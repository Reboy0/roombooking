"""Шар доступу до даних.

Сервіси залежать від абстрактних репозиторіїв (принцип DIP), тому
SQLite-реалізацію можна замінити, наприклад, на PostgreSQL або на
in-memory реалізацію в тестах.
"""
from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional

from .models import Booking, BookingStatus, Role, Room, User


class UserRepository(ABC):
    @abstractmethod
    def add(self, user: User) -> User: ...

    @abstractmethod
    def get(self, user_id: int) -> Optional[User]: ...

    @abstractmethod
    def get_by_email(self, email: str) -> Optional[User]: ...

    @abstractmethod
    def list(self) -> list[User]: ...

    @abstractmethod
    def update(self, user: User) -> None: ...


class RoomRepository(ABC):
    @abstractmethod
    def add(self, room: Room) -> Room: ...

    @abstractmethod
    def get(self, room_id: int) -> Optional[Room]: ...

    @abstractmethod
    def list(self) -> list[Room]: ...

    @abstractmethod
    def update(self, room: Room) -> None: ...

    @abstractmethod
    def delete(self, room_id: int) -> None: ...


class BookingRepository(ABC):
    @abstractmethod
    def add(self, booking: Booking) -> Booking: ...

    @abstractmethod
    def get(self, booking_id: int) -> Optional[Booking]: ...

    @abstractmethod
    def update(self, booking: Booking) -> None: ...

    @abstractmethod
    def list_for_room(self, room_id: int) -> list[Booking]: ...

    @abstractmethod
    def list_for_user(self, user_id: int) -> list[Booking]: ...

    @abstractmethod
    def list_all(self) -> list[Booking]: ...


class TokenRepository(ABC):
    @abstractmethod
    def save(self, token: str, user_id: int) -> None: ...

    @abstractmethod
    def user_id_for(self, token: str) -> Optional[int]: ...

    @abstractmethod
    def delete(self, token: str) -> None: ...

    @abstractmethod
    def delete_for_user(self, user_id: int) -> None: ...


# ---------------------------------------------------------------- SQLite

def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


USER_SELECT = ("SELECT u.*, r.code AS role FROM users u"
               " JOIN roles r ON r.id = u.role_id")
ROOM_SELECT = ("SELECT rm.*, b.name AS building FROM rooms rm"
               " JOIN buildings b ON b.id = rm.building_id")
BOOKING_SELECT = ("SELECT bk.*, s.code AS status FROM bookings bk"
                  " JOIN booking_statuses s ON s.id = bk.status_id")
ROLE_ID = "(SELECT id FROM roles WHERE code=?)"
STATUS_ID = "(SELECT id FROM booking_statuses WHERE code=?)"


class SqliteUserRepository(UserRepository):
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def _row(self, r) -> User:
        return User(id=r["id"], email=r["email"], last_name=r["last_name"],
                    first_name=r["first_name"], middle_name=r["middle_name"],
                    password_hash=r["password_hash"], role=Role(r["role"]),
                    is_active=bool(r["is_active"]))

    def add(self, user: User) -> User:
        cur = self.conn.execute(
            "INSERT INTO users(email, last_name, first_name, middle_name, password_hash,"
            f" role_id, is_active) VALUES (?,?,?,?,?,{ROLE_ID},?)",
            (user.email, user.last_name, user.first_name, user.middle_name,
             user.password_hash, user.role.value, int(user.is_active)))
        self.conn.commit()
        user.id = cur.lastrowid
        return user

    def get(self, user_id: int) -> Optional[User]:
        r = self.conn.execute(USER_SELECT + " WHERE u.id=?", (user_id,)).fetchone()
        return self._row(r) if r else None

    def get_by_email(self, email: str) -> Optional[User]:
        r = self.conn.execute(USER_SELECT + " WHERE u.email=?", (email,)).fetchone()
        return self._row(r) if r else None

    def list(self) -> list[User]:
        rows = self.conn.execute(
            USER_SELECT + " ORDER BY u.last_name, u.first_name, u.middle_name").fetchall()
        return [self._row(r) for r in rows]

    def update(self, user: User) -> None:
        self.conn.execute(
            "UPDATE users SET last_name=?, first_name=?, middle_name=?, password_hash=?,"
            f" role_id={ROLE_ID}, is_active=? WHERE id=?",
            (user.last_name, user.first_name, user.middle_name, user.password_hash,
             user.role.value, int(user.is_active), user.id))
        self.conn.commit()


