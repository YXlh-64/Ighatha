"""The same allowlist drives discovery, provider schemas, execution and navigation."""

from dataclasses import dataclass
from functools import partial
from typing import Callable
from ..errors import forbidden
from . import drafts, reads
from .context import combined
from .workflows import work_draft
from .knowledge import ARTICLES, HOME, localized
from .schemas import (
    Args,
    Donations,
    Directory,
    AvailabilityFields,
    ProfileFields,
    AssessmentFields,
    TransferFields,
    Guidance,
    Inventory,
    Missions,
    Navigate,
    Operations,
    Page,
    Proposal,
    Result,
    Urgent,
)


def guidance(db, c, args, lang, text):
    target, en, ar = ARTICLES[args.topic]
    if (
        args.topic == "enroll"
        and c.p.volunteer_profile_id
        and c.scope.workspace == "personal"
    ):
        return Result(
            type="guidance",
            message=localized(
                lang,
                "Open your volunteer profile to review your enrollment and skills.",
                "افتح ملف التطوع لمراجعة عضويتك ومهاراتك.",
            ),
            actions=["tasks"],
        )
    if target == "tasks" and args.topic == "missions":
        target = {"responder": "emergency", "field": "field"}.get(
            c.scope.workspace, target
        )
    return Result(
        type="guidance",
        message=localized(lang, en, ar),
        actions=[target] if target in c.targets else [],
    )


def navigate(db, c, args, lang, text):
    if args.target not in c.targets:
        raise forbidden("Action unavailable in this workspace.")
    return Result(
        type="guidance",
        message=localized(lang, "Open the workflow below.", "افتح الصفحة أدناه."),
        actions=[args.target],
    )


def draft(db, c, args, lang, text):
    return Result(
        type="draft",
        message=localized(
            lang,
            "Review the extracted items and complete the handover details.",
            "راجع المواد المستخرجة وأكمل تفاصيل التسليم.",
        ),
        draft=drafts.prepare(db, text, args, lang),
        actions=["offer"],
    )


def unsupported(c, lang):
    return Result(
        type="unsupported",
        message=localized(
            lang,
            "I can help with the actions available in this workspace.",
            "يمكنني مساعدتك في الإجراءات المتاحة ضمن مساحة العمل هذه.",
        ),
        actions=[HOME[c.scope.workspace]],
    )


@dataclass(frozen=True)
class Tool:
    schema: type[Args]
    run: Callable
    description: str
    allowed: Callable

    shared_read: bool = False

    def scope_fields(self, c):
        if not c:
            return ()
        fields = []
        if c.p.coordinator_orgs or c.p.field_orgs or c.p.warehouse_orgs:
            fields.append("association")
        if c.p.warehouse_ids:
            fields.append("warehouse")
        return fields

    def manifest(self, name, context=None):
        parameters = self.schema.model_json_schema()
        for key in self.scope_fields(context):
            parameters["properties"][key] = {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": f"Optional {key} filter. Copy the specific name from the question or follow-up. Omit for all accessible records.",
            }
        return {
            "name": name,
            "description": self.description,
            "parameters": parameters,
        }


def workspace(*names):
    return lambda c: c.scope.workspace in names


def stock(c):
    return bool(c.p.warehouse_ids)


def coord(c):
    return bool(c.p.coordinator_orgs)


def assigned(c):
    return (
        c.scope.workspace in ("personal", "responder", "field")
        and bool(c.p.volunteer_id)
        and (c.scope.workspace != "field" or c.p.volunteer_org_id in c.p.field_orgs)
    )


