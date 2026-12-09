"""Компонентні тести нових ендпоінтів: профіль, розклад, перенесення, адмін-панель."""
from conftest import login


def create_room(client, headers, number="101", building="Корпус 1", capacity=30):
    resp = client.post("/api/rooms", headers=headers,
                       json={"number": number, "building": building, "capacity": capacity})
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()


def book(client, headers, room_id, start="2026-12-08T10:00", end="2026-12-08T11:00", purpose=""):
    return client.post("/api/bookings", headers=headers,
                       json={"room_id": room_id, "start": start, "end": end, "purpose": purpose})


# ------------------------------------------------------------ профіль

def test_update_profile_and_change_password(client, user_headers):
    resp = client.patch("/api/auth/me", headers=user_headers,
                        json={"last_name": "Петренко", "middle_name": "Іванович"})
    body = resp.get_json()
    assert resp.status_code == 200 and body["first_name"] == "Іван"
    assert body["full_name"] == "Петренко Іван Іванович"

    wrong = client.post("/api/auth/password", headers=user_headers,
                        json={"old_password": "nope", "new_password": "new-password"})
    assert wrong.status_code == 400
    ok = client.post("/api/auth/password", headers=user_headers,
                     json={"old_password": "password1", "new_password": "new-password"})
    assert ok.status_code == 204
    assert client.get("/api/auth/me", headers=user_headers).status_code == 200
    assert login(client, "ivan@kpi.ua", "new-password")


# ------------------------------------------------- пошук і розклад

def test_building_filter_and_schedule(client, admin_headers, user_headers):
    room = create_room(client, admin_headers)
    create_room(client, admin_headers, number="14", building="Корпус 7")
    assert [r["number"] for r in client.get("/api/rooms?building=7").get_json()] == ["14"]

    book(client, user_headers, room["id"], purpose="Лекція")
    schedule = client.get(f"/api/rooms/{room['id']}/schedule?date=2026-12-08").get_json()
    assert schedule == [{"start": "2026-12-08T10:00", "end": "2026-12-08T11:00",
                         "purpose": "Лекція"}]


# ------------------------------------------------- мої бронювання

def test_my_bookings_scope_and_reschedule(client, admin_headers, user_headers):
    room = create_room(client, admin_headers)
    booking = book(client, user_headers, room["id"]).get_json()
    assert len(client.get("/api/bookings?scope=upcoming", headers=user_headers).get_json()) == 1
    assert client.get("/api/bookings?scope=cancelled", headers=user_headers).get_json() == []
    assert client.get("/api/bookings?scope=bad", headers=user_headers).status_code == 400

    moved = client.patch(f"/api/bookings/{booking['id']}", headers=user_headers,
                         json={"start": "2026-12-08T15:00", "end": "2026-12-08T16:30",
                               "purpose": "Семінар"})
    assert moved.status_code == 200
    assert moved.get_json()["start"] == "2026-12-08T15:00" and moved.get_json()["purpose"] == "Семінар"

    book(client, admin_headers, room["id"], "2026-12-08T17:00", "2026-12-08T18:00")
    clash = client.patch(f"/api/bookings/{booking['id']}", headers=user_headers,
                         json={"start": "2026-12-08T17:30", "end": "2026-12-08T18:30"})
    assert clash.status_code == 409


# ------------------------------------------------------- аудиторії

def test_edit_close_and_delete_room(client, admin_headers, user_headers):
    room = create_room(client, admin_headers)
    edited = client.patch(f"/api/rooms/{room['id']}", headers=admin_headers,
                          json={"capacity": 40, "has_projector": True})
    assert edited.get_json()["capacity"] == 40 and edited.get_json()["has_projector"] is True
    assert client.patch(f"/api/rooms/{room['id']}", headers=user_headers,
                        json={"capacity": 5}).status_code == 403

    closed = client.patch(f"/api/rooms/{room['id']}", headers=admin_headers,
                          json={"is_available": False})
    assert closed.get_json()["is_available"] is False
    assert book(client, user_headers, room["id"]).status_code == 409

    client.patch(f"/api/rooms/{room['id']}", headers=admin_headers, json={"is_available": True})
    booking = book(client, user_headers, room["id"]).get_json()
    assert client.delete(f"/api/rooms/{room['id']}", headers=admin_headers).status_code == 409
    client.delete(f"/api/bookings/{booking['id']}", headers=admin_headers)
    assert client.delete(f"/api/rooms/{room['id']}", headers=admin_headers).status_code == 204


