"""Incident intake, triage, review and closure. Shared by web routes, gateway and seeding."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..errors import AppError, conflict, invalid, not_found
from ..models import (
    ACTIVE_TASK_STATES,
    Area,
    AuditEvent,
    Delivery,
    Family,
    Incident,
    IncidentGrant,
    Item,
    Need,
    Organization,
    Outbox,
    Reservation,
    StockMovement,
    Task,
    User,
    Volunteer,
    Lot,
    utcnow,
)
from ..schemas import FieldAssessmentIn, IntakeIn, NeedCreateIn, NeedPatchIn, ResolveIn, TriageIn
from .auth import Principal, require_incident_coordinator, visible_incident_filter
from .common import audit, bump, check_version, page_bounds, payload_digest, public_ref
from .ledger import quantities_for

SEV_RANK = {"critical": 0, "high": 1, "normal": 2}


def default_intake_org(db: Session) -> Organization:
    org = db.execute(
        select(Organization).where(Organization.is_default_intake.is_(True))
    ).scalar_one_or_none()
    if org is None:
        raise AppError(503, "not_configured", "No default intake organization is configured.")
    return org


def location_quality(lat: float | None, accuracy: float | None, area_id: Any, landmark: Any) -> str:
    if lat is not None and accuracy is not None and accuracy <= 100:
        return "gps_precise"
    if lat is not None:
        return "gps_coarse"
    if area_id or landmark:
        return "described"
    return "unknown"


def queue_status(db: Session, incident: Incident, event: str) -> None:
    """Every accepted operational change on a mesh incident queues a signed return status."""
    if incident.source != "MESH":
        return
    db.add(
        Outbox(
            incident_id=incident.id,
            kind="status",
            source_revision=incident.source_revision or 0,
            op_version=incident.version,
            event_ref=event,
            payload={
                "state": incident.state,
                "operational_version": incident.version,
                "cancellation_status": incident.cancellation_status,
                "event": event,
            },
        )
    )


def touch(db: Session, incident: Incident, event: str) -> None:
    bump(incident)
    incident.updated_at = utcnow()
    queue_status(db, incident, event)


def _add_need_lines(
    db: Session, incident: Incident, lines: list[Any], source: str, reviewer: uuid.UUID | None
) -> None:
    for line in lines:
        db.add(
            Need(
                incident_id=incident.id,
                kind=line.kind,
                original_label=line.label,
                category=line.category,
                quantity=line.quantity,
                unit=line.unit,
                evidence=line.evidence,
                source=source,
                review_status="confirmed" if reviewer and (incident.area_id or incident.family_id) else "reported",
                reviewer_id=reviewer,
                reviewed_at=utcnow() if reviewer else None,
            )
        )


# --------------------------------------------------------------------------- online intake


def create_web_request(db: Session, data: IntakeIn) -> dict[str, Any]:
    """Keep the original digest for requests submitted before web SOS was available."""
    payload = data.model_dump(mode="json", exclude={"submission_id"})
    if data.type == "AID" and data.severity is None:
        payload.pop("type")
        payload.pop("severity")
    digest = payload_digest(payload)
    existing = db.execute(
        select(Incident).where(Incident.submission_id == data.submission_id)
    ).scalar_one_or_none()
    if existing is not None:
        return _replay(existing, digest, data.submission_id)

    loc = data.location
    if loc and loc.area_id and db.get(Area, loc.area_id) is None:
        raise invalid("Unknown area", {"location.area_id": "unknown"})
    org = default_intake_org(db)
    now = utcnow()
    incident = Incident(
        public_ref=public_ref(),
        source="WEB",
        type=data.type,
        reported_severity=data.severity,
        fix_at=now if loc and loc.lat is not None and loc.lon is not None else None,
        intake_org_id=org.id,
        area_id=loc.area_id if loc else None,
        landmark=loc.landmark if loc else None,
        lat=loc.lat if loc else None,
        lon=loc.lon if loc else None,
        accuracy_m=loc.accuracy_m if loc else None,
        location_quality=location_quality(
            loc.lat if loc else None,
            loc.accuracy_m if loc else None,
            loc.area_id if loc else None,
            loc.landmark if loc else None,
        ),
        original_text=data.text,
        needs_review=True,
        state="RECEIVED",
        source_created_at=now,
        arrived_at=now,
        updated_at=now,
        submission_id=data.submission_id,
        submission_digest=digest,
    )
    try:
        with db.begin_nested():
            db.add(incident)
            db.flush()
    except IntegrityError:
        # A concurrent retry with the same submission_id committed first.
        existing = db.execute(
            select(Incident).where(Incident.submission_id == data.submission_id)
        ).scalar_one()
        return _replay(existing, digest, data.submission_id)
    _add_need_lines(db, incident, data.needs, "requester", None)
    audit(db, None, "intake.web", "incident", incident.id, version=1, incident_id=incident.id,
          lines=len(data.needs))
    return {"receipt_ref": incident.public_ref, "submission_id": data.submission_id, "status": "received"}


def _replay(existing: Incident, digest: str, submission_id: uuid.UUID) -> dict[str, Any]:
    if existing.submission_digest != digest:
        raise conflict("submission_mismatch", "This submission ID was already used for another request.")
    return {"receipt_ref": existing.public_ref, "submission_id": submission_id, "status": "received"}


def create_field_assessment(db: Session, p: Principal, data: FieldAssessmentIn) -> dict[str, Any]:
    """A field worker's verified assessment (source=FIELD), reusing the intake shape."""
    p.require_field(data.org_id)
    scopes = p.field_orgs | p.coordinator_orgs
    org_id = data.org_id or (default_intake_org(db).id if default_intake_org(db).id in scopes else min(scopes,key=str))
    if data.family_id:
        household = db.get(Family, data.family_id)
        if not household or household.merged_into or household.org_id != org_id:
            raise not_found("household")
    existing = db.execute(
        select(Incident).where(Incident.submission_id == data.submission_id)
    ).scalar_one_or_none()
    payload = data.model_dump(mode="json", exclude={"submission_id"})
    for optional in ("fix", "accessibility"):
        if payload[optional] is None:
            payload.pop(optional)
    digest = payload_digest(payload)
    if existing is not None:
        if existing.intake_org_id != org_id or existing.source != "FIELD":
            raise not_found("assessment")
        return _replay(existing, digest, data.submission_id)
    area = db.get(Area, data.area_id)
    if area is None:
        raise invalid("Unknown area", {"area_id": "unknown"})
    now = utcnow()
    incident = Incident(
        public_ref=public_ref(),
        source="FIELD",
        type="ASSESSMENT",
        family_id=data.family_id,
        intake_org_id=org_id,
        area_id=area.id,
        landmark=data.landmark,
        accessibility=data.accessibility,
        lat=data.fix.lat if data.fix else None,
        lon=data.fix.lon if data.fix else None,
        accuracy_m=data.fix.accuracy_m if data.fix else None,
        fix_at=data.fix.observed_at if data.fix else None,
        location_quality=location_quality(data.fix.lat if data.fix else None,
                                          data.fix.accuracy_m if data.fix else None, area.id, data.landmark),
        original_text=data.text,
        households=data.households,
        people=data.people,
        reported_severity=data.severity,
        needs_review=True,
        state="RECEIVED",
        source_created_at=now,
        arrived_at=now,
        updated_at=now,
        submission_id=data.submission_id,
        submission_digest=digest,
    )
    db.add(incident)
    db.flush()
    _add_need_lines(db, incident, data.needs, "field", p.user_id)
    area.last_assessed_at = now
    audit(db, p.user_id, "intake.field", "incident", incident.id, version=1, incident_id=incident.id)
    return {"receipt_ref": incident.public_ref, "submission_id": data.submission_id, "status": "received"}


