"""Scoped household identity. A QR identifies a record; approved organization scope grants access."""

import base64
import secrets
from uuid import UUID

import qrcode
from qrcode.image.svg import SvgPathImage
from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import conflict, not_found
from ..models import HouseholdMember, Delivery, Family, FamilyGrant, Incident, Item, Need, Organization, utcnow
from ..schemas import Strict
from ..security import digest
from ..services.auth import Principal
from ..services.common import audit, audit_sensitive_read, bump, check_version
from .deps import principal, tx

router = APIRouter(prefix="/families", tags=["households"])


class Version(Strict):
    expected_version: int = Field(ge=1)


class Token(Strict):
    token: str = Field(min_length=32, max_length=128)


class Link(Version):
    destination: UUID
    reason: str = Field(min_length=1, max_length=300, pattern=r"\S")


def family(db, p, family_id, write=False):
    if write:
        p.require_coordinator()
    else:
        p.require_field()
    row = db.get(Family, family_id, with_for_update=write)
    if not row or row.merged_into:
        raise not_found("household")
    if row.org_id not in (p.coordinator_orgs if write else p.coordinator_orgs | p.field_orgs):
        grant = (
            None
            if write
            else db.scalar(
                select(FamilyGrant.org_id).where(
                    FamilyGrant.family_id == row.id, FamilyGrant.org_id.in_(p.coordinator_orgs)
                )
            )
        )
        if grant is None:
            raise not_found("household")
    return row


def view(row, writable=True):
    if not writable:
        return {"id": row.id, "reference": row.opaque_ref, "can_edit": False}
    return {
        "id": row.id,
        "reference": row.opaque_ref,
        "can_edit": True,
        "size": row.household_size,
        "area_id": row.area_id,
        "version": row.version,
        "verified_at": row.verified_at,
    }


