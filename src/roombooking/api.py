"""REST API (шар представлення)."""
from __future__ import annotations

from datetime import datetime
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
    rooms = _svc("rooms").list_rooms(min_capacity, _flag("projector"), _flag("computers"))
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


@api.delete("/rooms/<int:room_id>")
@login_required
def delete_room(room_id):
    _svc("rooms").delete(g.user, room_id)
    return "", 204


@api.get("/rooms/<int:room_id>/availability")
def availability(room_id):
    day = _parse_dt(request.args.get("date", datetime.now().date().isoformat()), "date")
    return jsonify(_svc("rooms").availability(room_id, day))


# -------------------------------------------------------------- bookings

@api.get("/bookings")
@login_required
def my_bookings():
    return jsonify([b.to_dict() for b in _svc("bookings").my_bookings(g.user)])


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


@api.delete("/bookings/<int:booking_id>")
@login_required
def cancel_booking(booking_id):
    return jsonify(_svc("bookings").cancel(g.user, booking_id).to_dict())
