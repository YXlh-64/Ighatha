"""Server side of the offline gateway contract, independent of the HTTP framework.

Identity of an incident is (owner_fingerprint, request_id). Events deduplicate by event ID and
signed digest; a changed digest under the same ID is a conflict. Full snapshots apply by source
revision; a cancellation marker is terminal and an old packet can never restore it.
"""
from __future__ import annotations

import base64
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..adapters.mesh_codec import MeshCodec, VerifiedMeshEvent
from ..config import get_settings
from ..errors import AppError, conflict
from ..models import (
    ACTIVE_TASK_STATES,
    Area,
    Delivery,
    Incident,
    MeshEvent,
    Need,
    Outbox,
    Reservation,
    Task,
    utcnow,
)
from .common import audit, bump, public_ref
from .incidents import default_intake_org, location_quality, queue_status

SEVERITIES = {"critical", "high", "normal"}


def _lock_key(db: Session, owner: str, request_id: str) -> None:
    db.execute(text("select pg_advisory_xact_lock(hashtextextended(:k, 7))"),
               {"k": f"{owner}/{request_id}"})


def _response(ev: MeshEvent, receipt: Outbox | None) -> dict[str, Any]:
    raw = ev.receipt_event_bytes or (receipt.signed_bytes if receipt else None)
    return {
        "result": ev.result,
        "event_id": ev.event_id,
        "event_digest": ev.event_digest,
        "receipt_event_bytes": base64.b64encode(raw).decode() if raw else None,
        "receipt_status": "signed" if raw else "pending",
        "incident_id": str(ev.incident_id) if ev.incident_id else None,
    }


def _receipt_row(db: Session, ev: MeshEvent) -> Outbox | None:
    if ev.incident_id is None:
        return None
    return db.execute(
        select(Outbox).where(
            Outbox.incident_id == ev.incident_id, Outbox.kind == "receipt", Outbox.event_ref == ev.event_id
        )
    ).scalar_one_or_none()


def _area_for_hint(db: Session, hint: str | None) -> Area | None:
    if not hint:
        return None
    return db.execute(
        select(Area).where((func.lower(Area.name) == hint.strip().lower()) | (Area.name_ar == hint.strip()))
    ).scalar_one_or_none()


def _has_active_work(db: Session, incident_id) -> bool:
    task = db.execute(
        select(Task.id).where(Task.incident_id == incident_id, Task.state.in_(ACTIVE_TASK_STATES))
    ).first()
    res = db.execute(
        select(Reservation.id)
        .join(Need, Need.id == Reservation.need_id)
        .where(Need.incident_id == incident_id,
               Reservation.allocated > Reservation.consumed + Reservation.released)
    ).first()
    return bool(task or res)


def _apply_snapshot(db: Session, inc: Incident, ev: VerifiedMeshEvent, creating: bool) -> list[str]:
    snap = ev.snapshot
    notes: list[str] = []
    if snap is None:
        raise AppError(422, "invalid_event", "snapshot event without snapshot")
    area = _area_for_hint(db, snap.area_hint)
    inc.original_text = snap.text[: get_settings().max_text_chars]
    inc.landmark = snap.landmark or snap.area_hint
    if area is not None:
        inc.area_id = area.id
    inc.lat, inc.lon, inc.accuracy_m = snap.lat, snap.lon, snap.accuracy_m
    inc.location_quality = location_quality(snap.lat, snap.accuracy_m, inc.area_id, inc.landmark)
    inc.fix_at = ev.fix_at
    inc.reported_severity = snap.severity if snap.severity in SEVERITIES else None
    inc.households = snap.households
    inc.people = snap.people
    inc.source_revision = ev.source_revision
    if creating:
        inc.source_created_at = ev.created_at

    existing = {
        n.source_line_ref: n
        for n in db.execute(
            select(Need).where(Need.incident_id == inc.id, Need.source == "mesh").with_for_update()
        ).scalars()
        if n.source_line_ref
    }
    seen: set[str] = set()
    for line in snap.needs:
        seen.add(line.line_ref)
        qty = line.quantity if (line.quantity or 0) > 0 else None
        need = existing.get(line.line_ref)
        if need is None:
            db.add(Need(incident_id=inc.id, kind=line.kind if line.kind in ("goods", "service") else "other",
                        original_label=line.label[:300], category=line.category, quantity=qty,
                        unit=line.unit, source="mesh", source_line_ref=line.line_ref,
                        evidence=line.label[:500]))
            if not creating:
                notes.append(f"new line {line.line_ref}")
            continue
        if need.quantity != qty and not (ev.raw and qty is None):
            stock_touched = db.execute(
                select(Reservation.id).where(Reservation.need_id == need.id)
            ).first() or db.execute(select(Delivery.id).where(Delivery.need_id == need.id)).first()
            need.quantity = qty
            need.review_status = "reported"
            bump(need)
            notes.append(f"quantity changed on {line.line_ref}")
            if stock_touched:
                # Completed deliveries stay intact; allocation is blocked until reconciliation.
                inc.needs_reconcile = True
    for ref, need in existing.items():
        if ref not in seen and need.review_status not in ("closed", "rejected"):
            notes.append(f"line {ref} missing from newer snapshot")
            inc.needs_reconcile = inc.needs_reconcile or _need_has_stock(db, need)
    return notes


