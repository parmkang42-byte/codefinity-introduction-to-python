"""Book a Life Time tennis court the moment the reservation window opens.

Drives the my.lifetime.life website (the same backend the Android app uses)
with a headless Chromium via Playwright.  All settings come from environment
variables so that secrets never live in the repo; see README.md.

Usage:
    python booker.py              # wait for the window, then book
    python booker.py --dry-run    # go as far as the confirm button, don't click it
    python booker.py --now        # skip the wait (e.g. testing on an open day)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time as time_mod
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

import ltapi
from schedule import WEEKDAYS, decide, next_window, now_in, parse_hhmm

LOGIN_URL = "https://my.lifetime.life/login.html"

# Text patterns for the steps after picking a time slot.  The site's wording
# changes occasionally; tweak these after a --dry-run if a step stalls.
CONFIRM_BUTTON = re.compile(r"^\s*(reserve|book|confirm|finish|complete|submit)\b", re.I)
AGREE_LABEL = re.compile(r"agree|terms|waiver|acknowledge", re.I)
SUCCESS_TEXT = re.compile(r"confirmed|you'?re all set|reservation (is )?complete|successfully|see you", re.I)
FAILURE_TEXT = re.compile(
    r"no longer available|already (have|has) a reservation|limit (reached|exceeded)|"
    r"maximum (number of )?reservations|unable to (book|reserve|complete)", re.I)


@dataclass
class Config:
    username: str
    password: str
    booking_url: str
    timezone: str
    target_weekday: int
    target_time: str          # as shown on the site, e.g. "8:00 AM"
    days_ahead: int
    open_time: str            # local "HH:MM" the window opens
    date_param: str
    date_format: str
    preferred_courts: list[str]
    min_lead: timedelta
    max_lead: timedelta
    late_grace: timedelta
    retry_seconds: int
    ntfy_topic: str | None
    out_dir: Path

    @classmethod
    def from_env(cls) -> "Config":
        def env(name: str, default: str | None = None) -> str:
            value = os.environ.get(name, default)
            if value is None or value == "":
                sys.exit(f"Missing required setting {name}")
            return value

        courts = os.environ.get("LT_PREFERRED_COURTS", "")
        return cls(
            username=env("LT_USERNAME"),
            password=env("LT_PASSWORD"),
            booking_url=env("LT_BOOKING_URL"),
            timezone=env("LT_TIMEZONE", "America/Los_Angeles"),
            target_weekday=WEEKDAYS[env("LT_TARGET_WEEKDAY", "saturday").lower()],
            target_time=env("LT_TARGET_TIME", "8:00 AM"),
            days_ahead=int(env("LT_DAYS_AHEAD", "8")),
            open_time=env("LT_OPEN_TIME", "08:00"),
            date_param=env("LT_DATE_PARAM", "date"),
            date_format=env("LT_DATE_FORMAT", "%Y-%m-%d"),
            preferred_courts=[c.strip() for c in courts.split(",") if c.strip()],
            min_lead=timedelta(minutes=float(env("LT_MIN_LEAD_MINUTES", "0"))),
            max_lead=timedelta(minutes=float(env("LT_MAX_LEAD_MINUTES", "100"))),
            late_grace=timedelta(minutes=float(env("LT_LATE_GRACE_MINUTES", "10"))),
            retry_seconds=int(env("LT_RETRY_SECONDS", "180")),
            ntfy_topic=os.environ.get("NTFY_TOPIC") or None,
            out_dir=Path(env("LT_OUT_DIR", "out")),
        )


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S.%f')[:-3]}] {msg}", flush=True)


def notify(cfg: Config, title: str, message: str) -> None:
    """Push a notification to the ntfy Android app (optional)."""
    log(f"{title}: {message}")
    if not cfg.ntfy_topic:
        return
    req = urllib.request.Request(
        f"https://ntfy.sh/{cfg.ntfy_topic}", data=message.encode(),
        headers={"Title": title, "Tags": "tennis"})
    try:
        urllib.request.urlopen(req, timeout=10)
    except Exception as exc:  # a failed notification must not fail the booking
        log(f"ntfy failed: {exc}")


def url_for_date(cfg: Config, day: date) -> str:
    parts = urllib.parse.urlsplit(cfg.booking_url)
    query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
    query[cfg.date_param] = day.strftime(cfg.date_format)
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


def shot(page: Page, cfg: Config, name: str) -> None:
    cfg.out_dir.mkdir(parents=True, exist_ok=True)
    try:
        page.screenshot(path=str(cfg.out_dir / f"{name}.png"), full_page=True, timeout=5_000)
    except PlaywrightError as exc:
        log(f"screenshot {name} failed: {exc}")


def sleep_until(moment: datetime) -> None:
    while True:
        remaining = (moment - datetime.now(moment.tzinfo)).total_seconds()
        if remaining <= 0:
            return
        # Coarse sleeps first, then fine-grained near the deadline.
        time_mod.sleep(min(remaining, 30) if remaining > 2 else 0.05)


# Life Time's login.html redirects to a Microsoft Azure AD B2C sign-in page
# on auth.lifetime.life; its username box is #signInName (B2C's standard id).
USERNAME_FIELDS = ", ".join(
    f"{sel}:visible" for sel in (
        "#signInName", "#logonIdentifier", "#username", "#email", "input[type=email]",
        "input[name*=user i]", "input[id*=user i]", "input[name*=email i]"))


def finish_sign_in(page: Page) -> None:
    """After B2C accepts the password it bounces to my.lifetime.life/login/
    landing.html#code=..., whose script trades the code for a session and
    then redirects again. Navigating away before that finishes aborts the
    login, so wait until we've left both the auth host and /login/."""
    def signed_in(url: str) -> bool:
        parts = urllib.parse.urlsplit(url)
        # MSAL may bounce back to login.html afterwards, so don't treat
        # every /login path as "still signing in" - only the hand-off page.
        return "auth." not in parts.netloc and "landing" not in parts.path.lower()

    # wait_for_url, not a sleep loop: in Playwright's sync API page.url only
    # updates while Playwright is running, so time.sleep() would see a stale URL.
    try:
        page.wait_for_url(signed_in, timeout=30_000, wait_until="commit")
    except PlaywrightError:
        log("still on the sign-in hand-off page after 30s; continuing anyway")
    log(f"after sign-in: {where(page)}")
    log_session_state(page)


