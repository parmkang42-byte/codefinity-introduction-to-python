"""Court requests and the timing rules for booking them (pure logic, tested).

A request is "a court on <day> around <time>, give or take <flex> minutes".
``day`` is either a weekday name (repeats every week) or a YYYY-MM-DD date.

Life Time opens a whole day's courts at once, at ``RELEASE_TIME`` (9:00 AM)
``DAYS_AHEAD`` (8) days before: every Saturday court opens the Friday before
at 9:00 AM. So for a request on day D around time T, at that moment the bot
takes the best open slot within T ± flex, retrying for a few minutes in case
slots appear a little late.

"Best" means longest duration first (120 before 90 minutes), then closest to T.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

DAYS_AHEAD = 8
RELEASE_TIME = time(9, 0)      # local time a day's courts open, DAYS_AHEAD days before
RETRY_MINUTES = 5              # keep trying this long after the release
DURATIONS = (120, 90)          # minutes, most preferred first
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


@dataclass
class Request:
    day: str                    # "saturday" (weekly) or "2026-10-10" (one-off)
    time: str                   # "08:00" (24h)
    flex: int = 90              # minutes either side
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:6])
    booked: list[str] = field(default_factory=list)   # play dates already booked/attempted
    courts: list[int] = field(default_factory=list)   # only these court numbers (empty = any)
    later_only: bool = False    # "9 or later": nothing before the preferred time

    @property
    def weekly(self) -> bool:
        return self.day.lower() in WEEKDAYS

    def preferred_time(self) -> time:
        h, m = self.time.split(":")
        return time(int(h), int(m))

    def describe(self) -> str:
        when = (f"every {self.day.capitalize()}" if self.weekly
                else f"{date.fromisoformat(self.day):%a %b %-d, %Y}")
        where = f", Court {' or '.join(map(str, self.courts))} only" if self.courts else ""
        t = to_12h(self.preferred_time())
        span = f"{t} or later (up to +{self.flex} min)" if self.later_only else f"around {t} (±{self.flex} min)"
        return f"[{self.id}] {when} {span}{where}"

    def earliest_offset(self) -> int:
        """Minutes before the preferred time that are still OK."""
        return 0 if self.later_only else self.flex


@dataclass
class Slot:
    start: datetime             # tz-aware
    duration: int               # minutes
    resource_id: str
    court: str


# ---------------------------------------------------------------- parsing

def parse_time(text: str) -> str:
    """'8', '8am', '8a', '8:00 AM', '18:30', '1830', '18' -> 'HH:MM' (24h).
    Without am/pm the hour is read on the 24-hour clock ('8' = 8 AM, '18' = 6 PM)."""
    t = text.strip().lower().replace(".", "")
    m = (re.fullmatch(r"(\d{1,2})(?:[:h](\d{2}))?\s*(am?|pm?)?", t)
         or re.fullmatch(r"(\d{1,2})(\d{2})\s*(am?|pm?)?", t))        # 0800, 1830
    if not m:
        raise ValueError(f"can't read time {text!r} (try 8, 8:00 AM, 18:30 or 1830)")
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    ampm = {"a": "am", "p": "pm"}.get(m.group(3), m.group(3))
    if ampm and not 1 <= hour <= 12:
        raise ValueError(f"time out of range: {text!r}")
    if ampm == "pm" and hour != 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError(f"time out of range: {text!r}")
    return f"{hour:02d}:{minute:02d}"


MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def parse_day(text: str, today: date | None = None) -> str:
    """'Saturday'/'sat' -> 'saturday'; a date -> 'YYYY-MM-DD'.

    Dates: '2026-10-10', '10/10/2026', '10/10/26', and without a year '10/10',
    '10-10', 'Oct 10', 'October 10' (the next time that date comes around)."""
    t = " ".join(text.strip().lower().replace(",", " ").split())
    for name in WEEKDAYS:
        if t == name or (len(t) >= 3 and name.startswith(t)):
            return name
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%b %d %Y", "%B %d %Y"):
        try:
            return datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})", t)
    n = re.fullmatch(r"([a-z]{3,9})\.? (\d{1,2})", t)
    if n and n.group(1)[:3] in MONTHS:
        m, month, day = n, MONTHS.index(n.group(1)[:3]) + 1, int(n.group(2))
    elif m:
        month, day = int(m.group(1)), int(m.group(2))
    if m:
        today = today or date.today()
        for year in (today.year, today.year + 1, today.year + 2, today.year + 3, today.year + 4):
            try:
                d = date(year, month, day)
            except ValueError:
                continue                                  # e.g. Feb 29 in a non-leap year
            if d >= today:
                return d.isoformat()
    raise ValueError(f"can't read day {text!r} (try Saturday, 10/10 or 2026-10-10)")


LATER_RE = re.compile(r"\s*(\+|(or|and)?\s*(later|after|onwards?))\s*$", re.I)


def parse_time_request(text: str) -> tuple[str, bool]:
    """'9', '9am+', '9 or later' -> ('09:00', later_only)."""
    t = (text or "").strip()
    later = bool(LATER_RE.search(t))
    return parse_time(LATER_RE.sub("", t) if later else t), later


def parse_courts(text: str) -> list[int]:
    """'5,6', '5 or 6', 'Court 5, Court 6' -> [5, 6]; '' or 'any' -> [] (any court)."""
    return sorted({int(n) for n in re.findall(r"\d+", text or "")})


def court_number(name: str) -> int | None:
    m = re.search(r"\d+", name or "")
    return int(m.group()) if m else None


def to_12h(t: time) -> str:
    return datetime.combine(date(2000, 1, 1), t).strftime("%-I:%M %p")


# ---------------------------------------------------------------- timing

def next_play_date(req: Request, today: date) -> date | None:
    """The next play date for this request whose booking hasn't opened too long ago.

    For weekly requests that's the next matching weekday that is at least
    DAYS_AHEAD days out (i.e. its window opens today or later)."""
    if not req.weekly:
        d = date.fromisoformat(req.day)
        return d if d - timedelta(days=DAYS_AHEAD) >= today - timedelta(days=1) else None
    target = WEEKDAYS.index(req.day.lower())
    first = today + timedelta(days=DAYS_AHEAD - 1)      # allow a window that opened yesterday (late-night slots)
    return first + timedelta(days=(target - first.weekday()) % 7)


def opens_at(play_date: date, tz: ZoneInfo) -> datetime:
    """When the courts for ``play_date`` become bookable (all at once)."""
    return datetime.combine(play_date - timedelta(days=DAYS_AHEAD), RELEASE_TIME, tzinfo=tz)


def window(req: Request, play_date: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """(first moment to act, last moment worth trying) for this request."""
    act = opens_at(play_date, tz)
    return act, act + timedelta(minutes=RETRY_MINUTES)


def reject_reason(slot: Slot, req: Request, play_date: date, tz: ZoneInfo, now: datetime) -> str | None:
    """Why ``slot`` can't be booked for ``req`` (None if it can)."""
    pref = datetime.combine(play_date, req.preferred_time(), tzinfo=tz)
    if slot.start.date() != play_date:
        return "different day"
    delta = (slot.start - pref).total_seconds()
    if delta < -req.earliest_offset() * 60 or delta > req.flex * 60:
        return "outside the time range"
    if req.courts and court_number(slot.court) not in req.courts:
        return "not a requested court"
    if slot.duration not in DURATIONS:
        return f"only {slot.duration} min free"
    if opens_at(play_date, tz) > now:
        return "not open for booking yet"
    if slot.start <= now:
        return "already started"
    return None


