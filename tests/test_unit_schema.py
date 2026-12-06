"""Юніт-тести нормалізованої схеми БД (3НФ): довідники, зовнішні ключі, обмеження."""
import sqlite3

import pytest

from roombooking import db
from roombooking.models import Role, Room, User
from roombooking.repositories import SqliteRoomRepository, SqliteUserRepository


@pytest.fixture
def conn():
    connection = db.connect(":memory:")
    yield connection
    connection.close()


def test_dictionaries_are_filled_on_create(conn):
    roles = [tuple(r) for r in conn.execute("SELECT id, code, name FROM roles ORDER BY id")]
    statuses = [tuple(r) for r in
                conn.execute("SELECT id, code, name FROM booking_statuses ORDER BY id")]
    assert roles == db.ROLES and statuses == db.BOOKING_STATUSES


def test_dictionaries_are_not_duplicated_on_reconnect(tmp_path):
    path = str(tmp_path / "rb.db")
    db.connect(path).close()
    again = db.connect(path)
    assert again.execute("SELECT COUNT(*) FROM roles").fetchone()[0] == len(db.ROLES)
    again.close()


def test_user_role_is_stored_as_foreign_key(conn):
    user = SqliteUserRepository(conn).add(
        User(email="t@kpi.ua", last_name="Шевченко", first_name="Андрій",
             middle_name="Іванович", password_hash="x", role=Role.TEACHER))
    row = conn.execute("SELECT role_id FROM users WHERE id = ?", (user.id,)).fetchone()
    assert row["role_id"] == 2
    loaded = SqliteUserRepository(conn).get(user.id)
    assert loaded.role is Role.TEACHER and loaded.full_name == "Шевченко Андрій Іванович"


def test_unknown_role_is_rejected_by_foreign_key(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO users (email, last_name, first_name, password_hash, role_id)"
                     " VALUES ('x@kpi.ua', 'X', 'Y', 'h', 99)")


def test_building_is_shared_between_rooms(conn):
    rooms = SqliteRoomRepository(conn)
    first = rooms.add(Room(number="101", building="Корпус 1", capacity=30))
    second = rooms.add(Room(number="102", building="Корпус 1", capacity=20))
    assert conn.execute("SELECT COUNT(*) FROM buildings").fetchone()[0] == 1
    assert rooms.get(first.id).building == rooms.get(second.id).building == "Корпус 1"


def test_room_number_unique_within_building(conn):
    rooms = SqliteRoomRepository(conn)
    rooms.add(Room(number="101", building="Корпус 1", capacity=30))
    rooms.add(Room(number="101", building="Корпус 7", capacity=30))
    with pytest.raises(sqlite3.IntegrityError):
        rooms.add(Room(number="101", building="Корпус 1", capacity=40))


def test_user_to_dict_has_name_parts_and_full_name():
    data = User(email="o@kpi.ua", last_name="Коваль", first_name="Олена",
                password_hash="h").to_dict()
    assert (data["last_name"], data["first_name"], data["middle_name"]) == ("Коваль", "Олена", "")
    assert data["full_name"] == "Коваль Олена" and "password_hash" not in data