TOOLS = {
    "get_platform_guidance": Tool(
        Guidance, guidance, "Approved workflow instructions by topic.", lambda c: True
    ),
    "navigate_to_feature": Tool(
        Navigate, navigate, "Open an existing workspace feature.", lambda c: True
    ),
    "get_my_donations": Tool(
        Donations,
        reads.donations,
        "My offers and their handover status, newest first.",
        workspace("personal"),
        shared_read=True,
    ),
    "prepare_donation_draft": Tool(
        Proposal,
        draft,
        "Prepare an editable offer of goods. Preserve explicit item evidence and quantities.",
        workspace("personal"),
    ),
    "get_my_missions": Tool(
        Missions,
        reads.missions,
        "My assigned missions.",
        assigned,
        shared_read=True,
    ),
    "list_urgent_requests": Tool(
        Urgent,
        reads.urgent,
        "Open high or critical requests across accessible associations.",
        coord,
        shared_read=True,
    ),
    "get_operations_summary": Tool(
        Operations,
        reads.operations,
        "Association case and delivery indicators.",
        coord,
        shared_read=True,
    ),
    "list_workspace_resources": Tool(
        Directory,
        reads.directory,
        "List the accessible association or warehouse names.",
        lambda c: bool(c.organizations or c.sites or c.related),
        shared_read=True,
    ),
    "get_inventory_summary": Tool(
        Inventory,
        reads.stock,
        "Available and reserved stock by product across the accessible warehouses.",
        stock,
        shared_read=True,
    ),
    "get_pending_donations": Tool(
        Donations,
        reads.donations,
        "Offers still awaiting processing.",
        lambda c: coord(c) or stock(c),
        shared_read=True,
    ),
    "get_expiring_stock": Tool(
        Inventory,
        partial(reads.stock, expiring=True),
        "Available batches expiring in seven days.",
        stock,
        shared_read=True,
    ),
    "get_pending_transfers": Tool(
        Page,
        reads.transfers,
        "Transfers awaiting completion across accessible warehouses.",
        stock,
        shared_read=True,
    ),
    "get_my_availability": Tool(
        Args,
        reads.availability,
        "Own declared work availability.",
        lambda c: c.scope.workspace == "personal" and bool(c.p.volunteer_profile_id),
        shared_read=True,
    ),
    "get_admin_pending_summary": Tool(
        Args,
        reads.admin,
        "Aggregate pending memberships and association applications.",
        workspace("admin"),
        shared_read=True,
    ),
    "prepare_volunteer_profile": Tool(
        ProfileFields,
        partial(work_draft, kind="profile"),
        "Draft a personal skill declaration or experience.",
        lambda c: "tasks" in c.targets and c.scope.workspace == "personal",
    ),
    "prepare_availability_update": Tool(
        AvailabilityFields,
        partial(work_draft, kind="availability"),
        "Prepare a declared availability window.",
        lambda c: "tasks" in c.targets and c.scope.workspace == "personal",
    ),
    "prepare_assessment_draft": Tool(
        AssessmentFields,
        partial(work_draft, kind="assessment"),
        "Draft observed household or area needs.",
        lambda c: c.scope.workspace in ("coordinator", "field")
        and bool(c.p.coordinator_orgs or c.p.field_orgs),
    ),
    "prepare_field_report": Tool(
        Args,
        partial(work_draft, kind="report"),
        "Prepare progress or an outcome for an assigned mission.",
        assigned,
    ),
    "prepare_transfer_draft": Tool(
        TransferFields,
        partial(work_draft, kind="transfer"),
        "Draft a manually requested transfer.",
        stock,
    ),
    "unsupported": Tool(
        Args,
        lambda db, c, args, lang, text: unsupported(c, lang),
        "Outside the allowed tasks or scope.",
        lambda c: True,
    ),
}


def available(c):
    return {name: spec for name, spec in TOOLS.items() if spec.allowed(c)}


def read_contexts(c):
    sources = {name: [c] for name in available(c)}
    for related in c.related:
        for name, tool in available(related).items():
            if tool.shared_read:
                sources.setdefault(name, []).append(related)
    return {name: combined(contexts) for name, contexts in sources.items()}


def quick_actions(c):
    names = [
        n
        for n in available(c)
        if n.startswith(("get_", "list_"))
        and n not in ("get_platform_guidance", "list_workspace_resources")
    ]
    topic = {
        "personal": "enroll" if not c.p.volunteer_profile_id else "missions",
        "coordinator": "assessments",
        "field": "assessments",
        "warehouse": "stock",
        "responder": "missions",
        "admin": "admin",
    }[c.scope.workspace]
    return {
        **{n: (n, {}) for n in names},
        "help_" + topic: ("get_platform_guidance", {"topic": topic}),
    }
