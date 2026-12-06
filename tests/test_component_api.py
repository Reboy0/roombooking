"""Компонентні тести: REST API + сервіси + SQLite разом."""


def create_room(client, headers, number="101", capacity=30, **extra):
    resp = client.post("/api/rooms", headers=headers,
                       json={"number": number, "building": "Корпус 1", "capacity": capacity, **extra})
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()


def test_health(client):
    assert client.get("/api/health").get_json() == {"status": "ok"}


def test_index_page_served(client):
    resp = client.get("/")
    assert resp.status_code == 200 and b"RoomBooking" in resp.data


def test_register_returns_201_without_password(client):
    resp = client.post("/api/auth/register", json={"email": "a@kpi.ua", "last_name": "А", "first_name": "А",
                                                   "password": "password1"})
    body = resp.get_json()
    assert resp.status_code == 201 and body["role"] == "student"
    assert "password" not in body and "password_hash" not in body


def test_register_duplicate_returns_409(client, user_headers):
    resp = client.post("/api/auth/register", json={"email": "ivan@kpi.ua", "last_name": "І", "first_name": "І",
                                                   "password": "password1"})
    assert resp.status_code == 409


def test_register_requires_json_object(client):
    assert client.post("/api/auth/register", data="nope").status_code == 400


def test_login_wrong_password_returns_401(client):
    resp = client.post("/api/auth/login", json={"email": "admin@kpi.ua", "password": "x"})
    assert resp.status_code == 401 and "error" in resp.get_json()


def test_protected_endpoint_requires_token(client):
    assert client.get("/api/bookings").status_code == 401
    assert client.get("/api/bookings", headers={"Authorization": "Bearer bad"}).status_code == 401


def test_me_and_logout(client, user_headers):
    assert client.get("/api/auth/me", headers=user_headers).get_json()["email"] == "ivan@kpi.ua"
    assert client.post("/api/auth/logout", headers=user_headers).status_code == 204
    assert client.get("/api/auth/me", headers=user_headers).status_code == 401


def test_student_cannot_create_room(client, user_headers):
    resp = client.post("/api/rooms", headers=user_headers,
                       json={"number": "1", "building": "К1", "capacity": 10})
    assert resp.status_code == 403


def test_room_crud_and_filters(client, admin_headers):
    room = create_room(client, admin_headers, has_projector=True)
    create_room(client, admin_headers, number="14", capacity=15, has_computers=True)
    assert len(client.get("/api/rooms").get_json()) == 2
    assert [r["number"] for r in client.get("/api/rooms?min_capacity=20").get_json()] == ["101"]
    assert [r["number"] for r in client.get("/api/rooms?computers=true").get_json()] == ["14"]
    assert client.get(f"/api/rooms/{room['id']}").get_json()["has_projector"] is True
    assert client.delete(f"/api/rooms/{room['id']}", headers=admin_headers).status_code == 204
    assert client.get(f"/api/rooms/{room['id']}").status_code == 404


def test_bad_min_capacity_returns_400(client):
    assert client.get("/api/rooms?min_capacity=abc").status_code == 400


def test_booking_flow_and_conflict(client, admin_headers, user_headers):
    room = create_room(client, admin_headers)
    payload = {"room_id": room["id"], "start": "2026-12-08T10:00", "end": "2026-12-08T11:30",
               "purpose": "Консультація"}
    created = client.post("/api/bookings", headers=user_headers, json=payload)
    assert created.status_code == 201 and created.get_json()["status"] == "active"

    clash = client.post("/api/bookings", headers=admin_headers,
                        json={**payload, "start": "2026-12-08T11:00", "end": "2026-12-08T12:00"})
    assert clash.status_code == 409

    slots = client.get(f"/api/rooms/{room['id']}/availability?date=2026-12-08").get_json()
    assert {"start": "2026-12-08T08:00", "end": "2026-12-08T10:00"} in slots

    mine = client.get("/api/bookings", headers=user_headers).get_json()
    assert len(mine) == 1 and mine[0]["purpose"] == "Консультація"


def test_booking_validation_errors(client, admin_headers, user_headers):
    room = create_room(client, admin_headers)
    bad_date = client.post("/api/bookings", headers=user_headers,
                           json={"room_id": room["id"], "start": "tomorrow", "end": "x"})
    assert bad_date.status_code == 400
    no_room = client.post("/api/bookings", headers=user_headers,
                          json={"start": "2026-12-08T10:00", "end": "2026-12-08T11:00"})
    assert no_room.status_code == 400
    missing = client.post("/api/bookings", headers=user_headers,
                          json={"room_id": 999, "start": "2026-12-08T10:00",
                                "end": "2026-12-08T11:00"})
    assert missing.status_code == 404


def test_cancel_permissions(client, admin_headers, user_headers):
    room = create_room(client, admin_headers)
    booking = client.post("/api/bookings", headers=admin_headers,
                          json={"room_id": room["id"], "start": "2026-12-08T10:00",
                                "end": "2026-12-08T11:00"}).get_json()
    assert client.delete(f"/api/bookings/{booking['id']}", headers=user_headers).status_code == 403
    resp = client.delete(f"/api/bookings/{booking['id']}", headers=admin_headers)
    assert resp.status_code == 200 and resp.get_json()["status"] == "cancelled"