# --------------------------------------------------------------------------- reads


def _active_primary(db: Session, incident_ids: list[uuid.UUID]) -> dict[uuid.UUID, Task]:
    if not incident_ids:
        return {}
    rows = db.execute(
        select(Task).where(
            Task.incident_id.in_(incident_ids),
            Task.role == "primary",
            Task.state.in_(ACTIVE_TASK_STATES),
        )
    ).scalars()
    return {t.incident_id: t for t in rows}


def list_incidents(
    db: Session,
    p: Principal,
    *,
    area_id: uuid.UUID | None = None,
    type_: str | None = None,
    state: str | None = None,
    owner_org_id: uuid.UUID | None = None,
    min_age_minutes: int | None = None,
    needs_review: bool | None = None,
    view: str | None = None,
    item_id: uuid.UUID | None = None,
    limit: int | None = None,
    offset: int | None = None,
    default_page: int = 25,
    max_page: int = 100,
) -> dict[str, Any]:
    p.require_coordinator()
    lim, off = page_bounds(limit, offset, default_page, max_page)
    now = utcnow()
    active_primary = exists().where(
        Task.incident_id == Incident.id,
        Task.role == "primary",
        Task.state.in_(ACTIVE_TASK_STATES),
    )
    open_state = Incident.state.notin_(("RESOLVED", "CANCELLED"))
    urgent = Incident.reviewed_severity.in_(("critical", "high")) | (
        Incident.reviewed_severity.is_(None) & Incident.reported_severity.in_(("critical", "high"))
    )
    q = select(Incident).where(visible_incident_filter(p))
    if area_id:
        q = q.where(Incident.area_id == area_id)
    if type_:
        q = q.where(Incident.type == type_)
    if state:
        if state == "OPEN":
            q = q.where(open_state)
        else:
            q = q.where(Incident.state == state)
    if owner_org_id:
        q = q.where(Incident.intake_org_id == owner_org_id)
    if min_age_minutes is not None:
        q = q.where(Incident.arrived_at <= now - timedelta(minutes=min_age_minutes))
    if needs_review is not None:
        q = q.where(Incident.needs_review.is_(needs_review))
    if view in ("unassigned_urgent", "all_urgent", "assigned_urgent"):
        q = q.where(open_state, urgent)
        if view != "all_urgent":
            q = q.where(active_primary if view == "assigned_urgent" else ~active_primary)
    elif view == "partially_met":
        delivered = (
            select(Delivery.need_id, func.sum(Delivery.quantity).label("d"))
            .group_by(Delivery.need_id)
            .subquery()
        )
        partial = (
            select(Need.incident_id)
            .join(delivered, delivered.c.need_id == Need.id)
            .where(Need.quantity.is_not(None), delivered.c.d > 0, delivered.c.d < Need.quantity)
        )
        q = q.where(Incident.id.in_(partial))
    elif view == "outstanding" and item_id:
        q = q.where(Incident.id.in_(select(Need.incident_id).where(Need.item_id == item_id)), open_state)
    elif view == "unknown_quantity":
        q = q.where(
            Incident.id.in_(
                select(Need.incident_id).where(
                    Need.quantity.is_(None), Need.review_status.notin_(("rejected", "closed"))
                )
            ),
            open_state,
        )
    total = db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
    sev_rank = func.coalesce(Incident.reviewed_severity, Incident.reported_severity, "zz")
    rows = (
        db.execute(
            q.order_by(
                # urgent & unassigned first, then severity, then oldest
                (open_state & urgent & ~active_primary).desc(),
                open_state.desc(),
                sev_rank.asc(),
                Incident.arrived_at.asc(),
                Incident.id.asc(),
            )
            .limit(lim)
            .offset(off)
        )
        .scalars()
        .all()
    )
    ids = [r.id for r in rows]
    primaries = _active_primary(db, ids)
    areas = {a.id: a for a in db.execute(select(Area)).scalars()}
    need_counts = dict(
        db.execute(
            select(Need.incident_id, func.count()).where(Need.incident_id.in_(ids)).group_by(Need.incident_id)
        ).all()
    ) if ids else {}
    items = []
    for inc in rows:
        task = primaries.get(inc.id)
        area = areas.get(inc.area_id) if inc.area_id else None
        items.append(
            {
                "id": inc.id,
                "public_ref": inc.public_ref,
                "source": inc.source,
                "type": inc.type,
                "state": inc.state,
                "severity": inc.reviewed_severity or inc.reported_severity,
                "severity_reviewed": inc.reviewed_severity is not None,
                "needs_review": inc.needs_review,
                "needs_reconcile": inc.needs_reconcile,
                "stale": inc.stale,
                "cancellation_status": inc.cancellation_status,
                "area": {"id": area.id, "name": area.name, "name_ar": area.name_ar} if area else None,
                "landmark": inc.landmark,
                "location_quality": inc.location_quality,
                "summary": (inc.original_text or "")[:140],
                "need_count": need_counts.get(inc.id, 0),
                "source_created_at": inc.source_created_at,
                "arrived_at": inc.arrived_at,
                "updated_at": inc.updated_at,
                "assigned": task is not None,
                "version": inc.version,
            }
        )
    return {"items": items, "total": total, "limit": lim, "offset": off}