NAV_TIMEOUT = 45_000  # Life Time's pages are heavy; runners are slow


def goto(page: Page, url: str) -> None:
    """page.goto that tolerates slow pages and the site's own redirects."""
    for attempt in range(4):
        try:
            # "commit" = server answered; then give the page time to build.
            response = page.goto(url, wait_until="commit", timeout=NAV_TIMEOUT)
            want = urllib.parse.urlsplit(url).path
            if urllib.parse.urlsplit(page.url).path != want:
                chain, req = [], response.request if response else None
                while req is not None:
                    chain.append(scrub(urllib.parse.urlsplit(req.url).path))
                    req = req.redirected_from
                log(f"asked for {scrub(want)} but got {scrub(urllib.parse.urlsplit(page.url).path)}"
                    f" (server redirects: {' <- '.join(chain)})")
            break
        except PlaywrightError as exc:
            # The page we're leaving can still be running its own redirect
            # (Life Time's club page does); that cancels ours. Let it land, retry.
            if attempt == 3 or not re.search(r"interrupted by another navigation|ERR_ABORTED", str(exc)):
                raise
            log(f"navigation cancelled by the site's own redirect; retrying ({attempt + 1}/3)")
            page.wait_for_timeout(2_000)
    try:
        page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT)
    except PlaywrightError:
        log(f"page still loading after {NAV_TIMEOUT // 1000}s; carrying on: {where(page)}")


def where(page: Page) -> str:
    parts = urllib.parse.urlsplit(page.url)
    try:
        title = page.title()
    except PlaywrightError:
        title = "?"
    title = re.sub(r"\s+(in|at|-)\s+[^|]+", " (club)", scrub(title))  # "... in Bellevue | Life Time"
    return scrub(f"{parts.scheme}://{parts.netloc}{parts.path}") + f"  title={title!r}"


