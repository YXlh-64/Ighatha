"""Shared building blocks for application services: audit, idempotency, versions, locks."""
from __future__ import annotations

import json
import secrets
import uuid
from typing import Any, Callable, TypeVar

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..errors import AppError, conflict, version_conflict
from ..models import AuditEvent, IdempotencyKey, utcnow
from ..security import digest

T = TypeVar("T")

# Keys that must never land in audit details (raw messages, tokens, secrets).
_FORBIDDEN_AUDIT_KEYS = {"text", "original_text", "password", "token", "key", "authorization"}


def audit(
    db: Session,
    actor_id: uuid.UUID | None,
    action: str,
    object_type: str,
    object_id: uuid.UUID | None,
    *,
    version: int | None = None,
    incident_id: uuid.UUID | None = None,
    reason: str | None = None,
    **details: Any,
) -> None:
    safe = {k: v for k, v in details.items() if k not in _FORBIDDEN_AUDIT_KEYS}
    db.add(
        AuditEvent(
            actor_id=actor_id,
            action=action,
            object_type=object_type,
            object_id=object_id,
            object_version=version,
            incident_id=incident_id,
            reason=reason,
            details=json.loads(json.dumps(safe, default=str)),
            created_at=utcnow(),
        )
    )


def audit_sensitive_read(db: Session, actor_id: uuid.UUID, resource: str, object_id: uuid.UUID) -> None:
    """Keep one attributable read per person, record and 15-minute UTC interval, including concurrent polls."""
    now = utcnow()
    interval = int(now.timestamp()) // 900
    event_id = uuid.uuid5(uuid.NAMESPACE_URL, f"ighatha/access/{resource}/{object_id}/{actor_id}/{interval}")
    db.execute(insert(AuditEvent).values(id=event_id, actor_id=actor_id, action="access.sensitive",
               object_type=resource, object_id=object_id, details={}, created_at=now).on_conflict_do_nothing(
                   index_elements=[AuditEvent.id]))


def check_version(obj: Any, expected: int | None) -> None:
    if expected is not None and obj.version != expected:
        raise version_conflict(obj.version)


def bump(obj: Any) -> None:
    obj.version = (obj.version or 0) + 1


def payload_digest(payload: Any) -> str:
    return digest(json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False))


def idempotent(
    db: Session,
    *,
    scope: str,
    operation: str,
    key: str | None,
    payload: Any,
    run: Callable[[], dict[str, Any]],
) -> tuple[dict[str, Any], bool]:
    """Run `run()` at most once per (scope, operation, key) inside the caller's transaction.

    Returns (result_ref, replayed). The unique constraint makes concurrent duplicates wait on
    the first transaction; a changed payload under the same key is a 409.
    """
    if not key:
        return run(), False
    if len(key) > 128:
        raise AppError(422, "invalid", "Idempotency-Key too long")
    req_digest = payload_digest(payload)
    inserted = db.execute(
        insert(IdempotencyKey)
        .values(
            id=uuid.uuid4(),
            scope=scope,
            operation=operation,
            key=key,
            request_digest=req_digest,
            created_at=utcnow(),
        )
        .on_conflict_do_nothing(constraint="uq_idempotency")
        .returning(IdempotencyKey.id)
    ).scalar_one_or_none()
    if inserted is None:
        row = db.execute(
            select(IdempotencyKey).where(
                IdempotencyKey.scope == scope,
                IdempotencyKey.operation == operation,
                IdempotencyKey.key == key,
            )
        ).scalar_one()
        if row.request_digest != req_digest:
            raise conflict(
                "idempotency_mismatch", "This Idempotency-Key was already used with another payload."
            )
        if row.result_ref is None:
            raise conflict("idempotency_in_progress", "The original request is still processing.")
        return row.result_ref, True
    result = run()
    row = db.get(IdempotencyKey, inserted)
    assert row is not None
    row.result_ref = json.loads(json.dumps(result, default=str))
    return result, False


def public_ref() -> str:
    """Opaque receipt reference with no embedded meaning (no IDs, dates or areas)."""
    alphabet = "ABCDEFGHJKMNPQRSTVWXYZ23456789"
    body = "".join(secrets.choice(alphabet) for _ in range(10))
    return f"CR-{body[:5]}-{body[5:]}"


def page_bounds(limit: int | None, offset: int | None, default: int, maximum: int) -> tuple[int, int]:
    lim = default if limit is None else limit
    if lim < 1 or lim > maximum:
        raise AppError(422, "invalid", f"limit must be between 1 and {maximum}",
                       field_errors={"limit": f"1..{maximum}"})
    off = offset or 0
    if off < 0:
        raise AppError(422, "invalid", "offset must be >= 0", field_errors={"offset": ">= 0"})
    return lim, off
