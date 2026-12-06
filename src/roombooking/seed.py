"""Наповнення бази демонстраційними даними: python -m roombooking.seed"""
import os

from . import db
from .models import Role, Room
from .repositories import (SqliteRoomRepository, SqliteTokenRepository,
                           SqliteUserRepository)
from .services import AuthService

ROOMS = [
    ("101", "Корпус 1", 30, True, False),
    ("102", "Корпус 1", 25, False, True),
    ("205", "Корпус 1", 120, True, False),
    ("14", "Корпус 7", 20, True, True),
    ("320", "Корпус 18", 60, True, False),
]


def main() -> None:
    conn = db.connect(os.environ.get("ROOMBOOKING_DB", "roombooking.db"))
    users, rooms = SqliteUserRepository(conn), SqliteRoomRepository(conn)
    auth = AuthService(users, SqliteTokenRepository(conn))
    if not users.get_by_email("admin@example.com"):
        auth.register("admin@example.com", "Петренко", "Олена", "admin12345",
                      middle_name="Василівна", role=Role.ADMIN)
    if not users.get_by_email("student@example.com"):
        auth.register("student@example.com", "Бондар", "Максим", "student123",
                      middle_name="Олегович")
    existing = {(r.building, r.number) for r in rooms.list()}
    for number, building, cap, proj, comp in ROOMS:
        if (building, number) not in existing:
            rooms.add(Room(number=number, building=building, capacity=cap,
                           has_projector=proj, has_computers=comp))
    conn.close()
    print("Базу наповнено: admin@example.com / admin12345, student@example.com / student123")


if __name__ == "__main__":
    main()
