from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from schedule import decide, next_window, parse_hhmm

PT = ZoneInfo("America/Los_Angeles")
SAT = 5
OPEN = parse_hhmm("08:00")
GRACE = timedelta(minutes=10)
MIN_LEAD = timedelta(minutes=15)
MAX_LEAD = timedelta(minutes=100)


def window_at(utc: datetime):
    now = utc.astimezone(PT)
    w = next_window(now, SAT, 8, OPEN, GRACE)
    return w, decide(now, w, MIN_LEAD, MAX_LEAD, GRACE)


def test_friday_opens_for_saturday_eight_days_later():
    now = datetime(2026, 10, 2, 7, 0, tzinfo=PT)          # Friday
    w = next_window(now, SAT, 8, OPEN, GRACE)
    assert w.open_at == datetime(2026, 10, 2, 8, 0, tzinfo=PT)
    assert w.target_date.isoformat() == "2026-10-10"       # Saturday
    assert w.target_date.weekday() == SAT


def test_rolls_to_next_week_after_grace():
    now = datetime(2026, 10, 2, 8, 30, tzinfo=PT)
    w = next_window(now, SAT, 8, OPEN, GRACE)
    assert w.target_date.isoformat() == "2026-10-17"


def test_cron_pair_exactly_one_acts_in_daylight_time():
    # PDT: 08:00 local = 15:00 UTC.  Cron fires 13:50 and 14:50 UTC.
    first = window_at(datetime(2026, 10, 2, 13, 50, tzinfo=timezone.utc))[1]
    second = window_at(datetime(2026, 10, 2, 14, 50, tzinfo=timezone.utc))[1]
    assert (first.act, second.act) == (True, False)


def test_cron_pair_exactly_one_acts_in_standard_time():
    # PST: 08:00 local = 16:00 UTC.
    first = window_at(datetime(2026, 12, 4, 13, 50, tzinfo=timezone.utc))[1]
    second = window_at(datetime(2026, 12, 4, 14, 50, tzinfo=timezone.utc))[1]
    assert (first.act, second.act) == (False, True)


def test_github_delay_is_tolerated():
    # A 40-minute-late scheduled run still acts.
    _, d = window_at(datetime(2026, 10, 2, 14, 30, tzinfo=timezone.utc))
    assert d.act


def test_dst_transition_week():
    # DST ends Sun 2026-11-01; the Friday before and the Friday after both work.
    for friday in (datetime(2026, 10, 30, tzinfo=timezone.utc), datetime(2026, 11, 6, tzinfo=timezone.utc)):
        acts = [window_at(friday.replace(hour=h, minute=50))[1].act for h in (13, 14)]
        assert acts.count(True) == 1
