"""Database engine and session management for SQLAlchemy 2.0."""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


settings = get_settings()


def _is_postgres_url(database_url: str) -> bool:
    scheme = database_url.split(":", maxsplit=1)[0].lower()
    return scheme.startswith("postgres")


def _build_connect_args(database_url: str) -> dict[str, Any]:
    if not _is_postgres_url(database_url):
        return {}

    parsed_url: URL = make_url(database_url)
    sslmode = parsed_url.query.get("sslmode")
    if sslmode:
        return {}

    return {"sslmode": "require"}

engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_timeout=settings.DB_POOL_TIMEOUT,
    pool_recycle=settings.DB_POOL_RECYCLE,
    echo=settings.DEBUG,
    connect_args=_build_connect_args(settings.DATABASE_URL),
)

SessionLocal = sessionmaker(
    bind=engine,
    class_=Session,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def get_db() -> Generator[Session, None, None]:
    """Provide a transactional database session for dependency injection."""
    db_session = SessionLocal()
    try:
        yield db_session
    finally:
        db_session.close()


def verify_database_connectivity() -> dict[str, str]:
    """Verify database connectivity without exposing credentials."""
    timestamp = datetime.now(tz=timezone.utc).isoformat()
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {
            "database_status": "available",
            "connection_status": "connected",
            "timestamp": timestamp,
        }
    except SQLAlchemyError:
        return {
            "database_status": "unavailable",
            "connection_status": "disconnected",
            "timestamp": timestamp,
        }
