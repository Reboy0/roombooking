"""Запуск сервера розробки: python run.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from roombooking import create_app  # noqa: E402

app = create_app()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5000)))
