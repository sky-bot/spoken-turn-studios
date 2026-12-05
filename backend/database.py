import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from uuid import UUID

from dotenv import dotenv_values
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid, create_engine, event
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("email", name="uq_accounts_email"),
        Index("uq_accounts_username_key", "username_key", unique=True),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    username: Mapped[str] = mapped_column(String(80))
    username_key: Mapped[str] = mapped_column(String(240), server_default="")
    email: Mapped[str] = mapped_column(String(320))
    password_hash: Mapped[str] = mapped_column(Text)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmailVerification(Base):
    # Older databases keep their verification records, but the account flow no longer uses them.
    __tablename__ = "email_verifications"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_email_verifications_token_hash"),)

    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[int] = mapped_column(Integer)


class AccountSession(Base):
    __tablename__ = "account_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[int] = mapped_column(Integer)


def database_url() -> URL:
    config = dotenv_values(BACKEND_DIR / ".env", interpolate=False)
    configured = (os.environ.get("DATABASE_URL", config.get("DATABASE_URL")) or "").strip()
    if configured:
        return make_url(configured)
    return URL.create("sqlite", database=(BACKEND_DIR / "accounts.sqlite3").as_posix())


def configured_engine():
    engine = create_engine(database_url(), hide_parameters=True)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _record):
            with connection:
                connection.execute("PRAGMA foreign_keys = ON").close()
    return engine


@contextmanager
def configured_sessions():
    engine = configured_engine()
    try:
        yield sessionmaker(engine, expire_on_commit=False)
    finally:
        engine.dispose()
