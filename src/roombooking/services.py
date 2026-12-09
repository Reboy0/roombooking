"""Бізнес-логіка: облікові записи, аудиторії, бронювання та адміністрування."""
from __future__ import annotations

import re
import secrets
from datetime import date, datetime, time, timedelta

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
WORKDAY_HOURS = (CLOSE_TIME.hour - OPEN_TIME.hour)
MAX_STATS_DAYS = 92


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
        if not user.is_active:
            raise PermissionDenied("Обліковий запис заблоковано адміністратором")
        token = secrets.token_hex(24)
        self.tokens.save(token, user.id)
        return token

    def logout(self, token: str) -> None:
        self.tokens.delete(token)

    def user_by_token(self, token: str) -> User:
        user_id = self.tokens.user_id_for(token or "")
        user = self.users.get(user_id) if user_id else None
        if not user or not user.is_active:
            raise AuthError("Потрібна авторизація")
        return user

    def update_profile(self, actor: User, last_name: str, first_name: str,
                       middle_name: str = "") -> User:
        actor.last_name, actor.first_name, actor.middle_name = _clean_name(
            last_name, first_name, middle_name)
        self.users.update(actor)
        return actor

    def change_password(self, actor: User, old_password: str, new_password: str,
                        keep_token: str = "") -> None:
        """Змінює пароль і завершує всі інші сесії користувача."""
        if not check_password_hash(actor.password_hash, old_password or ""):
            raise ValidationError("Поточний пароль введено невірно")
        if len(new_password or "") < MIN_PASSWORD_LEN:
            raise ValidationError(f"Пароль має містити щонайменше {MIN_PASSWORD_LEN} символів")
        actor.password_hash = generate_password_hash(new_password)
        self.users.update(actor)
        self.tokens.delete_for_user(actor.id)
        if keep_token:
            self.tokens.save(keep_token, actor.id)


class UserService:
    """Керування користувачами (лише для адміністратора)."""

    def __init__(self, users: UserRepository, tokens: TokenRepository):
        self.users = users
        self.tokens = tokens

    def list_users(self, actor: User) -> list[User]:
        _require_admin(actor)
        return self.users.list()

    def get(self, user_id: int) -> User:
        user = self.users.get(user_id)
        if not user:
            raise NotFound("Користувача не знайдено")
        return user

    def set_role(self, actor: User, user_id: int, role: str) -> User:
        _require_admin(actor)
        user = self.get(user_id)
        try:
            new_role = Role(role)
        except ValueError:
            raise ValidationError("Роль має бути student, teacher або admin") from None
        if user.id == actor.id and new_role != Role.ADMIN:
            raise ValidationError("Не можна зняти роль адміністратора із себе")
        user.role = new_role
        self.users.update(user)
        return user

    def set_active(self, actor: User, user_id: int, active: bool) -> User:
        _require_admin(actor)
        user = self.get(user_id)
        if user.id == actor.id and not active:
            raise ValidationError("Не можна заблокувати власний обліковий запис")
        user.is_active = bool(active)
        self.users.update(user)
        if not user.is_active:
            self.tokens.delete_for_user(user.id)
        return user


