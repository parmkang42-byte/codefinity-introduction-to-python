"""Court-request bot: keeps a list of wanted courts and books each one the
moment its day opens (9:00 AM, 8 days ahead), via Life Time's booking API.

    python bot.py add --day saturday --time "8:00 AM" [--flex 90]
    python bot.py add --day 2026-10-10 --time 7pm
    python bot.py remove --id 3f9a1c        (or --id all)
    python bot.py list
    python bot.py check                     (hourly: act on requests opening soon)
    python bot.py try --day 2026-10-03 --time 7pm   (show what it would book right now)

Settings come from environment variables (GitHub secrets/variables):
LT_USERNAME, LT_PASSWORD, LT_BOOKING_URL (sport + club), LT_TIMEZONE,
NTFY_TOPIC (optional push notifications), LT_BOOK=true to actually book
(otherwise it only reports what it would book).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time as time_mod
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import ltapi
import plan

HERE = Path(__file__).resolve().parent
REQUESTS = HERE / "requests.json"


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name) or default
    if not value:
        sys.exit(f"Missing required setting {name}")
    return value


def notify(title: str, message: str, urgent: bool = False) -> None:
    log(f"{title}: {message}")
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        return
    headers = {"Title": title, "Tags": "tennis"}
    if urgent:                                     # rings through on the phone
        headers.update({"Priority": "urgent", "Tags": "tennis,rotating_light"})
    try:
        urllib.request.urlopen(urllib.request.Request(
            f"https://ntfy.sh/{topic}", data=message.encode(), headers=headers),
            timeout=10)
    except Exception as exc:
        log(f"notification failed: {exc}")


def tz() -> ZoneInfo:
    return ZoneInfo(env("LT_TIMEZONE", "America/Los_Angeles"))


def sleep_until(moment: datetime) -> None:
    while (remaining := (moment - datetime.now(moment.tzinfo)).total_seconds()) > 0:
        time_mod.sleep(min(remaining, 30) if remaining > 2 else 0.05)


class Session:
    """Logged-in API session (log in lazily, once)."""

    def __init__(self) -> None:
        self.booking_url = env("LT_BOOKING_URL")
        self.api = ltapi.load_config(self.booking_url)
        self.base = ltapi.search_params(self.booking_url, self.api.club_id)
        self.logged_in = False

    def login(self) -> None:
        if not self.logged_in:
            ltapi.login(self.api, env("LT_USERNAME"), env("LT_PASSWORD"), log)
            self.logged_in = True

    last_seen: list[plan.Slot] = []

    def open_slots(self, play_date, req: plan.Request) -> list[plan.Slot]:
        """Open 120/90-minute slots, searched from the start of the request's
        window and from the preferred time (the API returns a window of times
        after startTime rather than the whole day)."""
        self.login()
        pref = req.preferred_time()
        pref_s = pref.hour * 3600 + pref.minute * 60
        # Each search returns courts starting at (about) startTime, so ask for
        # every half hour in the window, preferred time first.
        offsets = sorted(range(-req.flex, req.flex + 1, 30), key=abs)
        starts = [pref_s + o * 60 for o in offsets if 0 <= pref_s + o * 60 < 24 * 3600]
        slots: list[plan.Slot] = []
        for dur in plan.DURATIONS:
            for start in starts:
                slots += ltapi.search_slots(self.api, self.base, play_date, dur, log, start)
        unique = {(s.resource_id, s.start, s.duration): s for s in slots}
        self.last_seen = list(unique.values())
        return self.last_seen

    def why_none(self, req: plan.Request, play_date, now: datetime) -> str:
        """Short account of the nearby free courts that were turned down."""
        seen: dict[tuple, str] = {}
        for s in sorted(self.last_seen, key=lambda s: (s.start, -s.duration)):
            why = plan.reject_reason(s, req, play_date, tz(), now)
            if why and not why.startswith("outside") and why != "not a requested court":
                seen.setdefault((s.court, s.start), f"{s.court} {s.start:%-I:%M %p} ({why})")
        return ("; free nearby but not usable: " + ", ".join(list(seen.values())[:6])) if seen else ""


SLOT_DEBUG: list[str] = ltapi.RAW_SLOTS


def booking_enabled() -> bool:
    return os.environ.get("LT_BOOK", "").strip().lower() == "true"


def slot_label(slot: plan.Slot) -> str:
    return f"{slot.court}, {slot.start:%a %b %-d %-I:%M %p}, {slot.duration} min"


def notify_hold(slot: plan.Slot) -> None:
    notify("Tennis court HELD - confirm now",
           f"{slot_label(slot)} is held for you. Life Time wants a CAPTCHA, so open the "
           "Life Time app now and finish the booking - the hold only lasts a few minutes.",
           urgent=True)


def book_best(sess: Session, req: plan.Request, play_date, now: datetime,
              ranked: list[plan.Slot] | None = None,
              allow_booking: bool = False) -> tuple[plan.Slot | None, str]:
    """Book the best open slot for req - only if allow_booking; otherwise just report it.
    Returns (slot, outcome) with outcome "booked", "would", "held" or "none"."""
    if ranked is None:
        ranked = plan.rank(sess.open_slots(play_date, req), req, play_date, tz(), now)
    for slot in ranked[:3]:                       # if a court is snapped up mid-attempt, try the next
        label = slot_label(slot)
        if not allow_booking:
            log(f"WOULD BOOK: {label}")
            return slot, "would"
        try:
            ltapi.reserve(sess.api, slot, log)
            log(f"BOOKED: {label}")
            return slot, "booked"
        except ltapi.CaptchaHold:
            # The court is ours for a few minutes; hand the human check to the member.
            notify_hold(slot)
            return slot, "held"
        except ltapi.ApiError as exc:
            log(f"couldn't book {label}: {exc}")
    return None, "none"


def run_request(sess: Session, req: plan.Request, play_date) -> str:
    """Wait for the request's window, then keep trying until booked or out of window."""
    zone = tz()
    act, last = plan.window(req, play_date, zone)
    log(f"{req.describe()}: play {play_date}, act at {act:%a %-I:%M %p}, give up after {last:%-I:%M %p}")
    sleep_until(act - timedelta(minutes=2))
    sess.login()                                   # log in just before it opens
    sleep_until(act)
    while True:
        now = datetime.now(zone)
        slot, outcome = book_best(sess, req, play_date, now, allow_booking=booking_enabled())
        if slot:
            verb = {"booked": "Booked", "would": "Would book",
                    "held": "Held (waiting for you to confirm in the app)"}[outcome]
            return f"{verb} {slot.court}, {slot.start:%a %b %-d, %-I:%M %p}, {slot.duration} min"
        if now >= last:
            return (f"No court found for {play_date:%a %b %-d} within ±{req.flex} min of "
                    f"{plan.to_12h(req.preferred_time())}" + sess.why_none(req, play_date, now))
        # Right at an opening, retry quickly for a minute (slots can appear a few
        # seconds late); otherwise wait for the next half-hour slot to open.
        if (now - act).total_seconds() % 1800 < 60:
            time_mod.sleep(3)
        else:
            nxt = now.replace(second=0, microsecond=0) + timedelta(minutes=30 - now.minute % 30)
            sleep_until(min(nxt, last))


