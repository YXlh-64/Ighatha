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
