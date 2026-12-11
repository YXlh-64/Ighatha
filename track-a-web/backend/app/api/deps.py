"""Request dependencies: DB session, principal from the session cookie, CSRF, client identity."""
from __future__ import annotations

import hmac
from contextlib import contextmanager
from typing import Iterator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import AppError
from ..services.auth import Principal, load_principal, session_user

COOKIE = "cr_session"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@contextmanager
def tx(db: Session) -> Iterator[Session]:
    """One transaction per mutation (ends any read transaction the request opened first)."""
    if db.in_transaction():
        db.rollback()
    with db.begin():
        yield db


def client_id(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def optional_principal(request: Request, db: Session = Depends(get_db)) -> Principal | None:
    found = session_user(db, request.cookies.get(COOKIE))
    if found is None:
        return None
    row, user = found
    if request.method not in SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER, "")
        if not sent or not hmac.compare_digest(sent, row.csrf_token):
            raise AppError(403, "csrf_failed", "Missing or invalid CSRF token. Reload the page.")
    return load_principal(db, user, row.csrf_token)


def principal(p: Principal | None = Depends(optional_principal)) -> Principal:
    if p is None:
        raise AppError(401, "unauthenticated", "Sign in to continue.")
    return p
