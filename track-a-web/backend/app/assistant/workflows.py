"""Prepare local-only handoffs to existing forms. Bind optional subject references to current grants."""

from datetime import datetime
import re
from uuid import uuid4

from sqlalchemy import select
from ..errors import forbidden, invalid
from ..models import ACTIVE_TASK_STATES, Family, Incident, Item, Task
from ..services.inventory import list_items
from ..services.logistics import transfer_sites
from ..services.people import own_task_query
from .drafts import ZONE, has, verbatim
from .knowledge import localized
from .context import Resource, matches, clarify
from .schemas import Choice, Result, WorkflowDraft


def eligible_missions(db, c):
    q = (
        own_task_query(c.p)
        .join(Incident, Incident.id == Task.incident_id)
        .add_columns(Incident.public_ref)
    )
    q = q.where(
        Task.state.in_(ACTIVE_TASK_STATES),
        Task.skill.not_in(("medical", "rescue", "first_aid"))
        | Task.skill.in_(c.p.responder_skills),
    )
    if c.scope.workspace == "responder":
        q = q.where(Task.skill.in_(c.p.responder_skills))
    elif c.scope.workspace == "field":
        q = q.where(Task.skill.not_in(("medical", "rescue", "first_aid")))
    return [
        Choice(id=task.id, label=ref)
        for task, ref in db.execute(q.order_by(Task.created_at.desc()).limit(20))
    ]


def assessment_subject(db, c, text):
    match = re.search(r"\bHH-[\w-]+", text, re.I)
    if match:
        fid = db.scalar(
            select(Family.id).where(
                Family.org_id.in_(c.p.coordinator_orgs | c.p.field_orgs),
                Family.merged_into.is_(None),
                Family.opaque_ref == match[0].upper(),
            )
        )
        if not fid:
            raise forbidden("Assessment subject unavailable.")
        return fid


def work_draft(db, c, args, lang, text, *, kind):
    target = {
        "profile": "tasks",
        "availability": "tasks",
        "assessment": "families",
        "transfer": "transfers",
        "report": {"personal": "tasks", "responder": "emergency", "field": "field"}.get(
            c.scope.workspace, "tasks"
        ),
    }[kind]
    draft = WorkflowDraft(id=uuid4(), kind=kind, target=target, evidence=text[:2000])
    if kind == "profile":
        draft.experience = text[:300]
        draft.skill = args.skill
    elif kind == "availability":
        draft.available = args.available
        for key in ("available_from", "available_until"):
            value = getattr(args, key)
            if value:
                try:
                    moment = datetime.fromisoformat(value)
                    setattr(
                        draft,
                        key,
                        moment if moment.tzinfo else moment.replace(tzinfo=ZONE),
                    )
                except ValueError:
                    raise invalid("Check the stated date and time.")
        if (
            draft.available_from
            and draft.available_until
            and draft.available_from >= draft.available_until
        ):
            raise invalid("Availability must end after the start time.")
    elif kind == "report":
        draft.missions = eligible_missions(db, c)
        matched = [row for row in draft.missions if has(text, row.label)]
        draft.mission_id = matched[0].id if len(matched) == 1 else None
    elif kind in ("assessment", "transfer"):
        if args.evidence:
            verbatim(args.evidence, text)
            items = list_items(db, args.product or args.evidence)
            draft.item_id = items[0]["id"] if len(items) == 1 else None
            draft.quantity = args.quantity
        if kind == "assessment":
            draft.household_id = assessment_subject(db, c, text)
            draft.org_id = (
                db.get(Family, draft.household_id).org_id
                if draft.household_id
                else c.scope.org_id
            )
            if not draft.org_id:
                return clarify(
                    c.organizations,
                    lang,
                    localized(
                        lang,
                        "Which association should receive this assessment?",
                        "لأي جمعية تريد تسجيل هذا التقييم؟",
                    ),
                )
            draft.received = verbatim(args.received, text)
        else:
            sites = transfer_sites(db, c.p)
            endpoints = {row.id: row for row in c.managed_sites}
            for row in sites:
                endpoints.setdefault(row["id"], Resource(row["id"], row["name"]))
            for key in ("source", "destination"):
                name = verbatim(getattr(args, key), text)
                if name:
                    candidates = matches(name, endpoints.values())
                    if len(candidates) != 1:
                        return clarify(candidates, lang)
                    setattr(draft, key, candidates[0].id)
    validate_workflow(db, c, draft)
    return Result(
        type="draft",
        message=localized(
            lang,
            "Review these details in the existing form.",
            "راجع التفاصيل في الاستمارة.",
        ),
        workflow=draft,
        actions=[target],
    )


def validate_workflow(db, c, d):
    if d.item_id and not db.get(Item, d.item_id):
        d.item_id = None
    if d.kind == "report":
        d.missions = eligible_missions(db, c)
        if d.mission_id and d.mission_id not in {m.id for m in d.missions}:
            raise forbidden("Mission unavailable.")
    if d.kind == "assessment" and d.org_id:
        c.p.require_field(d.org_id)
    if d.kind == "assessment" and d.household_id:
        if assessment_subject(db, c, d.evidence) != d.household_id:
            raise forbidden("Assessment subject unavailable.")
    if d.kind == "transfer":
        permitted = {r["id"] for r in transfer_sites(db, c.p)}
        if {d.source, d.destination} - {None} - permitted or (
            d.source
            and d.destination
            and (
                d.source == d.destination
                or not c.p.warehouse_ids.intersection((d.source, d.destination))
            )
        ):
            raise forbidden("Transfer unavailable in this workspace.")
    fields = {
        "profile": ("skill",),
        "availability": ("available",),
        "assessment": ("item_id", "quantity"),
        "transfer": ("source", "destination", "item_id", "quantity"),
        "report": ("mission_id",),
    }
    d.missing = [k for k in fields[d.kind] if getattr(d, k) is None]
    if d.kind == "assessment":
        d.missing.append("area")
    return d
