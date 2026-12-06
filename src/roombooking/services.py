"""Бізнес-логіка: реєстрація й вхід, керування аудиторіями та бронюваннями."""
from __future__ import annotations

import re
import secrets
from datetime import datetime, time, timedelta

from werkzeug.security import check_password_hash, generate_password_hash

from .models import Booking, BookingStatus, Role, Room, User
from .repositories import (BookingRepository, RoomRepository, TokenRepository,
                           UserRepository)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LEN = 8
MAX_NAME_LEN = 60
OPEN_TIME = time(8, 0)
CLOSE_TIME = time(21, 0)
MAX_BOOKING = timedelta(hours=4)
MAX_DAYS_AHEAD = 30


class ServiceError(Exception):
    """Базова помилка бізнес-логіки; status — відповідний HTTP-код."""
    status = 400


class ValidationError(ServiceError):
    status = 400


class AuthError(ServiceError):
    status = 401


class PermissionDenied(ServiceError):
    status = 403


class NotFound(ServiceError):
    status = 404


class Conflict(ServiceError):
    status = 409


class AuthService:
    def __init__(self, users: UserRepository, tokens: TokenRepository):
        self.users = users
        self.tokens = tokens

    def register(self, email: str, last_name: str, first_name: str, password: str,
                 middle_name: str = "", role: Role = Role.STUDENT) -> User:
        email = (email or "").strip().lower()
        if not EMAIL_RE.match(email):
            raise ValidationError("Некоректна електронна адреса")
        last_name, first_name, middle_name = _clean_name(last_name, first_name, middle_name)
        if len(password or "") < MIN_PASSWORD_LEN:
            raise ValidationError(f"Пароль має містити щонайменше {MIN_PASSWORD_LEN} символів")
        if self.users.get_by_email(email):
            raise Conflict("Користувач з такою адресою вже існує")
        return self.users.add(User(email=email, last_name=last_name, first_name=first_name,
                                   middle_name=middle_name,
                                   password_hash=generate_password_hash(password),
                                   role=role))

    def login(self, email: str, password: str) -> str:
        user = self.users.get_by_email((email or "").strip().lower())
        if not user or not check_password_hash(user.password_hash, password or ""):
            raise AuthError("Невірна адреса або пароль")
        token = secrets.token_hex(24)
        self.tokens.save(token, user.id)
        return token

    def logout(self, token: str) -> None:
        self.tokens.delete(token)

    def user_by_token(self, token: str) -> User:
        user_id = self.tokens.user_id_for(token or "")
        user = self.users.get(user_id) if user_id else None
        if not user:
            raise AuthError("Потрібна авторизація")
        return user


class RoomService:
    def __init__(self, rooms: RoomRepository, bookings: BookingRepository):
        self.rooms = rooms
        self.bookings = bookings

    def list_rooms(self, min_capacity: int = 0, projector: bool | None = None,
                   computers: bool | None = None) -> list[Room]:
        result = [r for r in self.rooms.list() if r.capacity >= min_capacity]
        if projector is not None:
            result = [r for r in result if r.has_projector == projector]
        if computers is not None:
            result = [r for r in result if r.has_computers == computers]
        return result

    def get(self, room_id: int) -> Room:
        room = self.rooms.get(room_id)
        if not room:
            raise NotFound("Аудиторію не знайдено")
        return room

    def create(self, actor: User, number: str, building: str, capacity: int,
               has_projector: bool = False, has_computers: bool = False) -> Room:
        _require_admin(actor)
        if not str(number or "").strip() or not str(building or "").strip():
            raise ValidationError("Вкажіть номер і корпус")
        try:
            capacity = int(capacity)
        except (TypeError, ValueError):
            raise ValidationError("Місткість має бути числом") from None
        if capacity <= 0:
            raise ValidationError("Місткість має бути додатною")
        if any(r.number == str(number).strip() and r.building == str(building).strip()
               for r in self.rooms.list()):
            raise Conflict("Така аудиторія вже існує")
        return self.rooms.add(Room(number=str(number).strip(), building=str(building).strip(),
                                   capacity=capacity, has_projector=bool(has_projector),
                                   has_computers=bool(has_computers)))

    def delete(self, actor: User, room_id: int) -> None:
        _require_admin(actor)
        self.get(room_id)
        self.rooms.delete(room_id)

    def availability(self, room_id: int, day: datetime) -> list[dict]:
        """Повертає вільні проміжки аудиторії на вказаний день."""
        self.get(room_id)
        day_start = datetime.combine(day.date(), OPEN_TIME)
        day_end = datetime.combine(day.date(), CLOSE_TIME)
        busy = sorted((b for b in self.bookings.list_for_room(room_id)
                       if b.overlaps(day_start, day_end)), key=lambda b: b.start)
        free, cursor = [], day_start
        for b in busy:
            if b.start > cursor:
                free.append((cursor, b.start))
            cursor = max(cursor, b.end)
        if cursor < day_end:
            free.append((cursor, day_end))
        return [{"start": s.isoformat(timespec="minutes"),
                 "end": e.isoformat(timespec="minutes")} for s, e in free]


