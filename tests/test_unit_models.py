"""Юніт-тести доменних моделей."""
from datetime import datetime

from roombooking.models import Booking, BookingStatus, Room


def booking(start_h, end_h, status=BookingStatus.ACTIVE):
    return Booking(room_id=1, user_id=1, start=datetime(2026, 12, 8, start_h),
                   end=datetime(2026, 12, 8, end_h), status=status)


def test_overlap_detected_for_intersecting_interval():
    assert booking(10, 12).overlaps(datetime(2026, 12, 8, 11), datetime(2026, 12, 8, 13))


def test_adjacent_intervals_do_not_overlap():
    b = booking(10, 12)
    assert not b.overlaps(datetime(2026, 12, 8, 12), datetime(2026, 12, 8, 13))
    assert not b.overlaps(datetime(2026, 12, 8, 8), datetime(2026, 12, 8, 10))


def test_cancelled_booking_never_overlaps():
    assert not booking(10, 12, BookingStatus.CANCELLED).overlaps(
        datetime(2026, 12, 8, 10), datetime(2026, 12, 8, 12))


def test_room_to_dict_contains_equipment():
    d = Room(number="14", building="Корпус 7", capacity=20, has_computers=True, id=3).to_dict()
    assert d == {"id": 3, "number": "14", "building": "Корпус 7", "capacity": 20,
                 "has_projector": False, "has_computers": True, "is_available": True}


def test_booking_to_dict_formats_dates():
    d = booking(10, 12).to_dict()
    assert d["start"] == "2026-12-08T10:00" and d["status"] == "active"