def scrub(text: str) -> str:
    """Drop query strings/fragments from URLs in messages: they can carry
    one-time sign-in codes and account ids, and this repo's logs are public."""
    text = re.sub(r"(https?://[^\s\"'?#]+)[?#][^\s\"']*", r"\1?...", text)
    # Hide account/member ids that can appear in API paths.
    text = re.sub(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", "(id)", text, flags=re.I)
    text = re.sub(r"\b\d{5,}\b", "(n)", text)
    text = re.sub(r"\b[0-9a-f]{24,}\b", "(hex)", text, flags=re.I)  # API keys, tokens
    # Hide which club: /clubs/<state>/<club>.html and /clubs/<state>/<club>/...
    text = re.sub(r"/clubs/[^\s\"'?#/]+/[^\s\"'?#/]+\.html", "/clubs/(club).html", text)
    return re.sub(r"/clubs/[^\s\"'?#/]+/[^\s\"'?#/]+/", "/clubs/(club)/", text)


def log_session_state(page: Page) -> None:
    """Log (without values) whether the site considers us signed in."""
    try:
        page.wait_for_load_state("domcontentloaded", timeout=10_000)
    except PlaywrightError:
        pass
    signals = []
    for label, pattern in (("'Log Out' link", r"log ?out|sign ?out"),
                           ("'My Account' link", r"my account|my profile"),
                           ("'Log In' link", r"^\s*(log ?in|sign ?in)\s*$")):
        try:
            loc = page.get_by_role("link", name=re.compile(pattern, re.I))
            if loc.count() and loc.first.is_visible():
                signals.append(label)
        except PlaywrightError:
            pass
    try:
        keys = page.evaluate("""() => [...Object.keys(localStorage), ...Object.keys(sessionStorage)]""")
        # Just count MSAL token-cache entries; key names can contain account ids.
        msal = sum(1 for k in keys if re.search(r"msal|idtoken|accesstoken|refreshtoken", k, re.I))
    except PlaywrightError:
        msal = "?"
    log(f"session check: visible={signals or 'none found'}; token-cache entries in storage={msal}")
    names = sorted({c["name"] for c in page.context.cookies() if "lifetime" in c["domain"]})
    log(f"cookie names on lifetime.life (names only): {[scrub(n) for n in names]}")


BLOCKED_TYPES = {"image", "media", "font"}
BLOCKED_HOSTS = re.compile(
    r"google-analytics|googletagmanager|doubleclick|googlesyndication|facebook|fbcdn|"
    r"hotjar|optimizely|demdex|omtrdc|everesttech|bing\.com|clarity\.ms|tiktok|"
    r"pinterest|linkedin|twitter|criteo|nr-data|newrelic|fullstory|quantserve|"
    r"adsrvr|scorecardresearch|yahoo|snapchat|reddit|youtube|vimeo", re.I)


def install_blocking(context) -> None:
    """Skip images/video/fonts and ad/analytics trackers: the bot doesn't need
    them and they were keeping Life Time's pages 'loading' for 45s+."""
    def handle(route, request=None):
        request = request or route.request
        if request.resource_type in BLOCKED_TYPES or BLOCKED_HOSTS.search(
                urllib.parse.urlsplit(request.url).netloc):
            route.abort()
        else:
            route.continue_()
    context.route("**/*", handle)


API_CALLS: dict[str, int] = {}


def record_api_calls(page: Page) -> None:
    """Remember which data endpoints the site calls (host+path only), so the
    booking can later be done directly instead of through the slow pages."""
    def on_request(request):
        if request.resource_type in ("xhr", "fetch"):
            parts = urllib.parse.urlsplit(request.url)
            if not BLOCKED_HOSTS.search(parts.netloc):
                key = scrub(f"{request.method} {parts.netloc}{parts.path}")
                API_CALLS[key] = API_CALLS.get(key, 0) + 1
    page.on("request", on_request)


def log_api_calls() -> None:
    interesting = [k for k in API_CALLS if re.search(r"api|book|resource|schedul|reserv|court", k, re.I)]
    log(f"data calls seen ({len(API_CALLS)} total), booking-related: {interesting[:25]}")
    log(f"all data calls: {list(API_CALLS)[:40]}")


def probe_url(page: Page, url: str) -> None:
    """Fetch the URL outside the browser tab (same cookies) and log what the
    server does with it: status, redirect target, and the API endpoints its
    HTML/JS refers to. Host+path only; this repo's logs are public."""
    try:
        first = page.context.request.get(url, max_redirects=0, timeout=NAV_TIMEOUT)
        loc = first.headers.get("location", "")
        log(f"probe: {scrub(urllib.parse.urlsplit(url).path)} -> HTTP {first.status}"
            + (f", redirects to {scrub(urllib.parse.urlsplit(loc)._replace(query='', fragment='').geturl())}" if loc else ""))
        final = page.context.request.get(url, timeout=NAV_TIMEOUT)
        body = final.text()
        log(f"probe: after redirects HTTP {final.status} at {scrub(final.url)}; "
            f"{len(body)} bytes; mentions booking/reservation: "
            f"{bool(re.search(r'resource-?booking|reserv', body, re.I))}")
        refs = set()
        for m in re.finditer(r"""(https?://[a-z0-9.-]*(?:api|lifetime)[a-z0-9.-]*)?(/[\w./-]*(?:api|schedul|booking|reserv|resource)[\w./-]*)""", body, re.I):
            refs.add(scrub((m.group(1) or "") + m.group(2)))
        log(f"probe: endpoints referenced in page ({len(refs)}): {sorted(refs)[:30]}")
    except Exception as exc:
        log(f"probe failed: {scrub(str(exc))[:200]}")


NAV_STORY: list[str] = []


def record_navigation_story(page: Page) -> None:
    """Remember main-frame navigations and page errors, to see what makes the
    booking page redirect itself away."""
    start = time_mod.monotonic()

    def stamp() -> str:
        return f"+{time_mod.monotonic() - start:5.1f}s"

    def on_nav(frame):
        if frame == page.main_frame:
            parts = urllib.parse.urlsplit(frame.url)
            NAV_STORY.append(f"{stamp()} page navigated to {scrub(parts.netloc + parts.path)}")

    def on_console(msg):
        if msg.type in ("error", "warning") and len(NAV_STORY) < 80:
            NAV_STORY.append(f"{stamp()} console {msg.type}: {scrub(msg.text)[:160]}")

    def on_error(err):
        NAV_STORY.append(f"{stamp()} page error: {scrub(str(err))[:160]}")

    page.on("framenavigated", on_nav)
    page.on("console", on_console)
    page.on("pageerror", on_error)


def log_navigation_story() -> None:
    # Only the stretch since the last blank page, i.e. the booking-page visit.
    idx = max((i for i, line in enumerate(NAV_STORY) if line.endswith("navigated to blank")), default=0)
    shown, prev, repeats = 0, None, 0
    for line in NAV_STORY[idx:]:
        body = re.sub(r"^\+\s*[\d.]+s ", "", line)
        if body == prev:
            repeats += 1
            continue
        if repeats:
            log(f"   ... repeated {repeats} more times")
        prev, repeats = body, 0
        log(line)
        shown += 1
        if shown >= 25:
            break
    if repeats:
        log(f"   ... repeated {repeats} more times")


API_SNIPPET_KEYS = (
    "resources/booking/search", "edge/api/resources/", "v2/reservations?",
    "getApimKey(){", "getSSOToken(){", "getJwe(){", "subscription-key\":",
)


def probe_scripts(page: Page, url: str) -> None:
    """Pull the booking page's own (public) scripts and log the API paths they
    use, so the bot can call the booking service directly if the page itself
    won't cooperate. No personal data is involved: these are static files."""
    try:
        html = page.context.request.get(url, timeout=NAV_TIMEOUT).text()
        params = [k for k, _ in urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query, keep_blank_values=True)]
        log(f"booking link query parameter names: {params}")
        for m in list(re.finditer(r"apim|clubId|club-id|data-club|resourceType|sportType", html, re.I))[:8]:
            ctx = " ".join(html[max(0, m.start() - 120):m.end() + 160].split())
            log(f"page config: {scrub(ctx)}")
        srcs = re.findall(r"""<script[^>]+src=["']([^"']+)["']""", html, re.I)
        own = [s for s in srcs if re.search(r"schedul|booking|resource|reserv", s, re.I)]
        rest = [s for s in srcs if s not in own and "clientlib" in s and "vendor" not in s]
        srcs = own + rest
        log(f"booking-app scripts: {[scrub(urllib.parse.urlsplit(s).path) for s in own]}")
        found: dict[str, None] = {}
        snippets = 0
        for src in srcs[:12]:
            js_url = urllib.parse.urljoin(url, src)
            js = page.context.request.get(js_url, timeout=NAV_TIMEOUT).text()
            for m in re.finditer(r"""["'`]([^"'`\s<>]{0,100}?(?:resource|booking|reserv|court|web-schedules)[^"'`\s<>]{0,100})["'`]""", js, re.I):
                path = m.group(1)
                if "/" in path and not path.endswith((".css", ".png", ".svg", ".html")):
                    found[scrub(path)] = None
            # Show how the booking app builds its API requests (URL, params,
            # headers) so the bot can make the same requests directly.
            for key in API_SNIPPET_KEYS:
                for n, m in enumerate(re.finditer(re.escape(key), js)):
                    if n >= 2 or snippets >= 30:
                        break
                    snippets += 1
                    ctx = " ".join(js[max(0, m.start() - 350):m.end() + 350].split())
                    log(f"api code [{key}]: {scrub(ctx)}")
            log(f"script {scrub(urllib.parse.urlsplit(js_url).path)}: {len(js)} bytes"
                f"{'; uses an API subscription-key header' if 'ocp-apim-subscription-key' in js.lower() else ''}")
        log(f"API-ish paths in booking scripts ({len(found)}): {list(found)[:60]}")
    except Exception as exc:
        log(f"script probe failed: {scrub(str(exc))[:200]}")