def serialize_need(n: Need, qty: Any, items: dict[uuid.UUID, Item]) -> dict[str, Any]:
    item = items.get(n.item_id) if n.item_id else None
    return {
        "id": n.id,
        "kind": n.kind,
        "original_label": n.original_label,
        "category": n.category,
        "item": {"id": item.id, "code": item.code, "name": item.name, "name_ar": item.name_ar,
                 "unit": item.unit} if item else None,
        "quantity": n.quantity,
        "unit": n.unit,
        "evidence": n.evidence,
        "source": n.source,
        "review_status": n.review_status,
        "closure_reason": n.closure_reason,
        "delivered": qty.delivered,
        "reserved": qty.reserved_active,
        "still_needed": qty.still_needed,
        "open_to_allocation": qty.open_to_allocation,
        "version": n.version,
    }


def _tasks_view(db: Session, incident_id: uuid.UUID, only_volunteer: uuid.UUID | None = None):
    q = (
        select(Task, User.display_name)
        .outerjoin(Volunteer, Volunteer.id == Task.assignee_id)
        .outerjoin(User, User.id == Volunteer.user_id)
        .where(Task.incident_id == incident_id)
        .order_by(Task.created_at)
    )
    if only_volunteer:
        q = q.where(Task.assignee_id == only_volunteer)
    return [
        {
            "id": t.id,
            "assignee_id": t.assignee_id,
            "assignee_name": name,
            "role": t.role,
            "kind": t.kind,
            "skill": t.skill,
            "need_id": t.need_id,
            "state": t.state,
            "reason": t.reason,
            "outcome": t.outcome,
            "created_at": t.created_at,
            "updated_at": t.updated_at,
            "version": t.version,
        }
        for t, name in db.execute(q).all()
    ]


