"""Юніт-тести функцій адміністратора: аудиторії, користувачі, бронювання, статистика."""
from datetime import date, datetime

import pytest

from roombooking.models import BookingStatus, Role
from roombooking.services import (AuthError, Conflict, NotFound, PermissionDenied,
                                  ValidationError)


def dt(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute)


# ------------------------------------------------------ аудиторії

class TestRoomManagement:
    def test_edit_room_changes_only_given_fields(self, services, admin, room):
        edited = services["rooms"].update(admin, room.id, capacity=45, has_computers=True)
        assert (edited.capacity, edited.has_computers, edited.has_projector) == (45, True, True)
        assert edited.number == "101"

    def test_edit_room_validation_and_uniqueness(self, services, admin, room):
        services["rooms"].create(admin, "102", "Корпус 1", 20)
        with pytest.raises(ValidationError):
            services["rooms"].update(admin, room.id, capacity=0)
        with pytest.raises(Conflict):
            services["rooms"].update(admin, room.id, number="102")

    def test_only_admin_can_edit_room(self, services, student, room):
        with pytest.raises(PermissionDenied):
            services["rooms"].update(student, room.id, capacity=10)

    def test_closed_room_cannot_be_booked_and_has_no_free_time(self, services, admin,
                                                               student, room):
        services["rooms"].set_available(admin, room.id, False)
        with pytest.raises(Conflict):
            services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11))
        assert services["rooms"].availability(room.id, dt(8, 0)) == []
        services["rooms"].set_available(admin, room.id, True)
        assert services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11)).id

    def test_room_with_future_bookings_cannot_be_deleted(self, services, admin, student, room):
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11))
        with pytest.raises(Conflict):
            services["rooms"].delete(admin, room.id)
        services["bookings"].cancel(admin, b.id)
        services["rooms"].delete(admin, room.id)
        with pytest.raises(NotFound):
            services["rooms"].get(room.id)

    def test_student_cannot_delete_room(self, services, student, room):
        with pytest.raises(PermissionDenied):
            services["rooms"].delete(student, room.id)


# ------------------------------------------------------ користувачі

class TestUserManagement:
    def test_list_users_admin_only(self, services, admin, student):
        assert {u.email for u in services["users"].list_users(admin)} == {"admin@kpi.ua",
                                                                           "student@kpi.ua"}
        with pytest.raises(PermissionDenied):
            services["users"].list_users(student)

    def test_change_role(self, services, admin, student):
        assert services["users"].set_role(admin, student.id, "teacher").role == Role.TEACHER

    @pytest.mark.parametrize("role", ["boss", ""])
    def test_unknown_role_rejected(self, services, admin, student, role):
        with pytest.raises(ValidationError):
            services["users"].set_role(admin, student.id, role)

    def test_admin_cannot_demote_or_block_self(self, services, admin):
        with pytest.raises(ValidationError):
            services["users"].set_role(admin, admin.id, "student")
        with pytest.raises(ValidationError):
            services["users"].set_active(admin, admin.id, False)

    def test_blocked_user_loses_sessions_and_cannot_log_in(self, services, admin, student):
        token = services["auth"].login("student@kpi.ua", "password1")
        services["users"].set_active(admin, student.id, False)
        with pytest.raises(AuthError):
            services["auth"].user_by_token(token)
        with pytest.raises(PermissionDenied):
            services["auth"].login("student@kpi.ua", "password1")
        services["users"].set_active(admin, student.id, True)
        assert services["auth"].login("student@kpi.ua", "password1")

    def test_missing_user(self, services, admin):
        with pytest.raises(NotFound):
            services["users"].set_role(admin, 999, "teacher")


# --------------------------------------------- бронювання і статистика

class TestAdminBookings:
    def test_all_bookings_with_filters(self, services, admin, student, room):
        other = services["rooms"].create(admin, "14", "Корпус 7", 20)
        bookings = services["bookings"]
        a = bookings.create(student, room.id, dt(8, 10), dt(8, 11))
        bookings.create(admin, other.id, dt(8, 10), dt(8, 11))
        c = bookings.create(student, room.id, dt(9, 10), dt(9, 11))
        bookings.cancel(student, c.id)
        assert len(bookings.all_bookings(admin)) == 3
        assert [b.id for b in bookings.all_bookings(admin, day=date(2026, 12, 8),
                                                    room_id=room.id)] == [a.id]
        assert [b.id for b in bookings.all_bookings(admin, status="cancelled")] == [c.id]
        with pytest.raises(ValidationError):
            bookings.all_bookings(admin, status="lost")
        with pytest.raises(PermissionDenied):
            bookings.all_bookings(student)

    def test_stats_counts_hours_and_utilization(self, services, admin, student, room):
        services["rooms"].create(admin, "14", "Корпус 7", 20)
        services["bookings"].create(student, room.id, dt(8, 10), dt(8, 13))
        cancelled = services["bookings"].create(student, room.id, dt(8, 14), dt(8, 15))
        services["bookings"].cancel(student, cancelled.id)
        stats = services["rooms"].stats(admin, date(2026, 12, 8), date(2026, 12, 8))
        assert stats[0] == {"room_id": room.id, "room": "Корпус 1, ауд. 101", "bookings": 1,
                            "hours": 3.0, "utilization": 23.1}
        assert stats[1]["bookings"] == 0

    def test_stats_validation(self, services, admin, student):
        with pytest.raises(ValidationError):
            services["rooms"].stats(admin, date(2026, 12, 9), date(2026, 12, 8))
        with pytest.raises(ValidationError):
            services["rooms"].stats(admin, date(2026, 1, 1), date(2026, 12, 31))
        with pytest.raises(PermissionDenied):
            services["rooms"].stats(student, date(2026, 12, 8), date(2026, 12, 8))

    def test_booking_hours(self, services, student, room):
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11, 30))
        assert b.hours() == 1.5 and b.status == BookingStatus.ACTIVE
