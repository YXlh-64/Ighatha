"""Engine, session factory and transaction helpers."""
from __future__ import annotations

from contextlib import contextmanager
import os
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings

_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def database_error_reason(error: BaseException) -> str:
    """Return a log-safe category. Driver messages can contain connection details."""
    if get_settings().app_mode in {"staging", "production"} and not os.getenv("DATABASE_URL"):
        return "database_url_missing"
    message = str(error).casefold()
    if "root certificate file" in message:
        if "does not exist" in message or "no such file" in message:
            return "ca_file_missing"
        return "ca_file_unreadable_or_invalid"
    categories = (
        ("tls_verification_failed", ("certificate verify failed", "does not match host name")),
        ("password_missing", ("no password supplied",)),
        ("pooler_user_or_project_unknown", ("tenant or user not found",)),
        ("authentication_failed", ("authentication failed", "invalid password", "password authentication")),
        ("network_access_denied", ("no pg_hba.conf entry", "pg_hba.conf rejects", "address is not allowed")),
        ("connection_limit", ("too many clients", "remaining connection slots", "max client connections")),
        ("dns_lookup_failed", ("could not translate host name", "name or service not known", "temporary failure in name resolution")),
        ("connection_timeout", ("timeout expired", "timed out", "connection timeout")),
        ("connection_refused", ("connection refused",)),
        ("network_unreachable", ("network is unreachable", "no route to host")),
        ("connection_closed", ("server closed the connection", "connection reset by peer", "ssl connection has been closed")),
    )
    for reason, markers in categories:
        if any(marker in message for marker in markers):
            return reason
    return "unclassified"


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
