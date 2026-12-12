"""Physical offers and handover. Stock is posted only after a recorded inspection."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import conflict, forbidden, invalid, not_found
from ..models import (
    Donation,
    DonationEvent,
    DonationItem,
    Item,
    Organization,
    VolunteerSkill,
    Warehouse,
    utcnow,
)
from ..schemas import LotIn, Strict
from ..services.auth import Principal
from ..services.common import audit, bump, check_version
from ..services.inventory import create_lot
from ..services.logistics import once
from .deps import principal, tx
from .logistics import OperationKey

router = APIRouter(prefix="/donations", tags=["donations"])


class OfferLine(Strict):
    item_id: UUID
    quantity: int = Field(gt=0, le=1_000_000)
    condition: Literal["new", "used_good", "damaged"]
    expires_at: AwareDatetime | None = None
    batch: str = Field(default="", max_length=80)


class Offer(Strict):
    org_id: UUID | None = None
    method: Literal["pickup", "dropoff"]
    location: str = Field(min_length=1, max_length=240, pattern=r"\S")
    availability: str = Field(min_length=1, max_length=160, pattern=r"\S")
    notes: str = Field(default="", max_length=500)
    items: list[OfferLine] = Field(min_length=1, max_length=30)


class Decision(Strict):
    expected_version: int = Field(ge=1)
    warehouse_id: UUID | None = None
    quantities: dict[UUID, int] = Field(default_factory=dict, max_length=30)
    note: str = Field(default="", max_length=300)


# The source of each decision must have the appropriate authority at the time of the request.
TRANSITIONS = {
    "review": ("coordinator", {"SUBMITTED"}, "UNDER_REVIEW"),
    "accept": ("coordinator", {"UNDER_REVIEW"}, "ACCEPTED"),
    "reject": ("coordinator", {"SUBMITTED", "UNDER_REVIEW"}, "REJECTED"),
    "arrange": ("coordinator", {"ACCEPTED"}, "AWAITING_HANDOVER"),
    "cancel": (
        "donor",
        {"SUBMITTED", "UNDER_REVIEW", "ACCEPTED", "AWAITING_HANDOVER"},
        "CANCELLED",
    ),
    "receive": ("warehouse", {"AWAITING_HANDOVER", "PARTIALLY_RECEIVED"}, "RECEIVED"),
    "inspect": (
        "warehouse",
        {"RECEIVED", "PARTIALLY_RECEIVED", "INSPECTED", "PARTIALLY_ACCEPTED"},
        "INSPECTED",
    ),
    "stock": ("warehouse", {"INSPECTED", "PARTIALLY_ACCEPTED"}, "STOCKED"),
}


def allowed(p, row, role):
    if role == "donor":
        return row.donor_id == p.user_id
    if role == "coordinator":
        return row.org_id in p.coordinator_orgs
    return row.warehouse_id in p.warehouse_ids


def record(db, p, row, note="", quantities=None):
    db.add(
        DonationEvent(
            donation_id=row.id,
            actor_id=p.user_id,
            status=row.status,
            note=note,
            quantities={str(k): v for k, v in (quantities or {}).items()},
        )
    )
    audit(
        db,
        p.user_id,
        "donation." + row.status.lower(),
        "donation",
        row.id,
        version=row.version,
    )


@router.post("", status_code=201)
def submit(
    data: Offer,
    key: OperationKey,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    with tx(db):
        org_id = data.org_id or db.scalar(
            select(Organization.id).where(Organization.is_default_intake.is_(True))
        )
        org = db.get(Organization, org_id) if org_id else None
        if not org or not org.approved:
            raise invalid("Select an active receiving association.")

        def apply():
            row = Donation(
                donor_id=p.user_id,
                org_id=org.id,
                method=data.method,
                location=data.location,
                availability=data.availability,
                notes=data.notes,
            )
            db.add(row)
            db.flush()
            for line in data.items:
                if not db.get(Item, line.item_id):
                    raise invalid("Unknown catalogue product.")
                db.add(
                    DonationItem(
                        donation_id=row.id,
                        offered=line.quantity,
                        **line.model_dump(exclude={"quantity"}),
                    )
                )
            record(db, p, row)
            return {"id": str(row.id), "status": row.status, "version": row.version}

        return once(db, p, key, "donation.submit", data.model_dump(mode="json"), apply)


def lines(db, row):
    return db.execute(
        select(DonationItem, Item)
        .join(Item, Item.id == DonationItem.item_id)
        .where(DonationItem.donation_id == row.id)
        .order_by(DonationItem.id)
    ).all()


@router.get("")
def offers(
    view: Literal["mine", "incoming"] = "mine",
    org_id: UUID | None = None,
    warehouse_id: UUID | None = None,
    queue: Literal["review", "inspection"] | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    scope = (
        Donation.donor_id == p.user_id
        if view == "mine"
        else or_(
            Donation.org_id.in_(p.coordinator_orgs),
            Donation.warehouse_id.in_(p.warehouse_ids),
        )
    )
    if org_id:
        scope = scope & (Donation.org_id == org_id)
    if warehouse_id:
        scope = scope & (Donation.warehouse_id == warehouse_id)
    if queue:
        states = ("SUBMITTED", "UNDER_REVIEW") if queue == "review" else ("RECEIVED", "PARTIALLY_RECEIVED")
        scope = scope & Donation.status.in_(states)
    rows = db.scalars(
        select(Donation)
        .where(scope)
        .order_by(Donation.created_at.desc(), Donation.id)
        .limit(limit)
        .offset(offset)
    )
    results = []
    for row in rows:
        results.append(
            {
                "id": row.id,
                "org_id": row.org_id,
                "warehouse_id": row.warehouse_id,
                "version": row.version,
                "created_at": row.created_at,
                "status": row.status,
                "method": row.method,
                "location": row.location,
                "availability": row.availability,
                "notes": row.notes,
                "actions": [
                    action
                    for action, (role, states, _) in TRANSITIONS.items()
                    if row.status in states and allowed(p, row, role)
                ],
                "items": [
                    {
                        "id": line.id,
                        "name": item.name,
                        "name_ar": item.name_ar,
                        "unit": item.unit,
                        "category": item.category,
                        "offered": line.offered,
                        "received": line.received,
                        "accepted": line.accepted,
                        "condition": line.condition,
                        "expires_at": line.expires_at,
                        "batch": line.batch,
                        "lot_id": line.lot_id,
                    }
                    for line, item in lines(db, row)
                ],
                "history": [
                    {
                        "at": ev.created_at,
                        "status": ev.status,
                        "note": ev.note,
                        "quantities": ev.quantities,
                    }
                    for ev in db.scalars(
                        select(DonationEvent)
                        .where(DonationEvent.donation_id == row.id)
                        .order_by(DonationEvent.created_at, DonationEvent.id)
                    )
                ],
            }
        )
    return {
        "items": results,
        "total": db.scalar(select(func.count(Donation.id)).where(scope)),
    }


def check_usable(db, p, row, line, product, inspecting):
    if line.condition == "damaged" or (line.expires_at and line.expires_at <= utcnow()):
        raise invalid("Expired or damaged goods cannot be stocked.")
    if product.category == "health":
        if not line.expires_at or not line.batch.strip() or line.condition != "new":
            raise invalid(
                "Medical supplies require new condition, an expiry date and a traceable batch."
            )
        if inspecting and (
            p.user_id == row.donor_id
            or not db.scalar(
                select(VolunteerSkill.verified).where(
                    VolunteerSkill.volunteer_id == p.volunteer_id,
                    VolunteerSkill.skill == "medical",
                )
            )
        ):
            raise forbidden(
                "An independent, medically verified warehouse inspector must accept these supplies."
            )


@router.post("/{did}/{action}")
def decide(
    did: UUID,
    action: Literal[
        "review", "accept", "reject", "arrange", "cancel", "receive", "inspect", "stock"
    ],
    data: Decision,
    key: OperationKey,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    with tx(db):
        row = db.get(Donation, did, with_for_update=True)
        role, states, target = TRANSITIONS[action]
        if not row or not allowed(p, row, role):
            raise not_found("donation")

        def apply():
            check_version(row, data.expected_version)
            if row.status not in states:
                raise conflict(
                    "invalid_transition", "This donation is at a different stage."
                )
            status = target
            if action == "accept":
                site = (
                    db.get(Warehouse, data.warehouse_id) if data.warehouse_id else None
                )
                if not site or site.org_id != row.org_id:
                    raise invalid(
                        "Select a warehouse belonging to the receiving association."
                    )
                row.warehouse_id = site.id
            if action in ("reject", "arrange") and not data.note.strip():
                raise invalid("Record the decision or handover arrangements.")
            entries = lines(db, row)
            if action in ("receive", "inspect"):
                if set(data.quantities) != {line.id for line, _ in entries}:
                    raise invalid("Enter the total quantity for each item.")
                for line, product in entries:
                    quantity = data.quantities[line.id]
                    if action == "receive":
                        if not line.received <= quantity <= line.offered:
                            raise invalid(
                                "Receipt totals must be cumulative and within the offered quantity."
                            )
                        line.received = quantity
                    else:
                        if not 0 <= quantity <= line.received:
                            raise invalid(
                                "Accepted quantity exceeds the physical receipt."
                            )
                        if quantity:
                            check_usable(db, p, row, line, product, True)
                        line.accepted = quantity
                if action == "receive":
                    if not any(line.received for line, _ in entries):
                        raise invalid("Record a physical receipt before continuing.")
                    if any(line.received < line.offered for line, _ in entries):
                        status = "PARTIALLY_RECEIVED"
                elif any(line.accepted < line.offered for line, _ in entries):
                    if not data.note.strip():
                        raise invalid(
                            "Record why the remaining items were missing or rejected."
                        )
                    status = (
                        "PARTIALLY_ACCEPTED"
                        if any(line.accepted for line, _ in entries)
                        else "REJECTED"
                    )
            if action == "stock":
                for line, product in entries:
                    if line.accepted:
                        check_usable(db, p, row, line, product, False)
                        line.lot_id = create_lot(
                            db,
                            p,
                            LotIn(
                                warehouse_id=row.warehouse_id,
                                item_id=product.id,
                                quantity=line.accepted,
                                expires_at=line.expires_at,
                            ),
                        ).id
            row.status = status
            bump(row)
            record(db, p, row, data.note, data.quantities)
            return {"id": str(row.id), "status": row.status, "version": row.version}

        return once(
            db,
            p,
            key,
            "donation." + action,
            {"id": str(did), **data.model_dump(mode="json")},
            apply,
        )
