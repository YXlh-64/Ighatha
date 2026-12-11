"""Coverage summary (each relation summed at its own grain), audit and administration."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..errors import not_found
from ..models import (
    ACTIVE_TASK_STATES,
    Area,
    AuditEvent,
    Delivery,
    Incident,
    Item,
    Membership,
    Need,
    Organization,
    Task,
    User,
    utcnow,
)
from .auth import Principal, visible_incident_filter
from .common import audit, page_bounds
from .ledger import delivered_by_need, reserved_by_need


def analytics(db: Session, p: Principal) -> dict[str, Any]:
    p.require_coordinator()
    vis = visible_incident_filter(p)
    open_state = Incident.state.notin_(("RESOLVED", "CANCELLED"))
    incidents = db.execute(select(Incident).where(vis)).scalars().all()
    inc_by_id = {i.id: i for i in incidents}
    open_ids = {i.id for i in incidents if i.state not in ("RESOLVED", "CANCELLED")}

    active_primary = {
        r[0] for r in db.execute(
            select(Task.incident_id).where(Task.role == "primary", Task.state.in_(ACTIVE_TASK_STATES),
                                           Task.incident_id.in_(list(inc_by_id) or [uuid.uuid4()]))
        ).all()
    }

    def urgent(i: Incident) -> bool:
        return (i.reviewed_severity or i.reported_severity) in ("critical", "high")

    needs = db.execute(
        select(Need).where(Need.incident_id.in_(list(inc_by_id) or [uuid.uuid4()]))
    ).scalars().all()
    delivered = delivered_by_need(db, [n.id for n in needs])
    reserved = reserved_by_need(db, [n.id for n in needs])
    items = {i.id: i for i in db.execute(select(Item)).scalars()}
    areas = {a.id: a for a in db.execute(select(Area)).scalars()}

    partially_met = 0
    unknown_qty = 0
    services_open = 0
    outstanding: dict[tuple, dict[str, Any]] = {}
    for n in needs:
        if n.review_status in ("rejected", "closed"):
            continue
        d = delivered.get(n.id, 0)
        inc = inc_by_id[n.incident_id]
        if n.quantity is not None and 0 < d < n.quantity:
            partially_met += 1
        if inc.id not in open_ids:
            continue
        if n.kind != "goods":
            services_open += 1
            continue
        if n.quantity is None or n.item_id is None:
            unknown_qty += 1
            continue
        still = max(n.quantity - d, 0)
        if still == 0:
            continue
        item = items[n.item_id]
        area = areas.get(inc.area_id) if inc.area_id else None
        key = (item.id, item.unit, area.id if area else None)
        row = outstanding.setdefault(key, {
            "item_id": item.id, "item": item.name, "item_ar": item.name_ar, "unit": item.unit,
            "area_id": area.id if area else None, "area": area.name if area else None,
            "area_ar": area.name_ar if area else None, "still_needed": 0, "reserved": 0,
            "open_to_allocation": 0, "lines": 0,
        })
        r = reserved.get(n.id, 0)
        row["still_needed"] += still
        row["reserved"] += min(r, still)
        row["open_to_allocation"] += max(still - r, 0)
        row["lines"] += 1

    delivery_stats = db.execute(
        select(func.count(Delivery.id), func.coalesce(func.sum(Delivery.quantity), 0))
        .join(Need, Need.id == Delivery.need_id)
        .where(Need.incident_id.in_(list(inc_by_id) or [uuid.uuid4()]))
    ).one()
    delivered_by_item = db.execute(
        select(Item.name, Item.name_ar, Item.unit, func.sum(Delivery.quantity))
        .join(Need, Need.id == Delivery.need_id)
        .join(Item, Item.id == Need.item_id)
        .where(Need.incident_id.in_(list(inc_by_id) or [uuid.uuid4()]))
        .group_by(Item.name, Item.name_ar, Item.unit)
    ).all()
    linked_households = len({i.family_id for i in incidents if i.family_id is not None})
    assessed_area_ids = {a.id for a in areas.values() if a.last_assessed_at is not None}
    reported_area_ids = {i.area_id for i in incidents if i.area_id}
    return {
        "generated_at": utcnow(),
        "distinct_incidents": sum(1 for i in incidents if i.state != "CANCELLED"),
        "open_incidents": len(open_ids),
        "unassigned_urgent": sum(1 for i in incidents if i.id in open_ids and urgent(i) and i.id not in active_primary),
        "awaiting_review": sum(1 for i in incidents if i.id in open_ids and i.needs_review),
        "partially_met_needs": partially_met,
        "confirmed_deliveries": int(delivery_stats[0]),
        "delivered_units": int(delivery_stats[1]),
        "delivered_by_item": [{"item": r[0], "item_ar": r[1], "unit": r[2], "quantity": int(r[3])}
                              for r in delivered_by_item],
        "outstanding": sorted(outstanding.values(), key=lambda r: (r["item"], r["area"] or "")),
        "unknown_quantity_lines": unknown_qty,
        "open_service_lines": services_open,
        "linked_households": linked_households,
        "unassessed_areas": [
            {"id": a.id, "name": a.name, "name_ar": a.name_ar, "has_reports": a.id in reported_area_ids}
            for a in areas.values() if a.id not in assessed_area_ids
        ],
    }


def audit_log(db: Session, p: Principal, limit: int | None, offset: int | None) -> dict[str, Any]:
    """Sanitized history: who did what to which object and when; no narratives or messages."""
    p.require_admin()
    lim, off = page_bounds(limit, offset, 25, 100)
    total = db.execute(select(func.count(AuditEvent.id))).scalar_one()
    rows = db.execute(
        select(AuditEvent, User.login)
        .outerjoin(User, User.id == AuditEvent.actor_id)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id)
        .limit(lim).offset(off)
    ).all()
    return {
        "items": [
            {"at": e.created_at, "actor": login or "system", "action": e.action,
             "object_type": e.object_type, "object_id": e.object_id, "version": e.object_version,
             "has_reason": bool(e.reason)}
            for e, login in rows
        ],
        "total": total, "limit": lim, "offset": off,
    }


def list_organizations(db: Session, include_pending: bool) -> list[dict[str, Any]]:
    q = select(Organization).order_by(Organization.name)
    if not include_pending:
        q = q.where(Organization.approved.is_(True))
    return [{"id": o.id, "name": o.name, "approved": o.approved, "is_default_intake": o.is_default_intake}
            for o in db.execute(q).scalars()]


def approve_organization(db: Session, p: Principal, org_id: uuid.UUID) -> Organization:
    p.require_admin()
    org = db.execute(select(Organization).where(Organization.id == org_id).with_for_update()).scalar_one_or_none()
    if org is None:
        raise not_found("organization")
    org.approved = True
    org.approved_by = p.user_id
    org.approved_at = utcnow()
    audit(db, p.user_id, "organization.approve", "organization", org.id)
    return org


def list_accounts(db: Session, p: Principal) -> list[dict[str, Any]]:
    p.require_admin()
    orgs = {o.id: o.name for o in db.execute(select(Organization)).scalars()}
    out = []
    for u in db.execute(select(User).order_by(User.login)).scalars():
        ms = db.execute(select(Membership).where(Membership.user_id == u.id)).scalars().all()
        out.append({
            "id": u.id, "login": u.login, "display_name": u.display_name, "status": u.status,
            "is_admin": u.is_admin,
            "memberships": [{"id": m.id, "org": orgs.get(m.org_id), "role": m.role, "status": m.status} for m in ms],
        })
    return out


def approve_membership(db: Session, p: Principal, membership_id: uuid.UUID) -> Membership:
    """Admins approve privileged (and pending volunteer) memberships."""
    p.require_admin()
    m = db.execute(select(Membership).where(Membership.id == membership_id).with_for_update()).scalar_one_or_none()
    if m is None:
        raise not_found("membership")
    m.status = "approved"
    m.approved_by = p.user_id
    audit(db, p.user_id, "membership.approve", "membership", m.id, role=m.role)
    return m
