"""Only these inputs, draft fields, read results and navigation targets cross the assistant API."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator

Space = Literal["personal", "coordinator", "responder", "field", "warehouse", "admin"]
Lang = Annotated[
    str, Field(min_length=1, max_length=35, pattern=r"^[A-Za-z]+(?:-[A-Za-z0-9]+)*$")
]
Target = Literal[
    "donations",
    "offer",
    "enroll",
    "tasks",
    "emergency",
    "field",
    "families",
    "inbox",
    "coverage",
    "warehouse",
    "transfers",
    "incoming",
    "admin",
    "request",
]
Short = Annotated[str, Field(min_length=1, max_length=160)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Args(Strict):
    model_config = ConfigDict(extra="forbid", strict=True)


class Scope(Strict):
    include_related_reads: bool = True
    workspace: Space
    org_id: UUID | None = None
    site_id: UUID | None = None


class Turn(Scope):
    turn_id: UUID
    conversation_id: UUID | None = None
    language: Lang = "ar"
    message: str = Field(default="", max_length=4000)
    quick_action: Short | None = None

    @model_validator(mode="after")
    def one_input(self):
        if bool(self.message.strip()) == bool(self.quick_action):
            raise ValueError("Choose one message or quick action.")
        return self


class Page(Args):
    limit: int = Field(default=5, ge=1, le=20)


class Period(Page):
    start: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    end: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    @model_validator(mode="after")
    def valid_dates(self):
        for value in (self.start, self.end):
            if value:
                date.fromisoformat(value)
        if self.end == date.max.isoformat():
            raise ValueError("End date outside supported range")
        if self.start and self.end and self.start > self.end:
            raise ValueError("Invalid date range")
        return self


class Donations(Period):
    status: Literal["all", "pending", "completed", "cancelled", "rejected"] = "all"


class Missions(Period):
    status: Literal["all", "active", "completed"] = "all"


class Urgent(Page):
    assignment: Literal["all", "unassigned", "assigned"] = "unassigned"


class Inventory(Page):
    product: Short | None = Field(
        None,
        description="Optional singular product name in English or Arabic, or catalogue code. Omit for all products.",
    )


class NameFilters(Args):
    association: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    warehouse: Annotated[str, Field(min_length=1, max_length=200)] | None = None


class Directory(Page):
    resource: Literal["association", "warehouse"]


class Operations(Args):
    hours: int | None = Field(None, ge=1, le=8760)


class Guidance(Args):
    topic: Literal[
        "donations",
        "enroll",
        "qualifications",
        "availability",
        "missions",
        "assessments",
        "stock",
        "transfers",
        "sos",
        "offline",
        "admin",
    ]


class Navigate(Args):
    target: Target


class Decision(Args):
    name: Short
    arguments: dict = Field(default_factory=dict, max_length=12)


class Answer(Args):
    answer: str = Field(min_length=1, max_length=12000)


class DraftUpdate(Args):
    line: int | None = Field(
        None,
        ge=1,
        le=30,
        description="One-based index of the explicitly corrected item",
    )
    quantity: int | None = Field(None, gt=0, le=1000000)
    method: Literal["pickup", "dropoff"] | None = None
    location: Short | None = None
    availability: Short | None = None


class ProfileFields(Args):
    skill: (
        Literal[
            "delivery",
            "driving",
            "first_aid",
            "medical",
            "assessment",
            "repair",
            "childcare",
            "rescue",
        ]
        | None
    ) = None


class AvailabilityFields(Args):
    available: bool | None = None
    available_from: Short | None = Field(
        None, description="ISO 8601 date/time if explicitly specified"
    )
    available_until: Short | None = Field(
        None, description="ISO 8601 date/time if explicitly specified"
    )


class ProductFields(Args):
    product: Short | None = Field(
        None, description="Product name translated for catalogue lookup"
    )
    quantity: int | None = Field(None, gt=0, le=1000000)
    evidence: Short | None = Field(
        None, description="Verbatim phrase for the current requested goods and quantity"
    )


class AssessmentFields(ProductFields):
    received: Short | None = Field(
        None,
        description="Verbatim phrase describing aid already received, separate from outstanding needs",
    )


class TransferFields(ProductFields):
    source: Short | None = Field(None, description="Verbatim origin warehouse name")
    destination: Short | None = Field(
        None, description="Verbatim destination warehouse name"
    )


class ProposedLine(Args):
    evidence: Annotated[str, Field(min_length=1, max_length=160)]
    label: Short = Field(
        description="Product name translated to English for catalogue lookup"
    )
    condition: Literal["new", "used_good", "damaged"] | None = None
    quantity: int | None = Field(None, gt=0, le=1000000)

    batch: Short | None = None
    expiry_date: Short | None = Field(None, description="Explicit expiry as YYYY-MM-DD")


class Proposal(Args):
    items: list[ProposedLine] = Field(default_factory=list, max_length=30)
    method: Literal["pickup", "dropoff"] | None = None
    location: Short | None = None
    availability: Short | None = None


class Choice(Strict):
    id: UUID
    label: str


class Line(Strict):
    evidence: str
    label: str
    candidates: list[Choice]
    item_id: UUID | None
    quantity: int | None
    condition: Literal["new", "used_good", "damaged"] | None
    expires_at: str | None = None
    batch: str = ""


class Draft(Strict):
    id: UUID
    version: int
    kind: Literal["donation"] = "donation"
    items: list[Line]
    method: Literal["pickup", "dropoff"] | None
    location: str | None
    availability: str | None
    missing: list[str] = Field(default_factory=list)


class Fact(Strict):
    label: str
    value: str | int
    unit: str | None = None


class Card(Strict):
    evidence_id: str
    label: str
    value: str
    facts: list[Fact] = Field(default_factory=list, max_length=30)
    record_id: UUID | None = None
    target: Target | None = None


class WorkflowDraft(Strict):
    id: UUID
    version: int = 1
    org_id: UUID | None = None
    kind: Literal["profile", "availability", "assessment", "report", "transfer"]
    target: Target
    evidence: str
    missing: list[str] = Field(default_factory=list)
    experience: str | None = None
    skill: str | None = None
    available: bool | None = None
    available_from: datetime | None = None
    available_until: datetime | None = None
    item_id: UUID | None = None
    quantity: int | None = None
    received: str | None = None
    household_id: UUID | None = None
    mission_id: UUID | None = None
    missions: list[Choice] = Field(default_factory=list)
    source: UUID | None = None
    destination: UUID | None = None


class Result(Strict):
    _metrics: dict[str, int] = PrivateAttr(default_factory=dict)
    site_id: UUID | None = None
    type: Literal[
        "answer",
        "information",
        "guidance",
        "draft",
        "clarification",
        "unsupported",
        "unavailable",
    ]
    message: str
    actions: list[Target] = Field(default_factory=list)
    cards: list[Card] = Field(default_factory=list, max_length=20)
    count: int | None = None
    as_of: datetime | None = None
    draft: Draft | None = None
    workflow: WorkflowDraft | None = None


class Reply(Result):
    conversation_id: UUID
    turn_id: UUID


class EditLine(Strict):
    item_id: UUID | None = None
    quantity: int | None = Field(None, strict=True, gt=0, le=1000000)
    condition: Literal["new", "used_good", "damaged"] | None = None
    batch: str = Field("", max_length=80)
    expires_at: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class Validate(Scope):
    conversation_id: UUID
    version: int = Field(ge=1)
    items: list[EditLine] | None = Field(None, min_length=1, max_length=30)
    method: Literal["pickup", "dropoff"] | None = None
    availability: str | None = Field(None, max_length=160)
    location: str | None = Field(None, max_length=240)


class Handoff(Scope):
    conversation_id: UUID
    version: int = Field(ge=1)
    mission_id: UUID | None = None
