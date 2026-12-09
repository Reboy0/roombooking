"""Юніт-тести функцій користувача: профіль, пароль, розклад, перенесення бронювань."""
from datetime import datetime

import pytest

from roombooking.models import BookingStatus
from roombooking.services import (AuthError, Conflict, NotFound, PermissionDenied,
                                  ValidationError)


def dt(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute)


# ------------------------------------------------------------ профіль

class TestProfile:
    def test_update_name_parts(self, services, student):
        services["auth"].update_profile(student, "  Коваль ", " Олена ", " Петрівна ")
        assert (student.last_name, student.first_name, student.middle_name) == (
            "Коваль", "Олена", "Петрівна")
        assert student.full_name == "Коваль Олена Петрівна"

    def test_update_profile_requires_name(self, services, student):
        with pytest.raises(ValidationError):
            services["auth"].update_profile(student, "   ", "Олена")
        with pytest.raises(ValidationError):
            services["auth"].update_profile(student, "Коваль", "")

    def test_change_password_allows_login_with_new_password(self, services, student):
        services["auth"].change_password(student, "password1", "new-password")
        assert services["auth"].login("student@kpi.ua", "new-password")
        with pytest.raises(AuthError):
            services["auth"].login("student@kpi.ua", "password1")

    def test_change_password_ends_other_sessions_but_keeps_current(self, services, student):
        old = services["auth"].login("student@kpi.ua", "password1")
        current = services["auth"].login("student@kpi.ua", "password1")
        services["auth"].change_password(student, "password1", "new-password", keep_token=current)
        assert services["auth"].user_by_token(current).id == student.id
        with pytest.raises(AuthError):
            services["auth"].user_by_token(old)

    @pytest.mark.parametrize("old,new", [("wrong-pass", "new-password"), ("password1", "short")])
    def test_change_password_validation(self, services, student, old, new):
        with pytest.raises(ValidationError):
            services["auth"].change_password(student, old, new)


# ----------------------------------------------------- пошук і розклад

class TestRoomBrowsing:
    def test_filter_by_building(self, services, admin, room):
        services["rooms"].create(admin, "14", "Корпус 7", 20)
        assert [r.number for r in services["rooms"].list_rooms(building="корпус 7")] == ["14"]

    def test_schedule_shows_busy_slots_with_purpose(self, services, student, room):
        services["bookings"].create(student, room.id, dt(8, 14), dt(8, 15), "Лекція")
        services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11), "Консультація")
        assert services["rooms"].schedule(room.id, dt(8, 0)) == [
            {"start": "2026-12-08T10:00", "end": "2026-12-08T11:00", "purpose": "Консультація"},
            {"start": "2026-12-08T14:00", "end": "2026-12-08T15:00", "purpose": "Лекція"}]

    def test_schedule_of_missing_room(self, services):
        with pytest.raises(NotFound):
            services["rooms"].schedule(999, dt(8, 0))


# ------------------------------------------------- мої бронювання

class TestMyBookings:
    def test_scopes(self, services, student, room):
        bookings = services["bookings"]
        upcoming = bookings.create(student, room.id, dt(8, 10), dt(8, 11))
        cancelled = bookings.create(student, room.id, dt(8, 12), dt(8, 13))
        bookings.cancel(student, cancelled.id)
        past = bookings.create(student, room.id, dt(7, 10), dt(7, 11))
        bookings.clock = lambda: datetime(2026, 12, 7, 12, 0)
        assert [b.id for b in bookings.my_bookings(student, "upcoming")] == [upcoming.id]
        assert [b.id for b in bookings.my_bookings(student, "past")] == [past.id]
        assert [b.id for b in bookings.my_bookings(student, "cancelled")] == [cancelled.id]
        assert len(bookings.my_bookings(student)) == 3

    def test_unknown_scope_rejected(self, services, student):
        with pytest.raises(ValidationError):
            services["bookings"].my_bookings(student, "tomorrow")


# ---------------------------------------------- перенесення бронювання

class TestReschedule:
    def test_move_to_free_time_and_change_purpose(self, services, student, room):
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11), "Лекція")
        moved = services["bookings"].reschedule(student, b.id, dt(8, 15), dt(8, 16), "Семінар")
        assert (moved.start, moved.end, moved.purpose) == (dt(8, 15), dt(8, 16), "Семінар")

    def test_extend_own_booking_does_not_conflict_with_itself(self, services, student, room):
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11))
        assert services["bookings"].reschedule(student, b.id, end=dt(8, 12)).end == dt(8, 12)

    def test_purpose_only_keeps_time(self, services, student, room):
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11))
        changed = services["bookings"].reschedule(student, b.id, purpose="Захист")
        assert changed.start == dt(8, 10) and changed.purpose == "Захист"

    def test_move_into_busy_slot_rejected(self, services, student, admin, room):
        services["bookings"].create(admin, room.id, dt(8, 14), dt(8, 16))
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11))
        with pytest.raises(Conflict):
            services["bookings"].reschedule(student, b.id, dt(8, 15), dt(8, 16))

    def test_new_time_must_follow_rules(self, services, student, room):
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11))
        with pytest.raises(ValidationError):
            services["bookings"].reschedule(student, b.id, dt(8, 9), dt(8, 15))

    def test_cannot_move_foreign_booking(self, services, student, room):
        other = services["auth"].register("other@kpi.ua", "Інший", "Користувач", "password1")
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11))
        with pytest.raises(PermissionDenied):
            services["bookings"].reschedule(other, b.id, purpose="чуже")

    def test_cannot_move_cancelled_or_finished(self, services, student, room):
        bookings = services["bookings"]
        cancelled = bookings.create(student, room.id, dt(8, 10), dt(8, 11))
        bookings.cancel(student, cancelled.id)
        with pytest.raises(Conflict):
            bookings.reschedule(student, cancelled.id, purpose="x")
        finished = bookings.create(student, room.id, dt(7, 10), dt(7, 11))
        bookings.clock = lambda: datetime(2026, 12, 7, 12, 0)
        with pytest.raises(Conflict):
            bookings.reschedule(student, finished.id, purpose="x")
        assert finished.status == BookingStatus.ACTIVE
