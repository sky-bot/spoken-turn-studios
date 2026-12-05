from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy.engine import URL

from database import Account, configured_sessions
from main import app

SIGNUP = {
    "username": " Akash ",
    "email": "Guest@Example.com",
    "password": "a unique test passphrase",
}


@pytest.fixture
def account_database(tmp_path, monkeypatch):
    config = Path(__file__).resolve().parents[1] / "alembic.ini"
    url = URL.create("sqlite", database=(tmp_path / "accounts.sqlite3").as_posix())
    monkeypatch.setenv("DATABASE_URL", str(url))
    monkeypatch.setenv("DEEPGRAM_API_KEY", "")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    command.upgrade(Config(str(config)), "head")


def test_signup_persists_account_and_only_returns_public_fields(account_database):
    with TestClient(app) as client:
        response = client.post("/auth/signup", json=SIGNUP)

    assert response.status_code == 201
    account_id = UUID(response.json()["id"])
    assert response.json() == {
        "id": str(account_id),
        "username": "Akash",
        "email": "guest@example.com",
        "email_verified": False,
    }

    with configured_sessions() as sessions, sessions() as session:
        account = session.get(Account, account_id)
        assert account is not None
        assert account.email_verified_at is None
        assert account.password_hash.startswith("$argon2id$")
        assert PasswordHasher().verify(account.password_hash, SIGNUP["password"])


def test_simultaneous_signups_cannot_register_the_same_email(account_database):
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.post, "/auth/signup", json=SIGNUP)
        second = pool.submit(client.post, "/auth/signup", json={**SIGNUP, "email": "guest@example.COM"})
        assert sorted([first.result().status_code, second.result().status_code]) == [201, 409]
        different_email = client.post("/auth/signup", json={**SIGNUP, "email": "another@example.com"})
        assert different_email.status_code == 201


def test_invalid_signup_does_not_echo_password(account_database):
    with TestClient(app) as client:
        invalid = client.post("/auth/signup", json={**SIGNUP, "password": "private123"})
        malformed = client.post("/auth/signup", json=[SIGNUP])

    assert invalid.status_code == malformed.status_code == 422
    assert "private123" not in invalid.text
    assert SIGNUP["password"] not in malformed.text
    assert invalid.json()["detail"][0]["loc"] == ["body", "password"]
