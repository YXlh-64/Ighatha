"""Engine, session factory and transaction helpers."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings

_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine, _factory
    if _engine is None:
        _engine = create_engine(get_settings().database_url, hide_parameters=True, pool_pre_ping=True, future=True)
        _factory = sessionmaker(bind=_engine, expire_on_commit=False, autoflush=False)
    return _engine


def reset_engine() -> None:
    global _engine, _factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _factory = None


def new_session() -> Session:
    get_engine()
    assert _factory is not None
    return _factory()


@contextmanager
def transaction() -> Iterator[Session]:
    """One PostgreSQL transaction per mutation: commit on success, roll back on error."""
    session = new_session()
    try:
        with session.begin():
            yield session
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency for read paths; mutations open their own transaction()."""
    session = new_session()
    try:
        yield session
    finally:
        session.close()
