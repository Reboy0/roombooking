"""Юніт-тести бізнес-логіки (сервіси з in-memory репозиторіями)."""
from datetime import datetime

import pytest

from roombooking.models import BookingStatus
from roombooking.services import (AuthError, Conflict, NotFound, PermissionDenied,
                                  ValidationError)


def dt(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute)


# ---------------------------------------------------------------- Auth

class TestAuth:
    def test_register_hashes_password_and_normalizes_email(self, services):
        user = services["auth"].register("  Petro@KPI.ua ", "Петренко", "Петро", "password1")
        assert user.email == "petro@kpi.ua"
        assert user.password_hash != "password1"

    @pytest.mark.parametrize("email,last_name,first_name,password", [
        ("not-an-email", "Петренко", "Петро", "password1"),
        ("p@kpi.ua", "", "Петро", "password1"),
        ("p@kpi.ua", "Петренко", "  ", "password1"),
        ("p@kpi.ua", "П" * 61, "Петро", "password1"),
        ("p@kpi.ua", "Петренко", "Петро", "short"),
    ])
    def test_register_rejects_invalid_input(self, services, email, last_name, first_name,
                                            password):
        with pytest.raises(ValidationError):
            services["auth"].register(email, last_name, first_name, password)

    def test_register_stores_name_parts(self, services):
        user = services["auth"].register("o@kpi.ua", " Коваль ", " Олена ", "password1",
                                         middle_name=" Петрівна ")
        assert (user.last_name, user.first_name, user.middle_name) == ("Коваль", "Олена",
                                                                       "Петрівна")
        assert user.full_name == "Коваль Олена Петрівна"

    def test_register_middle_name_is_optional(self, services):
        user = services["auth"].register("t@kpi.ua", "Мельник", "Тарас", "password1")
        assert user.middle_name == "" and user.full_name == "Мельник Тарас"

    def test_register_rejects_duplicate_email(self, services, student):
        with pytest.raises(Conflict):
            services["auth"].register("student@kpi.ua", "Інший", "Користувач", "password1")

    def test_login_returns_token_that_identifies_user(self, services, student):
        token = services["auth"].login("student@kpi.ua", "password1")
        assert services["auth"].user_by_token(token).id == student.id

    def test_login_with_wrong_password_fails(self, services, student):
        with pytest.raises(AuthError):
            services["auth"].login("student@kpi.ua", "wrong-password")

    def test_logout_invalidates_token(self, services, student):
        token = services["auth"].login("student@kpi.ua", "password1")
        services["auth"].logout(token)
        with pytest.raises(AuthError):
            services["auth"].user_by_token(token)


# --------------------------------------------------------------- Rooms

class TestRooms:
    def test_only_admin_can_create_room(self, services, student):
        with pytest.raises(PermissionDenied):
            services["rooms"].create(student, "1", "Корпус 1", 10)

    @pytest.mark.parametrize("number,building,capacity", [
        ("", "Корпус 1", 10), ("1", "Корпус 1", 0), ("1", "Корпус 1", "abc")])
    def test_create_room_validates_fields(self, services, admin, number, building, capacity):
        with pytest.raises(ValidationError):
            services["rooms"].create(admin, number, building, capacity)

    def test_duplicate_room_rejected(self, services, admin, room):
        with pytest.raises(Conflict):
            services["rooms"].create(admin, "101", "Корпус 1", 50)

    def test_filters_by_capacity_and_equipment(self, services, admin, room):
        services["rooms"].create(admin, "14", "Корпус 7", 20, has_computers=True)
        assert [r.number for r in services["rooms"].list_rooms(min_capacity=25)] == ["101"]
        assert [r.number for r in services["rooms"].list_rooms(computers=True)] == ["14"]
        assert [r.number for r in services["rooms"].list_rooms(projector=False)] == ["14"]

    def test_get_missing_room_raises_not_found(self, services):
        with pytest.raises(NotFound):
            services["rooms"].get(999)

    def test_availability_excludes_booked_slots(self, services, student, room):
        services["bookings"].create(student, room.id, dt(8, 10), dt(8, 12))
        slots = services["rooms"].availability(room.id, dt(8, 0))
        assert slots == [{"start": "2026-12-08T08:00", "end": "2026-12-08T10:00"},
                         {"start": "2026-12-08T12:00", "end": "2026-12-08T21:00"}]

    def test_admin_can_delete_room(self, services, admin, room):
        services["rooms"].delete(admin, room.id)
        assert services["rooms"].list_rooms() == []


# ------------------------------------------------------------ Bookings

class TestBookings:
    def test_create_booking(self, services, student, room):
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11, 30), "Консультація")
        assert b.id and b.status == BookingStatus.ACTIVE and b.user_id == student.id

    def test_overlapping_booking_rejected(self, services, student, admin, room):
        services["bookings"].create(student, room.id, dt(8, 10), dt(8, 12))
        with pytest.raises(Conflict):
            services["bookings"].create(admin, room.id, dt(8, 11), dt(8, 13))

    def test_back_to_back_bookings_allowed(self, services, student, room):
        services["bookings"].create(student, room.id, dt(8, 10), dt(8, 12))
        assert services["bookings"].create(student, room.id, dt(8, 12), dt(8, 13)).id

    @pytest.mark.parametrize("start,end", [
        (dt(8, 12), dt(8, 10)),            # кінець раніше початку
        (dt(8, 20), dt(9, 9)),             # через північ на інший день
        (dt(6, 10), dt(6, 11)),            # минуле
        (dt(8, 7), dt(8, 9)),              # до відкриття
        (dt(8, 20), dt(8, 22)),            # після закриття
        (dt(8, 9), dt(8, 14)),             # довше 4 годин
        (datetime(2027, 2, 1, 10), datetime(2027, 2, 1, 11)),  # більше 30 днів уперед
    ])
    def test_invalid_intervals_rejected(self, services, student, room, start, end):
        with pytest.raises(ValidationError):
            services["bookings"].create(student, room.id, start, end)

    def test_booking_missing_room(self, services, student):
        with pytest.raises(NotFound):
            services["bookings"].create(student, 42, dt(8, 10), dt(8, 11))

    def test_cancel_frees_the_slot(self, services, student, room):
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 12))
        services["bookings"].cancel(student, b.id)
        assert services["bookings"].create(student, room.id, dt(8, 10), dt(8, 12)).id

    def test_cannot_cancel_foreign_booking(self, services, student, room):
        other = services["auth"].register("other@kpi.ua", "Інший", "Користувач", "password1")
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 12))
        with pytest.raises(PermissionDenied):
            services["bookings"].cancel(other, b.id)

    def test_admin_can_cancel_any_booking(self, services, student, admin, room):
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 12))
        assert services["bookings"].cancel(admin, b.id).status == BookingStatus.CANCELLED

    def test_double_cancel_rejected(self, services, student, room):
        b = services["bookings"].create(student, room.id, dt(8, 10), dt(8, 12))
        services["bookings"].cancel(student, b.id)
        with pytest.raises(Conflict):
            services["bookings"].cancel(student, b.id)

    def test_cancel_missing_booking(self, services, student):
        with pytest.raises(NotFound):
            services["bookings"].cancel(student, 999)

    def test_my_bookings_returns_only_own(self, services, student, admin, room):
        services["bookings"].create(student, room.id, dt(8, 10), dt(8, 11))
        services["bookings"].create(admin, room.id, dt(8, 11), dt(8, 12))
        assert len(services["bookings"].my_bookings(student)) == 1
