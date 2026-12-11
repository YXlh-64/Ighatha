"""Administrator routes: organizations, memberships, accounts and the sanitized audit trail."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..services import reports as rep_svc
from ..services.auth import Principal
from .deps import principal, tx

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/audit")
def audit_log(limit: int | None = None, offset: int | None = None, p: Principal = Depends(principal),
              db: Session = Depends(get_db)):
    return rep_svc.audit_log(db, p, limit, offset)


@router.get("/organizations")
def organizations(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_admin()
    return rep_svc.list_organizations(db, include_pending=True)


@router.post("/organizations/{org_id}/approve")
def approve_org(org_id: uuid.UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        org = rep_svc.approve_organization(db, p, org_id)
        return {"id": org.id, "approved": org.approved}


@router.get("/accounts")
def accounts(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return rep_svc.list_accounts(db, p)


@router.post("/memberships/{membership_id}/approve")
def approve_membership(membership_id: uuid.UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        m = rep_svc.approve_membership(db, p, membership_id)
        return {"id": m.id, "status": m.status}


from typing import Literal
from pydantic import Field
from sqlalchemy import func, select, update
from ..schemas import Strict
from ..models import Family, Incident, Membership, Organization, SessionRow, Task, User, utcnow
from ..services.common import audit
from ..errors import forbidden, not_found


class AccountChange(Strict):
    active: bool
    administrator: bool


@router.post("/accounts/{uid}/access")
def account_access(uid: uuid.UUID, data: AccountChange, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_admin()
    if uid == p.user_id:
        raise forbidden("Another administrator must manage your access.")
    with tx(db):
        account = db.get(User, uid, with_for_update=True)
        if not account:
            raise not_found("account")
        account.status = "active" if data.active else "disabled"
        account.is_admin = data.administrator
        db.execute(update(SessionRow).where(SessionRow.user_id == uid, SessionRow.revoked_at.is_(None))
                   .values(revoked_at=utcnow()))
        audit(db, p.user_id, "account.access", "user", uid, **data.model_dump())
        return {"status":account.status}


class Affiliation(Strict):
    org_id: uuid.UUID
    role: Literal["coordinator","warehouse_manager","volunteer"]


@router.post("/accounts/{uid}/membership")
def membership(uid: uuid.UUID, data: Affiliation, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_admin()
    if uid == p.user_id:
        raise forbidden("Another administrator must assign your own roles.")
    with tx(db):
        user = db.get(User,uid,with_for_update=True)
        org = db.get(Organization,data.org_id)
        if not user or not org or not org.approved:
            raise not_found("account or active association")
        member = db.scalar(select(Membership).where(Membership.org_id==org.id, Membership.user_id==uid).with_for_update())
        if not member:
            member=Membership(user_id=uid,org_id=org.id)
            db.add(member)
        member.role, member.status, member.approved_by = data.role, "approved", p.user_id
        db.flush()
        audit(db,p.user_id,"membership.assign","membership",member.id,role=member.role,org_id=org.id)
        return {"id":member.id}


@router.get("/overview")
def overview(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_admin()
    return {"households":db.scalar(select(func.count(Family.id)).where(Family.merged_into.is_(None))),
            "active_cases":db.scalar(select(func.count(Incident.id)).where(Incident.state.not_in(["RESOLVED","CANCELLED"]))),
            "completed_tasks":db.scalar(select(func.count(Task.id)).where(Task.state=="done"))}


class Rejection(Strict):
    reason: str = Field(min_length=1,max_length=300,pattern=r"\S")


@router.post("/organizations/{oid}/reject")
def reject(oid: uuid.UUID, data: Rejection, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_admin()
    with tx(db):
        org = db.get(Organization,oid,with_for_update=True)
        if not org or org.approved or org.suspension_reason:
            raise not_found("pending association")
        org.suspension_reason = "Rejected: " + data.reason[:290]
        audit(db,p.user_id,"organization.reject","organization",oid,reason=data.reason)
        return {"id":oid, "status":"rejected"}