def _reservations_view(db: Session, need_ids: list[uuid.UUID]):
    if not need_ids:
        return []
    from ..models import Warehouse

    rows = db.execute(
        select(Reservation, Lot, Warehouse)
        .join(Lot, Lot.id == Reservation.lot_id)
        .join(Warehouse, Warehouse.id == Lot.warehouse_id)
        .where(Reservation.need_id.in_(need_ids))
        .order_by(Reservation.created_at)
    ).all()
    return [
        {
            "id": r.id,
            "need_id": r.need_id,
            "lot_id": r.lot_id,
            "warehouse": w.name,
            "warehouse_id": w.id,
            "expires_at": lot.expires_at,
            "version": r.version,
            "allocated": r.allocated,
            "consumed": r.consumed,
            "released": r.released,
            "remaining": r.allocated - r.consumed - r.released,
            "needs_release": r.needs_release,
            "plan_id": r.plan_id,
        }
        for r, lot, w in rows
    ]


def get_incident(db: Session, p: Principal, incident_id: uuid.UUID) -> dict[str, Any]:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise not_found("incident")
    if p.coordinator_orgs:
        from .auth import can_coordinate_incident

        if can_coordinate_incident(db, p, inc):
            return _full_view(db, inc, p)
    if p.volunteer_id and db.execute(
        select(Task.id).where(Task.incident_id == inc.id, Task.assignee_id == p.volunteer_id,
                              Task.state.in_(ACTIVE_TASK_STATES))
    ).first():
        return _volunteer_view(db, inc, p.volunteer_id)
    raise not_found("incident")


def _area_view(db: Session, area_id: uuid.UUID | None):
    if not area_id:
        return None
    a = db.get(Area, area_id)
    return {"id": a.id, "name": a.name, "name_ar": a.name_ar} if a else None


