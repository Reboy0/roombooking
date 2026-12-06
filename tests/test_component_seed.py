"""Компонентний тест скрипта наповнення бази демо-даними."""
from roombooking import db, seed
from roombooking.repositories import SqliteRoomRepository, SqliteUserRepository


def test_seed_is_idempotent(tmp_path, monkeypatch):
    path = str(tmp_path / "seed.db")
    monkeypatch.setenv("ROOMBOOKING_DB", path)
    seed.main()
    seed.main()  # повторний запуск не має створювати дублікатів
    conn = db.connect(path)
    try:
        assert len(SqliteRoomRepository(conn).list()) == len(seed.ROOMS)
        assert SqliteUserRepository(conn).get_by_email("admin@example.com").role.value == "admin"
    finally:
        conn.close()
