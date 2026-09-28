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
        detail = body if isinstance(body, str) else (body or {}).get("message") if isinstance(body, dict) else ""
        raise ApiError(f"court search failed (HTTP {status}) {str(detail)[:150]}")
    return body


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
