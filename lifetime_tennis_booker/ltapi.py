"""Talk to Life Time's booking API directly (no browser).

The court-booking page is a thin shell around this API; its own script
(schedules-components.min.js) sends every request to
``{apimUrl}ux/web-schedules/v2/...`` with these headers:

    ocp-apim-subscription-key: <apimKey from the page's public config>
    X-LTF-SSOID / X-LTF-JWE / X-LTF-PROFILE / X-LTF-CT: the member's tokens

Logging here never prints token values: only HTTP statuses, key names and
the shape of responses, because this repo's Actions logs are public.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36")


@dataclass
class ApiConfig:
    apim_url: str          # e.g. https://api.lifetimefitness.com/
    apim_key: str          # public subscription key embedded in the page
    club_id: str           # e.g. "239"
    headers: dict = field(default_factory=dict)  # auth headers after login
    login_fields: dict = field(default_factory=dict)


class CaptchaHold(RuntimeError):
    """The court is held (registration started) but Life Time wants a human
    check to confirm it. The hold is left in place for the member to finish."""

    def __init__(self, reg_id: str) -> None:
        super().__init__("Life Time asked for a CAPTCHA - court is held for you to confirm in the app")
        self.reg_id = reg_id


class ApiError(RuntimeError):
    pass


def _request(method: str, url: str, headers: dict, body: dict | None = None,
             timeout: float = 20) -> tuple[int, object]:
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {"User-Agent": UA, "Accept": "application/json", **headers}
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            status = resp.status
    except urllib.error.HTTPError as exc:
        raw, status = exc.read(), exc.code
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, raw[:300].decode(errors="replace")


def load_config(booking_url: str) -> ApiConfig:
    """Read apimUrl / apimKey / clubId from the booking page's public HTML."""
    status, _ = 0, None
    req = urllib.request.Request(booking_url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        html = resp.read().decode(errors="replace")
    def find(pattern: str) -> str | None:
        m = re.search(pattern, html)
        return m.group(1) if m else None
    apim_url = find(r'"apimUrl"\s*:\s*"([^"]+)"') or "https://api.lifetimefitness.com/"
    apim_key = find(r'"apimKey"\s*:\s*"([^"]+)"')
    club_id = (dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(booking_url).query)).get("clubId")
               or find(r'"clubId"\s*:\s*"?(\d+)') or find(r'"mmsClubId"\s*:\s*(\d+)'))
    if not apim_key:
        raise ApiError("couldn't find apimKey in the booking page")
    if not apim_url.endswith("/"):
        apim_url += "/"
    return ApiConfig(apim_url=apim_url, apim_key=apim_key, club_id=club_id or "")


def base_headers(cfg: ApiConfig) -> dict:
    return {"ocp-apim-subscription-key": cfg.apim_key, "Pragma": "no-cache", **cfg.headers}


def shape(obj, depth: int = 0) -> str:
    """Describe a JSON value's structure without its (possibly personal) values."""
    if depth > 3:
        return "…"
    if isinstance(obj, dict):
        return "{" + ", ".join(f"{k}: {shape(v, depth + 1)}" for k, v in list(obj.items())[:25]) + "}"
    if isinstance(obj, list):
        return f"[{len(obj)} × {shape(obj[0], depth + 1)}]" if obj else "[]"
    return type(obj).__name__


def login(cfg: ApiConfig, username: str, password: str, log) -> None:
    """Log in through the API and store the auth headers on cfg."""
    url = cfg.apim_url + "auth/v2/login"
    status, body = _request("POST", url, {"ocp-apim-subscription-key": cfg.apim_key},
                            {"username": username, "password": password})
    keys = sorted(body) if isinstance(body, dict) else type(body).__name__
    log(f"api login: HTTP {status}; response keys: {keys}")
    if status != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else None
        raise ApiError(f"API login failed (HTTP {status}{': ' + str(msg)[:120] if msg else ''})")
    cfg.login_fields = {k: v for k, v in body.items() if isinstance(v, (str, int))}
    token = body.get("token") or body.get("jwe") or body.get("accessToken")
    sso = body.get("ssoId") or body.get("ssoid")
    if token:
        cfg.headers["X-LTF-JWE"] = token
    if sso:
        cfg.headers["X-LTF-SSOID"] = sso
    if not cfg.headers:
        raise ApiError(f"API login returned no token fields (keys: {keys})")


def search_courts(cfg: ApiConfig, params: dict, log) -> object:
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    url = cfg.apim_url + "ux/web-schedules/v2/resources/booking/search?" + query
    status, body = _request("GET", url, base_headers(cfg))
    log(f"api search: HTTP {status}; params={sorted(k for k, v in params.items() if v)}; shape: {shape(body)[:900]}")
    if status != 200:
        raise ApiError(f"court search failed (HTTP {status}) {error_text(body)}")
    return body


