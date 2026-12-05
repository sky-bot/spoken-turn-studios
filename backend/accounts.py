import hashlib
import os
import secrets
from time import time
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from dotenv import dotenv_values
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, EmailStr, Field, SecretStr, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.requests import HTTPConnection

from database import BACKEND_DIR, Account, AccountSession

SESSION_COOKIE = "spoken_turn_session"
SESSION_SECONDS = 8 * 60 * 60


def configured_frontend_origin() -> str:
    config = dotenv_values(BACKEND_DIR / ".env", interpolate=False)
    origin = os.environ.get("FRONTEND_ORIGIN", config.get("FRONTEND_ORIGIN") or "http://127.0.0.1:5173").rstrip("/")
    parsed = urlsplit(origin)
    if (
        parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.path
        or parsed.query or parsed.fragment or parsed.username is not None
    ):
        raise ValueError("FRONTEND_ORIGIN must be an HTTP or HTTPS origin without a path.")
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("A hosted frontend requires HTTPS.")
    return origin


def origin_allowed(connection: HTTPConnection) -> bool:
    origin = connection.headers.get("origin")
    current = urlsplit(str(connection.url))
    scheme = {"ws": "http", "wss": "https"}.get(current.scheme, current.scheme)
    return origin is None or origin in {
        connection.app.state.frontend_origin,
        f"{scheme}://{current.netloc}",
    }


class AccountRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request):
            if request.method == "POST" and not origin_allowed(request):
                raise HTTPException(status_code=403, detail="This origin is not allowed.")
            try:
                response = await handler(request)
            except RequestValidationError as exc:
                errors = [
                    {"loc": error["loc"], "msg": "Invalid value.", "type": error["type"]}
                    for error in exc.errors()
                ]
                response = JSONResponse(status_code=422, content={"detail": errors})
            response.headers["Cache-Control"] = "no-store"
            return response

        return handle


router = APIRouter(prefix="/auth", tags=["accounts"], route_class=AccountRoute)
password_hasher = PasswordHasher()
DUMMY_PASSWORD_HASH = password_hasher.hash(secrets.token_urlsafe(32))


class LoginRequest(BaseModel):
    username: Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$",
    )]
    password: SecretStr = Field(min_length=1, max_length=128)


class SignupRequest(LoginRequest):
    email: EmailStr
    password: SecretStr = Field(min_length=15, max_length=128)


class AccountView(BaseModel):
    id: UUID
    username: str
    email: EmailStr


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_account(connection: HTTPConnection) -> Account | None:
    token = connection.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    with connection.app.state.account_sessions() as session:
        return session.scalar(
            select(Account).join(AccountSession, Account.id == AccountSession.account_id).where(
                AccountSession.token_hash == token_hash(token), AccountSession.expires_at > int(time()),
            )
        )


def account_view(account: Account) -> AccountView:
    return AccountView(id=account.id, username=account.username, email=account.email)


def set_session(session: Session, account: Account, request: Request, response: Response) -> None:
    now = int(time())
    previous = request.cookies.get(SESSION_COOKIE)
    if previous:
        session.execute(delete(AccountSession).where(AccountSession.token_hash == token_hash(previous)))
    session.execute(delete(AccountSession).where(AccountSession.account_id == account.id, AccountSession.expires_at <= now))
    token = secrets.token_urlsafe(32)
    session.add(AccountSession(token_hash=token_hash(token), account_id=account.id, expires_at=now + SESSION_SECONDS))
    response.set_cookie(
        SESSION_COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
        secure=request.app.state.frontend_origin.startswith("https://"), samesite="lax",
    )


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, request: Request, response: Response) -> AccountView:
    email = payload.email.casefold()
    if len(email) > 320:
        raise HTTPException(status_code=422, detail="Email address is too long.")
    account = Account(
        id=uuid4(),
        username=payload.username,
        username_key=payload.username.casefold(),
        email=email,
        password_hash=password_hasher.hash(payload.password.get_secret_value()),
    )
    with request.app.state.account_sessions() as session:
        session.add(account)
        try:
            session.flush()
            set_session(session, account, request, response)
            session.commit()
        except IntegrityError:
            session.rollback()
            if session.scalar(select(Account.id).where(Account.email == email)) is not None:
                raise HTTPException(status_code=409, detail="An account already exists for this email.") from None
            if session.scalar(select(Account.id).where(Account.username_key == account.username_key)) is not None:
                raise HTTPException(status_code=409, detail="That username is already taken.") from None
            raise

    return account_view(account)


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response) -> AccountView:
    with request.app.state.account_sessions() as session:
        account = session.scalar(select(Account).where(Account.username_key == payload.username.casefold()))
        try:
            password_hasher.verify(account.password_hash if account else DUMMY_PASSWORD_HASH, payload.password.get_secret_value())
        except VerifyMismatchError:
            raise HTTPException(status_code=401, detail="Invalid username or password.") from None
        if account is None:
            raise HTTPException(status_code=401, detail="Invalid username or password.")
        set_session(session, account, request, response)
        session.commit()
        return account_view(account)


@router.get("/me")
def me(request: Request) -> AccountView:
    account = current_account(request)
    if account is None:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    return account_view(account)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with request.app.state.account_sessions() as session:
            session.execute(delete(AccountSession).where(AccountSession.token_hash == token_hash(token)))
            session.commit()
    response.delete_cookie(
        SESSION_COOKIE, httponly=True, secure=request.app.state.frontend_origin.startswith("https://"),
    )
