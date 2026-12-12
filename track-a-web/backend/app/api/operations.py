"""In-app activity, warehouse limits and location. Every query checks current resource scopes."""

from datetime import timedelta
from uuid import UUID
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import invalid, not_found
from ..models import (
    AuditEvent,
    Donation,
    Incident,
    Item,
    Lot,
    Membership,
    NotificationRead,
    Reservation,
    ReservationRequest,
    StockAlertState,
    StockThreshold,
    Task,
    Transfer,
    Volunteer,
    Warehouse,
    utcnow,
)
from ..schemas import ReasonIn, Strict
from ..services.auth import Principal, visible_incident_filter
from ..services.common import audit, bump, check_version
from ..services.ledger import lot_available
from .deps import principal, tx

router = APIRouter(tags=["operations"])


def visible_events(p):
    event = AuditEvent

    def resources(kind, ids):
        return and_(event.object_type == kind, event.object_id.in_(ids))

    cases = select(Incident.id).where(visible_incident_filter(p))
    donations = select(Donation.id).where(
        or_(
            Donation.donor_id == p.user_id,
            Donation.org_id.in_(p.coordinator_orgs),
            Donation.warehouse_id.in_(p.warehouse_ids),
        )
    )
    tasks = select(Task.id).where(
        or_(
            Task.incident_id.in_(cases),
            and_(Task.assignee_id.is_not(None), Task.assignee_id == p.volunteer_id),
        )
    )
    transfers = select(Transfer.id).where(
        or_(
            Transfer.source_wh.in_(p.warehouse_ids),
            Transfer.destination_wh.in_(p.warehouse_ids),
        )
    )
    members = select(Membership.id).where(
        or_(Membership.user_id == p.user_id, Membership.org_id.in_(p.coordinator_orgs))
    )
    volunteers = select(Volunteer.id).where(
        or_(Volunteer.user_id == p.user_id, Volunteer.org_id.in_(p.coordinator_orgs))
    )
    reservations = (
        select(Reservation.id).join(Lot).where(Lot.warehouse_id.in_(p.warehouse_ids))
    )
    requests = select(ReservationRequest.id).where(
        or_(
            ReservationRequest.warehouse_id.in_(p.warehouse_ids),
            ReservationRequest.requested_by == p.user_id,
        )
    )
    return or_(
        resources("stock_request", requests),
        and_(
            event.object_type == "warehouse",
            event.object_id.in_(p.warehouse_ids),
            event.action.in_(
                [
                    "stock.shortage",
                    "stock.surplus",
                    "stock.expired",
                    "stock.expires_soon",
                ]
            ),
        ),
        resources("donation", donations),
        resources("task", tasks),
        resources("transfer", transfers),
        resources("membership", members),
        resources("reservation", reservations),
        and_(
            resources("incident", cases),
            event.action.in_(
                [
                    "intake.web",
                    "intake.field",
                    "mesh.created",
                    "mesh.cancel_review",
                    "incident.cancel_confirm",
                ]
            ),
        ),
        and_(
            resources("volunteer", volunteers),
            event.action.in_(["qualification.submit", "volunteer.verify_skill"]),
        ),
        and_(
            event.object_type == "organization",
            or_(
                p.is_admin,
                event.object_id.in_(p.coordinator_orgs),
                event.actor_id == p.user_id,
            ),
            event.action.in_(
                [
                    "organization.apply",
                    "organization.reject",
                    "organization.approve",
                    "organization.suspend",
                    "volunteer.apply",
                ]
            ),
        ),
    )


@router.get("/notifications")
def notifications(
    offset: int = Query(0, ge=0),
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    if p.warehouse_ids:
        with tx(db):
            for wid in sorted(p.warehouse_ids):
                refresh_stock_alerts(db, wid)
    rows = db.execute(
        select(AuditEvent, NotificationRead.read_at)
        .outerjoin(
            NotificationRead,
            and_(
                NotificationRead.event_id == AuditEvent.id,
                NotificationRead.user_id == p.user_id,
            ),
        )
        .where(visible_events(p))
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id)
        .limit(26)
        .offset(offset)
    ).all()
    return {
        "items": [
            {
                "id": e.id,
                "kind": e.object_type,
                "action": e.action,
                "at": e.created_at,
                "read_at": at,
            }
            for e, at in rows[:25]
        ],
        "more": len(rows) > 25,
    }