class SqliteRoomRepository(RoomRepository):
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def _row(self, r) -> Room:
        return Room(id=r["id"], number=r["number"], building=r["building"],
                    capacity=r["capacity"], has_projector=bool(r["has_projector"]),
                    has_computers=bool(r["has_computers"]),
                    is_available=bool(r["is_available"]))

    def _building_id(self, name: str) -> int:
        """Повертає id корпусу з довідника, додаючи новий корпус за потреби."""
        self.conn.execute("INSERT OR IGNORE INTO buildings(name) VALUES (?)", (name,))
        return self.conn.execute("SELECT id FROM buildings WHERE name=?", (name,)).fetchone()["id"]

    def add(self, room: Room) -> Room:
        cur = self.conn.execute(
            "INSERT INTO rooms(number, building_id, capacity, has_projector, has_computers,"
            " is_available) VALUES (?,?,?,?,?,?)",
            (room.number, self._building_id(room.building), room.capacity,
             int(room.has_projector), int(room.has_computers), int(room.is_available)))
        self.conn.commit()
        room.id = cur.lastrowid
        return room

    def get(self, room_id: int) -> Optional[Room]:
        r = self.conn.execute(ROOM_SELECT + " WHERE rm.id=?", (room_id,)).fetchone()
        return self._row(r) if r else None

    def list(self) -> list[Room]:
        rows = self.conn.execute(ROOM_SELECT + " ORDER BY b.name, rm.number").fetchall()
        return [self._row(r) for r in rows]

    def update(self, room: Room) -> None:
        self.conn.execute(
            "UPDATE rooms SET number=?, building_id=?, capacity=?, has_projector=?,"
            " has_computers=?, is_available=? WHERE id=?",
            (room.number, self._building_id(room.building), room.capacity, int(room.has_projector),
             int(room.has_computers), int(room.is_available), room.id))
        self.conn.commit()

    def delete(self, room_id: int) -> None:
        self.conn.execute("DELETE FROM rooms WHERE id=?", (room_id,))
        self.conn.commit()


class SqliteBookingRepository(BookingRepository):
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def _row(self, r) -> Booking:
        return Booking(id=r["id"], room_id=r["room_id"], user_id=r["user_id"],
                       start=_dt(r["start"]), end=_dt(r["end"]), purpose=r["purpose"],
                       status=BookingStatus(r["status"]), created_at=_dt(r["created_at"]))

    def add(self, booking: Booking) -> Booking:
        cur = self.conn.execute(
            "INSERT INTO bookings(room_id, user_id, start, end, purpose, status_id, created_at)"
            f" VALUES (?,?,?,?,?,{STATUS_ID},?)",
            (booking.room_id, booking.user_id, booking.start.isoformat(),
             booking.end.isoformat(), booking.purpose, booking.status.value,
             booking.created_at.isoformat()))
        self.conn.commit()
        booking.id = cur.lastrowid
        return booking

    def get(self, booking_id: int) -> Optional[Booking]:
        r = self.conn.execute(BOOKING_SELECT + " WHERE bk.id=?", (booking_id,)).fetchone()
        return self._row(r) if r else None

    def update(self, booking: Booking) -> None:
        self.conn.execute(
            f"UPDATE bookings SET start=?, end=?, status_id={STATUS_ID}, purpose=? WHERE id=?",
            (booking.start.isoformat(), booking.end.isoformat(), booking.status.value,
             booking.purpose, booking.id))
        self.conn.commit()

    def list_for_room(self, room_id: int) -> list[Booking]:
        rows = self.conn.execute(
            BOOKING_SELECT + " WHERE bk.room_id=? ORDER BY bk.start", (room_id,)).fetchall()
        return [self._row(r) for r in rows]

    def list_for_user(self, user_id: int) -> list[Booking]:
        rows = self.conn.execute(
            BOOKING_SELECT + " WHERE bk.user_id=? ORDER BY bk.start", (user_id,)).fetchall()
        return [self._row(r) for r in rows]

    def list_all(self) -> list[Booking]:
        rows = self.conn.execute(BOOKING_SELECT + " ORDER BY bk.start").fetchall()
        return [self._row(r) for r in rows]


class SqliteTokenRepository(TokenRepository):
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def save(self, token: str, user_id: int) -> None:
        self.conn.execute("INSERT INTO tokens(token, user_id) VALUES (?,?)", (token, user_id))
        self.conn.commit()

    def user_id_for(self, token: str) -> Optional[int]:
        r = self.conn.execute("SELECT user_id FROM tokens WHERE token=?", (token,)).fetchone()
        return r["user_id"] if r else None

    def delete(self, token: str) -> None:
        self.conn.execute("DELETE FROM tokens WHERE token=?", (token,))
        self.conn.commit()

    def delete_for_user(self, user_id: int) -> None:
        self.conn.execute("DELETE FROM tokens WHERE user_id=?", (user_id,))
        self.conn.commit()
