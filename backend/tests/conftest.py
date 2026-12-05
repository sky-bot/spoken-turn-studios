from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL


@pytest.fixture
def account_database(tmp_path, monkeypatch):
    config = Path(__file__).resolve().parents[1] / "alembic.ini"
    url = URL.create("sqlite", database=(tmp_path / "accounts.sqlite3").as_posix())
    inbox = tmp_path / "email"
    monkeypatch.setenv("DATABASE_URL", str(url))
    monkeypatch.setenv("DEV_MAIL_DIR", str(inbox))
    monkeypatch.setenv("FRONTEND_ORIGIN", "http://127.0.0.1:5173")
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("DEEPGRAM_API_KEY", "")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    command.upgrade(Config(str(config)), "head")
    return inbox
