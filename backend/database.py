import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from uuid import UUID

from dotenv import dotenv_values
from sqlalchemy import DateTime, String, Text, UniqueConstraint, Uuid, create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (UniqueConstraint("email", name="uq_accounts_email"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    username: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(320))
    password_hash: Mapped[str] = mapped_column(Text)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def database_url() -> URL:
    config = dotenv_values(BACKEND_DIR / ".env", interpolate=False)
    configured = (os.environ.get("DATABASE_URL", config.get("DATABASE_URL")) or "").strip()
    if configured:
        return make_url(configured)
    return URL.create("sqlite", database=(BACKEND_DIR / "accounts.sqlite3").as_posix())


@contextmanager
def configured_sessions():
    engine = create_engine(database_url(), hide_parameters=True)
    try:
        yield sessionmaker(engine, expire_on_commit=False)
    finally:
        engine.dispose()