def _full_view(db: Session, inc: Incident, p: Principal) -> dict[str, Any]:
    needs = db.execute(
        select(Need).where(Need.incident_id == inc.id).order_by(Need.created_at, Need.id)
    ).scalars().all()
    qty = quantities_for(db, list(needs))
    items = {i.id: i for i in db.execute(select(Item)).scalars()}
    family = db.get(Family, inc.family_id) if inc.family_id else None
    history = []
    if family:
        others = db.execute(
            select(Incident.id, Incident.public_ref, Incident.state, Incident.arrived_at).where(
                visible_incident_filter(p), Incident.family_id == family.id, Incident.id != inc.id
            )
        ).all()
        history = [{"id": o[0], "public_ref": o[1], "state": o[2], "arrived_at": o[3]} for o in others]
    timeline = db.execute(
        select(AuditEvent, User.display_name)
        .outerjoin(User, User.id == AuditEvent.actor_id)
        .where(AuditEvent.incident_id == inc.id)
        .order_by(AuditEvent.created_at, AuditEvent.id)
    ).all()
    grants = db.execute(
        select(Organization.id, Organization.name)
        .join(IncidentGrant, IncidentGrant.org_id == Organization.id)
        .where(IncidentGrant.incident_id == inc.id)
    ).all()
    intake_org = db.get(Organization, inc.intake_org_id)
    return {
        "view": "coordinator",
        "id": inc.id,
        "public_ref": inc.public_ref,
        "source": inc.source,
        "type": inc.type,
        "state": inc.state,
        "original_text": inc.original_text,
        "accessibility": inc.accessibility,
        "reported_severity": inc.reported_severity,
        "reported_condition": inc.reported_condition,
        "fix_at": inc.fix_at,
        "reviewed_severity": inc.reviewed_severity,
        "needs_review": inc.needs_review,
        "needs_reconcile": inc.needs_reconcile,
        "stale": inc.stale,
        "review_note": inc.review_note,
        "cancellation_status": inc.cancellation_status,
        "area": _area_view(db, inc.area_id),
        "landmark": inc.landmark,
        "lat": inc.lat,
        "lon": inc.lon,
        "accuracy_m": inc.accuracy_m,
        "location_quality": inc.location_quality,
        "households": inc.households,
        "people": inc.people,
        "intake_org": {"id": intake_org.id, "name": intake_org.name} if intake_org else None,
        "grants": [{"id": g[0], "name": g[1]} for g in grants],
        "family": {"id": family.id, "opaque_ref": family.opaque_ref,
                   "household_size": family.household_size} if family else None,
        "family_history": history,
        "mesh": {"owner_fingerprint": inc.mesh_owner_fp, "request_id": inc.mesh_request_id,
                 "source_revision": inc.source_revision} if inc.source == "MESH" else None,
        "outcome": inc.outcome,
        "resolved_at": inc.resolved_at,
        "source_created_at": inc.source_created_at,
        "arrived_at": inc.arrived_at,
        "updated_at": inc.updated_at,
        "version": inc.version,
        "needs": [serialize_need(n, qty[n.id], items) for n in needs],
        "tasks": _tasks_view(db, inc.id),
        "reservations": _reservations_view(db, [n.id for n in needs]),
        "timeline": [
            {
                "at": e.created_at,
                "action": e.action,
                "actor": name,
                "reason": e.reason,
                "version": e.object_version,
                "details": e.details,
            }
            for e, name in timeline
        ],
    }


def _volunteer_view(db: Session, inc: Incident, volunteer_id: uuid.UUID) -> dict[str, Any]:
    """Minimum details for the responder: place, what to bring, their own tasks."""
    needs = db.execute(
        select(Need).where(Need.incident_id == inc.id, Need.review_status == "confirmed")
    ).scalars().all()
    qty = quantities_for(db, list(needs))
    items = {i.id: i for i in db.execute(select(Item)).scalars()}
    return {
        "view": "volunteer",
        "id": inc.id,
        "public_ref": inc.public_ref,
        "state": inc.state,
        "area": _area_view(db, inc.area_id),
        "landmark": inc.landmark,
        "lat": inc.lat,
        "lon": inc.lon,
        "severity": inc.reviewed_severity or inc.reported_severity,
        "cancellation_status": inc.cancellation_status,
        "version": inc.version,
        "needs": [serialize_need(n, qty[n.id], items) for n in needs],
        "tasks": _tasks_view(db, inc.id, only_volunteer=volunteer_id),
        "reservations": _reservations_view(db, [n.id for n in needs]),
    }