def select_club(page: Page, booking_url: str) -> None:
    """The booking page bounces away unless the site's remembered club matches
    the one in the link (a fresh browser gets a geo-guessed club). Visit the
    club's own page first, which is how a normal visit sets it."""
    parts = urllib.parse.urlsplit(booking_url)
    club_path = parts.path.rsplit("/", 1)[0] + ".html"   # /clubs/nv/x/resource-booking.html -> /clubs/nv/x.html
    club_url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, club_path, "", ""))
    page.goto("about:blank")
    goto(page, club_url)
    page.wait_for_timeout(3_000)
    stable = urllib.parse.urlsplit(page.url).path == club_path
    names = sorted({c["name"] for c in page.context.cookies() if re.search(r"club|location|home", c["name"], re.I)})
    log(f"visited club page (stayed there: {stable}); club-ish cookie names: {names}")
    # If the page offers "make this my club", accept it.
    btn = page.get_by_role("button", name=re.compile(r"(make|set) (this|as) (my|home) club|select (this )?club", re.I))
    try:
        if btn.count() and btn.first.is_visible():
            btn.first.click()
            log("clicked 'make this my club'")
            page.wait_for_timeout(2_000)
    except PlaywrightError:
        pass


def click_submit(page: Page) -> None:
    submit = page.locator("#next:visible")  # B2C's submit button
    if not submit.count():
        submit = page.get_by_role("button", name=re.compile(r"log ?in|sign ?in|next|continue", re.I))
    submit.first.click()


