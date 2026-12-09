from datetime import datetime

import pytest

from roombooking.models import Role
from roombooking.repositories import (BookingRepository, RoomRepository,
                                      TokenRepository, UserRepository)
from roombooking.services import AuthService, BookingService, RoomService, UserService

# Фіксований «поточний» час, щоб тести не залежали від дати запуску.
NOW = datetime(2026, 12, 7, 9, 0)


def fixed_clock():
    return NOW


# ------------------------------------------------ in-memory репозиторії

class MemUsers(UserRepository):
    def __init__(self):
        self.items = {}

    def add(self, user):
        user.id = len(self.items) + 1
        self.items[user.id] = user
        return user

    def get(self, user_id):
        return self.items.get(user_id)

    def get_by_email(self, email):
        return next((u for u in self.items.values() if u.email == email), None)

    def list(self):
        return sorted(self.items.values(), key=lambda u: (u.last_name, u.first_name, u.middle_name))

    def update(self, user):
        self.items[user.id] = user


class MemRooms(RoomRepository):
    def __init__(self):
        self.items, self.next_id = {}, 1

    def add(self, room):
        room.id, self.next_id = self.next_id, self.next_id + 1
        self.items[room.id] = room
        return room

    def get(self, room_id):
        return self.items.get(room_id)

    def list(self):
        return list(self.items.values())

    def update(self, room):
        self.items[room.id] = room

    def delete(self, room_id):
        self.items.pop(room_id, None)


class MemBookings(BookingRepository):
    def __init__(self):
        self.items = {}

    def add(self, booking):
        booking.id = len(self.items) + 1
        self.items[booking.id] = booking
        return booking

    def get(self, booking_id):
        return self.items.get(booking_id)

    def update(self, booking):
        self.items[booking.id] = booking

    def list_for_room(self, room_id):
        return [b for b in self.items.values() if b.room_id == room_id]

    def list_for_user(self, user_id):
        return [b for b in self.items.values() if b.user_id == user_id]

    def list_all(self):
        return sorted(self.items.values(), key=lambda b: b.start)


class MemTokens(TokenRepository):
    def __init__(self):
        self.items = {}

    def save(self, token, user_id):
        self.items[token] = user_id

    def user_id_for(self, token):
        return self.items.get(token)

    def delete(self, token):
        self.items.pop(token, None)

    def delete_for_user(self, user_id):
        self.items = {t: u for t, u in self.items.items() if u != user_id}


@pytest.fixture
def services():
    users, rooms, bookings, tokens = MemUsers(), MemRooms(), MemBookings(), MemTokens()
    return {
        "auth": AuthService(users, tokens),
        "users": UserService(users, tokens),
        "rooms": RoomService(rooms, bookings, clock=fixed_clock),
        "bookings": BookingService(rooms, bookings, clock=fixed_clock),
    }


@pytest.fixture
def student(services):
    return services["auth"].register("student@kpi.ua", "Тест", "Студент", "password1")


@pytest.fixture
def admin(services):
    return services["auth"].register("admin@kpi.ua", "Адмін", "Головний", "password1",
                                     role=Role.ADMIN)


@pytest.fixture
def room(services, admin):
    return services["rooms"].create(admin, "101", "Корпус 1", 30, has_projector=True)


# ------------------------------------------------------- Flask-клієнт

@pytest.fixture
def app(tmp_path):
    from roombooking import create_app

    application = create_app(str(tmp_path / "test.db"), clock=fixed_clock)
    application.config["TESTING"] = True
    auth = application.extensions["roombooking"]["auth"]
    auth.register("admin@kpi.ua", "Адмін", "Головний", "admin12345", role=Role.ADMIN)
    yield application
    application.extensions["roombooking"]["conn"].close()


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, email, password):
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.get_json()
    return {"Authorization": "Bearer " + resp.get_json()["token"]}


@pytest.fixture
def admin_headers(client):
    return login(client, "admin@kpi.ua", "admin12345")


@pytest.fixture
def user_headers(client):
    client.post("/api/auth/register", json={"email": "ivan@kpi.ua", "last_name": "Іваненко",
                                            "first_name": "Іван", "password": "password1"})
    return login(client, "ivan@kpi.ua", "password1")