class RoomService:
    def __init__(self, rooms: RoomRepository, bookings: BookingRepository,
                 clock=datetime.now):
        self.rooms = rooms
        self.bookings = bookings
        self.clock = clock

    def list_rooms(self, min_capacity: int = 0, projector: bool | None = None,
                   computers: bool | None = None, building: str = "") -> list[Room]:
        result = [r for r in self.rooms.list() if r.capacity >= min_capacity]
        if building.strip():
            needle = building.strip().lower()
            result = [r for r in result if needle in r.building.lower()]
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
        number, building, capacity = self._clean(number, building, capacity)
        self._ensure_unique(number, building)
        return self.rooms.add(Room(number=number, building=building, capacity=capacity,
                                   has_projector=bool(has_projector),
                                   has_computers=bool(has_computers)))

    def update(self, actor: User, room_id: int, **fields) -> Room:
        """Редагує аудиторію; змінюються лише передані поля."""
        _require_admin(actor)
        room = self.get(room_id)
        number, building, capacity = self._clean(fields.get("number", room.number),
                                                 fields.get("building", room.building),
                                                 fields.get("capacity", room.capacity))
        if (number, building) != (room.number, room.building):
            self._ensure_unique(number, building)
        room.number, room.building, room.capacity = number, building, capacity
        for flag in ("has_projector", "has_computers", "is_available"):
            if fields.get(flag) is not None:
                setattr(room, flag, bool(fields[flag]))
        self.rooms.update(room)
        return room

    def set_available(self, actor: User, room_id: int, available: bool) -> Room:
        return self.update(actor, room_id, is_available=available)

    def delete(self, actor: User, room_id: int) -> None:
        _require_admin(actor)
        self.get(room_id)
        now = self.clock()
        if any(b.status == BookingStatus.ACTIVE and b.end > now
               for b in self.bookings.list_for_room(room_id)):
            raise Conflict("Аудиторія має майбутні бронювання: скасуйте їх або закрийте "
                           "аудиторію для бронювання")
        self.rooms.delete(room_id)

    def schedule(self, room_id: int, day: datetime) -> list[dict]:
        """Зайняті проміжки аудиторії на день (без персональних даних)."""
        self.get(room_id)
        return [{"start": b.start.isoformat(timespec="minutes"),
                 "end": b.end.isoformat(timespec="minutes"), "purpose": b.purpose}
                for b in self._busy(room_id, day)]

    def availability(self, room_id: int, day: datetime) -> list[dict]:
        """Повертає вільні проміжки аудиторії на вказаний день."""
        room = self.get(room_id)
        if not room.is_available:
            return []
        day_start = datetime.combine(day.date(), OPEN_TIME)
        day_end = datetime.combine(day.date(), CLOSE_TIME)
        busy = self._busy(room_id, day)
        free, cursor = [], day_start
        for b in busy:
            if b.start > cursor:
                free.append((cursor, b.start))
            cursor = max(cursor, b.end)
        if cursor < day_end:
            free.append((cursor, day_end))
        return [{"start": s.isoformat(timespec="minutes"),
                 "end": e.isoformat(timespec="minutes")} for s, e in free]

    def stats(self, actor: User, date_from: date, date_to: date) -> list[dict]:
        """Завантаженість аудиторій за період: кількість бронювань, години, відсоток."""
        _require_admin(actor)
        if date_to < date_from:
            raise ValidationError("Кінець періоду має бути не раніше за початок")
        days = (date_to - date_from).days + 1
        if days > MAX_STATS_DAYS:
            raise ValidationError(f"Період статистики — не більше {MAX_STATS_DAYS} днів")
        start = datetime.combine(date_from, time.min)
        end = datetime.combine(date_to + timedelta(days=1), time.min)
        result = []
        for room in self.rooms.list():
            items = [b for b in self.bookings.list_for_room(room.id) if b.overlaps(start, end)]
            hours = sum(b.hours() for b in items)
            result.append({"room_id": room.id, "room": room.label(), "bookings": len(items),
                           "hours": round(hours, 1),
                           "utilization": round(100 * hours / (days * WORKDAY_HOURS), 1)})
        return sorted(result, key=lambda r: (-r["hours"], r["room"]))

    def _busy(self, room_id: int, day: datetime) -> list[Booking]:
        day_start = datetime.combine(day.date(), OPEN_TIME)
        day_end = datetime.combine(day.date(), CLOSE_TIME)
        return sorted((b for b in self.bookings.list_for_room(room_id)
                       if b.overlaps(day_start, day_end)), key=lambda b: b.start)

    @staticmethod
    def _clean(number, building, capacity) -> tuple[str, str, int]:
        number, building = str(number or "").strip(), str(building or "").strip()
        if not number or not building:
            raise ValidationError("Вкажіть номер і корпус")
        try:
            capacity = int(capacity)
        except (TypeError, ValueError):
            raise ValidationError("Місткість має бути числом") from None
        if capacity <= 0:
            raise ValidationError("Місткість має бути додатною")
        return number, building, capacity

    def _ensure_unique(self, number: str, building: str) -> None:
        if any(r.number == number and r.building == building for r in self.rooms.list()):
            raise Conflict("Така аудиторія вже існує")