def login(page: Page, cfg: Config) -> None:
    log("logging in")
    page.goto(LOGIN_URL, wait_until="domcontentloaded")
    # Wait for the redirect to the real sign-in page to land; typing earlier
    # fills a page that is about to be replaced (the first failed run).
    try:
        page.wait_for_url(re.compile(r"auth\.lifetime\.life"), timeout=20_000)
    except PlaywrightError:
        log(f"no redirect to auth.lifetime.life; staying on {urllib.parse.urlsplit(page.url).netloc}")
    user = page.locator(USERNAME_FIELDS).first
    user.wait_for(state="visible", timeout=20_000)
    user.fill(cfg.username)
    if not user.input_value():
        raise RuntimeError("Username box didn't keep the typed value")
    password = page.locator("input[type=password]:visible").first
    if not password.count():
        # Two-step sign-in: submit the username, then the password appears.
        click_submit(page)
        password.wait_for(state="visible", timeout=20_000)
    password.fill(cfg.password)
    click_submit(page)
    # Success = the password box is gone (we navigated away, or the login
    # form was replaced in place). An error or bot check leaves it showing.
    password = page.locator("input[type=password]")
    deadline = time_mod.monotonic() + 30
    while time_mod.monotonic() < deadline:
        page.wait_for_timeout(500)
        try:
            if not password.count() or not password.first.is_visible():
                finish_sign_in(page)
                log("logged in")
                return
        except PlaywrightError:
            pass  # page mid-navigation
    shot(page, cfg, "login-failed")
    describe_page(page)
    raise RuntimeError("Login did not complete - see 'page says' lines above")


