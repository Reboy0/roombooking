"""Системні тести: сценарії кінцевих користувачів і нефункціональні вимоги."""
import time

from conftest import login


def test_full_user_scenario(client, admin_headers):
    """Адміністратор додає аудиторію → студент реєструється, шукає, бронює,
    переглядає та скасовує бронювання → слот знову вільний."""
    room = client.post("/api/rooms", headers=admin_headers,
                       json={"number": "205", "building": "Корпус 1", "capacity": 120,
                             "has_projector": True}).get_json()

    assert client.post("/api/auth/register",
                       json={"email": "olena@kpi.ua", "last_name": "Коваль", "first_name": "Олена",
                             "middle_name": "Петрівна", "password": "secret-pass"}).status_code == 201
    headers = login(client, "olena@kpi.ua", "secret-pass")

    found = client.get("/api/rooms?min_capacity=100&projector=true").get_json()
    assert [r["id"] for r in found] == [room["id"]]

    booking = client.post("/api/bookings", headers=headers,
                          json={"room_id": room["id"], "start": "2026-12-09T14:00",
                                "end": "2026-12-09T15:30", "purpose": "Захист курсових"}).get_json()
    busy = client.get(f"/api/rooms/{room['id']}/availability?date=2026-12-09").get_json()
    assert {"start": "2026-12-09T08:00", "end": "2026-12-09T14:00"} in busy

    assert client.delete(f"/api/bookings/{booking['id']}", headers=headers).status_code == 200
    free = client.get(f"/api/rooms/{room['id']}/availability?date=2026-12-09").get_json()
    assert free == [{"start": "2026-12-09T08:00", "end": "2026-12-09T21:00"}]


def test_nfr_password_not_stored_in_plain_text(app, client):
    client.post("/api/auth/register", json={"email": "p@kpi.ua", "last_name": "П", "first_name": "П",
                                            "password": "plain-password"})
    conn = app.extensions["roombooking"]["conn"]
    stored = conn.execute("SELECT password_hash FROM users WHERE email='p@kpi.ua'").fetchone()[0]
    assert "plain-password" not in stored and stored.startswith(("scrypt:", "pbkdf2:"))


def test_nfr_response_time_under_200ms(client, admin_headers):
    """НФВ-1: 95% запитів на перегляд аудиторій виконуються швидше ніж за 200 мс."""
    for i in range(50):
        client.post("/api/rooms", headers=admin_headers,
                    json={"number": str(i), "building": "Корпус 5", "capacity": 20 + i})
    durations = []
    for _ in range(100):
        t0 = time.perf_counter()
        assert client.get("/api/rooms").status_code == 200
        durations.append(time.perf_counter() - t0)
    p95 = sorted(durations)[94]
    assert p95 < 0.2, f"p95 = {p95 * 1000:.1f} мс"


def test_nfr_errors_are_json_with_message(client):
    resp = client.post("/api/auth/login", json={"email": "x@kpi.ua", "password": "y"})
    assert resp.is_json and resp.get_json()["error"]


def test_admin_scenario(client, admin_headers):
    """Адміністратор додає й редагує аудиторію, закриває її на ремонт, переглядає всі
    бронювання, блокує порушника та дивиться статистику завантаженості."""
    room = client.post("/api/rooms", headers=admin_headers,
                       json={"number": "301", "building": "Корпус 15", "capacity": 40}).get_json()
    client.patch(f"/api/rooms/{room['id']}", headers=admin_headers, json={"has_projector": True})

    client.post("/api/auth/register", json={"email": "taras@kpi.ua", "last_name": "Мельник", "first_name": "Тарас",
                                            "password": "password1"})
    user = login(client, "taras@kpi.ua", "password1")
    booking = client.post("/api/bookings", headers=user,
                          json={"room_id": room["id"], "start": "2026-12-10T10:00",
                                "end": "2026-12-10T12:00", "purpose": "Репетиція"}).get_json()

    all_items = client.get("/api/admin/bookings?date=2026-12-10", headers=admin_headers).get_json()
    assert [b["user"]["email"] for b in all_items] == ["taras@kpi.ua"]
    stats = client.get("/api/admin/stats?from=2026-12-10&to=2026-12-10",
                       headers=admin_headers).get_json()["rooms"]
    assert stats[0]["hours"] == 2.0

    client.patch(f"/api/rooms/{room['id']}", headers=admin_headers, json={"is_available": False})
    assert client.delete(f"/api/bookings/{booking['id']}", headers=admin_headers).status_code == 200
    assert client.get(f"/api/rooms/{room['id']}/availability?date=2026-12-11").get_json() == []

    users = client.get("/api/admin/users", headers=admin_headers).get_json()
    taras = next(u for u in users if u["email"] == "taras@kpi.ua")
    client.patch(f"/api/admin/users/{taras['id']}", headers=admin_headers, json={"is_active": False})
    assert client.get("/api/bookings", headers=user).status_code == 401