def error_text(body) -> str:
    """Error reason from a JSON error body (RFC 7807 problem details or plain)."""
    if isinstance(body, dict):
        parts = [str(body.get(k)) for k in ("title", "detail", "message", "errors") if body.get(k)]
        return " | ".join(parts)[:300]
    return str(body)[:300]


def try_search(cfg: ApiConfig, params: dict, label: str, log,
               headers: dict | None = None) -> tuple[int, object]:
    """One search attempt, logged with its label; never raises.
    ``headers`` replaces the auth headers for this attempt when given."""
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    hdrs = ({"ocp-apim-subscription-key": cfg.apim_key, "Pragma": "no-cache", **headers}
            if headers is not None else base_headers(cfg))
    status, body = _request("GET", cfg.apim_url + "ux/web-schedules/v2/resources/booking/search?" + query,
                            hdrs)
    log(f"search [{label}]: HTTP {status}; "
        + (f"shape: {shape(body)[:1500]}" if status == 200 else f"reason: {error_text(body)}"))
    return status, body


def script_snippets(booking_url: str, keys: tuple[str, ...], log, width: int = 450) -> None:
    """Log the booking app's (public) code around the given strings."""
    req = urllib.request.Request(booking_url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        html = resp.read().decode(errors="replace")
    m = re.search(r"""src=["']([^"']*schedules-components[^"']*\.js[^"']*)["']""", html)
    if not m:
        log("booking-app script not found in page")
        return
    js_url = urllib.parse.urljoin(booking_url, m.group(1))
    with urllib.request.urlopen(urllib.request.Request(js_url, headers={"User-Agent": UA}), timeout=30) as resp:
        js = resp.read().decode(errors="replace")
    for key in keys:
        for n, hit in enumerate(re.finditer(re.escape(key), js)):
            if n >= 3:
                break
            ctx = " ".join(js[max(0, hit.start() - width):hit.end() + width].split())
            log(f"code [{key}] #{n + 1}: {ctx}")


TIME_RE = re.compile(r"\b\d{1,2}:\d{2}\s*[AP]M\b|\bT\d{2}:\d{2}", re.I)


def summarize_times(body, limit: int = 30) -> list[str]:
    """Pull time-looking strings out of a search response (for the log)."""
    found: list[str] = []

    def walk(o):
        if len(found) >= limit:
            return
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and TIME_RE.search(o) and len(o) < 40 and o not in found:
            found.append(o)
    walk(body)
    return found


def find_slots(body, target_time: str) -> list[dict]:
    """availableTimes entries (from results.dayParts[*]) whose text matches target_time."""
    want = target_time.replace(" ", "").lower()
    out = []
    parts = ((body or {}).get("results") or {}).get("dayParts") or []
    for part in parts:
        for slot in part.get("availableTimes") or []:
            text = json.dumps(slot).replace(" ", "").lower()
            if want in text:
                out.append(slot)
    return out


def endpoint_snippets(js: str, log, width: int = 320) -> None:
    """Log every endpoint the booking app defines that changes data (post/put/delete)."""
    seen = 0
    for m in re.finditer(r'key:"([^"]+-(?:post|put|delete|patch))"', js):
        ctx = " ".join(js[m.start():m.end() + width].split())
        log(f"write endpoint: {ctx}")
        seen += 1
        if seen >= 25:
            break


def fetch_app_js(booking_url: str) -> str:
    req = urllib.request.Request(booking_url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        html = resp.read().decode(errors="replace")
    m = re.search(r"""src=["']([^"']*schedules-components[^"']*\.js[^"']*)["']""", html)
    if not m:
        raise ApiError("booking-app script not found in page")
    js_url = urllib.parse.urljoin(booking_url, m.group(1))
    with urllib.request.urlopen(urllib.request.Request(js_url, headers={"User-Agent": UA}), timeout=30) as resp:
        return resp.read().decode(errors="replace")


def page_scripts(page_url: str, log) -> list[tuple[str, str]]:
    """Download a page's own (non-vendor) scripts; returns [(url, source)]."""
    req = urllib.request.Request(page_url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        html = resp.read().decode(errors="replace")
    srcs = re.findall(r"""<script[^>]+src=["']([^"']+)["']""", html, re.I)
    own = [x for x in srcs if not re.search(r"vendor|jquery|granite|foundation|analytics|gtm|onetrust|otSDK|launch-", x, re.I)]
    log(f"reservation page: {len(html)} bytes, {len(srcs)} scripts, app scripts: "
        f"{[urllib.parse.urlsplit(x).path.rsplit('/', 1)[-1] for x in own][:15]}")
    out = []
    for src in own[:12]:
        url = urllib.parse.urljoin(page_url, src)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                out.append((url, r.read().decode(errors="replace")))
        except Exception as exc:
            log(f"couldn't fetch {urllib.parse.urlsplit(url).path}: {exc}")
    return out


def get_resource(cfg: ApiConfig, resource_id: str, log) -> tuple[int, object]:
    url = cfg.apim_url + "edge/api/resources/" + urllib.parse.quote(resource_id, safe="")
    status, body = _request("GET", url, base_headers(cfg))
    log(f"resource details: HTTP {status}; "
        + (f"shape: {shape(body)[:1200]}" if status == 200 else f"reason: {error_text(body)}"))
    return status, body


def search_params(booking_url: str, club_id: str) -> dict:
    """Base search parameters from the member's booking link (sport, club, ...)."""
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(booking_url).query))
    club = q.get("clubId") or club_id
    return {"homeClub": club, "clubId": club, "sport": q.get("sport", "")}


RAW_SLOTS: list[str] = []   # raw slot fields seen (for diagnosing rejected slots)


def search_slots(cfg: ApiConfig, base: dict, play_date, duration: int, log=None,
                 start_seconds: int | None = None):
    """Open slots of ``duration`` minutes on ``play_date`` as plan.Slot objects.

    ``start_seconds`` (seconds after midnight) is where the search starts; with
    -1 ("any") Life Time falls back to the member's saved search time."""
    from datetime import datetime
    from plan import Slot
    params = {**base, "date": play_date.isoformat(),
              "startTime": str(start_seconds if start_seconds is not None else -1),
              "duration": str(duration)}
    query = urllib.parse.urlencode(params)
    status, body = _request("GET", cfg.apim_url + "ux/web-schedules/v2/resources/booking/search?" + query,
                            base_headers(cfg))
    if status != 200:
        raise ApiError(f"court search failed (HTTP {status}) {error_text(body)}")
    slots = []
    for part in ((body or {}).get("results") or {}).get("dayParts") or []:
        for s in part.get("availableTimes") or []:
            RAW_SLOTS.append(json.dumps({k: s.get(k) for k in ("time", "start", "duration", "resourceName")}))
            try:
                slots.append(Slot(datetime.fromisoformat(s["start"]), int(s.get("duration") or duration),
                                  s["resourceId"], s.get("resourceName", "?")))
            except (KeyError, ValueError):
                continue
    if log:
        times = sorted({f"{s.start:%H:%M}" for s in slots})
        log(f"search {play_date} {duration} min: {len(slots)} open slots at {times}")
    return slots


REG = "sys/registrations/V3/ux/resource"


def _reg_headers(cfg: ApiConfig) -> dict:
    """Registration calls also carry X-TIMESTAMP (includeTimestampHeader in the app)."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {**base_headers(cfg), "X-TIMESTAMP": now}


def _notification(body) -> str:
    if isinstance(body, dict):
        v = body.get("validation") or {}
        if isinstance(v, dict) and v.get("notification"):
            return str(v["notification"])[:200]
    return error_text(body)


def cancel(cfg: ApiConfig, reg_id, log, pending: bool = False) -> bool:
    status, body = _request("DELETE", f"{cfg.apim_url}{REG}/{reg_id}/cancel", _reg_headers(cfg))
    # An unconfirmed (pending) registration can't be cancelled (HTTP 406); it
    # simply expires after a few minutes, so that's fine too.
    note = " (pending hold - expires on its own)" if pending and status == 406 else (
        "" if status in (200, 204) else f"; {_notification(body)}")
    log(f"cancel registration: HTTP {status}{note}")
    return status in (200, 204) or (pending and status == 406)


def reserve(cfg: ApiConfig, slot, log) -> str:
    """Book ``slot`` the way the court page does: start a registration, check
    it's free, accept the club's agreement, complete. Returns the registration id.
    If Life Time wants a CAPTCHA to complete, raises CaptchaHold and leaves the
    court held for the member to confirm; any other problem cancels the hold."""
    body = {"resourceId": slot.resource_id, "start": slot.start.isoformat(),
            "service": None, "duration": str(slot.duration)}
    status, data = _request("POST", cfg.apim_url + REG, _reg_headers(cfg), body)
    log(f"start registration: HTTP {status}; "
        + (f"shape: {shape(data)[:700]}" if status == 200 else f"reason: {_notification(data)}"))
    if status != 200 or not isinstance(data, dict):
        raise ApiError(f"Life Time refused to start the booking (HTTP {status}): {_notification(data)}")
    reg_id = data.get("regId") or data.get("id")
    if not reg_id:
        raise ApiError(f"no registration id in reply (keys: {sorted(data)})")
    try:
        import os
        cost = float(data.get("cost") or 0)
        max_price = float(os.environ.get("LT_MAX_LISTED_PRICE") or 0)
        log(f"listed price ${cost:.2f}, paymentMode={data.get('paymentMode')!r}, status={data.get('regStatus')!r}")
        # Life Time lists a price even when a membership (e.g. Signature) includes
        # courts. Only proceed up to the listed price the member has approved.
        if cost > max_price:
            raise ApiError(f"listed price ${cost:.2f} is above LT_MAX_LISTED_PRICE (${max_price:.2f}) - not booking")
        agreement = data.get("agreement") or {}
        docs = [int(agreement["agreementId"])] if agreement.get("agreementId") else []
        log(f"agreement to accept: {agreement.get('agreementName') or 'none'}")
        status, done = _request("PUT", f"{cfg.apim_url}{REG}/{reg_id}/complete", _reg_headers(cfg),
                                {"acceptedDocuments": docs})
        log(f"complete registration: HTTP {status}; "
            + (f"shape: {shape(done)[:500]}" if status == 200 else f"reason: {_notification(done)}"))
        if status != 200:
            v = (done or {}).get("validation") if isinstance(done, dict) else None
            if (isinstance(v, dict) and v.get("requireRecaptchaV2")) or "captcha" in _notification(done).lower():
                raise CaptchaHold(str(reg_id))
            raise ApiError(f"Life Time didn't confirm the booking (HTTP {status}): {_notification(done)}")
        return str(reg_id)
    except CaptchaHold:
        # Keep the hold: the bot won the race, the member does the human check.
        # (The bot never tries to solve or skip the CAPTCHA.)
        log(f"registration {reg_id} held; waiting for the member to confirm in the app")
        raise
    except Exception:
        cancel(cfg, reg_id, log, pending=True)
        raise


# ---------------------------------------------------------------- my reservations

@dataclass
class Reservation:
    start: "datetime"
    end: "datetime"
    court: str                  # "Court 5", or the event name for non-court reservations
    kind: str                   # reservationType, e.g. "Tennis"
    can_cancel: bool            # still inside Life Time's free-cancel window
    online_cancel: bool         # Life Time offers (enabled) online cancel
    registration_id: str        # what the cancel call needs (never logged)
    club_phone: str
    too_late_message: str

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)

    def label(self) -> str:
        end = f"{self.end:%-I:%M %p}"
        return f"{self.start:%a %b %-d}, {self.start:%-I:%M}–{end}, {self.court}"


COURT_RE = re.compile(r"\bCourt\s*\d+\b", re.I)


def parse_reservation(r: dict) -> Reservation:
    from datetime import datetime
    reg = r.get("registration") or {}
    rule = (reg.get("rules") or {}).get("tooLateCancelRule") or {}
    online = None
    for member in reg.get("registeredMembers") or []:
        for cta in member.get("cancelCtas") or []:
            if cta.get("method") == "online" and cta.get("registrationId"):
                online = cta
    texts = [str(r.get(k) or "") for k in ("location", "locationName", "eventName")]
    court = next((m.group(0).title() for t in texts if (m := COURT_RE.search(t))), None)
    return Reservation(
        start=datetime.fromisoformat(r["start"]), end=datetime.fromisoformat(r["end"]),
        court=court or r.get("eventName") or r.get("locationName") or "?",
        kind=str(r.get("reservationType") or r.get("category") or ""),
        can_cancel=bool(rule.get("canCancel", True)),
        online_cancel=bool(online) and not online.get("disabled"),
        registration_id=(online or {}).get("registrationId", ""),
        club_phone=str(reg.get("clubPhone") or ""),
        too_late_message=str(rule.get("errorMessage") or "Too late to cancel."),
    )


def my_reservations(cfg: ApiConfig) -> list[Reservation]:
    """The member's upcoming reservations, soonest first (same call as the My Reservations page)."""
    status, body = _request("GET", cfg.apim_url + "ux/web-schedules/v3/reservations", base_headers(cfg))
    if status != 200 or not isinstance(body, dict):
        raise ApiError(f"couldn't read your reservations (HTTP {status}): {error_text(body)}")
    out = []
    for r in body.get("results") or []:
        try:
            out.append(parse_reservation(r))
        except (KeyError, ValueError):
            continue
    return sorted(out, key=lambda x: x.start)


def cancel_reservation(cfg: ApiConfig, res: Reservation, log) -> tuple[bool, str]:
    """Cancel a confirmed reservation the way the website's Cancel button does.
    Returns (ok, message). Nothing personal is logged."""
    if not res.registration_id:
        return False, "Life Time gave no online-cancel option for this reservation"
    status, body = _request("DELETE", f"{cfg.apim_url}sys/registrations/V3/ux/resource/0/attendees/"
                                      f"{urllib.parse.quote(res.registration_id, safe='')}", _reg_headers(cfg))
    log(f"cancel reservation: HTTP {status}" + ("" if status in (200, 204) else f"; {_notification(body)}"))
    return status in (200, 204), ("" if status in (200, 204) else _notification(body))