class BookingService:
    def __init__(self, rooms: RoomRepository, bookings: BookingRepository,
                 clock=datetime.now):
        self.rooms = rooms
        self.bookings = bookings
        self.clock = clock

    def create(self, actor: User, room_id: int, start: datetime, end: datetime,
               purpose: str = "") -> Booking:
        if not self.rooms.get(room_id):
            raise NotFound("Аудиторію не знайдено")
        self._validate_interval(start, end)
        if any(b.overlaps(start, end) for b in self.bookings.list_for_room(room_id)):
            raise Conflict("Аудиторія вже заброньована на цей час")
        return self.bookings.add(Booking(room_id=room_id, user_id=actor.id, start=start,
                                         end=end, purpose=(purpose or "").strip()[:200]))

    def cancel(self, actor: User, booking_id: int) -> Booking:
        booking = self.bookings.get(booking_id)
        if not booking:
            raise NotFound("Бронювання не знайдено")
        if booking.user_id != actor.id and actor.role != Role.ADMIN:
            raise PermissionDenied("Можна скасувати лише власне бронювання")
        if booking.status == BookingStatus.CANCELLED:
            raise Conflict("Бронювання вже скасовано")
        booking.status = BookingStatus.CANCELLED
        self.bookings.update(booking)
        return booking

    def my_bookings(self, actor: User) -> list[Booking]:
        return self.bookings.list_for_user(actor.id)

    def _validate_interval(self, start: datetime, end: datetime) -> None:
        now = self.clock()
        if end <= start:
            raise ValidationError("Час завершення має бути пізніше за час початку")
        if start < now:
            raise ValidationError("Не можна бронювати в минулому")
        if start.date() != end.date():
            raise ValidationError("Бронювання має бути в межах одного дня")
        if start.time() < OPEN_TIME or end.time() > CLOSE_TIME:
            raise ValidationError("Аудиторії доступні з 08:00 до 21:00")
        if end - start > MAX_BOOKING:
            raise ValidationError("Максимальна тривалість бронювання — 4 години")
        if start - now > timedelta(days=MAX_DAYS_AHEAD):
            raise ValidationError(f"Бронювати можна не більше ніж на {MAX_DAYS_AHEAD} днів уперед")


def _clean_name(last_name, first_name, middle_name) -> tuple[str, str, str]:
    """Перевіряє складові ПІБ: прізвище та ім'я обов'язкові, по батькові — ні."""
    last_name, first_name, middle_name = (str(v or "").strip()
                                          for v in (last_name, first_name, middle_name))
    if not last_name:
        raise ValidationError("Вкажіть прізвище")
    if not first_name:
        raise ValidationError("Вкажіть ім'я")
    if max(len(last_name), len(first_name), len(middle_name)) > MAX_NAME_LEN:
        raise ValidationError(f"Прізвище, ім'я та по батькові — не довше {MAX_NAME_LEN} символів")
    return last_name, first_name, middle_name


def _require_admin(actor: User) -> None:
    if actor.role != Role.ADMIN:
        raise PermissionDenied("Дія доступна лише адміністратору")