def _need_has_stock(db: Session, need: Need) -> bool:
    return bool(db.execute(select(Reservation.id).where(Reservation.need_id == need.id)).first())


def ingest_verified_event(db: Session, ev: VerifiedMeshEvent, codec: MeshCodec | None = None, *,
                          staged: MeshEvent | None = None) -> dict[str, Any]:
    """Commit event, incident, audit and durable receipt work together (caller's transaction)."""
    if ev.kind not in ("snapshot", "cancel"):
        raise AppError(422, "invalid_event", "unknown event kind")
    if ev.source_revision < 0:
        raise AppError(422, "invalid_event", "negative revision")
    _lock_key(db, ev.owner_fingerprint, ev.request_id)

    prior = db.execute(select(MeshEvent).where(MeshEvent.event_id == ev.event_id)).scalar_one_or_none()
    if prior is not None and staged is None:
        if prior.event_digest != ev.event_digest:
            raise conflict("event_digest_conflict", "A different event was already received under this ID.")
        out = _response(prior, _receipt_row(db, prior))
        out["result"] = "duplicate"
        out["original_result"] = prior.result
        return out

    now = utcnow()
    stale = ev.created_at < now - timedelta(hours=get_settings().stale_event_hours)
    stale = stale or (ev.expires_at is not None and ev.expires_at <= now)
    inc = db.execute(
        select(Incident)
        .where(Incident.mesh_owner_fp == ev.owner_fingerprint, Incident.mesh_request_id == ev.request_id)
        .with_for_update()
    ).scalar_one_or_none()

    result: str
    if inc is None:
        inc = Incident(
            public_ref=public_ref(),
            source="MESH",
            type=ev.incident_type,
            intake_org_id=default_intake_org(db).id,
            mesh_owner_fp=ev.owner_fingerprint,
            mesh_request_id=ev.request_id,
            source_revision=ev.source_revision,
            source_created_at=ev.created_at,
            arrived_at=now,
            updated_at=now,
            needs_review=True,
            stale=stale,
            state="RECEIVED",
        )
        db.add(inc)
        db.flush()
        if ev.kind == "cancel" and ev.raw is not None:
            inc.cancellation_status = "requested"
            result = "cancel_review"
        elif ev.kind == "cancel":
            # Cancellation arrived first: keep a terminal marker so later packets cannot revive it.
            inc.state = "CANCELLED"
            inc.cancellation_status = "confirmed"
            inc.cancelled_at = now
            inc.needs_review = False
            result = "cancelled"
        else:
            _apply_snapshot(db, inc, ev, creating=True)
            result = "created"
        audit(db, None, f"mesh.{result}", "incident", inc.id, version=inc.version, incident_id=inc.id,
              event_id=ev.event_id, revision=ev.source_revision, gateway=ev.gateway_id)
    elif inc.cancellation_status == "confirmed" or (inc.cancellation_status == "requested" and ev.kind != "cancel"):
        result = "ignored_cancelled"
    elif ev.kind == "cancel":
        if ev.raw is not None or _has_active_work(db, inc.id):
            inc.cancellation_status = "requested"
            inc.needs_review = True
            inc.review_note = "Requester cancelled while work is active: field review required."
            result = "cancel_review"
        else:
            inc.state = "CANCELLED"
            inc.cancellation_status = "confirmed"
            inc.cancelled_at = now
            inc.needs_review = False
            result = "cancelled"
        inc.source_revision = max(inc.source_revision or 0, ev.source_revision)
        bump(inc)
        inc.updated_at = now
        queue_status(db, inc, result)
        audit(db, None, f"mesh.{result}", "incident", inc.id, version=inc.version, incident_id=inc.id,
              event_id=ev.event_id, revision=ev.source_revision)
    elif ev.source_revision <= (inc.source_revision or 0):
        result = "stale_ignored"
    else:
        dispatched = inc.state in ("ASSIGNED", "ACCEPTED", "IN_PROGRESS") or _has_active_work(db, inc.id)
        notes = _apply_snapshot(db, inc, ev, creating=False)
        if dispatched or stale or notes:
            inc.needs_review = True
            inc.review_note = ("Source updated after dispatch: " if dispatched else "Source updated: ") + \
                "; ".join(notes)[:250]
        inc.stale = inc.stale or stale
        bump(inc)
        inc.updated_at = now
        queue_status(db, inc, "source_updated")
        result = "updated"
        audit(db, None, "mesh.updated", "incident", inc.id, version=inc.version, incident_id=inc.id,
              event_id=ev.event_id, revision=ev.source_revision, flagged=inc.needs_review)

    if ev.raw is not None:
        if inc.type != ev.incident_type or (inc.mesh_reply_key and ev.reply_key and inc.mesh_reply_key != ev.reply_key):
            raise conflict("mesh_identity_conflict", "Request identity changed.")
        if ev.reply_key:
            inc.mesh_reply_key = ev.reply_key
        if ev.condition and result in ("created", "updated"):
            inc.reported_condition = ev.condition
    row = staged or MeshEvent(
        event_id=ev.event_id,
        event_digest=ev.event_digest,
        owner_fp=ev.owner_fingerprint,
        request_id=ev.request_id,
        source_revision=ev.source_revision,
        kind=ev.kind,
        gateway_id=ev.gateway_id,
        result=result,
        incident_id=inc.id,
        received_at=now,
        wire_bytes=ev.raw, expires_at=ev.expires_at,
    )
    row.incident_id = inc.id
    row.result = result
    db.add(row)
    receipt = Outbox(
        incident_id=inc.id,
        kind="receipt",
        source_revision=ev.source_revision,
        op_version=0,
        event_ref=ev.event_id,
        payload={"event_id": ev.event_id, "event_digest": ev.event_digest, "result": result},
    )
    db.add(receipt)
    db.flush()
    _try_sign(codec, receipt, row)
    return _response(row, receipt)


