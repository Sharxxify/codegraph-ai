"""Database engine and session management."""
from __future__ import annotations

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""
    pass


def _set_sqlite_pragma(dbapi_conn, _connection_record):
    """Enable WAL mode and foreign-key enforcement for SQLite."""
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_db_engine():
    """Create the SQLAlchemy engine, configured for the current backend."""
    connect_args = {}
    if settings.database_url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}

    engine = create_engine(
        settings.database_url,
        connect_args=connect_args,
        echo=False,
    )

    if settings.database_url.startswith("sqlite"):
        event.listen(engine, "connect", _set_sqlite_pragma)

    return engine


engine = create_db_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    """FastAPI dependency that yields a database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Create all tables (idempotent for SQLite; migrations handle Postgres)."""
    import app.models  # noqa: F401 – ensure models are registered
    Base.metadata.create_all(bind=engine)
