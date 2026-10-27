from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from plan import (Request, Slot, due, next_play_date, parse_day, parse_time, prune, rank,
                  window)

PT = ZoneInfo("America/Los_Angeles")


def slot(play, hhmm, dur, court="Court 1"):
    h, m = map(int, hhmm.split(":"))
    return Slot(datetime(play.year, play.month, play.day, h, m, tzinfo=PT), dur, "id-" + court, court)


@pytest.mark.parametrize("text,want", [("8", "08:00"), ("8am", "08:00"), ("8:30 PM", "20:30"),
                                       ("12:00 AM", "00:00"), ("12 pm", "12:00"), ("18:30", "18:30"),
                                       ("18", "18:00"), ("1830", "18:30"), ("0800", "08:00"),
                                       ("7p", "19:00"), ("8a", "08:00"), ("6:30pm", "18:30")])
def test_parse_time(text, want):
    assert parse_time(text) == want


def test_parse_day():
    assert parse_day("Sat") == "saturday"
    assert parse_day("10/10/2026") == "2026-10-10"
    with pytest.raises(ValueError):
        parse_day("someday")


@pytest.mark.parametrize("text,want", [("10/10", "2026-10-10"), ("10-10", "2026-10-10"),
                                       ("Oct 10", "2026-10-10"), ("october 10", "2026-10-10"),
                                       ("9/28", "2026-09-28"), ("1/5", "2027-01-05"),
                                       ("2/29", "2028-02-29"), ("Oct 10, 2026", "2026-10-10")])
def test_parse_day_without_year(text, want):
    assert parse_day(text, today=date(2026, 9, 28)) == want


@pytest.mark.parametrize("text", ["13/5", "25:00", "13pm", "0 am"])
def test_parse_rejects_nonsense(text):
    with pytest.raises(ValueError):
        parse_day(text, today=date(2026, 9, 28)) if "/" in text else parse_time(text)


def test_weekly_next_play_date_is_8_days_out():
    fri = date(2026, 10, 2)
    assert next_play_date(Request("saturday", "08:00"), fri) == date(2026, 10, 10)


def test_whole_day_opens_at_9am_8_days_before():
    for t in ("08:00", "16:30", "06:00"):
        act, last = window(Request("saturday", t, 90), date(2026, 10, 10), PT)
        assert act == datetime(2026, 10, 2, 9, 0, tzinfo=PT)
        assert last == datetime(2026, 10, 2, 9, 5, tzinfo=PT)


def test_rank_prefers_120_then_closest_and_only_open_slots():
    play = date(2026, 10, 10)
    req = Request(play.isoformat(), "08:00", 90)
    slots = [slot(play, "08:00", 90), slot(play, "07:00", 120), slot(play, "08:30", 120),
             slot(play, "10:00", 120), slot(play, "07:30", 60)]
    now = datetime(2026, 10, 2, 9, 0, 5, tzinfo=PT)          # the whole day just opened
    best = rank(slots, req, play, PT, now)
    assert [(s.start.strftime("%H:%M"), s.duration) for s in best] == [("08:30", 120), ("07:00", 120),
                                                                         ("08:00", 90)]
    assert rank(slots, req, play, PT, now - timedelta(minutes=1)) == []   # 8:59 - not open yet


def test_due_only_near_act_moment_and_not_twice():
    req = Request("saturday", "08:00", 90)
    before = datetime(2026, 10, 2, 8, 10, tzinfo=PT)
    assert due([req], before, PT, timedelta(minutes=65)) == [(req, date(2026, 10, 10))]
    assert due([req], datetime(2026, 10, 2, 5, 0, tzinfo=PT), PT, timedelta(minutes=65)) == []
    assert due([req], datetime(2026, 10, 2, 9, 3, tzinfo=PT), PT, timedelta(minutes=65))  # late but in window
    req.booked.append("2026-10-10")
    assert due([req], before, PT, timedelta(minutes=65)) == []


