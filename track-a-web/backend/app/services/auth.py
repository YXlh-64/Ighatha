"""Local accounts, server-side sessions and the authorization principal."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..errors import AppError, forbidden
from ..models import (
    Incident,
    IncidentGrant,
    Membership,
    Organization,
    SessionRow,
    Task,
    User,
    Volunteer,
    utcnow,
)
from ..security import hash_password, new_token, token_hash, verify_password
from .common import audit


@dataclass
class Principal:
    user_id: uuid.UUID
    login: str
    display_name: str
    is_admin: bool
    coordinator_orgs: set[uuid.UUID] = field(default_factory=set)
    warehouse_orgs: set[uuid.UUID] = field(default_factory=set)
    volunteer_orgs: set[uuid.UUID] = field(default_factory=set)
    volunteer_id: uuid.UUID | None = None
    csrf_token: str = ""

    @property
    def is_coordinator(self) -> bool:
        return bool(self.coordinator_orgs)

    def require_coordinator(self, org_id: uuid.UUID | None = None) -> None:
        if not self.coordinator_orgs or (org_id is not None and org_id not in self.coordinator_orgs):
            raise forbidden("coordinator access to this organization is required")

    @property
    def stock_orgs(self):
        return self.coordinator_orgs | self.warehouse_orgs

    def require_stock(self, org_id=None):
        if not self.stock_orgs or (org_id is not None and org_id not in self.stock_orgs):
            raise forbidden("warehouse access required")

    def require_admin(self) -> None:
        if not self.is_admin:
            raise forbidden("administrator access is required")

    def roles(self) -> list[str]:
        out = []
        if self.is_admin:
            out.append("admin")
        if self.coordinator_orgs:
            out.append("coordinator")
        if self.warehouse_orgs:
            out.append("warehouse_manager")
        if self.volunteer_id:
            out.append("volunteer")
        return out


def load_principal(db: Session, user: User, csrf: str = "") -> Principal:
    rows = db.execute(
        select(Membership.org_id, Membership.role)
        .join(Organization, Organization.id == Membership.org_id)
        .where(
            Membership.user_id == user.id,
            Membership.status == "approved",
            Organization.approved.is_(True),
        )
    ).all()
    vol = db.execute(select(Volunteer).where(Volunteer.user_id == user.id)).scalar_one_or_none()
    p = Principal(
        user_id=user.id,
        login=user.login,
        display_name=user.display_name,
        is_admin=user.is_admin,
        csrf_token=csrf,
    )
    for org_id, role in rows:
        scopes = {"coordinator": p.coordinator_orgs, "warehouse_manager": p.warehouse_orgs, "volunteer": p.volunteer_orgs}
        scopes[role].add(org_id)
    if vol is not None and vol.org_id in p.volunteer_orgs:
        p.volunteer_id = vol.id
    return p


def login(db: Session, login_name: str, password: str) -> tuple[str, SessionRow, User]:
    user = db.execute(select(User).where(User.login == login_name.strip().lower())).scalar_one_or_none()
    ok = verify_password(user.password_hash if user else None, password)
    if not ok or user is None or user.status != "active":
        raise AppError(401, "invalid_credentials", "Login or password is incorrect.")
    token = new_token()
    row = SessionRow(
        token_hash=token_hash(token),
        csrf_token=new_token(),
        user_id=user.id,
        created_at=utcnow(),
        expires_at=utcnow() + timedelta(hours=get_settings().session_hours),
    )
    db.add(row)
    audit(db, user.id, "auth.login", "user", user.id)
    return token, row, user


def session_user(db: Session, token: str | None) -> tuple[SessionRow, User] | None:
    if not token:
        return None
    row = db.execute(
        select(SessionRow).where(SessionRow.token_hash == token_hash(token))
    ).scalar_one_or_none()
    if row is None or row.revoked_at is not None or row.expires_at <= utcnow():
        return None
    user = db.get(User, row.user_id)
    if user is None or user.status != "active":
        return None
    return row, user


def logout(db: Session, token: str | None) -> None:
    found = session_user(db, token)
    if found:
        found[0].revoked_at = utcnow()
        audit(db, found[1].id, "auth.logout", "user", found[1].id)


def signup_volunteer(
    db: Session, login_name: str, display_name: str, password: str, org_id: uuid.UUID
) -> User:
    """Self-service signup creates a *pending* volunteer membership; never a privileged role."""
    login_name = login_name.strip().lower()
    if len(password) < 10:
        raise AppError(422, "invalid", "Password too short", field_errors={"password": ">= 10 chars"})
    org = db.get(Organization, org_id)
    if org is None or not org.approved:
        raise AppError(422, "invalid", "Unknown organization", field_errors={"org_id": "unknown"})
    if db.execute(select(User.id).where(User.login == login_name)).first():
        raise AppError(409, "login_taken", "This login is already used.")
    user = User(login=login_name, display_name=display_name, password_hash=hash_password(password))
    db.add(user)
    db.flush()
    db.add(Membership(user_id=user.id, org_id=org_id, role="volunteer", status="pending"))
    db.add(Volunteer(user_id=user.id, org_id=org_id, capacity=1, available=False))
    audit(db, user.id, "auth.signup", "user", user.id, org_id=str(org_id))
    return user


# --------------------------------------------------------------------------- object scope


def visible_incident_filter(p: Principal):
    """SQL predicate for incidents a coordinator may see (intake org or explicit grant)."""
    granted = select(IncidentGrant.incident_id).where(IncidentGrant.org_id.in_(p.coordinator_orgs))
    return or_(Incident.intake_org_id.in_(p.coordinator_orgs), Incident.id.in_(granted))


def can_coordinate_incident(db: Session, p: Principal, incident: Incident) -> bool:
    if not p.coordinator_orgs:
        return False
    if incident.intake_org_id in p.coordinator_orgs:
        return True
    return (
        db.execute(
            select(IncidentGrant.id).where(
                IncidentGrant.incident_id == incident.id,
                IncidentGrant.org_id.in_(p.coordinator_orgs),
            )
        ).first()
        is not None
    )


def require_incident_coordinator(db: Session, p: Principal, incident: Incident) -> None:
    if not can_coordinate_incident(db, p, incident):
        # 404 rather than 403 so references cannot be probed.
        raise AppError(404, "not_found", "incident not found")


def is_assigned_volunteer(db: Session, p: Principal, incident_id: uuid.UUID) -> bool:
    if p.volunteer_id is None:
        return False
    return (
        db.execute(
            select(Task.id).where(Task.incident_id == incident_id, Task.assignee_id == p.volunteer_id)
        ).first()
        is not None
    )
