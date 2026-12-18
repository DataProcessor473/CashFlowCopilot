"""SQLAlchemy database engine, session factory, and declarative base."""
from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    """Base class for all ORM models."""


def _engine_args() -> dict:
    if settings.database_url.startswith("sqlite"):
        return {
            "connect_args": {
                "check_same_thread": False,
                "timeout": 5.0,
            }
        }
    return {}


engine = create_engine(settings.database_url, echo=False, future=True, **_engine_args())


# Documented SQLAlchemy pattern for explicit SQLite transaction control:
# disable pysqlite's implicit BEGIN, then emit BEGIN IMMEDIATE ourselves.
if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _disable_sqlite_implicit_transactions(dbapi_connection, _connection_record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _begin_sqlite_immediate(conn):
        conn.exec_driver_sql("BEGIN IMMEDIATE")


SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, class_=Session)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