def resolve_mesh_alias(db: Session, owner: str, request_id: str) -> Incident:
    inc = db.execute(
        select(Incident).where(Incident.mesh_owner_fp == owner, Incident.mesh_request_id == request_id)
    ).scalar_one_or_none()
    if inc is None:
        raise not_found("incident")
    return inc


# --------------------------------------------------------------------------- coordinator actions


def lock_incident(db: Session, incident_id: uuid.UUID) -> Incident:
    inc = db.execute(
        select(Incident).where(Incident.id == incident_id).with_for_update()
    ).scalar_one_or_none()
    if inc is None:
        raise not_found("incident")
    return inc


def triage(db: Session, p: Principal, incident_id: uuid.UUID, data: TriageIn) -> Incident:
    # Household merges lock the household before its cases. Use that order so a
    # concurrent triage cannot link a case to an alias after the merge commits.
    family = db.get(Family, data.family_id, with_for_update=True) if data.family_id is not None else None
    inc = lock_incident(db, incident_id)
    require_incident_coordinator(db, p, inc)
    check_version(inc, data.expected_version)
    if inc.state in ("RESOLVED", "CANCELLED"):
        raise conflict("incident_closed", "This incident is closed.")
    previous = inc.reviewed_severity
    inc.reviewed_severity = data.reviewed_severity
    if data.area_id is not None:
        if db.get(Area, data.area_id) is None:
            raise invalid("Unknown area", {"area_id": "unknown"})
        inc.area_id = data.area_id
    if data.family_id is not None:
        if family is None or family.merged_into or family.org_id not in p.coordinator_orgs:
            raise invalid("Unknown family", {"family_id": "unknown"})
        inc.family_id = family.id
    if data.households is not None:
        inc.households = data.households
    for org_id in data.grant_org_ids:
        if org_id not in p.coordinator_orgs:
            raise AppError(403, "forbidden", "You can only grant organizations you coordinate.")
        if not db.execute(
            select(IncidentGrant.id).where(
                IncidentGrant.incident_id == inc.id, IncidentGrant.org_id == org_id
            )
        ).first():
            db.add(IncidentGrant(incident_id=inc.id, org_id=org_id, granted_by=p.user_id))
    inc.needs_review = False
    inc.stale = False
    if inc.state == "RECEIVED":
        inc.state = "TRIAGED"
    touch(db, inc, "triaged")
    audit(db, p.user_id, "incident.triage", "incident", inc.id, version=inc.version,
          incident_id=inc.id, reason=data.reason, severity_from=previous,
          severity_to=data.reviewed_severity)
    return inc


def reconcile(db: Session, p: Principal, incident_id: uuid.UUID, expected_version: int, reason: str) -> Incident:
    inc = lock_incident(db, incident_id)
    require_incident_coordinator(db, p, inc)
    check_version(inc, expected_version)
    inc.needs_reconcile = False
    inc.needs_review = False
    inc.stale = False
    inc.review_note = None
    touch(db, inc, "reconciled")
    audit(db, p.user_id, "incident.reconcile", "incident", inc.id, version=inc.version,
          incident_id=inc.id, reason=reason)
    return inc


def release_reservation(db: Session, actor: uuid.UUID, res: Reservation, reason: str, quantity: int | None = None) -> int:
    """Release the unconsumed remainder of a reservation (caller holds the locks)."""
    remaining = res.allocated - res.consumed - res.released
    if quantity is not None:
        if not 0 < quantity <= remaining:
            raise conflict("release_quantity", "Quantity exceeds the reserved remainder.")
        remaining = quantity
    if remaining <= 0:
        return 0
    lot = db.execute(select(Lot).where(Lot.id == res.lot_id).with_for_update()).scalar_one()
    res.released += remaining
    res.needs_release = False
    bump(res)
    lot.reserved -= remaining
    bump(lot)
    db.add(StockMovement(lot_id=lot.id, kind="release", quantity=remaining, reservation_id=res.id,
                         actor_id=actor, reason=reason))
    need = db.get(Need, res.need_id)
    if need is not None:
        bump(need)
    return remaining