BLOCK_HINTS = re.compile(
    r"captcha|verify you are (a )?human|access denied|unusual (activity|traffic)|"
    r"verification code|one-time (pass)?code|check your (email|phone)", re.I)


def describe_page(page: Page) -> None:
    """Log where the browser ended up and any error text, for debugging.

    Deliberately avoids dumping the whole page (the repo's logs are public);
    GitHub also masks secret values if the site echoes them.
    """
    log(f"page is at {where(page)}")
    try:
        body = page.locator("body").inner_text(timeout=3_000)
    except PlaywrightError:
        body = ""
    if match := BLOCK_HINTS.search(body):
        log(f"page says (bot check / 2-step?): ...{body[max(0, match.start() - 80):match.end() + 80]!r}...")
    errors = page.locator("[role=alert], .error, .alert, [class*=error i], [class*=invalid i]")
    for i in range(min(errors.count(), 10)):
        try:
            # B2C ships hidden boilerplate errors (e.g. "cookies blocked");
            # only report what is actually shown.
            if not errors.nth(i).is_visible():
                continue
            text = errors.nth(i).inner_text(timeout=1_000).strip()
        except PlaywrightError:
            continue
        if text:
            log(f"page says: {text[:200]!r}")
    for frame in page.frames[1:]:
        if re.search(r"captcha|challenge|turnstile|akamai|perimeterx|px-", frame.url, re.I):
            log(f"page has a bot-check frame: {urllib.parse.urlsplit(frame.url).netloc}")


def slot_locator(page: Page, cfg: Config):
    hour_min, _, ampm = cfg.target_time.partition(" ")
    # Anchor to the start so "7:00 AM - 8:00 AM" doesn't match an 8:00 AM target.
    pattern = re.compile(rf"^\s*{re.escape(hour_min)}\s*{re.escape(ampm)}", re.I)
    return page.locator("a, button, [role=button]").filter(has_text=pattern)


def grab_slot(page: Page, cfg: Config, url: str) -> bool:
    """Reload until the target time slot appears, then click it."""
    deadline = time_mod.monotonic() + cfg.retry_seconds
    attempt = 0
    while time_mod.monotonic() < deadline:
        attempt += 1
        page.goto("about:blank")
        goto(page, url)
        slot = slot_locator(page, cfg)
        try:
            slot.first.wait_for(state="visible", timeout=4_000)
        except PlaywrightError:
            log(f"attempt {attempt}: {cfg.target_time} not bookable yet")
            if attempt == 1:
                describe_booking_page(page)
                log_navigation_story()
            if "resource-booking" not in page.url and attempt >= 2:
                raise RuntimeError("The site keeps redirecting away from the booking page "
                                   "(see 'page navigated'/'console error' lines)")
            continue
        log(f"attempt {attempt}: found {cfg.target_time}, clicking")
        slot.first.click()
        return True
    return False


TIME_TEXT = re.compile(r"\b\d{1,2}:\d{2}\s*[AP]M\b", re.I)


def describe_booking_page(page: Page) -> None:
    """Log the page and the clickable times on it, to tune the matching."""
    log(f"booking page: {where(page)}")
    if page.locator("input[type=password]:visible").count():
        log("booking page is asking for a password - the login session didn't stick")
    clickables = page.locator("a, button, [role=button]")
    times = []
    for i in range(min(clickables.count(), 300)):
        try:
            text = " ".join(clickables.nth(i).inner_text(timeout=500).split())
        except PlaywrightError:
            continue
        if TIME_TEXT.search(text) and clickables.nth(i).is_visible():
            times.append(text[:40])
    log(f"clickable times on page ({len(times)}): {times[:15]}")
    log_api_calls()
    if not times:
        body = " ".join(page.locator("body").inner_text(timeout=3_000).split())
        found = TIME_TEXT.findall(body)
        log(f"times anywhere in page text: {found[:15]}")