def cmd_check(args) -> int:
    zone = tz()
    reqs = plan.prune(plan.load(REQUESTS), datetime.now(zone).date())
    plan.save(REQUESTS, reqs)
    todo = plan.due(reqs, datetime.now(zone), zone, timedelta(minutes=args.lookahead))
    if not todo:
        log(f"nothing opening in the next {args.lookahead} min ({len(reqs)} request(s) on file)")
        return 0
    sess = Session()
    todo.sort(key=lambda rp: plan.window(rp[0], rp[1], zone)[0])
    failed = False
    for req, play in todo:
        try:
            result = run_request(sess, req, play)
            notify("Tennis court", result)
        except Exception as exc:
            failed = True
            notify("Tennis booking FAILED", f"{req.describe()}: {exc}")
        req.booked.append(play.isoformat())         # don't try the same date again
        plan.save(REQUESTS, plan.prune(reqs, datetime.now(zone).date()))
    return 1 if failed else 0


def cmd_try(args) -> int:
    """Show (or with LT_BOOK=true, make) the best booking for a date right now, ignoring timing."""
    req = new_request(args)
    if req.weekly:
        sys.exit("try needs a date, e.g. 2026-10-03")
    play = datetime.fromisoformat(req.day).date()
    sess = Session()
    now = datetime.now(tz())
    ranked = plan.rank(sess.open_slots(play, req), req, play, tz(), now)
    log(f"{len(ranked)} acceptable slot(s) for {req.describe()}:")
    if not ranked:
        log("  nothing usable" + sess.why_none(req, play, now))
    for s in ranked[:10]:
        log(f"  {s.court:10} {s.start:%-I:%M %p}  {s.duration} min")
    slot, _ = book_best(sess, req, play, now, ranked, allow_booking=False)  # test: never books
    notify("Tennis test", f"{play:%a %b %-d} ~{plan.to_12h(req.preferred_time())}: "
           + (f"best is {slot.court} {slot.start:%-I:%M %p} {slot.duration} min" if slot else "nothing suitable"))
    return 0


