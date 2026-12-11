"""Human-managed organization rosters. Team membership never grants extra incident scope."""

from uuid import UUID
from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..db import get_db
from ..errors import conflict, not_found
from ..models import Membership, Organization, Team, TeamMember, User
from ..schemas import Strict
from ..services.auth import Principal
from ..services.common import audit
from .deps import principal, tx

router = APIRouter(tags=["organizations"])


class NameIn(Strict):
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")


class Reason(Strict):
    reason: str = Field(min_length=1, max_length=300, pattern=r"\S")


@router.post("/organizations", status_code=201)
def register(data: NameIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_admin()
    with tx(db):
        org = Organization(name=data.name.strip())
        db.add(org)
        db.flush()
        audit(db, p.user_id, "organization.register", "organization", org.id)
        return {"id": org.id, "approved": False}


@router.post("/admin/organizations/{org_id}/suspend")
def suspend(org_id: UUID, data: Reason, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_admin()
    with tx(db):
        org = db.get(Organization, org_id, with_for_update=True)
        if not org:
            raise not_found("organization")
        if org.is_default_intake:
            raise conflict("intake_required", "Assign an active intake organization before suspension.")
        org.approved, org.suspension_reason = False, data.reason
        audit(db, p.user_id, "organization.suspend", "organization", org.id, reason=data.reason)
        return {"id": org_id, "approved": False}


@router.get("/organizations/{org_id}/roster")
def roster(org_id: UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from ..models import Warehouse, WarehouseGrant
    if not p.is_admin:
        p.require_coordinator(org_id)
    sites = list(db.scalars(select(Warehouse).where(Warehouse.org_id == org_id).order_by(Warehouse.name)))
    grants = {}
    for mid, wid in db.execute(select(WarehouseGrant.membership_id, WarehouseGrant.warehouse_id)
                               .where(WarehouseGrant.warehouse_id.in_([w.id for w in sites]))):
        grants.setdefault(mid, []).append(wid)
    members = db.execute(
        select(Membership, User.display_name)
        .join(User, User.id == Membership.user_id)
        .where(Membership.org_id == org_id)
        .order_by(User.display_name, Membership.id)
        .limit(100)
    )
    teams = db.scalars(select(Team).where(Team.org_id == org_id).order_by(Team.name).limit(100)).all()
    joins = db.execute(
        select(TeamMember.team_id, TeamMember.membership_id).where(
            TeamMember.team_id.in_([t.id for t in teams])
        )
    )
    by_team = {}
    for team, member in joins:
        by_team.setdefault(team, []).append(member)
    return {
        "warehouses": [{"id": w.id, "name": w.name} for w in sites],
        "members": [{"id": m.id, "name": name, "user_id":m.user_id, "field_authorized":m.field_authorized,
                     "responder_authorized": m.responder_authorized, "warehouse_ids":grants.get(m.id, []), "role": m.role, "status": m.status} for m, name in members],
        "teams": [{"id": t.id, "name": t.name, "members": by_team.get(t.id, [])} for t in teams],
    }


@router.post("/organizations/{org_id}/teams", status_code=201)
def create_team(
    org_id: UUID, data: NameIn, p: Principal = Depends(principal), db: Session = Depends(get_db)
):
    p.require_coordinator(org_id)
    with tx(db):
        team = Team(org_id=org_id, name=data.name.strip())
        db.add(team)
        db.flush()
        audit(db, p.user_id, "team.create", "team", team.id, org_id=str(org_id))
        return {"id": team.id}


@router.put("/teams/{team_id}/members/{member_id}")
def join_team(
    team_id: UUID, member_id: UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)
):
    with tx(db):
        team = db.get(Team, team_id, with_for_update=True)
        if not team:
            raise not_found("team")
        p.require_coordinator(team.org_id)
        m = db.get(Membership, member_id, with_for_update=True)
        if not m or m.org_id != team.org_id or m.status != "approved":
            raise not_found("approved member")
        if not db.get(TeamMember, (team.id, m.id)):
            db.add(TeamMember(team_id=team.id, membership_id=m.id))
            audit(db, p.user_id, "team.add_member", "team", team.id, member=str(m.id))
        return {"id": m.id}


@router.post("/organizations/{org_id}/members/{member_id}/approve")
def approve(
    org_id: UUID, member_id: UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)
):
    p.require_coordinator(org_id)
    with tx(db):
        m = db.get(Membership, member_id, with_for_update=True)
        if not m or m.org_id != org_id or m.role != "volunteer":
            raise not_found("volunteer membership")
        if m.status == "revoked":
            raise conflict("revoked", "Revoked membership requires administrative review.")
        m.status, m.approved_by = "approved", p.user_id
        audit(db, p.user_id, "membership.approve", "membership", m.id)
        return {"id": m.id, "status": m.status}


class DirectoryProfile(Strict):
    expected_version: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    legal_name: str | None = Field(default=None, max_length=200)
    contact: str | None = Field(default=None, max_length=160)
    area_ids: list[UUID] = Field(max_length=100)


@router.get("/organizations/{oid}/profile")
def profile(oid: UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from ..models import OrganizationArea

    org = db.get(Organization, oid)
    if org is None or not (p.is_admin or org.approved):
        raise not_found("organization")
    if not (p.is_admin or p.coordinator_orgs or p.volunteer_id or p.stock_orgs):
        raise not_found("organization")
    result = {
        "id": oid,
        "name": org.name,
        "area_ids": list(
            db.scalars(select(OrganizationArea.area_id).where(OrganizationArea.org_id == oid))
        ),
    }
    if p.is_admin or oid in p.coordinator_orgs:
        result.update(legal_name=org.legal_name, contact=org.contact, version=org.version)
    return result


@router.patch("/organizations/{oid}/profile")
def edit_profile(
    oid: UUID, data: DirectoryProfile, p: Principal = Depends(principal), db: Session = Depends(get_db)
):
    from sqlalchemy import delete
    from ..models import Area, OrganizationArea
    from ..services.common import bump, check_version

    if not p.is_admin:
        p.require_coordinator(oid)
    with tx(db):
        org = db.get(Organization, oid, with_for_update=True)
        if not org:
            raise not_found("organization")
        check_version(org, data.expected_version)
        ids = set(data.area_ids)
        if ids != set(db.scalars(select(Area.id).where(Area.id.in_(ids)))):
            raise not_found("area")
        org.name, org.legal_name, org.contact = data.name.strip(), data.legal_name, data.contact
        db.execute(delete(OrganizationArea).where(OrganizationArea.org_id == oid))
        db.add_all([OrganizationArea(org_id=oid, area_id=aid) for aid in ids])
        bump(org)
        audit(db, p.user_id, "organization.edit", "organization", oid, version=org.version)
        return {"id": oid, "version": org.version}


@router.post("/organizations/{oid}/members/{mid}/invite", status_code=201)
def invite(oid: UUID, mid: UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from datetime import timedelta
    from ..models import Invitation, utcnow
    from ..security import digest, new_token
    from sqlalchemy import update

    p.require_coordinator(oid)
    with tx(db):
        m = db.get(Membership, mid, with_for_update=True)
        if not m or m.org_id != oid or m.role != "volunteer" or m.status != "pending":
            raise not_found("pending volunteer")
        now = utcnow()
        db.execute(
            update(Invitation)
            .where(Invitation.membership_id == mid, Invitation.used_at.is_(None))
            .values(used_at=now)
        )
        token = new_token()
        row = Invitation(
            membership_id=mid, digest=digest(token), issuer=p.user_id, expires_at=now + timedelta(hours=24)
        )
        db.add(row)
        db.flush()
        audit(db, p.user_id, "membership.invite", "membership", mid)
        return {"token": token, "expires_at": row.expires_at}


class InviteToken(Strict):
    token: str = Field(min_length=32, max_length=128)


@router.post("/invitations/accept")
def accept_invite(data: InviteToken, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from ..models import Invitation, utcnow
    from ..security import digest
    from ..services.auth import load_principal

    with tx(db):
        row = db.scalar(select(Invitation).where(Invitation.digest == digest(data.token)))
        if not row:
            raise not_found("invitation")
        m = db.get(Membership, row.membership_id, with_for_update=True)
        db.refresh(row)
        issuer = db.get(User, row.issuer)
        now = utcnow()
        if (
            m.user_id != p.user_id
            or m.role != "volunteer"
            or m.status != "pending"
            or row.used_at
            or row.expires_at <= now
            or issuer.status != "active"
            or m.org_id not in load_principal(db, issuer).coordinator_orgs
        ):
            raise not_found("invitation")
        m.status, m.approved_by, row.used_at = "approved", issuer.id, now
        audit(db, p.user_id, "membership.accept", "membership", m.id)
        return {"status": "approved"}


@router.post("/organizations/{oid}/volunteer")
def apply_to_volunteer(oid: UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from ..services.auth import enroll_volunteer
    with tx(db):
        return {"status": enroll_volunteer(db, p.user_id, oid)}


class Responsibilities(Strict):
    field_authorized: bool
    responder_authorized: bool
    warehouse_ids: list[UUID] = Field(max_length=200)


@router.put("/organizations/{oid}/members/{mid}/responsibilities")
def responsibilities(oid: UUID, mid: UUID, data: Responsibilities, p: Principal = Depends(principal),
                     db: Session = Depends(get_db)):
    from sqlalchemy import delete
    from ..models import Warehouse, WarehouseGrant
    from ..errors import forbidden
    if not p.is_admin:
        p.require_coordinator(oid)
    with tx(db):
        m = db.get(Membership, mid, with_for_update=True)
        if not m or m.org_id != oid or m.status != "approved":
            raise not_found("approved member")
        if m.user_id == p.user_id:
            raise forbidden("Another authorized person must assign your responsibilities.")
        sites = set(data.warehouse_ids)
        if sites != set(db.scalars(select(Warehouse.id).where(Warehouse.org_id == oid, Warehouse.id.in_(sites)))):
            raise not_found("warehouse")
        db.execute(delete(WarehouseGrant).where(WarehouseGrant.membership_id == mid))
        db.add_all(WarehouseGrant(warehouse_id=wid, membership_id=mid) for wid in sites)
        m.field_authorized, m.responder_authorized = data.field_authorized, data.responder_authorized
        audit(db, p.user_id, "membership.responsibilities", "membership", mid, **data.model_dump(mode="json"))
        return {"status": "saved"}


@router.post("/organizations/{oid}/members/{mid}/revoke")
def revoke(oid: UUID, mid: UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from sqlalchemy import delete
    from ..models import WarehouseGrant
    if not p.is_admin:
        p.require_coordinator(oid)
    with tx(db):
        m = db.get(Membership, mid, with_for_update=True)
        if not m or m.org_id != oid or m.user_id == p.user_id or (m.role == "coordinator" and not p.is_admin):
            raise not_found("membership")
        m.status = "revoked"
        m.field_authorized = m.responder_authorized = False
        db.execute(delete(WarehouseGrant).where(WarehouseGrant.membership_id == mid))
        audit(db, p.user_id, "membership.revoke", "membership", mid)
        return {"status": m.status}


@router.get("/organizations/{oid}/receiving-sites")
def receiving_sites(oid: UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from ..models import Warehouse
    p.require_coordinator(oid)
    return [{"id":w.id,"name":w.name} for w in db.scalars(
        select(Warehouse).where(Warehouse.org_id == oid).order_by(Warehouse.name))]


@router.post("/organization-applications", status_code=201)
def apply_organization(data: NameIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        org = Organization(name=data.name.strip())
        db.add(org)
        db.flush()
        db.add(Membership(user_id=p.user_id, org_id=org.id, role="coordinator", status="pending"))
        audit(db,p.user_id,"organization.apply","organization",org.id)
        return {"id":org.id,"approved":False}
