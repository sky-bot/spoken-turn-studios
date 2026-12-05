from concurrent.futures import ThreadPoolExecutor
import re
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

import accounts
from database import Account, configured_sessions
from main import app

SIGNUP = {
    "username": " Akash ",
    "email": "Guest@Example.com",
    "password": "a unique test passphrase",
}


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
        "verification_email_sent": True,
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


def read_verification_tokens(inbox):
    return {
        re.search(r"#verify-email=([A-Za-z0-9_-]+)", email.read_text()).group(1)
        for email in inbox.glob("*.eml")
    }


def test_verification_and_login_gate_websocket_and_logout_revokes_it(account_database):
    with TestClient(app) as client:
        assert client.get("/auth/me").status_code == 401
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws"):
                pass
        signup = client.post("/auth/signup", json=SIGNUP)
        assert "HttpOnly" in signup.headers["set-cookie"]
        assert client.get("/auth/me").json()["email_verified"] is False
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws"):
                pass
        token, = read_verification_tokens(account_database)
        assert client.post("/auth/verify-email", json={"token": token}).status_code == 204
        assert client.post("/auth/verify-email", json={"token": token}).status_code == 400
        assert client.post("/auth/logout").status_code == 204
        assert client.post("/auth/login", json={**SIGNUP, "password": "wrong"}).status_code == 401
        assert client.post("/auth/login", json=SIGNUP).json()["email_verified"] is True
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws", headers={"Origin": "https://unrelated.example"}):
                pass
        with client.websocket_connect("/ws") as socket:
            assert client.post("/auth/logout").status_code == 204
            socket.send_json({"type": "turn_start"})
            with pytest.raises(WebSocketDisconnect):
                socket.receive_json()
        assert client.get("/auth/me").status_code == 401


def test_resend_replaces_old_link_and_links_expire(account_database, monkeypatch):
    with TestClient(app) as client:
        assert client.post("/auth/signup", json=SIGNUP).status_code == 201
        old_token, = read_verification_tokens(account_database)
        assert client.post("/auth/resend-verification").status_code == 429
        now = int(accounts.time())
        monkeypatch.setattr(accounts, "time", lambda: now + 61)
        assert client.post("/auth/resend-verification").status_code == 204
        new_token, = read_verification_tokens(account_database) - {old_token}
        assert client.post("/auth/verify-email", json={"token": old_token}).status_code == 400
        monkeypatch.setattr(accounts, "time", lambda: now + 3601 + 61)
        assert client.post("/auth/verify-email", json={"token": new_token}).status_code == 400


def test_untrusted_origin_cannot_submit_signin(account_database):
    with TestClient(app) as client:
        response = client.post("/auth/signup", json=SIGNUP, headers={"Origin": "https://unrelated.example"})
        assert response.status_code == 403
        assert not list(account_database.glob("*.eml"))


def test_account_created_before_verification_can_request_its_first_link(account_database):
    with configured_sessions() as sessions, sessions() as session:
        session.add(Account(
            id=uuid4(), username="Akash", email=SIGNUP["email"].casefold(),
            password_hash=PasswordHasher().hash(SIGNUP["password"]),
        ))
        session.commit()
    with TestClient(app) as client:
        assert client.post("/auth/login", json=SIGNUP).status_code == 200
        assert client.post("/auth/resend-verification").status_code == 204
        token, = read_verification_tokens(account_database)
        assert client.post("/auth/verify-email", json={"token": token}).status_code == 204
        assert client.get("/auth/me").json()["email_verified"] is True
