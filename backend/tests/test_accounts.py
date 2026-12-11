from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from database import Account, configured_engine, configured_sessions
from main import app

SIGNUP = {
    "username": " Akash ",
    "email": "Guest@Example.com",
    "password": "a unique test passphrase",
}
LOGIN = {"username": " AKASH ", "password": SIGNUP["password"]}


def test_signup_persists_account_and_only_returns_public_fields(account_database):
    with TestClient(app) as client:
        response = client.post("/auth/signup", json=SIGNUP)

    assert response.status_code == 201
    account_id = UUID(response.json()["id"])
    assert response.json() == {
        "id": str(account_id),
        "username": "Akash",
        "email": "guest@example.com",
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
        second = pool.submit(client.post, "/auth/signup", json={**SIGNUP, "username": "Another", "email": "guest@example.COM"})
        assert sorted([first.result().status_code, second.result().status_code]) == [201, 409]


def test_username_is_unique_regardless_of_case(account_database):
    with TestClient(app) as client:
        assert client.post("/auth/signup", json=SIGNUP).status_code == 201
        duplicate = client.post("/auth/signup", json={**SIGNUP, "username": " AKASH ", "email": "another@example.com"})
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"] == "That username is already taken."


def test_invalid_signup_does_not_echo_password(account_database):
    with TestClient(app) as client:
        invalid = client.post("/auth/signup", json={**SIGNUP, "password": "secret7"})
        malformed = client.post("/auth/signup", json=[SIGNUP])

    assert invalid.status_code == malformed.status_code == 422
    assert "secret7" not in invalid.text
    assert SIGNUP["password"] not in malformed.text
    assert invalid.json()["detail"][0]["loc"] == ["body", "password"]


def test_signup_accepts_eight_character_password(account_database):
    with TestClient(app) as client:
        response = client.post("/auth/signup", json={**SIGNUP, "password": "example8"})
        assert response.status_code == 201
        assert client.post("/auth/logout").status_code == 204
        assert client.post("/auth/login", json={**LOGIN, "password": "example8"}).status_code == 200


def test_username_login_gates_websocket_and_logout_revokes_it(account_database):
    with TestClient(app) as client:
        assert client.get("/auth/me").status_code == 401
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws"):
                pass
        signup = client.post("/auth/signup", json=SIGNUP)
        assert "HttpOnly" in signup.headers["set-cookie"]
        assert client.get("/auth/me").json() == signup.json()
        with client.websocket_connect("/ws"):
            pass
        assert client.post("/auth/logout").status_code == 204
        assert client.post("/auth/login", json={**LOGIN, "password": "wrong"}).status_code == 401
        assert client.post("/auth/login", json={"email": SIGNUP["email"], "password": SIGNUP["password"]}).status_code == 422
        assert client.post("/auth/login", json=LOGIN).json() == signup.json()
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws", headers={"Origin": "https://unrelated.example"}):
                pass
        with client.websocket_connect("/ws") as socket:
            assert client.post("/auth/logout").status_code == 204
            socket.send_json({"type": "turn_start"})
            with pytest.raises(WebSocketDisconnect):
                socket.receive_json()
        assert client.get("/auth/me").status_code == 401


def test_untrusted_origin_cannot_submit_signin(account_database):
    with TestClient(app) as client:
        response = client.post("/auth/signup", json=SIGNUP, headers={"Origin": "https://unrelated.example"})
        assert response.status_code == 403
        assert client.get("/auth/me").status_code == 401


def test_username_migration_preserves_accounts_with_legacy_duplicate_names(tmp_path, monkeypatch):
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    url = sa.URL.create("sqlite", database=(tmp_path / "legacy.sqlite3").as_posix())
    monkeypatch.setenv("DATABASE_URL", str(url))
    monkeypatch.setenv("DEEPGRAM_API_KEY", "")
    command.upgrade(config, "0002_add_account_access")
    ids = sorted((uuid4(), uuid4()))
    digest = PasswordHasher().hash(SIGNUP["password"])
    engine = configured_engine()
    try:
        with engine.begin() as connection:
            connection.execute(
                sa.text("INSERT INTO accounts (id, username, email, password_hash) VALUES (:id, :name, :email, :digest)"),
                [
                    {"id": ids[0].hex, "name": "Akash", "email": "first@example.com", "digest": digest},
                    {"id": ids[1].hex, "name": "AKASH", "email": "second@example.com", "digest": digest},
                ],
            )
    finally:
        engine.dispose()
    command.upgrade(config, "head")

    with TestClient(app) as client:
        first = client.post("/auth/login", json=LOGIN)
        second = client.post("/auth/login", json={**LOGIN, "username": f"AKASH-{ids[1].hex}"})
        assert first.json()["id"] == str(ids[0])
        assert second.json()["id"] == str(ids[1])
