"""REST API (шар представлення)."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, request

from .services import ServiceError, ValidationError

api = Blueprint("api", __name__, url_prefix="/api")


def _svc(name):
    return current_app.extensions["roombooking"][name]


def _json() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError("Очікується JSON-об'єкт")
    return data


def _parse_dt(value, field: str) -> datetime:
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise ValidationError(f"Поле '{field}' має бути датою у форматі ISO 8601") from None


def _parse_date(value, field: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise ValidationError(f"Поле '{field}' має бути датою у форматі YYYY-MM-DD") from None


def _optional_dt(data: dict, field: str):
    return _parse_dt(data[field], field) if data.get(field) else None


def _token() -> str:
    header = request.headers.get("Authorization", "")
    return header[7:] if header.startswith("Bearer ") else ""


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        g.user = _svc("auth").user_by_token(_token())
        return view(*args, **kwargs)
    return wrapper


@api.errorhandler(ServiceError)
def handle_service_error(err: ServiceError):
    return jsonify(error=str(err)), err.status


@api.get("/health")
def health():
    return jsonify(status="ok")


# ------------------------------------------------------------------ auth

@api.post("/auth/register")
def register():
    data = _json()
    user = _svc("auth").register(data.get("email"), data.get("last_name"),
                                 data.get("first_name"), data.get("password"),
                                 middle_name=data.get("middle_name", ""))
    return jsonify(user.to_dict()), 201


@api.post("/auth/login")
def login():
    data = _json()
    token = _svc("auth").login(data.get("email"), data.get("password"))
    return jsonify(token=token)


@api.post("/auth/logout")
@login_required
def logout():
    _svc("auth").logout(_token())
    return "", 204


@api.get("/auth/me")
@login_required
def me():
    return jsonify(g.user.to_dict())


@api.patch("/auth/me")
@login_required
def update_me():
    d, user = _json(), g.user
    return jsonify(_svc("auth").update_profile(
        user, d.get("last_name", user.last_name), d.get("first_name", user.first_name),
        d.get("middle_name", user.middle_name)).to_dict())


@api.post("/auth/password")
@login_required
def change_password():
    d = _json()
    _svc("auth").change_password(g.user, d.get("old_password"), d.get("new_password"),
                                 keep_token=_token())
    return "", 204


# ----------------------------------------------------------------- rooms

def _flag(name):
    value = request.args.get(name)
    return None if value is None else value.lower() in ("1", "true", "yes")


@api.get("/rooms")
def list_rooms():
    try:
        min_capacity = int(request.args.get("min_capacity", 0))
    except ValueError:
        raise ValidationError("min_capacity має бути числом") from None
    rooms = _svc("rooms").list_rooms(min_capacity, _flag("projector"), _flag("computers"),
                                     request.args.get("building", ""))
    return jsonify([r.to_dict() for r in rooms])


@api.get("/rooms/<int:room_id>")
def get_room(room_id):
    return jsonify(_svc("rooms").get(room_id).to_dict())


@api.post("/rooms")
@login_required
def create_room():
    d = _json()
    room = _svc("rooms").create(g.user, d.get("number"), d.get("building"), d.get("capacity"),
                                d.get("has_projector", False), d.get("has_computers", False))
    return jsonify(room.to_dict()), 201


@api.patch("/rooms/<int:room_id>")
@login_required
def update_room(room_id):
    d = _json()
    allowed = ("number", "building", "capacity", "has_projector", "has_computers",
               "is_available")
    room = _svc("rooms").update(g.user, room_id, **{k: d[k] for k in allowed if k in d})
    return jsonify(room.to_dict())


@api.delete("/rooms/<int:room_id>")
@login_required
def delete_room(room_id):
    _svc("rooms").delete(g.user, room_id)
    return "", 204


@api.get("/rooms/<int:room_id>/availability")
def availability(room_id):
    day = _parse_dt(request.args.get("date", datetime.now().date().isoformat()), "date")
    return jsonify(_svc("rooms").availability(room_id, day))


@api.get("/rooms/<int:room_id>/schedule")
def schedule(room_id):
    day = _parse_dt(request.args.get("date", datetime.now().date().isoformat()), "date")
    return jsonify(_svc("rooms").schedule(room_id, day))


# -------------------------------------------------------------- bookings

@api.get("/bookings")
@login_required
def my_bookings():
    items = _svc("bookings").my_bookings(g.user, request.args.get("scope", "all"))
    return jsonify([b.to_dict() for b in items])


@api.post("/bookings")
@login_required
def create_booking():
    d = _json()
    try:
        room_id = int(d.get("room_id"))
    except (TypeError, ValueError):
        raise ValidationError("Вкажіть room_id") from None
    booking = _svc("bookings").create(g.user, room_id, _parse_dt(d.get("start"), "start"),
                                      _parse_dt(d.get("end"), "end"), d.get("purpose", ""))
    return jsonify(booking.to_dict()), 201


@api.patch("/bookings/<int:booking_id>")
@login_required
def reschedule_booking(booking_id):
    d = _json()
    booking = _svc("bookings").reschedule(g.user, booking_id, _optional_dt(d, "start"),
                                          _optional_dt(d, "end"), d.get("purpose"))
    return jsonify(booking.to_dict())


@api.delete("/bookings/<int:booking_id>")
@login_required
def cancel_booking(booking_id):
    return jsonify(_svc("bookings").cancel(g.user, booking_id).to_dict())


# ----------------------------------------------------------------- admin

def _booking_details(booking) -> dict:
    """Бронювання з назвою аудиторії та даними користувача — для адмін-панелі."""
    data = booking.to_dict()
    user = _svc("users").get(booking.user_id)
    data["room"] = _svc("rooms").get(booking.room_id).label()
    data["user"] = {"full_name": user.full_name, "email": user.email}
    return data


@api.get("/admin/bookings")
@login_required
def all_bookings():
    day = _parse_date(request.args["date"], "date") if request.args.get("date") else None
    try:
        room_id = int(request.args["room_id"]) if request.args.get("room_id") else None
    except ValueError:
        raise ValidationError("room_id має бути числом") from None
    items = _svc("bookings").all_bookings(g.user, day, room_id, request.args.get("status"))
    return jsonify([_booking_details(b) for b in items])


@api.get("/admin/users")
@login_required
def list_users():
    return jsonify([u.to_dict() for u in _svc("users").list_users(g.user)])


@api.patch("/admin/users/<int:user_id>")
@login_required
def update_user(user_id):
    d = _json()
    user = None
    if "role" in d:
        user = _svc("users").set_role(g.user, user_id, d["role"])
    if "is_active" in d:
        user = _svc("users").set_active(g.user, user_id, bool(d["is_active"]))
    if user is None:
        raise ValidationError("Вкажіть role або is_active")
    return jsonify(user.to_dict())


@api.get("/admin/stats")
@login_required
def stats():
    today = datetime.now().date()
    date_from = _parse_date(request.args.get("from", today.isoformat()), "from")
    date_to = _parse_date(request.args.get("to", (date_from + timedelta(days=6)).isoformat()), "to")
    return jsonify({"from": date_from.isoformat(), "to": date_to.isoformat(),
                    "rooms": _svc("rooms").stats(g.user, date_from, date_to)})