class BookingService:
    def __init__(self, rooms: RoomRepository, bookings: BookingRepository,
                 clock=datetime.now):
        self.rooms = rooms
        self.bookings = bookings
        self.clock = clock

    def create(self, actor: User, room_id: int, start: datetime, end: datetime,
               purpose: str = "") -> Booking:
        room = self.rooms.get(room_id)
        if not room:
            raise NotFound("Аудиторію не знайдено")
        if not room.is_available:
            raise Conflict("Аудиторія тимчасово закрита для бронювання")
        self._validate_interval(start, end)
        self._check_conflict(room_id, start, end)
        return self.bookings.add(Booking(room_id=room_id, user_id=actor.id, start=start,
                                         end=end, purpose=(purpose or "").strip()[:200]))

    def reschedule(self, actor: User, booking_id: int, start: datetime | None = None,
                   end: datetime | None = None, purpose: str | None = None) -> Booking:
        """Переносить активне майбутнє бронювання на інший час і/або змінює мету."""
        booking = self._own(actor, booking_id, "Можна змінити лише власне бронювання")
        if booking.status == BookingStatus.CANCELLED:
            raise Conflict("Скасоване бронювання не можна змінити")
        if booking.end <= self.clock():
            raise Conflict("Завершене бронювання не можна змінити")
        new_start, new_end = start or booking.start, end or booking.end
        if (new_start, new_end) != (booking.start, booking.end):
            self._validate_interval(new_start, new_end)
            self._check_conflict(booking.room_id, new_start, new_end, ignore_id=booking.id)
        booking.start, booking.end = new_start, new_end
        if purpose is not None:
            booking.purpose = purpose.strip()[:200]
        self.bookings.update(booking)
        return booking

    def cancel(self, actor: User, booking_id: int) -> Booking:
        booking = self._own(actor, booking_id, "Можна скасувати лише власне бронювання")
        if booking.status == BookingStatus.CANCELLED:
            raise Conflict("Бронювання вже скасовано")
        booking.status = BookingStatus.CANCELLED
        self.bookings.update(booking)
        return booking

    def my_bookings(self, actor: User, scope: str = "all") -> list[Booking]:
        """Бронювання користувача; scope: all, upcoming, past, cancelled."""
        items = self.bookings.list_for_user(actor.id)
        now = self.clock()
        filters = {
            "all": lambda b: True,
            "upcoming": lambda b: b.status == BookingStatus.ACTIVE and b.end > now,
            "past": lambda b: b.status == BookingStatus.ACTIVE and b.end <= now,
            "cancelled": lambda b: b.status == BookingStatus.CANCELLED,
        }
        if scope not in filters:
            raise ValidationError("scope має бути all, upcoming, past або cancelled")
        return [b for b in items if filters[scope](b)]

    def all_bookings(self, actor: User, day: date | None = None, room_id: int | None = None,
                     status: str | None = None) -> list[Booking]:
        """Усі бронювання системи з фільтрами (для адміністратора)."""
        _require_admin(actor)
        items = self.bookings.list_all()
        if day:
            items = [b for b in items if b.start.date() == day]
        if room_id:
            items = [b for b in items if b.room_id == room_id]
        if status:
            try:
                wanted = BookingStatus(status)
            except ValueError:
                raise ValidationError("status має бути active або cancelled") from None
            items = [b for b in items if b.status == wanted]
        return items

    def _own(self, actor: User, booking_id: int, message: str) -> Booking:
        booking = self.bookings.get(booking_id)
        if not booking:
            raise NotFound("Бронювання не знайдено")
        if booking.user_id != actor.id and actor.role != Role.ADMIN:
            raise PermissionDenied(message)
        return booking

    def _check_conflict(self, room_id: int, start: datetime, end: datetime,
                        ignore_id: int | None = None) -> None:
        if any(b.id != ignore_id and b.overlaps(start, end)
               for b in self.bookings.list_for_room(room_id)):
            raise Conflict("Аудиторія вже заброньована на цей час")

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
