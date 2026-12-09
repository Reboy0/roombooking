"""Доменні моделі системи бронювання аудиторій."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class Role(str, Enum):
    STUDENT = "student"
    TEACHER = "teacher"
    ADMIN = "admin"


class BookingStatus(str, Enum):
    ACTIVE = "active"
    CANCELLED = "cancelled"


@dataclass
class User:
    email: str
    last_name: str
    first_name: str
    password_hash: str
    middle_name: str = ""
    role: Role = Role.STUDENT
    is_active: bool = True
    id: Optional[int] = None

    @property
    def full_name(self) -> str:
        """ПІБ для відображення: прізвище, ім'я та (за наявності) по батькові."""
        return " ".join(p for p in (self.last_name, self.first_name, self.middle_name) if p)

    def to_dict(self) -> dict:
        return {"id": self.id, "email": self.email, "last_name": self.last_name,
                "first_name": self.first_name, "middle_name": self.middle_name,
                "full_name": self.full_name, "role": self.role.value,
                "is_active": self.is_active}


@dataclass
class Room:
    number: str
    building: str
    capacity: int
    has_projector: bool = False
    has_computers: bool = False
    is_available: bool = True
    id: Optional[int] = None

    def label(self) -> str:
        return f"{self.building}, ауд. {self.number}"

    def to_dict(self) -> dict:
        return {"id": self.id, "number": self.number, "building": self.building,
                "capacity": self.capacity, "has_projector": self.has_projector,
                "has_computers": self.has_computers, "is_available": self.is_available}


@dataclass
class Booking:
    room_id: int
    user_id: int
    start: datetime
    end: datetime
    purpose: str = ""
    status: BookingStatus = BookingStatus.ACTIVE
    id: Optional[int] = None
    created_at: datetime = field(default_factory=datetime.now)

    def overlaps(self, start: datetime, end: datetime) -> bool:
        """Перевіряє, чи перетинається бронювання з інтервалом [start, end)."""
        return self.status == BookingStatus.ACTIVE and self.start < end and start < self.end

    def hours(self) -> float:
        return (self.end - self.start).total_seconds() / 3600

    def to_dict(self) -> dict:
        return {"id": self.id, "room_id": self.room_id, "user_id": self.user_id,
                "start": self.start.isoformat(timespec="minutes"),
                "end": self.end.isoformat(timespec="minutes"),
                "purpose": self.purpose, "status": self.status.value}
