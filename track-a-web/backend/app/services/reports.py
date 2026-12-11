"""Coverage summary (each relation summed at its own grain), audit and administration."""
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..errors import not_found
from ..models import (
    ACTIVE_TASK_STATES,
    Area, Family, Lot, Transfer, Volunteer, Warehouse,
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
from .ledger import quantities_for


def analytics(db: Session, p: Principal, hours: int | None = None) -> dict[str, Any]:
    p.require_coordinator()
    vis = visible_incident_filter(p)
    now = utcnow()
    if hours is not None:
        vis = vis & (Incident.arrived_at >= now - timedelta(hours=hours))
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
    quantities = quantities_for(db, list(needs))
    items = {i.id: i for i in db.execute(select(Item)).scalars()}
    areas = {a.id: a for a in db.execute(select(Area)).scalars()}

    partially_met = 0
    unknown_qty = 0
    services_open = 0
    outstanding: dict[tuple, dict[str, Any]] = {}
    for n in needs:
        if n.review_status in ("rejected", "closed"):
            continue
        d = quantities[n.id].delivered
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
        r = quantities[n.id].reserved_active
        row["still_needed"] += still
        row["reserved"] += min(r, still)
        row["open_to_allocation"] += quantities[n.id].open_to_allocation or 0
        row["lines"] += 1

    delivery_stats = db.execute(
        select(func.count(Delivery.id).filter(Delivery.correction_of.is_(None)), func.coalesce(func.sum(Delivery.quantity), 0))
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
        "delivered_units": int(delivery_stats[1]) if len({r[2] for r in delivered_by_item}) <= 1 else None,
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
    return [{"id": o.id, "name": o.name, "approved": o.approved, "status": ("approved" if o.approved else "rejected" if (o.suspension_reason or "").startswith("Rejected: ") else "suspended" if o.suspension_reason else "pending"), "is_default_intake": o.is_default_intake}
            for o in db.execute(q).scalars()]


def approve_organization(db: Session, p: Principal, org_id: uuid.UUID) -> Organization:
    p.require_admin()
    org = db.execute(select(Organization).where(Organization.id == org_id).with_for_update()).scalar_one_or_none()
    if org is None:
        raise not_found("organization")
    org.approved = True
    org.suspension_reason = None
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
    if m.user_id == p.user_id:
        from ..errors import forbidden
        raise forbidden("Another administrator must approve your membership.")
    m.status = "approved"
    m.approved_by = p.user_id
    audit(db, p.user_id, "membership.approve", "membership", m.id, role=m.role)
    return m


def dashboard(db: Session, p: Principal, hours: int | None):
    """Incident indicators use the arrival cohort. Resource balances use current operational scope."""
    report = analytics(db, p, hours)
    report.pop("delivered_units")  # Older clients use this legacy field. Dashboard totals are unit-specific.
    now = report["generated_at"]
    stock = {}
    batches = db.execute(select(Lot, Item).join(Item, Item.id == Lot.item_id)
                         .join(Warehouse, Warehouse.id == Lot.warehouse_id)
                         .where(Warehouse.id.in_(p.warehouse_ids)).order_by(Item.code, Lot.id))
    sites = select(Warehouse.id).where(Warehouse.id.in_(p.warehouse_ids))

    def inventory_row(item):
        return stock.setdefault(item.id, dict(item=item.name, item_ar=item.name_ar, unit=item.unit,
                                               available=0, reserved=0, quarantined=0, expired=0,
                                               expires_soon=0, in_transit=0))

    for lot, item in batches:
        row = inventory_row(item)
        if lot.quarantined:
            row["quarantined"] += lot.on_hand
        elif lot.expires_at and lot.expires_at <= now:
            row["expired"] += lot.on_hand
        else:
            row["reserved"] += lot.reserved
            row["available"] += lot.on_hand - lot.reserved
            if lot.expires_at and lot.expires_at <= now + timedelta(days=7):
                row["expires_soon"] += lot.on_hand
    transit = Transfer.dispatched - Transfer.received - Transfer.lost
    for item, count in db.execute(select(Item, func.sum(transit)).join(Transfer, Transfer.item_id == Item.id)
                                  .where((Transfer.source_wh.in_(sites) | Transfer.destination_wh.in_(sites)), transit > 0)
                                  .group_by(Item.id)):
        inventory_row(item)["in_transit"] += int(count)
    active = select(func.count(Task.id)).where(Task.assignee_id == Volunteer.id,
                                                Task.state.in_(ACTIVE_TASK_STATES)).correlate(Volunteer).scalar_subquery()
    available = db.scalar(select(func.count(Volunteer.id)).join(User, User.id == Volunteer.user_id)
                          .join(Membership, (Membership.user_id == User.id) & (Membership.org_id == Volunteer.org_id))
                          .where(User.status == "active", Membership.status == "approved",
                                 Volunteer.org_id.in_(p.coordinator_orgs), Volunteer.available, (Volunteer.available_from.is_(None) | (Volunteer.available_from <= now)),
                                 (Volunteer.available_until.is_(None) | (Volunteer.available_until > now)), Volunteer.capacity > active))
    reached = select(Incident.family_id).join(Need, Need.incident_id == Incident.id).join(
        Delivery, Delivery.need_id == Need.id).where(Incident.family_id == Family.id).group_by(Incident.family_id, Need.item_id)
    reached = reached.having(func.sum(Delivery.quantity)>0).correlate(Family).exists()
    registered = select(func.count(Family.id)).where(Family.org_id.in_(p.coordinator_orgs), Family.merged_into.is_(None))
    verified = registered.where(Family.verified_at.is_not(None))
    return {**report, "arrival_window_hours": hours, "inventory": list(stock.values()),
            "registered_households": db.scalar(registered), "reached_households": db.scalar(registered.where(reached)),
            "available_volunteers": available, "verified_households": db.scalar(verified),
            "unreached_households": db.scalar(verified.where(~reached))}
