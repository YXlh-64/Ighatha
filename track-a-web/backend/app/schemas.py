"""HTTP request/response shapes. These are published through OpenAPI as the team contract."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

NeedKind = Literal["goods", "service", "other"]
Category = Literal[
    "water",
    "food",
    "shelter",
    "health",
    "hygiene",
    "clothing",
    "transport",
    "education",
    "livelihood",
    "other",
]
Severity = Literal["critical", "high", "normal"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorBody(BaseModel):
    code: str
    message: str
    correlation_id: str
    field_errors: dict[str, str] | None = None


# --------------------------------------------------------------------------- auth


class LoginIn(Strict):
    login: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class SignupIn(Strict):
    login: str = Field(min_length=3, max_length=80, pattern=r"^[a-zA-Z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=200)
    org_id: uuid.UUID | None = None


class MeOut(BaseModel):
    user_id: uuid.UUID
    login: str
    display_name: str
    roles: list[str]
    field_orgs: list[uuid.UUID]
    volunteer_status: str | None
    coordinator_orgs: list[uuid.UUID]
    warehouse_orgs: list[uuid.UUID]
    warehouse_ids: list[uuid.UUID]
    volunteer_org_id: uuid.UUID | None
    responder_skills: list[str]
    volunteer_id: uuid.UUID | None
    csrf_token: str


# --------------------------------------------------------------------------- intake


class LocationIn(Strict):
    area_id: uuid.UUID | None = None
    landmark: str | None = Field(default=None, max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0, le=100000)


class NeedLineIn(Strict):
    kind: NeedKind
    category: Category = "other"
    label: str = Field(min_length=1, max_length=300)
    quantity: int | None = Field(default=None, gt=0, le=1_000_000)
    unit: str | None = Field(default=None, max_length=20)
    evidence: str | None = Field(default=None, max_length=500)


class PreviewIn(Strict):
    text: str = Field(min_length=1, max_length=4000)


class IntakeIn(Strict):
    type: Literal["AID", "SOS"] = "AID"
    severity: Severity | None = None
    submission_id: uuid.UUID
    text: str = Field(min_length=1, max_length=4000)
    location: LocationIn | None = None
    needs: list[NeedLineIn] = Field(default_factory=list, max_length=20)


class ObservationFix(Strict):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0, le=100000)
    observed_at: AwareDatetime


class FieldAssessmentIn(Strict):
    fix: ObservationFix | None = None
    accessibility: str | None = Field(None, max_length=200)
    org_id: uuid.UUID | None = None
    family_id: uuid.UUID | None = None
    submission_id: uuid.UUID
    text: str = Field(default="", max_length=4000)
    area_id: uuid.UUID
    landmark: str | None = Field(default=None, max_length=300)
    households: int | None = Field(default=None, gt=0, le=100000)
    people: int | None = Field(default=None, gt=0, le=1000000)
    severity: Severity = "normal"
    needs: list[NeedLineIn] = Field(default_factory=list, max_length=20)


class ReceiptOut(BaseModel):
    receipt_ref: str
    submission_id: uuid.UUID
    status: Literal["received"]


# --------------------------------------------------------------------------- incidents


class TriageIn(Strict):
    expected_version: int
    reviewed_severity: Severity
    reason: str = Field(min_length=1, max_length=300)
    area_id: uuid.UUID | None = None
    family_id: uuid.UUID | None = None
    households: int | None = Field(default=None, gt=0, le=100000)
    grant_org_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)


class AssignIn(Strict):
    proposal_id: uuid.UUID | None = None
    expected_version: int
    volunteer_id: uuid.UUID
    skill: str = Field(default="delivery", min_length=1, max_length=40)
    need_id: uuid.UUID | None = None
    role: Literal["primary", "support"] = "primary"
    reason: str | None = Field(default=None, max_length=300)


class ReasonIn(Strict):
    expected_version: int
    reason: str = Field(min_length=1, max_length=300)


class ResolveIn(Strict):
    expected_version: int
    outcome: str = Field(min_length=1, max_length=2000)


class NeedCreateIn(NeedLineIn):
    incident_id: uuid.UUID
    item_id: uuid.UUID | None = None


class NeedPatchIn(Strict):
    expected_version: int
    kind: NeedKind | None = None
    category: Category | None = None
    item_id: uuid.UUID | None = None
    clear_item: bool = False
    quantity: int | None = Field(default=None, gt=0, le=1_000_000)
    clear_quantity: bool = False
    unit: str | None = Field(default=None, max_length=20)
    review_status: Literal["confirmed", "rejected", "closed"] | None = None
    closure_reason: str | None = Field(default=None, max_length=300)


class FamilyIn(Strict):
    contact: str | None = Field(None, max_length=160)
    support: str | None = Field(None, max_length=300)
    opaque_ref: str = Field(default_factory=lambda: "HH-" + uuid.uuid4().hex[:16], min_length=3, max_length=40)
    household_size: int | None = Field(default=None, gt=0, le=200)
    area_id: uuid.UUID | None = None
    org_id: uuid.UUID


# --------------------------------------------------------------------------- inventory


class WarehouseIn(Strict):
    org_id: uuid.UUID
    name: str = Field(min_length=1, max_length=120)
    area_id: uuid.UUID | None = None


class CoverageIn(Strict):
    area_id: uuid.UUID
    travel_cost: int = Field(ge=0, le=1_000_000)
    reachable: bool = True


class ItemIn(Strict):
    code: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1, max_length=120)
    name_ar: str = Field(default="", max_length=120)
    category: Category
    unit: str = Field(min_length=1, max_length=20)


class LotIn(Strict):
    warehouse_id: uuid.UUID
    item_id: uuid.UUID
    quantity: int = Field(gt=0, le=1_000_000)
    expires_at: datetime | None = None


class StockMovementIn(Strict):
    kind: Literal["receipt", "reserve", "release", "correction"]
    lot_id: uuid.UUID | None = None
    reservation_id: uuid.UUID | None = None
    need_id: uuid.UUID | None = None
    quantity: int = Field(ge=-1_000_000, le=1_000_000)
    expected_version: int | None = None
    reason: str | None = Field(default=None, max_length=300)

    @field_validator("quantity")
    @classmethod
    def _nonzero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("quantity must not be zero")
        return v


# --------------------------------------------------------------------------- volunteers & tasks


class VolunteerPatchIn(Strict):
    contact: str | None = Field(default=None,max_length=160)
    experience: str | None = Field(default=None,max_length=300)
    available_from: AwareDatetime | None = None
    available_until: AwareDatetime | None = None
    expected_version: int
    available: bool | None = None
    capacity: int | None = Field(default=None, ge=0, le=20)
    area_id: uuid.UUID | None = None


class TaskTransitionIn(Strict):
    expected_version: int
    action: Literal["accept", "decline", "start", "complete", "request_reassignment", "progress", "arrive", "fail"]
    reason: str | None = Field(default=None, max_length=300)
    outcome: str | None = Field(default=None, max_length=2000)


class DeliveryIn(Strict):
    task_id: uuid.UUID
    reservation_id: uuid.UUID
    quantity: int = Field(gt=0, le=1_000_000)
    note: str | None = Field(default=None, max_length=300)


# --------------------------------------------------------------------------- planning


class PlanPreviewIn(Strict):
    item_id: uuid.UUID
    unit: str = Field(min_length=1, max_length=20)
    area_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    need_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)


class PlanApproveIn(Strict):
    expected_version: int
    choice: Literal["proposed", "baseline"] = "proposed"


class Page(BaseModel):
    items: list[dict[str, Any]]
    total: int
    limit: int
    offset: int


class TransferView(BaseModel):
    id: uuid.UUID
    state: str
    source_wh: uuid.UUID
    destination_wh: uuid.UUID
    item_id: uuid.UUID
    requested: int
    approved: int
    dispatched: int
    received: int
    lost: int
    in_transit: int
    version: int


class TransferResult(TransferView):
    replayed: bool


class CustodyResult(BaseModel):
    id: uuid.UUID
    issued: int
    delivered: int
    returned: int
    remaining: int
    version: int
    replayed: bool


class ItemTotal(BaseModel):
    item: str
    item_ar: str
    unit: str


class DeliveredTotal(ItemTotal):
    quantity: int


class InventoryTotal(ItemTotal):
    available: int
    reserved: int
    quarantined: int
    expired: int
    expires_soon: int
    in_transit: int


class OutstandingTotal(ItemTotal):
    item_id: uuid.UUID
    area_id: uuid.UUID | None
    area: str | None
    area_ar: str | None
    still_needed: int
    reserved: int
    open_to_allocation: int
    lines: int


class UnassessedArea(BaseModel):
    id: uuid.UUID
    name: str
    name_ar: str
    has_reports: bool


class DashboardSummary(BaseModel):
    generated_at: datetime
    arrival_window_hours: int | None
    distinct_incidents: int
    open_incidents: int
    unassigned_urgent: int
    awaiting_review: int
    partially_met_needs: int
    confirmed_deliveries: int
    delivered_by_item: list[DeliveredTotal]
    outstanding: list[OutstandingTotal]
    unknown_quantity_lines: int
    open_service_lines: int
    linked_households: int
    unassessed_areas: list[UnassessedArea]
    available_volunteers: int
    registered_households: int
    reached_households: int
    verified_households: int
    unreached_households: int
    inventory: list[InventoryTotal]
