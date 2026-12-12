"""SQLAlchemy 2 models. Quantities are positive integers in each item's canonical base unit.

Every mutable aggregate carries a `version` column used for optimistic concurrency and
plan snapshots. All timestamps are UTC timestamptz.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    Identity,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> uuid.UUID:
    return uuid.uuid4()


class Base(DeclarativeBase):
    pass


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)


def fk(target: str, nullable: bool = False, ondelete: str | None = None) -> Mapped[Any]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey(target, ondelete=ondelete), nullable=nullable
    )


def ts(nullable: bool = False, default: bool = False) -> Mapped[Any]:
    if default:
        return mapped_column(
            DateTime(timezone=True), nullable=nullable, default=utcnow, server_default=text("now()")
        )
    return mapped_column(DateTime(timezone=True), nullable=nullable)


# --------------------------------------------------------------------------- identity


class Organization(Base):
    contact: Mapped[str | None] = mapped_column(String(160))
    legal_name: Mapped[str | None] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200), unique=True)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_by: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    approved_at: Mapped[datetime | None] = ts(nullable=True)
    suspension_reason: Mapped[str | None] = mapped_column(String(300))
    is_default_intake: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (
        Index(
            "uq_single_default_intake",
            "is_default_intake",
            unique=True,
            postgresql_where=text("is_default_intake"),
        ),
    )


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = pk()
    login: Mapped[str] = mapped_column(String(80), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="active")
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (CheckConstraint("status in ('active','disabled')", name="ck_user_status"),)


class Membership(Base):
    field_authorized: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    responder_authorized: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    __tablename__ = "memberships"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = fk("users.id", ondelete="CASCADE")
    org_id: Mapped[uuid.UUID] = fk("organizations.id", ondelete="CASCADE")
    role: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    approved_by: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (
        UniqueConstraint("user_id", "org_id", name="uq_membership_user_org"),
        CheckConstraint("role in ('coordinator','volunteer','warehouse_manager')", name="ck_membership_role"),
        CheckConstraint("status in ('pending','approved','revoked')", name="ck_membership_status"),
    )


class SessionRow(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = pk()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[uuid.UUID] = fk("users.id", ondelete="CASCADE")
    created_at: Mapped[datetime] = ts(default=True)
    expires_at: Mapped[datetime] = ts()
    revoked_at: Mapped[datetime | None] = ts(nullable=True)


# --------------------------------------------------------------------------- places & people


class Area(Base):
    __tablename__ = "areas"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(120), unique=True)
    name_ar: Mapped[str] = mapped_column(String(120), default="")
    last_assessed_at: Mapped[datetime | None] = ts(nullable=True)


class FamilyGrant(Base):
    __tablename__ = "family_grants"
    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id"), primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    granted_by: Mapped[uuid.UUID] = fk("users.id")


class Family(Base):
    contact: Mapped[str | None] = mapped_column(String(160))
    support: Mapped[str | None] = mapped_column(String(300))
    verified_at: Mapped[datetime | None] = ts(nullable=True)
    qr_digest: Mapped[str | None] = mapped_column(String(64), unique=True)
    merged_into: Mapped[uuid.UUID | None] = fk("families.id", nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __tablename__ = "families"
    id: Mapped[uuid.UUID] = pk()
    opaque_ref: Mapped[str] = mapped_column(String(40), unique=True)
    household_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    area_id: Mapped[uuid.UUID | None] = fk("areas.id", nullable=True)
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (
        CheckConstraint("household_size is null or household_size > 0", name="ck_family_size"),
    )


# --------------------------------------------------------------------------- incidents

INCIDENT_STATES = (
    "RECEIVED",
    "TRIAGED",
    "ASSIGNED",
    "ACCEPTED",
    "IN_PROGRESS",
    "RESOLVED",
    "CANCELLED",
)
SEVERITIES = ("critical", "high", "normal")


class Incident(Base):
    accessibility: Mapped[str | None] = mapped_column(String(200))
    fix_at: Mapped[datetime | None] = ts(nullable=True)
    __tablename__ = "incidents"
    id: Mapped[uuid.UUID] = pk()
    public_ref: Mapped[str] = mapped_column(String(24), unique=True)
    source: Mapped[str] = mapped_column(String(10))
    type: Mapped[str] = mapped_column(String(20), default="AID")
    intake_org_id: Mapped[uuid.UUID] = fk("organizations.id")
    family_id: Mapped[uuid.UUID | None] = fk("families.id", nullable=True)
    area_id: Mapped[uuid.UUID | None] = fk("areas.id", nullable=True)
    landmark: Mapped[str | None] = mapped_column(String(300), nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_quality: Mapped[str] = mapped_column(String(20), default="unknown")
    original_text: Mapped[str] = mapped_column(Text, default="")
    households: Mapped[int | None] = mapped_column(Integer, nullable=True)
    people: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reported_severity: Mapped[str | None] = mapped_column(String(10), nullable=True)
    reviewed_severity: Mapped[str | None] = mapped_column(String(10), nullable=True)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=True)
    needs_reconcile: Mapped[bool] = mapped_column(Boolean, default=False)
    stale: Mapped[bool] = mapped_column(Boolean, default=False)
    review_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    state: Mapped[str] = mapped_column(String(20), default="RECEIVED")
    cancellation_status: Mapped[str] = mapped_column(String(20), default="none")
    cancelled_at: Mapped[datetime | None] = ts(nullable=True)
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    resolved_at: Mapped[datetime | None] = ts(nullable=True)
    source_created_at: Mapped[datetime | None] = ts(nullable=True)
    arrived_at: Mapped[datetime] = ts(default=True)
    updated_at: Mapped[datetime] = ts(default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    # Offline gateway identity and ordering (separate from the operational version).
    mesh_owner_fp: Mapped[str | None] = mapped_column(String(128), nullable=True)
    mesh_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mesh_reply_key: Mapped[bytes | None] = mapped_column(LargeBinary)
    reported_condition: Mapped[str | None] = mapped_column(String(16))
    # Online intake idempotency.
    submission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, unique=True
    )
    submission_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint("mesh_owner_fp", "mesh_request_id", name="uq_incident_mesh_key"),
        CheckConstraint(f"state in {INCIDENT_STATES}", name="ck_incident_state"),
        CheckConstraint("source in ('WEB','MESH','FIELD')", name="ck_incident_source"),
        CheckConstraint(
            "cancellation_status in ('none','requested','confirmed')", name="ck_incident_cancel"
        ),
        CheckConstraint(
            "reported_severity is null or reported_severity in ('critical','high','normal')",
            name="ck_incident_reported_sev",
        ),
        CheckConstraint(
            "reviewed_severity is null or reviewed_severity in ('critical','high','normal')",
            name="ck_incident_reviewed_sev",
        ),
        Index("ix_incidents_open", "intake_org_id", "state", "reviewed_severity", "arrived_at"),
    )


class IncidentGrant(Base):
    __tablename__ = "incident_grants"
    id: Mapped[uuid.UUID] = pk()
    incident_id: Mapped[uuid.UUID] = fk("incidents.id", ondelete="CASCADE")
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    granted_by: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (UniqueConstraint("incident_id", "org_id", name="uq_grant"),)


class MeshEvent(Base):
    expires_at: Mapped[datetime | None] = ts(nullable=True)
    __tablename__ = "mesh_events"
    id: Mapped[uuid.UUID] = pk()
    event_id: Mapped[str] = mapped_column(String(128), unique=True)
    event_digest: Mapped[str] = mapped_column(String(128))
    owner_fp: Mapped[str] = mapped_column(String(128))
    request_id: Mapped[str] = mapped_column(String(128))
    source_revision: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    gateway_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    result: Mapped[str] = mapped_column(String(30))
    incident_id: Mapped[uuid.UUID | None] = fk("incidents.id", nullable=True)
    wire_bytes: Mapped[bytes | None] = mapped_column(LargeBinary)
    receipt_event_bytes: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    received_at: Mapped[datetime] = ts(default=True)


class Outbox(Base):
    """Durable receipt / status work for mesh incidents (signed later when a signer exists)."""

    __tablename__ = "outbox"
    id: Mapped[uuid.UUID] = pk()
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    incident_id: Mapped[uuid.UUID] = fk("incidents.id", ondelete="CASCADE")
    kind: Mapped[str] = mapped_column(String(20))  # receipt | status
    source_revision: Mapped[int] = mapped_column(Integer, default=0)
    op_version: Mapped[int] = mapped_column(Integer, default=0)
    event_ref: Mapped[str] = mapped_column(String(128), default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | signed
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    wire_id: Mapped[str | None] = mapped_column(String(32), unique=True)
    expires_at: Mapped[datetime | None] = ts(nullable=True)
    signed_bytes: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (
        UniqueConstraint(
            "incident_id", "kind", "source_revision", "op_version", "event_ref", name="uq_outbox_work"
        ),
    )


# --------------------------------------------------------------------------- needs & catalogue


class Item(Base):
    __tablename__ = "items"
    id: Mapped[uuid.UUID] = pk()
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    name_ar: Mapped[str] = mapped_column(String(120), default="")
    category: Mapped[str] = mapped_column(String(20))
    unit: Mapped[str] = mapped_column(String(20))


class Need(Base):
    __tablename__ = "needs"
    id: Mapped[uuid.UUID] = pk()
    incident_id: Mapped[uuid.UUID] = fk("incidents.id", ondelete="CASCADE")
    kind: Mapped[str] = mapped_column(String(10))
    original_label: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(20), default="other")
    item_id: Mapped[uuid.UUID | None] = fk("items.id", nullable=True)
    quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    evidence: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="requester")
    source_line_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    review_status: Mapped[str] = mapped_column(String(20), default="reported")
    reviewer_id: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    reviewed_at: Mapped[datetime | None] = ts(nullable=True)
    closure_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    closed_at: Mapped[datetime | None] = ts(nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (
        CheckConstraint("quantity is null or quantity > 0", name="ck_need_qty_positive"),
        CheckConstraint("kind in ('goods','service','other')", name="ck_need_kind"),
        CheckConstraint(
            "review_status in ('reported','confirmed','rejected','closed')", name="ck_need_review"
        ),
        Index("ix_needs_incident", "incident_id"),
    )


class Warehouse(Base):
    operational_status: Mapped[str] = mapped_column(String(16), server_default="unknown")
    capacity_note: Mapped[str | None] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(String(240))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    __table_args__ = (CheckConstraint("(latitude IS NULL AND longitude IS NULL) OR (latitude IS NOT NULL AND longitude IS NOT NULL AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)", name="ck_warehouse_coordinates"),
        CheckConstraint("operational_status IN ('unknown','open','limited','closed')", name="ck_site_status"),)
    __tablename__ = "warehouses"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    name: Mapped[str] = mapped_column(String(120))
    area_id: Mapped[uuid.UUID | None] = fk("areas.id", nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class WarehouseArea(Base):
    """Explicit coverage: which areas a warehouse can reach, at what integer cost."""

    __tablename__ = "warehouse_areas"
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"), primary_key=True
    )
    area_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("areas.id", ondelete="CASCADE"), primary_key=True
    )
    travel_cost: Mapped[int] = mapped_column(Integer)
    reachable: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (CheckConstraint("travel_cost >= 0", name="ck_cost_nonneg"),)


class Lot(Base):
    quarantined: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    __tablename__ = "lots"
    id: Mapped[uuid.UUID] = pk()
    warehouse_id: Mapped[uuid.UUID] = fk("warehouses.id")
    item_id: Mapped[uuid.UUID] = fk("items.id")
    expires_at: Mapped[datetime | None] = ts(nullable=True)
    on_hand: Mapped[int] = mapped_column(Integer, default=0)
    reserved: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (
        CheckConstraint("reserved >= 0 and reserved <= on_hand", name="ck_lot_balance"),
        CheckConstraint("on_hand >= 0", name="ck_lot_on_hand"),
        Index("ix_lots_wh_item_exp", "warehouse_id", "item_id", "expires_at"),
    )


# --------------------------------------------------------------------------- people & tasks


class Volunteer(Base):
    area_lat: Mapped[float | None] = mapped_column(Float)
    area_lon: Mapped[float | None] = mapped_column(Float)
    position_at: Mapped[datetime | None] = ts(nullable=True)
    available_from: Mapped[datetime | None] = ts(nullable=True)
    available_until: Mapped[datetime | None] = ts(nullable=True)
    contact: Mapped[str | None] = mapped_column(String(160))
    experience: Mapped[str | None] = mapped_column(String(300))
    __tablename__ = "volunteers"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), unique=True
    )
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    area_id: Mapped[uuid.UUID | None] = fk("areas.id", nullable=True)
    capacity: Mapped[int] = mapped_column(Integer, default=2)
    available: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (CheckConstraint("capacity >= 0", name="ck_vol_capacity"),)


class VolunteerSkill(Base):
    qualification_ref: Mapped[str | None] = mapped_column(String(160))
    __tablename__ = "volunteer_skills"
    id: Mapped[uuid.UUID] = pk()
    volunteer_id: Mapped[uuid.UUID] = fk("volunteers.id", ondelete="CASCADE")
    skill: Mapped[str] = mapped_column(String(40))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_by: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    verified_at: Mapped[datetime | None] = ts(nullable=True)
    __table_args__ = (UniqueConstraint("volunteer_id", "skill", name="uq_vol_skill"),)


ACTIVE_TASK_STATES = ("assigned", "accepted", "in_progress", "reassign_requested")


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[uuid.UUID] = pk()
    incident_id: Mapped[uuid.UUID] = fk("incidents.id")
    need_id: Mapped[uuid.UUID | None] = fk("needs.id", nullable=True)
    assigned_at: Mapped[datetime | None] = ts(nullable=True)
    assignee_id: Mapped[uuid.UUID | None] = fk("volunteers.id",nullable=True)
    role: Mapped[str] = mapped_column(String(10), default="primary")
    kind: Mapped[str] = mapped_column(String(20), default="delivery")
    skill: Mapped[str] = mapped_column(String(40), default="delivery")
    state: Mapped[str] = mapped_column(String(20), default="assigned")
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID] = fk("users.id")
    created_at: Mapped[datetime] = ts(default=True)
    updated_at: Mapped[datetime] = ts(default=True)
    accepted_at: Mapped[datetime | None] = ts(nullable=True)
    started_at: Mapped[datetime | None] = ts(nullable=True)
    completed_at: Mapped[datetime | None] = ts(nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        CheckConstraint(
            "state in ('assigned','accepted','in_progress','reassign_requested','declined',"
            "'done','cancelled','failed','proposed')",
            name="ck_task_state",
        ),
        CheckConstraint("assignee_id IS NOT NULL OR state IN ('proposed','cancelled')",name="ck_task_assignee"),
        CheckConstraint("role in ('primary','support')", name="ck_task_role"),
        Index(
            "uq_one_active_primary_task",
            "incident_id",
            unique=True,
            postgresql_where=text(
                "role = 'primary' and state in "
                "('assigned','accepted','in_progress','reassign_requested')"
            ),
        ),
        Index("ix_tasks_assignee_state", "assignee_id", "state"),
    )


# --------------------------------------------------------------------------- planning & stock


class Plan(Base):
    __tablename__ = "plans"
    id: Mapped[uuid.UUID] = pk()
    item_id: Mapped[uuid.UUID] = fk("items.id")
    unit: Mapped[str] = mapped_column(String(20))
    scope: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    baseline: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    proposed: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    uncovered: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    excluded: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="proposed")
    solver_status: Mapped[str] = mapped_column(String(30), default="")
    elapsed_ms: Mapped[int] = mapped_column(Integer, default=0)
    author_id: Mapped[uuid.UUID] = fk("users.id")
    created_at: Mapped[datetime] = ts(default=True)
    expires_at: Mapped[datetime] = ts()
    approved_by: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    approved_at: Mapped[datetime | None] = ts(nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        CheckConstraint(
            "status in ('proposed','approved','invalidated','expired')", name="ck_plan_status"
        ),
    )


class Reservation(Base):
    __tablename__ = "reservations"
    id: Mapped[uuid.UUID] = pk()
    need_id: Mapped[uuid.UUID] = fk("needs.id")
    lot_id: Mapped[uuid.UUID] = fk("lots.id")
    plan_id: Mapped[uuid.UUID | None] = fk("plans.id", nullable=True)
    allocated: Mapped[int] = mapped_column(Integer)
    consumed: Mapped[int] = mapped_column(Integer, default=0)
    released: Mapped[int] = mapped_column(Integer, default=0)
    needs_release: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[uuid.UUID] = fk("users.id")
    created_at: Mapped[datetime] = ts(default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        CheckConstraint("allocated > 0", name="ck_res_alloc_pos"),
        CheckConstraint(
            "consumed >= 0 and released >= 0 and consumed + released <= allocated",
            name="ck_res_balance",
        ),
        Index(
            "ix_res_active_lot",
            "lot_id",
            postgresql_where=text("consumed + released < allocated"),
        ),
        Index(
            "ix_res_active_need",
            "need_id",
            postgresql_where=text("consumed + released < allocated"),
        ),
    )


class Delivery(Base):
    custody_id: Mapped[uuid.UUID | None] = fk("field_custody.id", nullable=True)
    __tablename__ = "deliveries"
    id: Mapped[uuid.UUID] = pk()
    need_id: Mapped[uuid.UUID] = fk("needs.id")
    reservation_id: Mapped[uuid.UUID] = fk("reservations.id")
    task_id: Mapped[uuid.UUID] = fk("tasks.id")
    quantity: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[uuid.UUID] = fk("users.id")
    correction_of: Mapped[uuid.UUID | None] = fk("deliveries.id", nullable=True)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (
        CheckConstraint("quantity <> 0", name="ck_delivery_nonzero"),
        Index("ix_deliveries_need", "need_id"),
    )


class StockMovement(Base):
    custody_id: Mapped[uuid.UUID | None] = fk("field_custody.id",nullable=True)
    transfer_id: Mapped[uuid.UUID | None] = fk("transfers.id",nullable=True)
    __tablename__ = "stock_movements"
    id: Mapped[uuid.UUID] = pk()
    lot_id: Mapped[uuid.UUID] = fk("lots.id")
    kind: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[int] = mapped_column(Integer)
    reservation_id: Mapped[uuid.UUID | None] = fk("reservations.id", nullable=True)
    delivery_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("deliveries.id"), nullable=True, unique=True
    )
    actor_id: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (
        CheckConstraint(
            "kind in ('receipt','reserve','release','distribution','correction','issue','return','transfer_dispatch','transfer_receive')",
            name="ck_movement_kind",
        ),
    )


# --------------------------------------------------------------------------- integrity


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    id: Mapped[uuid.UUID] = pk()
    scope: Mapped[str] = mapped_column(String(80))
    operation: Mapped[str] = mapped_column(String(60))
    key: Mapped[str] = mapped_column(String(128))
    request_digest: Mapped[str] = mapped_column(String(64))
    result_ref: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (UniqueConstraint("scope", "operation", "key", name="uq_idempotency"),)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[uuid.UUID] = pk()
    actor_id: Mapped[uuid.UUID | None] = fk("users.id", nullable=True)
    action: Mapped[str] = mapped_column(String(60))
    object_type: Mapped[str] = mapped_column(String(40))
    object_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    object_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    incident_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (Index("ix_audit_incident", "incident_id", "created_at"),)


class AppMeta(Base):
    """Small key/value table recording initialization and other application metadata."""

    __tablename__ = "app_meta"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (UniqueConstraint("org_id","name",name="uq_team_name"),)


class TeamMember(Base):
    __tablename__ = "team_members"
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id"), primary_key=True)
    membership_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("memberships.id"), primary_key=True)


class Transfer(Base):
    __tablename__ = "transfers"
    id: Mapped[uuid.UUID] = pk()
    source_wh: Mapped[uuid.UUID] = fk("warehouses.id")
    destination_wh: Mapped[uuid.UUID] = fk("warehouses.id")
    item_id: Mapped[uuid.UUID] = fk("items.id")
    lot_id: Mapped[uuid.UUID | None] = fk("lots.id",nullable=True)
    destination_lot: Mapped[uuid.UUID | None] = fk("lots.id",nullable=True)
    requested: Mapped[int] = mapped_column(Integer)
    approved: Mapped[int] = mapped_column(Integer,default=0)
    dispatched: Mapped[int] = mapped_column(Integer,default=0)
    received: Mapped[int] = mapped_column(Integer,default=0)
    lost: Mapped[int] = mapped_column(Integer,default=0)
    state: Mapped[str] = mapped_column(String(24),default="requested")
    version: Mapped[int] = mapped_column(Integer,default=1)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (CheckConstraint("source_wh <> destination_wh AND requested > 0 AND approved BETWEEN 0 AND requested AND dispatched BETWEEN 0 AND approved AND received >= 0 AND lost >= 0 AND received+lost <= dispatched",name="ck_transfer_balance"),)


class FieldCustody(Base):
    lost: Mapped[int] = mapped_column(Integer,server_default="0")
    __tablename__ = "field_custody"
    id: Mapped[uuid.UUID] = pk()
    reservation_id: Mapped[uuid.UUID] = fk("reservations.id")
    task_id: Mapped[uuid.UUID] = fk("tasks.id")
    issued: Mapped[int] = mapped_column(Integer)
    delivered: Mapped[int] = mapped_column(Integer,default=0)
    returned: Mapped[int] = mapped_column(Integer,default=0)
    version: Mapped[int] = mapped_column(Integer,default=1)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (CheckConstraint("issued > 0 AND delivered >= 0 AND returned >= 0 AND lost >= 0 AND delivered+returned+lost <= issued",name="ck_custody_balance"),)


class Handoff(Base):
    __tablename__ = "case_handoffs"
    id: Mapped[uuid.UUID] = pk()
    incident_id: Mapped[uuid.UUID] = fk("incidents.id")
    source_org: Mapped[uuid.UUID] = fk("organizations.id")
    target_org: Mapped[uuid.UUID] = fk("organizations.id")
    offered_by: Mapped[uuid.UUID] = fk("users.id")
    state: Mapped[str] = mapped_column(String(12), default="pending")
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (
        CheckConstraint("source_org <> target_org AND state IN ('pending','accepted','declined')", name="ck_handoff"),
        Index("uq_pending_handoff", "incident_id", unique=True, postgresql_where=text("state = 'pending'")),
    )


class NeedSource(Base):
    __tablename__ = "need_sources"
    need_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("needs.id"), primary_key=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("incidents.id"), primary_key=True)
    linked_by: Mapped[uuid.UUID] = fk("users.id")


class OrganizationArea(Base):
    __tablename__ = "organization_areas"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    area_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("areas.id"), primary_key=True)


class Invitation(Base):
    __tablename__ = "membership_invitations"
    id: Mapped[uuid.UUID] = pk()
    membership_id: Mapped[uuid.UUID] = fk("memberships.id")
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    issuer: Mapped[uuid.UUID] = fk("users.id")
    expires_at: Mapped[datetime] = ts()
    used_at: Mapped[datetime | None] = ts(nullable=True)


class WarehouseGrant(Base):
    __tablename__ = "warehouse_grants"
    warehouse_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("warehouses.id"), primary_key=True)
    membership_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("memberships.id"), primary_key=True)


class Donation(Base):
    __tablename__ = "donations"
    id: Mapped[uuid.UUID] = pk()
    donor_id: Mapped[uuid.UUID] = fk("users.id")
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    warehouse_id: Mapped[uuid.UUID | None] = fk("warehouses.id", nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="SUBMITTED")
    method: Mapped[str] = mapped_column(String(10))
    location: Mapped[str] = mapped_column(String(240))
    availability: Mapped[str] = mapped_column(String(160))
    notes: Mapped[str] = mapped_column(String(500), default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (
        CheckConstraint("method IN ('pickup','dropoff')", name="ck_donation_method"),
        CheckConstraint("status IN ('SUBMITTED','UNDER_REVIEW','ACCEPTED','AWAITING_HANDOVER','RECEIVED','PARTIALLY_RECEIVED','INSPECTED','PARTIALLY_ACCEPTED','STOCKED','CANCELLED','REJECTED')", name="ck_donation_status"),
        Index("ix_donation_donor", "donor_id", "created_at"),
        Index("ix_donation_org", "org_id", "created_at"),
    )


class DonationItem(Base):
    __tablename__ = "donation_items"
    id: Mapped[uuid.UUID] = pk()
    donation_id: Mapped[uuid.UUID] = fk("donations.id")
    item_id: Mapped[uuid.UUID] = fk("items.id")
    offered: Mapped[int] = mapped_column(Integer)
    received: Mapped[int] = mapped_column(Integer, default=0)
    accepted: Mapped[int] = mapped_column(Integer, default=0)
    condition: Mapped[str] = mapped_column(String(16))
    expires_at: Mapped[datetime | None] = ts(nullable=True)
    batch: Mapped[str] = mapped_column(String(80), default="")
    lot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("lots.id"), unique=True)
    __table_args__ = (CheckConstraint("offered > 0 AND received BETWEEN 0 AND offered AND accepted BETWEEN 0 AND received", name="ck_donation_quantities"),
                      Index("ix_donation_lines", "donation_id"))


class DonationEvent(Base):
    __tablename__ = "donation_events"
    id: Mapped[uuid.UUID] = pk()
    donation_id: Mapped[uuid.UUID] = fk("donations.id")
    actor_id: Mapped[uuid.UUID] = fk("users.id")
    status: Mapped[str] = mapped_column(String(24))
    note: Mapped[str] = mapped_column(String(300), default="")
    quantities: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (Index("ix_donation_history", "donation_id", "created_at"),)


class HouseholdMember(Base):
    __tablename__ = "household_members"
    id: Mapped[uuid.UUID] = pk()
    family_id: Mapped[uuid.UUID] = fk("families.id")
    label: Mapped[str] = mapped_column(String(80))
    support: Mapped[str] = mapped_column(String(160), default="")
    registered_by: Mapped[uuid.UUID] = fk("users.id")
    registered_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (Index("ix_household_member_family","family_id"),)


class StockThreshold(Base):
    __tablename__ = "stock_thresholds"
    warehouse_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("warehouses.id"),primary_key=True)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("items.id"),primary_key=True)
    minimum: Mapped[int] = mapped_column(Integer)
    maximum: Mapped[int] = mapped_column(Integer)
    __table_args__ = (CheckConstraint("minimum >= 0 AND maximum >= minimum",name="ck_stock_threshold"),)


class NotificationRead(Base):
    __tablename__ = "notification_reads"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"),primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("audit_events.id"),primary_key=True)
    read_at: Mapped[datetime] = ts(default=True)


class ReservationRequest(Base):
    __tablename__ = "reservation_requests"
    id: Mapped[uuid.UUID] = pk()
    need_id: Mapped[uuid.UUID] = fk("needs.id")
    warehouse_id: Mapped[uuid.UUID] = fk("warehouses.id")
    item_id: Mapped[uuid.UUID] = fk("items.id")
    quantity: Mapped[int] = mapped_column(Integer)
    requested_by: Mapped[uuid.UUID] = fk("users.id")
    decided_by: Mapped[uuid.UUID | None] = fk("users.id",nullable=True)
    reservation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reservations.id"),unique=True)
    status: Mapped[str] = mapped_column(String(12),default="pending")
    reason: Mapped[str] = mapped_column(String(300),default="")
    created_at: Mapped[datetime] = ts(default=True)
    __table_args__ = (CheckConstraint("quantity > 0 AND status IN ('pending','approved','rejected','cancelled')",name="ck_res_request"),
                      Index("ix_res_request_site","warehouse_id","status"),)


class StockAlertState(Base):
    __tablename__ = "stock_alert_states"
    warehouse_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("warehouses.id"),primary_key=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),primary_key=True)
    kind: Mapped[str] = mapped_column(String(16),primary_key=True)