PROBE_KEYS = tuple(k for k in os.environ.get("LT_PROBE_KEYS", "").split("|") if k) or (
    "includeTimestampHeader&&", ".putComplete(", ".postRequest().then", "waiverContent",
    "acceptedDocuments", "captcha-sitekey", "regId:",
)


def cmd_probe(args) -> int:
    """Read-only: log how the booking app builds its 'start booking' and
    'complete' requests (from Life Time's public page script)."""
    js = ltapi.fetch_app_js(env("LT_BOOKING_URL"))
    log(f"booking app script: {len(js)} bytes")
    shown = 0
    for key in PROBE_KEYS:
        for n, hit in enumerate(re.finditer(re.escape(key), js)):
            if n >= 3 or shown >= 40:
                break
            shown += 1
            ctx = " ".join(js[max(0, hit.start() - 400):hit.end() + 600].split())
            log(f"code [{key}] #{n + 1}: {ctx}")
    return 0


ACCOUNT_PAGES = ("/account/my-reservations.html", "/account/reservations.html",
                 "/account/my-schedule.html", "/account/schedule.html")
LIST_HINTS = re.compile(r"registration|reservation|schedule|upcoming|member|cancel", re.I)


def endpoint_catalog(js: str, name: str) -> None:
    """Log the API endpoints a Life Time page script defines (names, and the
    code around the ones that look like 'my reservations' / cancel)."""
    keys = sorted(set(re.findall(r'key:"([A-Za-z0-9_.-]+-(?:get|post|put|delete|patch)[A-Za-z0-9_-]*)"', js)))
    log(f"[{name}] {len(js)} bytes, {len(keys)} endpoints: {keys[:80]}")
    shown = 0
    for k in keys:
        if LIST_HINTS.search(k) and shown < 25:
            m = re.search(re.escape(f'key:"{k}"'), js)
            log(f"[{name}] {k}: {' '.join(js[m.start():m.end() + 420].split())}")
            shown += 1
    for word in ("/registrations", "upcoming", "myReservations", "my-reservations"):
        for n, hit in enumerate(re.finditer(re.escape(word), js)):
            if n >= 2:
                break
            log(f"[{name}] code [{word}] #{n + 1}: {' '.join(js[max(0, hit.start() - 250):hit.end() + 350].split())}")


def cmd_discover(args) -> int:
    """Read-only: find how Life Time lists a member's reservations - from the
    public page scripts, plus GETs of the reservations endpoint (logs only the
    reply's structure, never its values)."""
    url = env("LT_BOOKING_URL")
    js = ltapi.fetch_app_js(url)
    for word in ("handleCtaClicked(s){", 'type==="cancel"', "deleteCancel(this", "deleteCancel(e", "deleteCancel(t"):
        for n, hit in enumerate(re.finditer(re.escape(word), js)):
            if n >= 3:
                break
            log(f"use [{word}] #{n + 1}: {' '.join(js[max(0, hit.start() - 600):hit.end() + 600].split())}")
    sess = Session()
    sess.login()
    status, body = ltapi._request("GET", f"{sess.api.apim_url}ux/web-schedules/v3/reservations",
                                  ltapi.base_headers(sess.api))
    mask = lambda v: re.sub(r"[A-Za-z]", "a", re.sub(r"\d", "9", str(v)))   # format, not value
    for r in (body or {}).get("results", [])[:3]:
        reg = r.get("registration") or {}
        log(f"reservation: type={r.get('reservationType')!r} category={r.get('category')!r} "
            f"eventName={r.get('eventName')!r} id~{mask(r.get('id'))} eventId~{mask(r.get('eventId'))}")
        log(f"  registration keys: {sorted(reg)}; rules: {ltapi.shape(reg.get('rules'))[:400]}")
        for m in (reg.get("registeredMembers") or [])[:1]:
            log(f"  registeredMember keys: {sorted(m)}")
            log(f"  attendeeId~{mask(m.get('attendeeId'))} id~{mask(m.get('id'))}")
            for cta in (m.get("cancelCtas") or [])[:4]:
                log("  cancelCta: " + re.sub(r"\d", "9", str(cta))[:400])
    return 0


