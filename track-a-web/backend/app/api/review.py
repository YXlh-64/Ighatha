"""Coordinator decisions spanning cases. An invitation only discloses the public case reference."""

from typing import Literal
from uuid import UUID

from pydantic import Field
from fastapi import APIRouter, Depends
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import conflict, not_found, invalid
from ..models import (
    ACTIVE_TASK_STATES,
    Handoff,
    Incident,
    Need,
    NeedSource,
    Organization,
    Task,
    VolunteerSkill,
    Volunteer,
    utcnow,
)
from ..schemas import ReasonIn, Strict
from ..services.auth import Principal, require_incident_coordinator
from ..services.common import audit, bump, check_version
from ..services.incidents import lock_incident, touch
from .deps import principal, tx

router = APIRouter(tags=["coordination"])


class Offer(ReasonIn):
    target_org: UUID


class Source(ReasonIn):
    source_incident: UUID


def handoff_allowed(db, incident):
    if incident.state in ("CANCELLED", "RESOLVED") or incident.cancellation_status != "none":
        raise conflict("case_closed", "Review this case before transferring responsibility.")
    if db.scalar(
        select(Task.id).where(Task.incident_id == incident.id, Task.state.in_(ACTIVE_TASK_STATES)).limit(1)
    ):
        raise conflict("lead_active", "Release the active assignment before changing responsibility.")


@router.post("/incidents/{iid}/handoff", status_code=201)
def offer(iid: UUID, data: Offer, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        inc = lock_incident(db, iid)
        require_incident_coordinator(db, p, inc)
        p.require_coordinator(inc.intake_org_id)
        check_version(inc, data.expected_version)
        handoff_allowed(db, inc)
        target = db.get(Organization, data.target_org)
        if not target or not target.approved or target.id == inc.intake_org_id:
            raise conflict("invalid_target", "Select another approved association.")
        row = Handoff(
            incident_id=iid, source_org=inc.intake_org_id, target_org=target.id, offered_by=p.user_id
        )
        db.add(row)
        db.flush()
        audit(db, p.user_id, "handoff.offer", "handoff", row.id, incident_id=iid, reason=data.reason)
        return {"id": row.id, "state": row.state}


@router.get("/handoffs")
def invitations(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_coordinator()
    rows = db.execute(
        select(Handoff, Incident.public_ref)
        .join(Incident, Incident.id == Handoff.incident_id)
        .where(Handoff.target_org.in_(p.coordinator_orgs), Handoff.state == "pending")
        .order_by(Handoff.created_at, Handoff.id)
        .limit(100)
    )
    return [
        {"id": h.id, "reference": ref, "source_org": h.source_org, "target_org": h.target_org}
        for h, ref in rows
    ]


@router.post("/handoffs/{hid}/{decision}")
def decide(
    hid: UUID,
    decision: Literal["accept", "decline"],
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    with tx(db):
        row = db.get(Handoff, hid, with_for_update=True)
        if not row or row.target_org not in p.coordinator_orgs:
            raise not_found("handoff")
        if row.state != "pending":
            raise conflict("already_reviewed", "This invitation has already been reviewed.")
        inc = lock_incident(db, row.incident_id)
        if decision == "accept":
            handoff_allowed(db, inc)
            if inc.intake_org_id != row.source_org:
                raise conflict("ownership_changed", "Case responsibility changed.")
            inc.intake_org_id = row.target_org
            touch(db, inc, "handoff_accepted")
        row.state = "accepted" if decision == "accept" else "declined"
        audit(db, p.user_id, "handoff." + decision, "handoff", hid, incident_id=inc.id)
        return {"state": row.state}


@router.post("/incidents/{iid}/reopen")
def reopen(iid: UUID, data: ReasonIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        inc = lock_incident(db, iid)
        require_incident_coordinator(db, p, inc)
        check_version(inc, data.expected_version)
        if inc.state != "RESOLVED":
            raise conflict("not_resolved", "Only a resolved case can reopen for assessment.")
        inc.state, inc.needs_review = "TRIAGED", True
        inc.resolved_at, inc.resolved_by, inc.outcome = None, None, None
        touch(db, inc, "reopened")
        audit(
            db,
            p.user_id,
            "incident.reopen",
            "incident",
            iid,
            incident_id=iid,
            reason=data.reason,
            version=inc.version,
        )
        return {"state": inc.state, "version": inc.version}


@router.post("/needs/{nid}/link-source")
def link_source(nid: UUID, data: Source, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        need = db.get(Need, nid, with_for_update=True)
        if not need:
            raise not_found("need")
        for iid in {need.incident_id, data.source_incident}:
            inc = db.get(Incident, iid)
            if not inc:
                raise not_found("incident")
            require_incident_coordinator(db, p, inc)
        check_version(need, data.expected_version)
        if not db.scalar(text("SELECT 1 FROM assessed_need_subjects WHERE need_id=:id"), {"id": nid}):
            raise conflict("unverified_subject", "Verify the need and its household or area first.")
        if not db.get(NeedSource, (nid, data.source_incident)):
            db.add(NeedSource(need_id=nid, incident_id=data.source_incident, linked_by=p.user_id))
            bump(need)
            audit(
                db,
                p.user_id,
                "need.link_source",
                "need",
                nid,
                incident_id=data.source_incident,
                reason=data.reason,
            )
        return {"id": nid, "version": need.version}


class Position(Strict):
    expected_version: int = Field(ge=1)
    consent: bool
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


@router.post("/volunteers/me/position")
def position(data: Position, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from ..services.people import position_for

    if not p.volunteer_id:
        raise not_found("volunteer")
    with tx(db):
        vol = db.get(Volunteer, p.volunteer_id, with_for_update=True)
        check_version(vol, data.expected_version)
        if data.consent:
            if data.latitude is None or data.longitude is None:
                raise invalid("Enter both approximate coordinates.")
            vol.area_lat, vol.area_lon, vol.position_at = (
                round(data.latitude, 2),
                round(data.longitude, 2),
                utcnow(),
            )
        else:
            vol.area_lat = vol.area_lon = vol.position_at = None
        bump(vol)
        audit(
            db,
            p.user_id,
            "volunteer.position_consent",
            "volunteer",
            vol.id,
            version=vol.version,
            consent=data.consent,
        )
        return {**position_for(vol), "version": vol.version}


class Credential(Strict):
    qualification_ref: str = Field(default="", max_length=160)


@router.post("/volunteers/me/skills/{skill}")
def declare_skill(skill: str, data: Credential | None = None, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from ..services.people import SKILLS

    if skill not in SKILLS:
        raise invalid("Unknown skill.")
    if not p.volunteer_profile_id:
        raise not_found("volunteer")
    with tx(db):
        vol = db.get(Volunteer, p.volunteer_profile_id, with_for_update=True)
        row = db.scalar(
            select(VolunteerSkill).where(
                VolunteerSkill.volunteer_id == vol.id, VolunteerSkill.skill == skill
            )
        )
        if not row:
            row = VolunteerSkill(volunteer_id=vol.id, skill=skill, verified=False)
            db.add(row)
            db.flush()
            audit(db, p.user_id, "volunteer.declare_skill", "volunteer", vol.id, skill=skill)
        if data and data.qualification_ref != (row.qualification_ref or ""):
            row.qualification_ref = data.qualification_ref.strip() or None
            row.verified, row.verified_by, row.verified_at = False, None, None
            audit(db,p.user_id,"qualification.submit","volunteer",vol.id,skill=skill)
        return {"skill": skill, "verified": row.verified}