def _active_reservations_for_incident(db: Session, incident_id: uuid.UUID) -> list[Reservation]:
    return list(
        db.execute(
            select(Reservation)
            .join(Need, Need.id == Reservation.need_id)
            .where(
                Need.incident_id == incident_id,
                Reservation.allocated > Reservation.consumed + Reservation.released,
            )
            .order_by(Reservation.lot_id, Reservation.id)
            .with_for_update(of=Reservation)
        ).scalars()
    )


def confirm_cancellation(db: Session, p: Principal, incident_id: uuid.UUID, expected_version: int,
                         reason: str) -> Incident:
    """Field-reviewed cancellation: release reservations and stop active work, keep deliveries."""
    inc = lock_incident(db, incident_id)
    require_incident_coordinator(db, p, inc)
    check_version(inc, expected_version)
    if inc.state in ("RESOLVED", "CANCELLED"):
        raise conflict("incident_closed", "This incident is already closed.")
    for res in _active_reservations_for_incident(db, inc.id):
        release_reservation(db, p.user_id, res, "incident cancelled")
    tasks = db.execute(
        select(Task).where(Task.incident_id == inc.id, Task.state.in_((*ACTIVE_TASK_STATES,"proposed")))
        .order_by(Task.id).with_for_update()
    ).scalars()
    for t in tasks:
        t.state = "cancelled"
        t.reason = reason
        t.updated_at = utcnow()
        bump(t)
    inc.state = "CANCELLED"
    inc.cancellation_status = "confirmed"
    inc.cancelled_at = utcnow()
    inc.needs_review = False
    touch(db, inc, "cancelled")
    audit(db, p.user_id, "incident.cancel_confirm", "incident", inc.id, version=inc.version,
          incident_id=inc.id, reason=reason)
    return inc


def resolve(db: Session, p: Principal, incident_id: uuid.UUID, data: ResolveIn) -> Incident:
    """Close only with a recorded outcome; every unfulfilled line must be delivered or closed."""
    inc = lock_incident(db, incident_id)
    require_incident_coordinator(db, p, inc)
    check_version(inc, data.expected_version)
    if inc.state in ("RESOLVED", "CANCELLED"):
        raise conflict("incident_closed", "This incident is already closed.")
    needs = db.execute(select(Need).where(Need.incident_id == inc.id)).scalars().all()
    qty = quantities_for(db, list(needs))
    open_lines = [
        n for n in needs
        if n.review_status not in ("rejected", "closed")
        and (n.quantity is None or (qty[n.id].still_needed or 0) > 0)
        and not (n.kind != "goods" and n.review_status == "confirmed" and _service_done(db, n))
    ]
    if open_lines:
        raise conflict(
            "unfulfilled_lines",
            "Deliver or close each remaining need line (with a reason) before resolving.",
            open_need_ids=[str(n.id) for n in open_lines],
        )
    for res in _active_reservations_for_incident(db, inc.id):
        release_reservation(db, p.user_id, res, "incident resolved")
    inc.state = "RESOLVED"
    inc.outcome = data.outcome
    inc.resolved_by = p.user_id
    inc.resolved_at = utcnow()
    touch(db, inc, "resolved")
    audit(db, p.user_id, "incident.resolve", "incident", inc.id, version=inc.version, incident_id=inc.id)
    return inc


def _service_done(db: Session, need: Need) -> bool:
    return db.execute(
        select(Task.id).where(Task.need_id == need.id, Task.state == "done")
    ).first() is not None


# --------------------------------------------------------------------------- needs


