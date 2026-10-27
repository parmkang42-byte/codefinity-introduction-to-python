from datetime import date

import ltapi
from bot import bookings_text, pick_booking


def raw(start, end, location="Green Valley, Court 5", online=True, disabled=True, can_cancel=True):
    ctas = [{"type": "cancel", "method": "phone", "disabled": False}]
    if online:
        ctas.insert(0, {"type": "cancel", "method": "online", "disabled": disabled,
                        "registrationId": "REG-" + start[:10], "registrationMode": "resource"})
    return {"start": start, "end": end, "location": location, "eventName": "Tennis Indoor Court Time",
            "reservationType": "Tennis", "category": "court",
            "registration": {"clubPhone": "702-555-0100",
                             "rules": {"tooLateCancelRule": {"minutesFromStart": 1440, "canCancel": can_cancel,
                                                             "errorMessage": "Too late to cancel reservation."}},
                             "registeredMembers": [{"id": 1, "cancelCtas": ctas}]}}


SAT = raw("2026-10-31T07:00:00-07:00", "2026-10-31T08:30:00-07:00")
SUN = raw("2026-11-01T16:30:00-08:00", "2026-11-01T18:30:00-08:00", "Green Valley, Court 4")


def test_parse_reservation():
    r = ltapi.parse_reservation(SAT)
    assert (r.court, r.minutes, r.can_cancel, r.online_cancel, r.registration_id) == \
        ("Court 5", 90, True, False, "REG-2026-10-31")       # online cancel shown but disabled
    assert r.label() == "Sat Oct 31, 7:00–8:30 AM, Court 5"
    assert ltapi.parse_reservation(raw(SAT["start"], SAT["end"], location="Pickleball")).court == \
        "Tennis Indoor Court Time"                            # no court number -> event name


def test_bookings_text_numbers_and_flags():
    items = [ltapi.parse_reservation(SAT), ltapi.parse_reservation(raw(
        "2026-11-01T16:30:00-08:00", "2026-11-01T18:30:00-08:00", can_cancel=False))]
    assert bookings_text(items) == ("1. Sat Oct 31, 7:00–8:30 AM, Court 5\n"
                                    "2. Sun Nov 1, 4:30–6:30 PM, Court 5  (too late to cancel)")
    assert bookings_text([]) == "No upcoming reservations."


def test_pick_booking_by_date_weekday_number_and_time():
    items = [ltapi.parse_reservation(x) for x in (SAT, SUN)]
    today = date(2026, 10, 27)
    assert pick_booking(items, "10/31", "", today)[0] == [items[0]]
    assert pick_booking(items, "Sunday", "", today)[0] == [items[1]]
    assert pick_booking(items, "2", "", today)[0] == [items[1]]
    assert pick_booking(items, "11/5", "", today)[0] == []
    assert pick_booking(items, "someday", "", today)[1]          # unreadable -> message
    two = items + [ltapi.parse_reservation(raw("2026-10-31T18:00:00-07:00", "2026-10-31T20:00:00-07:00"))]
    assert len(pick_booking(two, "10/31", "", today)[0]) == 2       # ambiguous without a time
    assert pick_booking(two, "10/31", "6pm", today)[0] == [two[2]]
