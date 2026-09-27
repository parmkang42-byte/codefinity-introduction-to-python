"""Pure date/time logic for the booking window (no network, easy to test).

Life Time opens court reservations ``days_ahead`` days before the slot.  For a
Saturday 8:00 AM court with an 8-day window, that means the *Friday* of the
week before, at ``open_time`` local club time.

GitHub Actions cron runs in UTC and knows nothing about daylight saving, so the
workflow fires twice (once for each UTC offset).  ``decide`` lets exactly one of
those runs act: the one whose lead time before the window opens falls inside
``[min_lead, max_lead]``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}


@dataclass(frozen=True)
class Window:
    target_date: date      # the day you want to play
    open_at: datetime      # tz-aware moment reservations for that day open


def parse_hhmm(value: str) -> time:
    hours, minutes = value.strip().split(":")
    return time(int(hours), int(minutes))


def next_window(now: datetime, target_weekday: int, days_ahead: int,
                open_time: time, late_grace: timedelta) -> Window:
    """Return the soonest window whose opening is not further than
    ``late_grace`` in the past.

    ``now`` must be tz-aware in the club's timezone.
    """
    tz = now.tzinfo
    # Opening day is days_ahead before the target weekday.
    open_weekday = (target_weekday - days_ahead) % 7
    days_until_open = (open_weekday - now.weekday()) % 7
    open_date = now.date() + timedelta(days=days_until_open)
    open_at = datetime.combine(open_date, open_time, tzinfo=tz)
    if open_at < now - late_grace:
        open_at = datetime.combine(open_date + timedelta(days=7), open_time, tzinfo=tz)
    return Window(target_date=open_at.date() + timedelta(days=days_ahead), open_at=open_at)


@dataclass(frozen=True)
class Decision:
    act: bool
    reason: str
    window: Window


def decide(now: datetime, window: Window, min_lead: timedelta,
           max_lead: timedelta, late_grace: timedelta) -> Decision:
    lead = window.open_at - now
    mins = lead.total_seconds() / 60
    if lead > max_lead:
        return Decision(False, f"window opens in {mins:.0f} min (> max lead); not this run's job", window)
    if lead < -late_grace:
        return Decision(False, f"window opened {-mins:.0f} min ago (past grace)", window)
    if lead < min_lead:
        return Decision(False, f"only {mins:.0f} min lead (< min lead); the other cron run owns this", window)
    return Decision(True, f"window opens in {mins:.1f} min", window)


def now_in(tz_name: str) -> datetime:
    return datetime.now(ZoneInfo(tz_name))
