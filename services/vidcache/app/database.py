from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

_engine = None
_SessionLocal = None


class Base(DeclarativeBase):
    """The models' base. The tables themselves are defined by the migrations in migrations/."""


def get_engine(database_url: str):
    global _engine, _SessionLocal
    if _engine is None:
        is_sqlite = database_url.startswith("sqlite")

        if is_sqlite:
            db_path = database_url.split("sqlite:///", 1)[-1]
            if db_path and db_path != ":memory:":
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)
            connect_args = {"check_same_thread": False}
        else:
            connect_args = {}

        _engine = create_engine(database_url, connect_args=connect_args)

        if is_sqlite:
            @event.listens_for(_engine, "connect")
            def _set_pragma(dbapi_conn, _):
                # The raw sqlite3 connection, which takes a plain SQL string.
                dbapi_conn.execute("PRAGMA foreign_keys = ON")

        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_engine)
    return _engine


def get_db():
    db = _SessionLocal()
    try:
        yield db
    finally:
        db.close()
