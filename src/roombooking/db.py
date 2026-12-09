"""Підключення до SQLite та створення схеми бази даних."""
import sqlite3

SCHEMA = """
-- Довідники: значення ролей, статусів і корпусів зберігаються один раз,
-- а основні таблиці посилаються на них зовнішніми ключами (3НФ).
CREATE TABLE IF NOT EXISTS roles (
    id   INTEGER PRIMARY KEY,
    code TEXT    NOT NULL UNIQUE,
    name TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS booking_statuses (
    id   INTEGER PRIMARY KEY,
    code TEXT    NOT NULL UNIQUE,
    name TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS buildings (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT    NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT    NOT NULL UNIQUE,
    last_name     TEXT    NOT NULL,
    first_name    TEXT    NOT NULL,
    middle_name   TEXT    NOT NULL DEFAULT '',
    password_hash TEXT    NOT NULL,
    role_id       INTEGER NOT NULL REFERENCES roles(id),
    is_active     INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS rooms (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    building_id   INTEGER NOT NULL REFERENCES buildings(id),
    number        TEXT    NOT NULL,
    capacity      INTEGER NOT NULL CHECK (capacity > 0),
    has_projector INTEGER NOT NULL DEFAULT 0,
    has_computers INTEGER NOT NULL DEFAULT 0,
    is_available  INTEGER NOT NULL DEFAULT 1,
    UNIQUE (building_id, number)
);
CREATE TABLE IF NOT EXISTS bookings (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id    INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    start      TEXT    NOT NULL,
    end        TEXT    NOT NULL,
    purpose    TEXT    NOT NULL DEFAULT '',
    status_id  INTEGER NOT NULL REFERENCES booking_statuses(id),
    created_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bookings_room ON bookings(room_id, start);
CREATE INDEX IF NOT EXISTS idx_bookings_user ON bookings(user_id);
CREATE TABLE IF NOT EXISTS tokens (
    token   TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id)
);
"""

# Початкові значення довідників (код збігається зі значенням enum у models.py).
ROLES = [(1, "student", "Студент"), (2, "teacher", "Викладач"), (3, "admin", "Адміністратор")]
BOOKING_STATUSES = [(1, "active", "Активне"), (2, "cancelled", "Скасоване")]


# Колонки, додані після першої версії схеми: (таблиця, колонка, визначення).
MIGRATIONS = [
    ("users", "is_active", "INTEGER NOT NULL DEFAULT 1"),
    ("rooms", "is_available", "INTEGER NOT NULL DEFAULT 1"),
]


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    migrate(conn)
    fill_dictionaries(conn)
    return conn


def fill_dictionaries(conn: sqlite3.Connection) -> None:
    """Заповнює довідники ролей і статусів бронювань (ідемпотентно)."""
    conn.executemany("INSERT OR IGNORE INTO roles(id, code, name) VALUES (?,?,?)", ROLES)
    conn.executemany("INSERT OR IGNORE INTO booking_statuses(id, code, name) VALUES (?,?,?)",
                     BOOKING_STATUSES)
    conn.commit()


def migrate(conn: sqlite3.Connection) -> None:
    """Додає нові колонки до бази, створеної попередньою версією застосунку."""
    for table, column, definition in MIGRATIONS:
        columns = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        if column not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    conn.commit()
