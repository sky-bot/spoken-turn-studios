from typing import Annotated
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from fastapi import APIRouter, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, EmailStr, Field, SecretStr, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database import Account


class AccountSignupRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request):
            try:
                return await handler(request)
            except RequestValidationError as exc:
                errors = [
                    {"loc": error["loc"], "msg": "Invalid value.", "type": error["type"]}
                    for error in exc.errors()
                ]
                return JSONResponse(status_code=422, content={"detail": errors})

        return handle


router = APIRouter(prefix="/auth", tags=["accounts"], route_class=AccountSignupRoute)
password_hasher = PasswordHasher()


class SignupRequest(BaseModel):
    username: Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$",
    )]
    email: EmailStr
    password: SecretStr = Field(min_length=15, max_length=128)


class CreatedAccount(BaseModel):
    id: UUID
    username: str
    email: EmailStr
    email_verified: bool


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, request: Request) -> CreatedAccount:
    email = payload.email.casefold()
    if len(email) > 320:
        raise HTTPException(status_code=422, detail="Email address is too long.")
    account = Account(
        id=uuid4(),
        username=payload.username,
        email=email,
        password_hash=password_hasher.hash(payload.password.get_secret_value()),
    )
    with request.app.state.account_sessions() as session:
        session.add(account)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            if session.scalar(select(Account.id).where(Account.email == email)) is not None:
                raise HTTPException(status_code=409, detail="An account already exists for this email.") from None
            raise

        return CreatedAccount(id=account.id, username=account.username, email=account.email, email_verified=False)