def add_need(db: Session, p: Principal, data: NeedCreateIn) -> Need:
    inc = lock_incident(db, data.incident_id)
    require_incident_coordinator(db, p, inc)
    if inc.state in ("RESOLVED", "CANCELLED"):
        raise conflict("incident_closed", "This incident is closed.")
    if not (inc.family_id or inc.area_id):
        raise invalid("Link a household or affected area before confirming a need.")
    item = None
    if data.item_id:
        item = db.get(Item, data.item_id)
        if item is None:
            raise invalid("Unknown item", {"item_id": "unknown"})
    need = Need(
        incident_id=inc.id,
        kind=data.kind,
        original_label=data.label,
        category=data.category,
        item_id=item.id if item else None,
        quantity=data.quantity,
        unit=item.unit if item else data.unit,
        evidence=data.evidence,
        source="coordinator",
        review_status="confirmed",
        reviewer_id=p.user_id,
        reviewed_at=utcnow(),
    )
    db.add(need)
    db.flush()
    touch(db, inc, "need_added")
    audit(db, p.user_id, "need.create", "need", need.id, version=1, incident_id=inc.id)
    return need


def patch_need(db: Session, p: Principal, need_id: uuid.UUID, data: NeedPatchIn) -> Need:
    need = db.get(Need, need_id)
    if need is None:
        raise not_found("need")
    inc = lock_incident(db, need.incident_id)
    require_incident_coordinator(db, p, inc)
    need = db.execute(select(Need).where(Need.id == need_id).with_for_update()).scalar_one()
    check_version(need, data.expected_version)
    if data.review_status == "confirmed" and not (inc.family_id or inc.area_id):
        raise invalid("Link a household or affected area before confirming a need.")
    changes: dict[str, Any] = {}
    if data.kind is not None:
        need.kind = data.kind
        changes["kind"] = data.kind
    if data.category is not None:
        need.category = data.category
        changes["category"] = data.category
    if data.clear_item:
        if _has_reservation_or_delivery(db, need.id):
            raise conflict("need_has_stock", "Keep the catalogue item for posted stock history.")
        need.item_id = None
        changes["item"] = None
    elif data.item_id is not None:
        item = db.get(Item, data.item_id)
        if item is None:
            raise invalid("Unknown item", {"item_id": "unknown"})
        if need.item_id and need.item_id != item.id and _has_reservation_or_delivery(db, need.id):
            raise conflict("need_has_stock", "Release reservations before changing the item.")
        need.item_id = item.id
        need.unit = item.unit
        changes["item"] = item.code
    if data.clear_quantity:
        if _has_reservation_or_delivery(db, need.id):
            raise conflict("need_has_stock", "Keep the assessed quantity for posted stock history.")
        need.quantity = None
        changes["quantity"] = None
    elif data.quantity is not None:
        q = quantities_for(db, [need])[need.id]
        if data.quantity < q.delivered:
            raise conflict("quantity_below_delivered",
                           f"{q.delivered} units were already delivered for this line.")
        need.quantity = data.quantity
        changes["quantity"] = data.quantity
    if data.unit is not None and not need.item_id:
        need.unit = data.unit
    if data.review_status is not None:
        if data.review_status == "closed":
            if not data.closure_reason:
                raise invalid("A reason is required to close a line", {"closure_reason": "required"})
            need.closure_reason = data.closure_reason
            need.closed_at = utcnow()
            for res in db.execute(
                select(Reservation).where(
                    Reservation.need_id == need.id,
                    Reservation.allocated > Reservation.consumed + Reservation.released,
                ).order_by(Reservation.lot_id).with_for_update()
            ).scalars():
                release_reservation(db, p.user_id, res, "need closed")
        need.review_status = data.review_status
        need.reviewer_id = p.user_id
        need.reviewed_at = utcnow()
        changes["review_status"] = data.review_status
    bump(need)
    touch(db, inc, "need_updated")
    audit(db, p.user_id, "need.update", "need", need.id, version=need.version, incident_id=inc.id,
          reason=data.closure_reason, **changes)
    return need


def _has_reservation_or_delivery(db: Session, need_id: uuid.UUID) -> bool:
    return bool(
        db.execute(select(Reservation.id).where(Reservation.need_id == need_id)).first()
        or db.execute(select(Delivery.id).where(Delivery.need_id == need_id)).first()
    )


def mark_triage_needed_for_mesh_change(inc: Incident, note: str) -> None:
    inc.needs_review = True
    inc.review_note = note[:300]