def finish_booking(page: Page, cfg: Config, dry_run: bool) -> str:
    """Walk the confirmation screens.  Returns a human-readable result."""
    for step in range(6):
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_timeout(500)
        body = page.locator("body").inner_text()
        if SUCCESS_TEXT.search(body):
            shot(page, cfg, "success")
            return "confirmed"
        if FAILURE_TEXT.search(body):
            shot(page, cfg, "failure")
            raise RuntimeError(f"Site reported a problem: {FAILURE_TEXT.search(body).group(0)!r}")

        for court in cfg.preferred_courts:
            option = page.get_by_text(court, exact=False)
            if option.count() and option.first.is_visible():
                log(f"choosing {court}")
                option.first.click()
                break

        for box in page.locator("input[type=checkbox]").all():
            label = box.evaluate("el => (el.labels && el.labels[0]?.innerText) || el.getAttribute('aria-label') || ''")
            if box.is_visible() and not box.is_checked() and AGREE_LABEL.search(label):
                box.check()

        button = page.get_by_role("button", name=CONFIRM_BUTTON)
        if not button.count():
            shot(page, cfg, f"stuck-step{step}")
            raise RuntimeError("No confirm/reserve button found - see stuck screenshot")
        if dry_run:
            shot(page, cfg, "dry-run-before-confirm")
            return f"dry run stopped before clicking {button.first.inner_text().strip()!r}"
        log(f"step {step}: clicking {button.first.inner_text().strip()!r}")
        button.first.click()
    shot(page, cfg, "no-confirmation")
    raise RuntimeError("Clicked through but never saw a confirmation message")