@router.post("/notifications/{eid}/acknowledge")
def acknowledge(
    eid: UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)
):
    with tx(db):
        if not db.scalar(
            select(AuditEvent.id).where(AuditEvent.id == eid, visible_events(p))
        ):
            raise not_found("notification")
        db.execute(
            insert(NotificationRead)
            .values(user_id=p.user_id, event_id=eid)
            .on_conflict_do_nothing()
        )
        return {"read": True}


class Threshold(Strict):
    item_id: UUID
    minimum: int = Field(ge=0, le=1_000_000)
    maximum: int = Field(ge=0, le=1_000_000)


@router.put("/warehouses/{wid}/threshold")
def threshold(
    wid: UUID,
    data: Threshold,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    p.require_stock(wid)
    with tx(db):
        if not db.get(Item, data.item_id) or data.maximum < data.minimum:
            raise invalid(
                "Select a product and a maximum at least as large as the minimum."
            )
        values = {"minimum": data.minimum, "maximum": data.maximum}
        db.execute(
            insert(StockThreshold)
            .values(warehouse_id=wid, item_id=data.item_id, **values)
            .on_conflict_do_update(
                index_elements=["warehouse_id", "item_id"], set_=values
            )
        )
        audit(
            db,
            p.user_id,
            "stock.threshold",
            "warehouse",
            wid,
            item_id=data.item_id,
            **values,
        )
        return values


@router.get("/warehouses/{wid}/alerts")
def alerts(wid: UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_stock(wid)
    with tx(db):
        return refresh_stock_alerts(db, wid)


def refresh_stock_alerts(db, wid):
    # The warehouse row serializes change detection across dashboard and notification polls.
    db.get(Warehouse, wid, with_for_update=True)
    balances, result = {}, []
    now = utcnow()
    for lot, item in db.execute(
        select(Lot, Item).join(Item).where(Lot.warehouse_id == wid)
    ):
        balances[item.id] = balances.get(item.id, 0) + lot_available(lot, now)
        if lot.on_hand and lot.expires_at and lot.expires_at <= now + timedelta(days=7):
            result.append(
                {
                    "item": item.name,
                    "item_ar": item.name_ar,
                    "unit": item.unit,
                    "kind": "expired" if lot.expires_at <= now else "expires_soon",
                    "quantity": lot.on_hand,
                    "subject": lot.id,
                    "batch": lot.id,
                }
            )
    for limit, item in db.execute(
        select(StockThreshold, Item)
        .join(Item)
        .where(StockThreshold.warehouse_id == wid)
    ):
        qty = balances.get(item.id, 0)
        if qty < limit.minimum or qty > limit.maximum:
            result.append(
                {
                    "item": item.name,
                    "item_ar": item.name_ar,
                    "unit": item.unit,
                    "quantity": qty,
                    "subject": item.id,
                    "kind": "shortage" if qty < limit.minimum else "surplus",
                    "threshold": limit.minimum
                    if qty < limit.minimum
                    else limit.maximum,
                }
            )
    current = {(r["subject"], r["kind"]): r for r in result}
    previous = {
        (r.subject_id, r.kind): r
        for r in db.scalars(
            select(StockAlertState).where(StockAlertState.warehouse_id == wid)
        )
    }
    for subject, kind in current.keys() - previous.keys():
        db.add(StockAlertState(warehouse_id=wid, subject_id=subject, kind=kind))
        audit(
            db,
            None,
            "stock." + kind,
            "warehouse",
            wid,
            subject=subject,
            quantity=current[subject, kind]["quantity"],
        )
    for key in previous.keys() - current.keys():
        db.delete(previous[key])
    return result


class SiteDetails(Strict):
    operational_status: Literal["unknown", "open", "limited", "closed"] | None = None
    capacity_note: str | None = Field(None, max_length=200)
    expected_version: int = Field(ge=1)
    address: str = Field(max_length=240)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


@router.patch("/warehouses/{wid}/location")
def set_location(
    wid: UUID,
    data: SiteDetails,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    p.require_stock(wid)
    with tx(db):
        row = db.get(Warehouse, wid, with_for_update=True)
        check_version(row, data.expected_version)
        if (data.latitude is None) != (data.longitude is None):
            raise invalid("Provide both coordinates, or clear both.")
        if data.operational_status is not None:
            row.operational_status = data.operational_status
        if "capacity_note" in data.model_fields_set:
            row.capacity_note = data.capacity_note
        row.address, row.latitude, row.longitude = (
            data.address,
            data.latitude,
            data.longitude,
        )
        bump(row)
        audit(
            db, p.user_id, "warehouse.location", "warehouse", wid, version=row.version
        )
        return {"version": row.version}


@router.get("/geography")
def geography(
    org_id: UUID | None = None,
    area_id: UUID | None = None,
    kind: str = Query(
        "case", pattern="^(case|warehouse|volunteer|mission|household|area)$"
    ),
    offset: int = Query(0, ge=0),
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    from ..models import Area, Family, User
    from ..services.people import position_for

    p = p.coordinator_scope(db, org_id)
    # Each row uses its own reported coordinates. A missing fix stays null in the list.
    if kind in ("case", "mission"):
        q = select(Incident).where(visible_incident_filter(p))
        if kind == "mission":
            q = q.join(Task, Task.incident_id == Incident.id).add_columns(Task)
        if area_id:
            q = q.where(Incident.area_id == area_id)
        result = [
            {
                "id": (row[1].id if kind == "mission" else inc.id),
                "label": inc.public_ref,
                "type": inc.type,
                "severity": inc.reviewed_severity or inc.reported_severity,
                "reviewed": inc.reviewed_severity is not None,
                "submitted": inc.source_created_at or inc.arrived_at,
                "landmark": inc.landmark,
                "quality": inc.location_quality,
                "area_id": inc.area_id,
                "latitude": inc.lat,
                "longitude": inc.lon,
                "accuracy": inc.accuracy_m,
                "at": inc.fix_at,
                "state": row[1].state if kind == "mission" else inc.state,
            }
            for row in db.execute(
                q.order_by(Incident.id, *([Task.id] if kind == "mission" else []))
                .limit(101)
                .offset(offset)
            )
            for inc in [row[0]]
        ]
        if kind == "case" and result:
            from ..models import ACTIVE_TASK_STATES, Need

            by_id = {row["id"]: row for row in result}
            for row in result:
                row.update(categories=[], missions=0, assigned=False)
            for iid, category in db.execute(select(Need.incident_id, Need.category).where(
                    Need.incident_id.in_(by_id), Need.review_status != "rejected").distinct()):
                by_id[iid]["categories"].append(category)
            for iid, role in db.execute(select(Task.incident_id, Task.role).where(
                    Task.incident_id.in_(by_id), Task.state.in_(ACTIVE_TASK_STATES))):
                by_id[iid]["missions"] += 1
                if role == "primary":
                    by_id[iid]["assigned"] = True
    elif kind == "volunteer":
        q = (
            select(Volunteer, User.display_name)
            .join(User, User.id == Volunteer.user_id)
            .join(
                Membership,
                and_(
                    Membership.user_id == Volunteer.user_id,
                    Membership.org_id == Volunteer.org_id,
                ),
            )
            .where(
                Volunteer.org_id.in_(p.coordinator_orgs),
                Membership.status == "approved",
                User.status == "active",
                Volunteer.available,
            )
        )
        if area_id:
            q = q.where(Volunteer.area_id == area_id)
        now = utcnow()
        q = q.where(
            or_(Volunteer.available_from.is_(None), Volunteer.available_from <= now),
            or_(Volunteer.available_until.is_(None), Volunteer.available_until > now),
        )
        result = [
            {
                "id": v.id,
                "label": name,
                "area_id": v.area_id,
                "latitude": pos.get("lat"),
                "longitude": pos.get("lon"),
                "accuracy": None,
                "at": pos.get("at"),
                "state": pos["status"],
            }
            for v, name in db.execute(
                q.order_by(Volunteer.id).limit(101).offset(offset)
            )
            for pos in [position_for(v)]
        ]
    else:
        if kind == "warehouse":
            model = Warehouse
            scope = Warehouse.org_id.in_(p.coordinator_orgs)
        elif kind == "household":
            model = Family
            scope = and_(
                Family.org_id.in_(p.coordinator_orgs), Family.merged_into.is_(None)
            )
        else:
            model = Area
            scope = Area.id.in_(
                select(Incident.area_id).where(visible_incident_filter(p))
            )
        q = select(model).where(scope)
        if area_id:
            q = q.where((model.id if kind == "area" else model.area_id) == area_id)
        result = [
            {
                "id": r.id,
                "label": r.opaque_ref if kind == "household" else r.name,
                "area_id": r.id if kind == "area" else r.area_id,
                "latitude": getattr(r, "latitude", None),
                "longitude": getattr(r, "longitude", None),
                "accuracy": None,
                "at": None,
                "state": None,
            }
            for r in db.scalars(q.order_by(model.id).limit(101).offset(offset))
        ]
        if kind in ("area", "household") and result:
            # A collective assessment can locate an area. An individual household fix cannot.
            subject = Incident.area_id if kind == "area" else Incident.family_id
            lookup = {row["id"]: row for row in result}
            observations = select(Incident).where(
                visible_incident_filter(p),
                Incident.source == "FIELD",
                Incident.lat.is_not(None),
                subject.in_(lookup),
            )
            if kind == "area":
                observations = observations.where(Incident.family_id.is_(None))
            observations = observations.distinct(subject).order_by(
                subject, Incident.fix_at.desc(), Incident.id
            )
            for obs in db.scalars(observations):
                row = lookup[obs.area_id if kind == "area" else obs.family_id]
                row.update(
                    latitude=obs.lat,
                    longitude=obs.lon,
                    accuracy=obs.accuracy_m,
                    at=obs.fix_at,
                )
    return {"items": result[:100], "more": len(result) > 100}


@router.get("/dashboard/operations")
def operational_summary(
    org_id: UUID | None = None,
    area_id: UUID | None = None,
    category: str | None = Query(None, max_length=20),
    hours: int | None = Query(None, ge=1, le=8760),
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    from ..models import ACTIVE_TASK_STATES, Delivery, DonationItem, Need

    p.require_coordinator(org_id)
    orgs = {org_id} if org_id else p.coordinator_orgs
    cases = select(Incident.id).where(visible_incident_filter(p))
    if org_id:
        cases = cases.where(Incident.intake_org_id == org_id)
    if area_id:
        cases = cases.where(Incident.area_id == area_id)
    if hours:
        cases = cases.where(Incident.arrived_at >= utcnow() - timedelta(hours=hours))
    if category:
        cases = cases.where(
            Incident.id.in_(select(Need.incident_id).where(Need.category == category))
        )
    active = Task.state.in_(ACTIVE_TASK_STATES)
    task_counts = db.execute(
        select(
            func.count(Task.id).filter(active),
            func.count(Task.id).filter(Task.state == "done"),
            func.count(func.distinct(Task.assignee_id)).filter(active),
        ).where(Task.incident_id.in_(cases))
    ).one()
    opened = Incident.state.not_in(["CANCELLED", "RESOLVED"])
    case_counts = db.execute(
        select(
            func.count(Incident.id).filter(and_(opened, Incident.type == "SOS")),
            func.count(Incident.id).filter(
                and_(
                    opened,
                    func.coalesce(
                        Incident.reviewed_severity, Incident.reported_severity
                    )
                    == "critical",
                )
            ),
            func.count(Incident.id).filter(
                and_(
                    opened,
                    ~Incident.id.in_(
                        select(Task.incident_id).where(active, Task.role == "primary")
                    ),
                )
            ),
        ).where(Incident.id.in_(cases))
    ).one()

    # One first human acceptance and one first positive delivery per case.
    def mean_delay(firsts):
        first = firsts.subquery()
        return db.scalar(
            select(
                func.avg(func.extract("epoch", first.c.at - Incident.arrived_at)) / 60
            )
            .join_from(Incident, first, first.c.case_id == Incident.id)
            .where(Incident.id.in_(cases))
        )

    response = mean_delay(
        select(
            Task.incident_id.label("case_id"), func.min(Task.accepted_at).label("at")
        )
        .where(Task.accepted_at.is_not(None))
        .group_by(Task.incident_id)
    )
    delivery = mean_delay(
        select(
            Need.incident_id.label("case_id"), func.min(Delivery.created_at).label("at")
        )
        .join(Delivery, Delivery.need_id == Need.id)
        .where(Delivery.quantity > 0)
        .group_by(Need.incident_id)
    )
    offers = select(Donation.id).where(Donation.org_id.in_(orgs))
    if hours:
        offers = offers.where(Donation.created_at >= utcnow() - timedelta(hours=hours))
    if area_id:
        offers = offers.where(
            Donation.warehouse_id.in_(
                select(Warehouse.id).where(Warehouse.area_id == area_id)
            )
        )
    products = select(Item.id)
    if category:
        products = products.where(Item.category == category)
        offers = offers.where(
            Donation.id.in_(
                select(DonationItem.donation_id).where(
                    DonationItem.item_id.in_(products)
                )
            )
        )
    received = db.execute(
        select(
            Item.name,
            Item.name_ar,
            Item.unit,
            func.sum(DonationItem.received),
            func.sum(DonationItem.accepted),
        )
        .join(DonationItem, DonationItem.item_id == Item.id)
        .where(
            DonationItem.donation_id.in_(offers),
            Item.id.in_(products),
            DonationItem.received > 0,
        )
        .group_by(Item.id)
        .order_by(Item.name)
    )
    sites = select(Warehouse.id).where(
        Warehouse.id.in_(p.warehouse_ids), Warehouse.org_id.in_(orgs)
    )
    if area_id:
        sites = sites.where(Warehouse.area_id == area_id)
    pending = db.scalar(
        select(func.count(Transfer.id)).where(
            or_(Transfer.source_wh.in_(sites), Transfer.destination_wh.in_(sites)),
            Transfer.item_id.in_(products),
            Transfer.state.in_(
                [
                    "requested",
                    "awaiting_destination",
                    "reserved",
                    "dispatched",
                    "partially_received",
                    "discrepancy",
                ]
            ),
        )
    )
    return {
        "sos": case_counts[0],
        "critical": case_counts[1],
        "unassigned": case_counts[2],
        "active_missions": task_counts[0],
        "completed_missions": task_counts[1],
        "assigned_volunteers": task_counts[2],
        "response_minutes": None if response is None else round(float(response), 1),
        "delivery_minutes": None if delivery is None else round(float(delivery), 1),
        "pending_transfers": pending,
        "stocked_offers": db.scalar(
            select(func.count(Donation.id)).where(
                Donation.id.in_(offers), Donation.status == "STOCKED"
            )
        ),
        "received": [
            {
                "item": name,
                "item_ar": arabic,
                "unit": unit,
                "received": r,
                "accepted": a,
            }
            for name, arabic, unit, r, a in received
        ],
    }


@router.post("/incidents/{iid}/missions/{tid}/cancel")
def cancel_mission(
    iid: UUID,
    tid: UUID,
    data: ReasonIn,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    from ..models import ACTIVE_TASK_STATES
    from ..services.auth import require_incident_coordinator
    from ..services.incidents import lock_incident, touch

    with tx(db):
        case = lock_incident(db, iid)
        require_incident_coordinator(db, p, case)
        task = db.get(Task, tid, with_for_update=True)
        if not task or task.incident_id != iid:
            raise not_found("mission")
        check_version(task, data.expected_version)
        if task.state not in (*ACTIVE_TASK_STATES, "proposed"):
            raise invalid("Only a proposed or active mission can be cancelled.")
        if (
            task.role == "primary"
            and task.state != "proposed"
            and case.state not in ("RESOLVED", "CANCELLED")
        ):
            case.state = "TRIAGED"
            case.needs_review = True
        if not data.reason.strip():
            raise invalid("Record the reason for cancellation.")
        task.state, task.reason, task.updated_at = "cancelled", data.reason, utcnow()
        bump(task)
        touch(db, case, "mission_cancelled")
        audit(
            db,
            p.user_id,
            "mission.cancel",
            "task",
            tid,
            incident_id=iid,
            reason=data.reason,
            version=task.version,
        )
        return {"id": tid, "state": task.state, "version": task.version}


class MissionProposal(Strict):
    expected_version: int = Field(ge=1)
    need_id: UUID | None = None
    skill: str = Field(min_length=1, max_length=40)
    role: str = Field(pattern="^(primary|support)$")
    reason: str = Field(min_length=1, max_length=300, pattern=r"\S")


@router.post("/incidents/{iid}/mission-proposals", status_code=201)
def propose_mission(
    iid: UUID,
    data: MissionProposal,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    from ..models import Need
    from ..services.auth import require_incident_coordinator
    from ..services.incidents import lock_incident
    from ..services.people import SKILLS

    with tx(db):
        incident = lock_incident(db, iid)
        require_incident_coordinator(db, p, incident)
        check_version(incident, data.expected_version)
        if (
            incident.state in ("RESOLVED", "CANCELLED")
            or incident.cancellation_status != "none"
        ):
            raise invalid("This case is closed or awaiting cancellation review.")
        need = db.get(Need, data.need_id) if data.need_id else None
        if data.skill not in SKILLS or (
            data.need_id and (not need or need.incident_id != iid)
        ):
            raise invalid("Select a supported skill and a need belonging to this case.")
        task = Task(
            incident_id=iid,
            need_id=data.need_id,
            skill=data.skill,
            state="proposed",
            role=data.role,
            kind="service" if need and need.kind != "goods" else "delivery",
            created_by=p.user_id,
            reason=data.reason,
        )
        db.add(task)
        db.flush()
        bump(incident)
        audit(
            db,
            p.user_id,
            "mission.propose",
            "task",
            task.id,
            incident_id=iid,
            reason=data.reason,
        )
        return {"id": task.id, "state": task.state}


class RequestStock(Strict):
    warehouse_id: UUID
    quantity: int = Field(gt=0, le=1_000_000)


class StockDecision(Strict):
    lot_id: UUID | None = None
    reason: str = Field(default="", max_length=300)


from .logistics import OperationKey


@router.get("/stock-request-sites")
def request_sites(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_coordinator()
    return [
        {"id": w.id, "name": w.name}
        for w in db.scalars(
            select(Warehouse)
            .where(Warehouse.org_id.in_(p.coordinator_orgs))
            .order_by(Warehouse.name)
        )
    ]


@router.post("/needs/{nid}/stock-requests", status_code=201)
def request_stock(
    nid: UUID,
    data: RequestStock,
    key: OperationKey,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    from ..models import Need
    from ..services.auth import require_incident_coordinator
    from ..services.logistics import once

    with tx(db):
        need = db.get(Need, nid)
        if not need:
            raise not_found("need")
        case = db.get(Incident, need.incident_id)
        require_incident_coordinator(db, p, case)
        site = db.get(Warehouse, data.warehouse_id)
        if not site or site.org_id not in p.coordinator_orgs:
            raise not_found("warehouse")

        def apply():
            if (
                not need.item_id
                or need.review_status != "confirmed"
                or not need.quantity
                or case.state in ("RESOLVED", "CANCELLED")
                or case.cancellation_status != "none"
            ):
                raise invalid(
                    "Request stock for a confirmed, quantified need on an open case."
                )
            row = ReservationRequest(
                need_id=nid,
                item_id=need.item_id,
                warehouse_id=site.id,
                quantity=data.quantity,
                requested_by=p.user_id,
            )
            db.add(row)
            db.flush()
            audit(
                db,
                p.user_id,
                "reservation.request",
                "stock_request",
                row.id,
                incident_id=case.id,
            )
            return {"id": str(row.id), "status": row.status}

        return once(
            db, p, key, "reservation.request", {"need": nid, **data.model_dump()}, apply
        )


@router.get("/stock-requests")
def stock_requests(
    need_id: UUID | None = None,
    warehouse_id: UUID | None = None,
    offset: int = Query(0, ge=0),
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    from ..models import Need
    from ..services.auth import require_incident_coordinator

    q = select(ReservationRequest, Item).join(
        Item, Item.id == ReservationRequest.item_id
    )
    if need_id:
        need = db.get(Need, need_id)
        if not need:
            raise not_found("need")
        require_incident_coordinator(db, p, db.get(Incident, need.incident_id))
        q = q.where(ReservationRequest.need_id == need_id)
    else:
        p.require_stock(warehouse_id)
        q = q.where(
            ReservationRequest.warehouse_id.in_(
                [warehouse_id] if warehouse_id else p.warehouse_ids
            )
        )
    return [
        {
            "id": r.id,
            "item": i.name,
            "item_ar": i.name_ar,
            "item_id": i.id,
            "quantity": r.quantity,
            "unit": i.unit,
            "status": r.status,
            "warehouse_id": r.warehouse_id,
            "reason": r.reason,
        }
        for r, i in db.execute(
            q.order_by(ReservationRequest.created_at.desc(), ReservationRequest.id)
            .limit(25)
            .offset(offset)
        )
    ]


@router.post("/stock-requests/{rid}/{action}")
def decide_stock(
    rid: UUID,
    action: str,
    data: StockDecision,
    key: OperationKey,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    from ..models import User
    from ..services.auth import load_principal
    from ..services.inventory import manual_reserve
    from ..services.logistics import once
    from ..errors import conflict

    with tx(db):
        row = db.get(ReservationRequest, rid, with_for_update=True)
        if not row or action not in ("approve", "reject", "cancel"):
            raise not_found("reservation request")
        if action == "cancel":
            if row.requested_by != p.user_id:
                raise not_found("reservation request")
        else:
            p.require_stock(row.warehouse_id)

        def apply():
            if row.status != "pending":
                raise conflict(
                    "already_decided", "This request already has a decision."
                )
            if action == "approve":
                lot = db.get(Lot, data.lot_id) if data.lot_id else None
                user = db.get(User, row.requested_by)
                if (
                    not lot
                    or lot.warehouse_id != row.warehouse_id
                    or lot.item_id != row.item_id
                    or user.status != "active"
                ):
                    raise invalid(
                        "An active requester and matching source batch are required."
                    )
                requester = load_principal(db, user)
                requester.require_coordinator(
                    db.get(Warehouse, row.warehouse_id).org_id
                )
                result = manual_reserve(
                    db,
                    p,
                    row.need_id,
                    lot.id,
                    row.quantity,
                    data.reason,
                    requester=requester,
                )
                row.reservation_id = result["reservation_id"]
                row.status = "approved"
            else:
                if not data.reason.strip():
                    raise invalid("A reason is required.")
                row.status = "rejected" if action == "reject" else "cancelled"
            row.reason, row.decided_by = data.reason, p.user_id
            audit(
                db,
                p.user_id,
                "reservation." + row.status,
                "stock_request",
                row.id,
                reason=data.reason,
            )
            return {"id": str(rid), "status": row.status}

        return once(
            db, p, key, "reservation." + action, {"id": rid, **data.model_dump()}, apply
        )