# ----------------------------------------------------- адмін-панель

def test_admin_bookings_list_with_details(client, admin_headers, user_headers):
    room = create_room(client, admin_headers)
    book(client, user_headers, room["id"], purpose="Консультація")
    items = client.get("/api/admin/bookings?date=2026-12-08", headers=admin_headers).get_json()
    assert items[0]["room"] == "Корпус 1, ауд. 101"
    assert items[0]["user"] == {"full_name": "Іваненко Іван", "email": "ivan@kpi.ua"}
    assert client.get(f"/api/admin/bookings?room_id={room['id']}&status=active",
                      headers=admin_headers).get_json()[0]["purpose"] == "Консультація"
    assert client.get("/api/admin/bookings", headers=user_headers).status_code == 403
    assert client.get("/api/admin/bookings?date=xx", headers=admin_headers).status_code == 400
    assert client.get("/api/admin/bookings?room_id=x", headers=admin_headers).status_code == 400


def test_admin_manages_users(client, admin_headers, user_headers):
    users = client.get("/api/admin/users", headers=admin_headers).get_json()
    ivan = next(u for u in users if u["email"] == "ivan@kpi.ua")
    assert ivan["role"] == "student" and ivan["is_active"] is True

    resp = client.patch(f"/api/admin/users/{ivan['id']}", headers=admin_headers,
                        json={"role": "teacher"})
    assert resp.get_json()["role"] == "teacher"
    assert client.patch(f"/api/admin/users/{ivan['id']}", headers=admin_headers,
                        json={}).status_code == 400

    blocked = client.patch(f"/api/admin/users/{ivan['id']}", headers=admin_headers,
                           json={"is_active": False})
    assert blocked.get_json()["is_active"] is False
    assert client.get("/api/auth/me", headers=user_headers).status_code == 401
    denied = client.post("/api/auth/login", json={"email": "ivan@kpi.ua", "password": "password1"})
    assert denied.status_code == 403 and "заблоковано" in denied.get_json()["error"]
    assert client.get("/api/admin/users", headers=admin_headers).status_code == 200


def test_admin_stats(client, admin_headers, user_headers):
    room = create_room(client, admin_headers)
    book(client, user_headers, room["id"], "2026-12-08T09:00", "2026-12-08T12:00")
    body = client.get("/api/admin/stats?from=2026-12-08&to=2026-12-08",
                      headers=admin_headers).get_json()
    assert body["rooms"][0]["hours"] == 3.0 and body["rooms"][0]["bookings"] == 1
    week = client.get("/api/admin/stats?from=2026-12-07", headers=admin_headers).get_json()
    assert (week["from"], week["to"]) == ("2026-12-07", "2026-12-13")
    assert client.get("/api/admin/stats", headers=user_headers).status_code == 403


# ------------------------------------------------------- міграція БД

def test_old_database_is_migrated(tmp_path):
    """База, створена першою версією застосунку, отримує нові колонки без втрати даних."""
    import sqlite3

    from roombooking import db

    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT, last_name TEXT,
                            first_name TEXT, middle_name TEXT, password_hash TEXT,
                            role_id INTEGER);
        CREATE TABLE buildings (id INTEGER PRIMARY KEY, name TEXT UNIQUE);
        CREATE TABLE rooms (id INTEGER PRIMARY KEY, building_id INTEGER, number TEXT,
                            capacity INTEGER, has_projector INTEGER, has_computers INTEGER);
        INSERT INTO buildings VALUES (1, 'Корпус 1');
        INSERT INTO rooms VALUES (1, 1, '101', 30, 1, 0);
    """)
    old.close()
    conn = db.connect(path)
    row = conn.execute("SELECT number, is_available FROM rooms").fetchone()
    assert (row["number"], row["is_available"]) == ("101", 1)
    assert "is_active" in {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    conn.close()
