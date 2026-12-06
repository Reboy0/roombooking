"""Фабрика застосунку: збирає всі шари разом (composition root)."""
from __future__ import annotations

import os
from datetime import datetime

from flask import Flask, send_from_directory

from . import db
from .api import api
from .repositories import (SqliteBookingRepository, SqliteRoomRepository,
                           SqliteTokenRepository, SqliteUserRepository)
from .services import AuthService, BookingService, RoomService


def create_app(database: str | None = None, clock=datetime.now) -> Flask:
    app = Flask(__name__, static_folder="static")
    conn = db.connect(database or os.environ.get("ROOMBOOKING_DB", "roombooking.db"))

    users, rooms = SqliteUserRepository(conn), SqliteRoomRepository(conn)
    bookings, tokens = SqliteBookingRepository(conn), SqliteTokenRepository(conn)
    app.extensions["roombooking"] = {
        "conn": conn,
        "users": users,
        "auth": AuthService(users, tokens),
        "rooms": RoomService(rooms, bookings),
        "bookings": BookingService(rooms, bookings, clock=clock),
    }
    app.register_blueprint(api)

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    return app