def cmd_booktest(args) -> int:
    """End-to-end check: really book the best slot for a date, then cancel it at once."""
    req = new_request(args)
    if req.weekly:
        sys.exit("booktest needs a date, e.g. 2026-10-03")
    play = datetime.fromisoformat(req.day).date()
    sess = Session()
    ranked = plan.rank(sess.open_slots(play, req), req, play, tz(), datetime.now(tz()))
    if not ranked:
        notify("Tennis book-and-cancel test", "no suitable court to test with")
        return 1
    slot = ranked[0]
    label = slot_label(slot)
    try:
        reg = ltapi.reserve(sess.api, slot, log)
    except ltapi.CaptchaHold:
        notify("Tennis book-and-cancel test",
               f"{label}: held, but Life Time wants a CAPTCHA to confirm. This is only a test - "
               "don't confirm it; the hold expires on its own in a few minutes.", urgent=True)
        return 1
    except ltapi.ApiError as exc:
        notify("Tennis book-and-cancel test FAILED", f"{label}: {exc}")
        return 1
    log(f"BOOKED {label}; cancelling it now")
    ok = ltapi.cancel(sess.api, reg, log)
    notify("Tennis book-and-cancel test",
           f"booked and {'cancelled' if ok else 'COULD NOT CANCEL - please cancel it in the app'}: {label}")
    return 0 if ok else 1


def new_request(args) -> plan.Request:
    today = datetime.now(tz()).date()
    return plan.Request(plan.parse_day(args.day, today), plan.parse_time(args.time), args.flex,
                        courts=plan.parse_courts(getattr(args, "courts", "")))


def cmd_add(args) -> int:
    req = new_request(args)
    now = datetime.now(tz())
    if not req.weekly:
        play = datetime.fromisoformat(req.day).date()
        if play < now.date():
            notify("Court request NOT added", f"{req.describe()}: that date has passed.")
            return 1
        if plan.window(req, play, tz())[0] <= now:
            return book_now(req, play)
    reqs = plan.load(REQUESTS) + [req]
    plan.save(REQUESTS, reqs)
    notify("Court request added", req.describe())
    return cmd_list(args, push=False)


def book_now(req: plan.Request, play) -> int:
    """A one-off date whose preferred time is already open: book the best free
    court now (same rules as at an opening, and still trying later slots in the
    range as they open). Nothing is saved, so the hourly check can't repeat it."""
    log(f"{req.describe()}: already open for booking - booking now")
    try:
        result = run_request(Session(), req, play)
    except Exception as exc:
        notify("Tennis booking FAILED", f"{req.describe()}: {exc}")
        return 1
    notify("Tennis court", result)
    return 0


def cmd_remove(args) -> int:
    reqs = plan.load(REQUESTS)
    keep = [] if args.id == "all" else [r for r in reqs if r.id != args.id]
    if len(keep) == len(reqs):
        log(f"no request with id {args.id}")
        return 1
    plan.save(REQUESTS, keep)
    log(f"removed {len(reqs) - len(keep)} request(s)")
    return cmd_list(args)                          # pushes the remaining list


def cmd_list(args, push: bool = True) -> int:
    reqs = plan.load(REQUESTS)
    zone = tz()
    today = datetime.now(zone).date()
    lines = []
    for r in reqs:
        play = plan.next_play_date(r, today)
        while play and r.weekly and play.isoformat() in r.booked:    # already handled -> next week
            play += timedelta(days=7)
        if play and play.isoformat() in r.booked:
            play = None
        nxt = f"next: {play:%a %b %-d}, tries at {plan.window(r, play, zone)[0]:%a %b %-d %-I:%M %p}" if play else "done"
        lines.append(f"{r.describe()} - {nxt}")
    for line in lines or ["no court requests on file"]:
        log(line)
    if push and os.environ.get("NTFY_TOPIC"):
        notify("Tennis requests", "\n".join(lines) or "No court requests on file")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Life Time court-request bot")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("add", "try", "booktest"):
        s = sub.add_parser(name)
        s.add_argument("--day", required=True)
        s.add_argument("--time", required=True)
        s.add_argument("--flex", type=int, default=90)
        s.add_argument("--courts", default="", help="only these courts, e.g. '4,5' (blank = any)")
    sub.add_parser("remove").add_argument("--id", required=True)
    sub.add_parser("list")
    sub.add_parser("probe")
    sub.add_parser("discover")
    sub.add_parser("check").add_argument("--lookahead", type=int, default=65)
    args = p.parse_args()
    try:
        return run(args)
    except ValueError as exc:                    # a day or time it couldn't read
        notify("Court bot: couldn't read that", str(exc))
        return 1


def run(args) -> int:
    return {"add": cmd_add, "try": cmd_try, "remove": cmd_remove, "list": cmd_list,
            "probe": cmd_probe, "discover": cmd_discover, "check": cmd_check, "booktest": cmd_booktest}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