def acceptable(slot: Slot, req: Request, play_date: date, tz: ZoneInfo, now: datetime) -> bool:
    return reject_reason(slot, req, play_date, tz, now) is None


def rank(slots: list[Slot], req: Request, play_date: date, tz: ZoneInfo, now: datetime) -> list[Slot]:
    """Acceptable, already-open slots, best first: longer, then closer to the preferred time."""
    pref = datetime.combine(play_date, req.preferred_time(), tzinfo=tz)
    ok = [s for s in slots if acceptable(s, req, play_date, tz, now)]
    return sorted(ok, key=lambda s: (-s.duration, abs((s.start - pref).total_seconds()), s.court))


def due(reqs: list[Request], now: datetime, tz: ZoneInfo, lookahead: timedelta) -> list[tuple[Request, date]]:
    """Requests whose act moment falls in [now - small grace, now + lookahead)
    and that haven't been handled for that play date yet."""
    out = []
    for req in reqs:
        play = next_play_date(req, now.date())
        if play is None or play.isoformat() in req.booked:
            continue
        act, last = window(req, play, tz)
        if now - timedelta(minutes=5) <= act < now + lookahead or act <= now <= last:
            out.append((req, play))
    return out


# ---------------------------------------------------------------- storage

def load(path: Path) -> list[Request]:
    if not path.exists():
        return []
    return [Request(**r) for r in json.loads(path.read_text() or "[]")]


def save(path: Path, reqs: list[Request]) -> None:
    path.write_text(json.dumps([asdict(r) for r in reqs], indent=2) + "\n")


def prune(reqs: list[Request], today: date) -> list[Request]:
    """Drop one-off requests that are done or in the past; trim weekly history."""
    keep = []
    for r in reqs:
        if not r.weekly:
            d = date.fromisoformat(r.day)
            if d < today or r.day in r.booked:
                continue
        r.booked = [b for b in r.booked if date.fromisoformat(b) >= today - timedelta(days=14)]
        keep.append(r)
    return keep