@router.post("/qr/lookup")
def lookup(data: Token, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_field()
    ident = db.scalar(select(Family.id).where(Family.qr_digest == digest(data.token)))
    if not ident:
        raise not_found("household")
    row = family(db, p, ident)
    return view(row, row.org_id in p.coordinator_orgs)


@router.post("/{fid}/qr/rotate")
def rotate(fid: UUID, data: Version, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        row = family(db, p, fid, True)
        check_version(row, data.expected_version)
        token = secrets.token_urlsafe(32)
        row.qr_digest = digest(token)
        bump(row)
        audit(db, p.user_id, "family.qr.rotate", "family", fid, version=row.version)
        svg = qrcode.make(token, image_factory=SvgPathImage).to_string()
        return {
            "token": token,
            "version": row.version,
            "image": "data:image/svg+xml;base64," + base64.b64encode(svg).decode(),
        }


@router.get("/{fid}/aid-history")
def history(fid: UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        row = family(db, p, fid)
        audit_sensitive_read(db, p.user_id, "family", row.id)
        return household_history(db, p, row)


def household_history(db, p, row):
    fid = row.id
    # Shared access exposes only cumulative item/unit totals, never another team's incident narratives.
    totals = db.execute(
        select(Item.name, Item.unit, func.sum(Delivery.quantity))
        .select_from(Delivery)
        .join(Need, Need.id == Delivery.need_id)
        .join(Item, Item.id == Need.item_id)
        .join(Incident, Incident.id == Need.incident_id)
        .where(Incident.family_id == fid)
        .group_by(Item.id, Item.name, Item.unit)
        .order_by(Item.name)
        .limit(100)
    )
    from ..services.ledger import quantities_for
    needs = list(db.scalars(select(Need).join(Incident).where(Incident.family_id==fid,Need.review_status=="confirmed")))
    quantities = quantities_for(db,needs)
    outstanding = {}
    for need in needs:
        if need.item_id and need.quantity is not None:
            item = db.get(Item,need.item_id)
            key = (item.name,item.unit)
            outstanding[key] = outstanding.get(key,0) + quantities[need.id].still_needed
    return {
        **view(row, row.org_id in p.coordinator_orgs),
        **({"contact": row.contact, "support": row.support, "assessments": [
            {"reference": obs.public_ref, "recorded_at": obs.arrived_at, "observation": obs.original_text,
             "accessibility": obs.accessibility, "estimated_people": obs.people}
            for obs in db.scalars(select(Incident).where(Incident.family_id == fid,
                Incident.source == "FIELD", Incident.intake_org_id.in_(p.coordinator_orgs | p.field_orgs))
                .order_by(Incident.arrived_at.desc(), Incident.id).limit(25))
        ]} if row.org_id in p.coordinator_orgs | p.field_orgs else {}),
        "remaining":[{"item":name,"unit":unit,"quantity":amount} for (name,unit),amount in outstanding.items() if amount],
        "members":[{"id":m.id,"label":m.label,"support":m.support} for m in db.scalars(
            select(HouseholdMember).where(HouseholdMember.family_id==fid).order_by(HouseholdMember.registered_at))
            ] if row.org_id in p.coordinator_orgs | p.field_orgs else [],
        "delivered": [{"item": i, "unit": u, "quantity": q} for i, u, q in totals],
    }


@router.post("/{fid}/share")
def share(fid: UUID, data: Link, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        row = family(db, p, fid, True)
        check_version(row, data.expected_version)
        org = db.get(Organization, data.destination)
        if not org or not org.approved:
            raise not_found("approved association")
        if not db.get(FamilyGrant, (fid, org.id)):
            db.add(FamilyGrant(family_id=fid, org_id=org.id, granted_by=p.user_id))
            bump(row)
            audit(db, p.user_id, "family.share", "family", fid, reason=data.reason, org_id=org.id)
        return view(row)


@router.post("/{fid}/merge")
def merge(fid: UUID, data: Link, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    if fid == data.destination:
        raise conflict("same_household", "Select two distinct households.")
    with tx(db):
        rows = {i: family(db, p, i, True) for i in sorted((fid, data.destination))}
        alias, canonical = rows[fid], rows[data.destination]
        check_version(alias, data.expected_version)
        # Both canonical records were locked and checked for write access in family() above.
        for inc in db.scalars(
            select(Incident).where(Incident.family_id == fid).order_by(Incident.id).with_for_update()
        ):
            inc.family_id = canonical.id
            inc.needs_review = True
            bump(inc)
        db.execute(update(HouseholdMember).where(HouseholdMember.family_id == fid).values(family_id=canonical.id))
        alias.merged_into, alias.qr_digest = canonical.id, None
        bump(alias)
        bump(canonical)
        audit(db, p.user_id, "family.merge", "family", canonical.id, reason=data.reason, alias_id=fid)
        return view(canonical)


@router.post("/{fid}/verify")
def verify_household(
    fid: UUID, data: Version, p: Principal = Depends(principal), db: Session = Depends(get_db)
):
    with tx(db):
        row = family(db, p, fid, True)
        check_version(row, data.expected_version)
        if row.verified_at is None:
            row.verified_at = utcnow()
            bump(row)
            audit(db, p.user_id, "family.verify", "family", fid, version=row.version)
        return view(row)


class MemberIn(Strict):
    label: str = Field(min_length=1,max_length=80,pattern=r"\S")
    support: str = Field(default="",max_length=160)


@router.post("/{fid}/members",status_code=201)
def register_member(fid:UUID,data:MemberIn,p:Principal=Depends(principal),db:Session=Depends(get_db)):
    with tx(db):
        row = db.get(Family,fid,with_for_update=True)
        if not row or row.merged_into:
            raise not_found("household")
        p.require_field(row.org_id)
        member = HouseholdMember(family_id=fid, registered_by=p.user_id, **data.model_dump())
        db.add(member)
        db.flush()
        bump(row)
        audit(db,p.user_id,"family.member","family",fid,version=row.version)
        return {"id":member.id}