def _try_sign(codec: MeshCodec | None, work: Outbox, ev: MeshEvent | None = None) -> None:
    """Sign now if possible; otherwise the work stays pending for a safe retry."""
    if codec is None:
        return
    try:
        signed = codec.sign_receipt(work.payload) if work.kind == "receipt" else codec.sign_status(work.payload)
    except Exception:  # signer temporarily unavailable: keep pending
        return
    work.signed_bytes = signed
    work.status = "signed"
    if ev is not None:
        ev.receipt_event_bytes = signed


def retry_pending_signing(db: Session, codec: MeshCodec, limit: int = 100) -> int:
    rows = db.execute(
        select(Outbox).where(Outbox.status == "pending").order_by(Outbox.seq).limit(limit).with_for_update(skip_locked=True)
    ).scalars().all()
    done = 0
    for work in rows:
        ev = None
        if work.kind == "receipt":
            ev = db.execute(select(MeshEvent).where(MeshEvent.event_id == work.event_ref)).scalar_one_or_none()
        _try_sign(codec, work, ev)
        done += work.status == "signed"
    return done


def relay_updates(db: Session, incident_keys: list[tuple[str, str]], cursor: int = 0, limit: int = 50) -> dict[str, Any]:
    """Relay-safe page of signed receipts/status events. Contains no private record data."""
    if len(incident_keys) > 32:
        raise AppError(422, "invalid", "at most 32 incident keys per page")
    if not incident_keys:
        return {"items": [], "next_cursor": cursor}
    ids = {}
    for owner, rid in incident_keys:
        inc = db.execute(
            select(Incident.id).where(Incident.mesh_owner_fp == owner, Incident.mesh_request_id == rid)
        ).scalar_one_or_none()
        if inc is not None:
            ids[inc] = (owner, rid)
    if not ids:
        return {"items": [], "next_cursor": cursor}
    rows = db.execute(
        select(Outbox)
        .where(Outbox.incident_id.in_(list(ids)), Outbox.status == "signed", Outbox.seq > cursor)
        .order_by(Outbox.seq)
        .limit(min(limit, 100))
    ).scalars().all()
    items = [
        {
            "owner_fingerprint": ids[r.incident_id][0],
            "request_id": ids[r.incident_id][1],
            "kind": r.kind,
            "event_bytes": base64.b64encode(r.signed_bytes or b"").decode(),
        }
        for r in rows
    ]
    return {"items": items, "next_cursor": rows[-1].seq if rows else cursor}
