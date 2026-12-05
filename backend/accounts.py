import hashlib
import secrets
from datetime import UTC, datetime
from time import time
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, EmailStr, Field, SecretStr, StringConstraints
from sqlalchemy import delete, insert, literal, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.requests import HTTPConnection

from database import Account, AccountSession, EmailVerification

SESSION_COOKIE = "spoken_turn_session"
SESSION_SECONDS = 8 * 60 * 60
VERIFICATION_SECONDS = 60 * 60
RESEND_SECONDS = 60
RESEND_WAIT_MESSAGE = "Wait a minute before requesting another verification email."


def origin_allowed(connection: HTTPConnection) -> bool:
    origin = connection.headers.get("origin")
    current = urlsplit(str(connection.url))
    scheme = {"ws": "http", "wss": "https"}.get(current.scheme, current.scheme)
    return origin is None or origin in {
        connection.app.state.account_mail.frontend_origin,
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
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)


class SignupRequest(LoginRequest):
    username: Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$",
    )]
    password: SecretStr = Field(min_length=15, max_length=128)


class AccountView(BaseModel):
    id: UUID
    username: str
    email: EmailStr
    email_verified: bool


class SignupResult(AccountView):
    verification_email_sent: bool


class VerificationRequest(BaseModel):
    token: Annotated[str, StringConstraints(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]+$")]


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
    return AccountView(
        id=account.id, username=account.username, email=account.email,
        email_verified=account.email_verified_at is not None,
    )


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
        secure=request.app.state.account_mail.secure_cookies, samesite="lax",
    )


def deliver_verification(request: Request, account: Account, token: str) -> bool:
    try:
        request.app.state.account_mail.send_verification(account.email, token)
        return True
    except OSError:
        with request.app.state.account_sessions() as session:
            session.execute(
                update(EmailVerification).where(
                    EmailVerification.account_id == account.id, EmailVerification.token_hash == token_hash(token),
                ).values(expires_at=0)
            )
            session.commit()
        return False


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, request: Request, response: Response) -> SignupResult:
    email = payload.email.casefold()
    if len(email) > 320:
        raise HTTPException(status_code=422, detail="Email address is too long.")
    account = Account(
        id=uuid4(),
        username=payload.username,
        email=email,
        password_hash=password_hasher.hash(payload.password.get_secret_value()),
    )
    token = secrets.token_urlsafe(32)
    with request.app.state.account_sessions() as session:
        session.add(account)
        try:
            session.flush()
            session.add(EmailVerification(
                account_id=account.id, token_hash=token_hash(token), expires_at=int(time()) + VERIFICATION_SECONDS,
            ))
            set_session(session, account, request, response)
            session.commit()
        except IntegrityError:
            session.rollback()
            if session.scalar(select(Account.id).where(Account.email == email)) is not None:
                raise HTTPException(status_code=409, detail="An account already exists for this email.") from None
            raise

    sent = deliver_verification(request, account, token)
    return SignupResult(**account_view(account).model_dump(), verification_email_sent=sent)


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response) -> AccountView:
    with request.app.state.account_sessions() as session:
        account = session.scalar(select(Account).where(Account.email == payload.email.casefold()))
        try:
            password_hasher.verify(account.password_hash if account else DUMMY_PASSWORD_HASH, payload.password.get_secret_value())
        except VerifyMismatchError:
            raise HTTPException(status_code=401, detail="Invalid email or password.") from None
        if account is None:
            raise HTTPException(status_code=401, detail="Invalid email or password.")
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
    response.delete_cookie(SESSION_COOKIE, httponly=True, secure=request.app.state.account_mail.secure_cookies)


@router.post("/verify-email", status_code=204)
def verify_email(payload: VerificationRequest, request: Request) -> None:
    with request.app.state.account_sessions() as session:
        account_id = session.scalar(
            delete(EmailVerification).where(
                EmailVerification.token_hash == token_hash(payload.token), EmailVerification.expires_at > int(time()),
            ).returning(EmailVerification.account_id)
        )
        if account_id is None:
            raise HTTPException(status_code=400, detail="This verification link is invalid or expired.")
        account = session.get(Account, account_id)
        account.email_verified_at = datetime.now(UTC)
        session.commit()


@router.post("/resend-verification", status_code=204)
def resend_verification(request: Request) -> None:
    account = current_account(request)
    if account is None:
        raise HTTPException(status_code=401, detail="Sign in to resend the verification email.")
    if account.email_verified_at is not None:
        return
    token = secrets.token_urlsafe(32)
    now = int(time())
    with request.app.state.account_sessions() as session:
        digest = token_hash(token)
        expires_at = now + VERIFICATION_SECONDS
        result = session.execute(
            update(EmailVerification).where(
                EmailVerification.account_id == account.id,
                EmailVerification.expires_at <= now + VERIFICATION_SECONDS - RESEND_SECONDS,
            ).values(token_hash=digest, expires_at=expires_at)
        )
        if not result.rowcount:
            if session.get(EmailVerification, account.id) is not None:
                raise HTTPException(status_code=429, detail=RESEND_WAIT_MESSAGE)
            # Accounts created before email verification have no token row yet.
            try:
                account_id = session.scalar(
                    insert(EmailVerification).from_select(
                        ["account_id", "token_hash", "expires_at"],
                        select(Account.id, literal(digest), literal(expires_at)).where(
                            Account.id == account.id, Account.email_verified_at.is_(None),
                        ),
                    ).returning(EmailVerification.account_id)
                )
            except IntegrityError:
                session.rollback()
                if session.get(EmailVerification, account.id) is not None:
                    raise HTTPException(status_code=429, detail=RESEND_WAIT_MESSAGE) from None
                raise
            if account_id is None:
                return
        session.commit()
    if not deliver_verification(request, account, token):
        raise HTTPException(status_code=503, detail="Verification email is temporarily unavailable. Try again.")