def api_probe(cfg: Config, url: str, target: date) -> int:
    """Dry run over the booking API: no browser, nothing gets booked."""
    try:
        api = ltapi.load_config(url)
        log(f"api config: host={urllib.parse.urlsplit(api.apim_url).netloc}, clubId={api.club_id}, key found")
        params = {k: v for k, v in urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)
                  if k != "hideModal"}
        log(f"search params: { {k: (v if k != 'clubId' else '(club)') for k, v in params.items()} }")
        ltapi.login(api, cfg.username, cfg.password, log)
        # The booking page always sends homeClub (the member's club) too.
        params = {"homeClub": params.get("clubId"), **params}
        tok = str(api.login_fields.get("token", ""))
        sso = str(api.login_fields.get("ssoId", ""))
        # Harmless look-ups to learn which way of sending the token it wants.
        variants = [
            ("homeClub, JWE+SSOID", params, {"X-LTF-JWE": tok, "X-LTF-SSOID": sso}),
            ("homeClub, PROFILE+SSOID", params, {"X-LTF-PROFILE": tok, "X-LTF-SSOID": sso}),
            ("homeClub, JWE+PROFILE+SSOID", params, {"X-LTF-JWE": tok, "X-LTF-PROFILE": tok, "X-LTF-SSOID": sso}),
            ("homeClub, no auth", params, {}),
            ("homeClub, JWE+SSOID, no time/duration",
             {k: v for k, v in params.items() if k not in ("startTime", "duration")},
             {"X-LTF-JWE": tok, "X-LTF-SSOID": sso}),
        ]
        body = None
        for label, p, hdrs in variants:
            status, resp = ltapi.try_search(api, p, label, log, headers=hdrs)
            if status == 200 and body is None:
                body, params = resp, p
                api.headers = hdrs
        if body is None:
            raise ltapi.ApiError("every search variant failed (see 'search [...]' lines)")
        times = ltapi.summarize_times(body)
        log(f"times in search results ({len(times)}): {times}")
        # Learn what a slot looks like and how the app reserves one.
        slots = ltapi.find_slots(body, cfg.target_time)
        log(f"{len(slots)} slot(s) match {cfg.target_time}")
        for slot in slots[:2]:
            log(f"slot detail: {scrub(json.dumps(slot))[:1500]}")
        if slots:
            slot = slots[0]
            # What the booking page links to when you tap this slot:
            res_url = urllib.parse.urljoin(url, "/account/reservations.html") + "?" + urllib.parse.urlencode(
                {"resourceId": slot.get("resourceId"), "start": slot.get("start"), "duration": slot.get("duration")})
            status, detail = ltapi.get_resource(api, slot.get("resourceId", ""), log)
            if status == 200:
                log(f"resource details (values): {scrub(json.dumps(detail))[:1500]}")
            try:
                for js_url, js in ltapi.page_scripts(res_url, lambda m: log(scrub(m))):
                    name = urllib.parse.urlsplit(js_url).path.rsplit("/", 1)[-1]
                    hits = 0
                    for m in re.finditer(r'key:"([^"]+-(?:post|put|delete|patch)[^"]*)"', js):
                        log(f"[{name}] write endpoint: {scrub(' '.join(js[m.start():m.end() + 260].split()))}")
                        hits += 1
                    for key in ("resourceId", "edge/api/resources", "/registration", "reserveResource",
                                "createReservation", "agreement", "waiver"):
                        for n, hit in enumerate(re.finditer(re.escape(key), js)):
                            if n >= 2:
                                break
                            hits += 1
                            ctx = " ".join(js[max(0, hit.start() - 300):hit.end() + 400].split())
                            log(f"[{name}] code [{key}] #{n + 1}: {scrub(ctx)}")
                    if not hits:
                        log(f"[{name}] ({len(js)} bytes) nothing booking-related")
            except Exception as exc:
                log(f"reservation page read failed: {scrub(str(exc))[:150]}")
        want = cfg.target_time.replace(" ", "").lower()
        hit = any(want in t.replace(" ", "").lower() for t in times)
        notify(cfg, "Tennis dry run (API)",
               f"{target:%a %b %d}: login ok, search ok, {len(times)} times; {cfg.target_time} {'seen' if hit else 'not seen'}")
        return 0
    except Exception as exc:
        notify(cfg, "Tennis dry run (API) FAILED", scrub(str(exc))[:300])
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--now", action="store_true", help="don't wait for the window")
    parser.add_argument("--date", help="override target date YYYY-MM-DD")
    args = parser.parse_args()
    cfg = Config.from_env()

    now = now_in(cfg.timezone)
    window = next_window(now, cfg.target_weekday, cfg.days_ahead,
                         parse_hhmm(cfg.open_time), cfg.late_grace)
    target = date.fromisoformat(args.date) if args.date else window.target_date

    if not args.now:
        decision = decide(now, window, cfg.min_lead, cfg.max_lead, cfg.late_grace)
        log(f"target {target} {cfg.target_time}; {decision.reason}")
        if not decision.act:
            return 0
    log(f"target {target:%A %Y-%m-%d} {cfg.target_time}")

    url = url_for_date(cfg, target)
    if args.dry_run:
        # The website's pages loop in a headless browser, so test the direct
        # API route instead: log in, search courts, report what came back.
        return api_probe(cfg, url, target)
    with sync_playwright() as p:
        # channel="chromium" = full Chrome in new headless mode, which looks far
        # more like a normal browser to bot filters than the stripped-down
        # headless shell; the UA drops the "HeadlessChrome" giveaway.
        browser = p.chromium.launch(
            channel="chromium", headless=True,
            args=["--disable-blink-features=AutomationControlled"])
        probe = browser.new_page()
        ua = probe.evaluate("navigator.userAgent").replace("HeadlessChrome", "Chrome")
        probe.close()
        context = browser.new_context(
            timezone_id=cfg.timezone, locale="en-US", user_agent=ua,
            viewport={"width": 1280, "height": 900})
        install_blocking(context)
        page = context.new_page()
        record_api_calls(page)
        record_navigation_story(page)
        page.set_default_timeout(15_000)
        page.set_default_navigation_timeout(NAV_TIMEOUT)
        try:
            if not args.now:
                # Log in ~3 min early so the session is fresh but ready.
                sleep_until(window.open_at - timedelta(minutes=3))
            login(page, cfg)
            probe_url(page, url)
            probe_scripts(page, url)
            page.goto("about:blank")
            goto(page, url)
            shot(page, cfg, "booking-page-before-open")
            if not args.now:
                log(f"waiting for {window.open_at:%H:%M:%S %Z}")
                sleep_until(window.open_at)
            if not grab_slot(page, cfg, url):
                shot(page, cfg, "slot-never-appeared")
                raise RuntimeError(f"{cfg.target_time} never became bookable within {cfg.retry_seconds}s")
            result = finish_booking(page, cfg, args.dry_run)
        except Exception as exc:
            shot(page, cfg, "error")
            try:
                describe_page(page)
                log_api_calls()
            except Exception:
                pass
            notify(cfg, "Tennis booking FAILED", scrub(f"{target:%a %b %d} {cfg.target_time}: {exc}"))
            return 1
        finally:
            browser.close()

    notify(cfg, "Tennis court booked" if not args.dry_run else "Tennis dry run",
           f"{target:%a %b %d} {cfg.target_time}: {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