def test_dst_week_uses_local_clock():
    # DST ends Sun Nov 1 2026; Sat Nov 7 (PST) courts open Fri Oct 30 9 AM PDT.
    act, _ = window(Request("saturday", "08:00"), date(2026, 11, 7), PT)
    assert act.utcoffset() == timedelta(hours=-7) and act.hour == 9


def test_prune_drops_done_and_past_one_offs():
    reqs = [Request("2026-09-01", "08:00"), Request("2026-10-10", "08:00", booked=["2026-10-10"]),
            Request("2026-10-17", "08:00"), Request("saturday", "08:00", booked=["2026-08-01", "2026-10-03"])]
    kept = prune(reqs, date(2026, 10, 5))
    assert [r.day for r in kept] == ["2026-10-17", "saturday"]
    assert kept[1].booked == ["2026-10-03"]


def test_rank_skips_courts_that_already_started():
    play = date(2026, 10, 3)
    now = datetime(2026, 10, 3, 8, 15, tzinfo=PT)
    got = rank([slot(play, "08:00", 120), slot(play, "08:30", 90), slot(play, "09:00", 120, "Court 2")],
               Request("2026-10-03", "08:00", 90), play, PT, now)
    assert [(s.start.strftime("%H:%M"), s.duration) for s in got] == [("09:00", 120), ("08:30", 90)]


def test_reject_reason_explains_short_gaps():
    from plan import reject_reason
    play = date(2026, 9, 30)
    req = Request("2026-09-30", "18:00", 90)
    now = datetime(2026, 9, 28, 17, 0, tzinfo=PT)
    assert reject_reason(slot(play, "18:00", 60), req, play, PT, now) == "only 60 min free"
    assert reject_reason(slot(play, "21:00", 120), req, play, PT, now) == "outside the time range"
    assert reject_reason(slot(play, "18:30", 90), req, play, PT, now) is None


@pytest.mark.parametrize("text,want", [("5,6", [5, 6]), ("5 or 6", [5, 6]), ("Court 6, Court 5", [5, 6]),
                                       ("", []), ("any", [])])
def test_parse_courts(text, want):
    from plan import parse_courts
    assert parse_courts(text) == want


def test_only_requested_courts_are_booked():
    play = date(2026, 10, 11)
    req = Request("sunday", "08:00", 90, courts=[5, 6])
    now = datetime(2026, 10, 3, 9, 0, tzinfo=PT)                # the 9:00 court has opened too
    got = rank([slot(play, "08:00", 120, "Court 2"), slot(play, "08:00", 90, "Court 6"),
                slot(play, "09:00", 120, "Court 5")], req, play, PT, now)
    assert [s.court for s in got] == ["Court 5", "Court 6"]      # 120 min on Court 5 beats 90 on Court 6
    assert "Court 5 or 6 only" in req.describe()


def test_old_saved_requests_still_load(tmp_path):
    from plan import load
    p = tmp_path / "r.json"
    p.write_text('[{"day":"saturday","time":"08:00","flex":90,"id":"5b37b0","booked":[]}]')
    assert load(p)[0].courts == []


@pytest.mark.parametrize("text,want", [("9", ("09:00", False)), ("9+", ("09:00", True)),
                                       ("9am or later", ("09:00", True)), ("9:30 AM later", ("09:30", True)),
                                       ("18:00 onwards", ("18:00", True)), ("7p", ("19:00", False))])
def test_parse_time_request(text, want):
    from plan import parse_time_request
    assert parse_time_request(text) == want


def test_later_only_never_books_before_the_time():
    play = date(2026, 11, 7)
    req = Request("saturday", "09:00", 90, later_only=True)
    now = datetime(2026, 10, 30, 9, 0, 5, tzinfo=PT)
    got = rank([slot(play, "08:30", 120), slot(play, "09:00", 90), slot(play, "10:00", 120),
                slot(play, "10:30", 120, "Court 2"), slot(play, "11:00", 120, "Court 3")], req, play, PT, now)
    assert [(s.start.strftime("%H:%M"), s.duration) for s in got] == [("10:00", 120), ("10:30", 120),
                                                                        ("09:00", 90)]
    assert req.describe().endswith("every Saturday 9:00 AM or later (up to +90 min)")
