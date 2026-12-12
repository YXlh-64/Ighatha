"""Volunteers, verified skills, eligibility, assignment and responder task transitions."""
from __future__ import annotations

from datetime import timedelta
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..errors import AppError, conflict, invalid, not_found
from ..models import (
    Membership,
    ACTIVE_TASK_STATES,
    AuditEvent,
    Area,
    Incident,
    Need,
    Organization,
    Task,
    User,
    Volunteer,
    VolunteerSkill,
    utcnow,
)
from ..schemas import AssignIn, TaskTransitionIn, VolunteerPatchIn
from .auth import Principal, require_incident_coordinator
from .common import audit, bump, check_version
from .incidents import _reservations_view, lock_incident, serialize_need, touch
from .ledger import quantities_for

SKILLS = ("delivery", "driving", "first_aid", "medical", "assessment", "repair", "childcare", "rescue")
CATEGORY_SKILL = {"transport": "driving", "health": "first_aid", "livelihood": "repair"}


def _workloads(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not ids:
        return {}
    return dict(
        db.execute(
            select(Task.assignee_id, func.count())
            .where(Task.assignee_id.in_(ids), Task.state.in_(ACTIVE_TASK_STATES))
            .group_by(Task.assignee_id)
        ).all()
    )


def list_volunteers(db: Session, p: Principal, incident_id: uuid.UUID | None, skill: str | None) -> list[dict[str, Any]]:
    """Coordinator view; with an incident, eligible responders first, ranked by workload."""
    p.require_coordinator()
    inc = None
    if incident_id:
        inc = db.get(Incident, incident_id)
        if inc is None:
            raise not_found("incident")
        require_incident_coordinator(db, p, inc)
    rows = db.execute(
        select(Volunteer, User, Membership.responder_authorized)
        .join(User, User.id == Volunteer.user_id)
        .join(Membership,(Membership.user_id==User.id) & (Membership.org_id==Volunteer.org_id))
        .where(Membership.status=="approved")
        .where(Volunteer.org_id.in_(p.coordinator_orgs), User.status == "active")
        .order_by(User.display_name)
    ).all()
    ids = [v.id for v, _, _ in rows]
    load = _workloads(db, ids)
    skills: dict[uuid.UUID, list[VolunteerSkill]] = {}
    for s in db.execute(select(VolunteerSkill).where(VolunteerSkill.volunteer_id.in_(ids))).scalars():
        skills.setdefault(s.volunteer_id, []).append(s)
    areas = {a.id: a for a in db.execute(select(Area)).scalars()}
    orgs = {o.id: o.name for o in db.execute(select(Organization)).scalars()}
    out = []
    for v, u, responder_authorized in rows:
        active = load.get(v.id, 0)
        reasons = []
        if inc is not None:
            want = skill or "delivery"
            if not any(s.skill == want and s.verified for s in skills.get(v.id, [])):
                reasons.append("skill_not_verified")
            if want in ("medical","rescue","first_aid") and not responder_authorized:
                reasons.append("responder_authorization_required")
            if not available_now(v, utcnow()):
                reasons.append("unavailable")
            if active >= v.capacity:
                reasons.append("at_capacity")
            if inc.area_id is None:
                reasons.append("incident_area_unknown")
            elif v.area_id != inc.area_id:
                reasons.append("outside_service_area")
        out.append({
            "id": v.id, "user_id": u.id, "name": u.display_name, "org": orgs.get(v.org_id),
            "org_id": v.org_id, "area": {"id": v.area_id, "name": areas[v.area_id].name} if v.area_id in areas else None,
            "position": position_for(v), "available": available_now(v, utcnow()), "capacity": v.capacity, "active_tasks": active,
            "skills": [{"skill": s.skill, "verified": s.verified, "qualification_ref":s.qualification_ref} for s in skills.get(v.id, [])],
            "eligible": inc is not None and not reasons, "ineligible_reasons": reasons,
            "version": v.version,
        })
    if inc is not None:
        out.sort(key=lambda r: (not r["eligible"], r["active_tasks"], r["name"]))
    return out


def position_for(vol):
    if vol.position_at is None: return {"status":"unknown"}
    if vol.position_at < utcnow()-timedelta(hours=4): return {"status":"stale"}
    return {"status":"shared", "lat":vol.area_lat, "lon":vol.area_lon,
            "at":vol.position_at, "precision_degrees":0.01}


def available_now(vol, now):
    return vol.available and (not vol.available_from or vol.available_from <= now) and (
        not vol.available_until or vol.available_until > now)


def assign(db: Session, p: Principal, incident_id: uuid.UUID, data: AssignIn) -> Task:
    """Assign a lead (or support) responder. Capacity and eligibility are checked under lock."""
    inc = lock_incident(db, incident_id)
    require_incident_coordinator(db, p, inc)
    check_version(inc, data.expected_version)
    if inc.state in ("RESOLVED", "CANCELLED") or inc.cancellation_status != "none":
        raise conflict("incident_closed", "This incident is closed or being cancelled.")
    if inc.reviewed_severity is None or inc.needs_review:
        raise conflict("not_triaged", "Review urgency and needs before assigning a responder.")
    proposal = db.get(Task,data.proposal_id,with_for_update=True) if data.proposal_id else None
    if data.proposal_id:
        if not proposal or proposal.incident_id != inc.id or proposal.state != "proposed":
            raise not_found("open mission proposal")
        if (data.skill,data.need_id,data.role) != (proposal.skill,proposal.need_id,proposal.role):
            raise invalid("The assignment must meet the proposed mission requirements.")
    need = None
    if data.need_id:
        need = db.get(Need, data.need_id)
        if need is None or need.incident_id != inc.id:
            raise invalid("Unknown need line", {"need_id": "unknown"})
    # Replace an active primary only with an explicit, recorded reason.
    current = db.execute(
        select(Task).where(Task.incident_id == inc.id, Task.role == "primary",
                           Task.state.in_(ACTIVE_TASK_STATES)).with_for_update()
    ).scalar_one_or_none()
    if data.role == "primary" and current is not None:
        if not data.reason:
            raise conflict("already_assigned", "A lead responder is active. Give a reason to reassign.")
        current.state = "cancelled"
        current.reason = f"reassigned: {data.reason}"
        current.updated_at = utcnow()
        bump(current)
        db.flush()
    vol = db.execute(select(Volunteer).where(Volunteer.id == data.volunteer_id).with_for_update()).scalar_one_or_none()
    if vol is None or vol.org_id not in p.coordinator_orgs:
        raise invalid("Unknown volunteer", {"volunteer_id": "unknown"})
    if not db.scalar(select(Membership.id).join(User, User.id == Membership.user_id).where(
            Membership.user_id == vol.user_id, Membership.org_id == vol.org_id,
            Membership.status == "approved", User.status == "active")):
        raise conflict("volunteer_unavailable", "An approved active volunteer is required.")
    skill = db.execute(
        select(VolunteerSkill).where(VolunteerSkill.volunteer_id == vol.id, VolunteerSkill.skill == data.skill)
    ).scalar_one_or_none()
    if skill is None or not skill.verified:
        raise conflict("skill_not_verified", f"This volunteer has no verified '{data.skill}' skill.")
    if data.skill in ("medical", "rescue", "first_aid") and not db.scalar(select(Membership.responder_authorized)
            .where(Membership.org_id == vol.org_id, Membership.user_id == vol.user_id)):
        raise conflict("responder_authorization_required", "Specialized response requires association authorization.")
    if need and need.category == "health" and need.kind == "service" and data.skill not in ("medical","first_aid"):
        raise conflict("medical_qualification_required", "Assign a qualified emergency responder.")
    if not available_now(vol, utcnow()):
        raise conflict("volunteer_unavailable", "This volunteer is not available.")
    if inc.area_id is None or vol.area_id != inc.area_id:
        raise conflict("outside_service_area", "This volunteer does not serve the incident's area.")
    active = db.execute(
        select(func.count()).select_from(Task).where(Task.assignee_id == vol.id, Task.state.in_(ACTIVE_TASK_STATES))
    ).scalar_one()
    if active >= vol.capacity:
        raise conflict("at_capacity", "This volunteer has no remaining capacity.")
    if db.scalar(select(Task.id).where(Task.incident_id==inc.id,Task.assignee_id==vol.id,
                                       Task.need_id==data.need_id,Task.state.in_(ACTIVE_TASK_STATES)).limit(1)):
        raise conflict("already_assigned", "This responder is already assigned to this intervention.")
    task = proposal or Task(incident_id=inc.id, need_id=data.need_id, role=data.role,
                            kind="service" if need and need.kind != "goods" else "delivery",
                            skill=data.skill, created_by=p.user_id)
    task.assignee_id,task.assigned_at,task.state = vol.id,utcnow(),"assigned"
    if data.reason:
        task.reason=data.reason
    if proposal:
        bump(task)
    db.add(task)
    bump(vol)
    db.flush()
    if data.role == "primary":
        inc.state = "ASSIGNED"
    touch(db, inc, "assigned")
    audit(db, p.user_id, "incident.assign", "task", task.id, version=inc.version, incident_id=inc.id,
          reason=data.reason, volunteer_id=str(vol.id), role=data.role, skill=data.skill,
          replaced_task=str(current.id) if current is not None and data.role == "primary" else None)
    return task


_TRANSITIONS = {
    "progress": ({"in_progress"}, "in_progress"),
    "arrive": ({"in_progress"}, "in_progress"),
    "fail": ({"accepted","in_progress"}, "failed"),
    "accept": ({"assigned"}, "accepted"),
    "decline": ({"assigned", "accepted"}, "declined"),
    "start": ({"accepted"}, "in_progress"),
    "complete": ({"accepted", "in_progress"}, "done"),
    "request_reassignment": ({"assigned", "accepted", "in_progress"}, "reassign_requested"),
}


def transition(db: Session, p: Principal, task_id: uuid.UUID, data: TaskTransitionIn) -> Task:
    t0 = db.get(Task, task_id)
    if t0 is None:
        raise not_found("task")
    inc = lock_incident(db, t0.incident_id)
    task = db.execute(select(Task).where(Task.id == task_id).with_for_update()).scalar_one()
    if p.volunteer_id is None or task.assignee_id != p.volunteer_id:
        raise not_found("task")
    if data.action == "arrive":
        if task.skill not in p.responder_skills:
            raise AppError(403, "responder_authorization_required", "Current responder authorization is required.")
        if db.scalar(select(AuditEvent.id).where(
                AuditEvent.object_type == "task", AuditEvent.object_id == task.id,
                AuditEvent.actor_id == p.user_id, AuditEvent.action == "task.arrive")):
            raise conflict("already_arrived", "Arrival already recorded.")
    if task.skill in ("medical", "first_aid", "rescue") and data.action in ("accept", "start", "progress", "complete", "arrive"):
        volunteer = db.get(Volunteer, task.assignee_id)
        authorized = db.scalar(select(Membership.responder_authorized).where(
            Membership.org_id == volunteer.org_id, Membership.user_id == p.user_id))
        verified = db.scalar(select(VolunteerSkill.verified).where(
            VolunteerSkill.volunteer_id == volunteer.id, VolunteerSkill.skill == task.skill))
        if not authorized or not verified:
            raise AppError(403, "responder_authorization_required", "Current responder authorization is required.")
    check_version(task, data.expected_version)
    allowed, target = _TRANSITIONS[data.action]
    if task.state not in allowed:
        raise conflict("invalid_transition", f"Cannot {data.action} a task that is {task.state}.")
    if data.action in ("decline", "request_reassignment", "progress", "fail") and not (data.reason or "").strip():
        raise invalid("A reason is required", {"reason": "required"})
    if data.action == "complete" and not data.outcome:
        raise invalid("Record the outcome", {"outcome": "required"})
    now = utcnow()
    task.state = target
    task.updated_at = now
    if data.reason:
        task.reason = data.reason
    if data.action == "accept":
        task.accepted_at = now
    elif data.action == "start":
        task.started_at = now
    elif data.action in ("complete","fail"):
        task.completed_at = now
        task.outcome = data.outcome
    bump(task)
    if task.role == "primary":
        if data.action == "accept" and inc.state == "ASSIGNED":
            inc.state = "ACCEPTED"
        elif data.action == "start" and inc.state in ("ASSIGNED", "ACCEPTED"):
            inc.state = "IN_PROGRESS"
        elif data.action == "decline" and inc.state in ("ASSIGNED", "ACCEPTED"):
            inc.state = "TRIAGED"
        elif data.action == "fail":
            inc.needs_review = True
            inc.state = "TRIAGED"
        elif data.action == "request_reassignment":
            inc.needs_review = True
            inc.review_note = "Responder requested reassignment."
    touch(db, inc, f"task_{data.action}")
    audit(db, p.user_id, f"task.{data.action}", "task", task.id, version=task.version, incident_id=inc.id,
          reason=data.reason, outcome_recorded=bool(data.outcome))
    return task


def own_task_query(p: Principal):
    if p.volunteer_id is None:
        raise AppError(403, "forbidden", "volunteer access required")
    return select(Task).where(Task.assignee_id == p.volunteer_id)


def my_tasks(db: Session, p: Principal) -> list[dict[str, Any]]:
    tasks = db.scalars(own_task_query(p).order_by(
        Task.state.in_(ACTIVE_TASK_STATES).desc(), Task.created_at.desc())).all()
    from ..models import Item, FieldCustody, Reservation

    items = {i.id: i for i in db.execute(select(Item)).scalars()}
    areas = {a.id: a for a in db.execute(select(Area)).scalars()}
    out = []
    arrivals = dict(db.execute(select(AuditEvent.object_id, func.min(AuditEvent.created_at)).where(
        AuditEvent.actor_id == p.user_id, AuditEvent.object_type == "task",
        AuditEvent.action == "task.arrive",
        AuditEvent.object_id.in_([task.id for task in tasks])).group_by(AuditEvent.object_id)).all())
    for t in tasks:
        active = t.state in ACTIVE_TASK_STATES
        emergency = active and t.skill in p.responder_skills
        inc = db.get(Incident, t.incident_id)
        assert inc is not None
        needs = db.execute(
            select(Need).where(Need.incident_id == inc.id, Need.review_status == "confirmed")
            .order_by(Need.created_at, Need.id)
        ).scalars().all()
        if not active:
            needs = []
        if t.need_id:
            needs = [n for n in needs if n.id == t.need_id]
        qty = quantities_for(db, list(needs))
        area = areas.get(inc.area_id) if inc.area_id else None
        out.append({
            "id": t.id, "state": t.state, "role": t.role, "kind": t.kind, "skill": t.skill,
            "accepted_at": t.accepted_at, "started_at": t.started_at, "completed_at": t.completed_at,
            "arrived_at": arrivals.get(t.id), "authorized_response": emergency,
            "reason": t.reason, "outcome": t.outcome, "version": t.version, "created_at": t.created_at,
            "incident": {
                "id": inc.id, "public_ref": inc.public_ref, "state": inc.state,
                "severity": inc.reviewed_severity, "landmark": inc.landmark if active else None,
                "condition":inc.reported_condition if emergency else None,
                "latitude":inc.lat if emergency else None,"longitude":inc.lon if emergency else None,
                "accuracy":inc.accuracy_m if emergency else None,"fix_at":inc.fix_at if emergency else None,
                "area": {"name": area.name, "name_ar": area.name_ar} if area else None,
                "cancellation_status": inc.cancellation_status,
            },
            "needs": [serialize_need(n, qty[n.id], items) for n in needs],
            "reservations": _reservations_view(db, [n.id for n in needs]),
            "custody": [{"id": c.id, "label": n.original_label, "unit": n.unit, "version": c.version,
                         "remaining": c.issued-c.delivered-c.returned-c.lost}
                        for c,n in db.execute(select(FieldCustody,Need)
                            .join(Reservation,Reservation.id==FieldCustody.reservation_id)
                            .join(Need,Need.id==Reservation.need_id)
                            .where(FieldCustody.task_id==t.id,FieldCustody.issued>FieldCustody.delivered+FieldCustody.returned+FieldCustody.lost)
                            .order_by(FieldCustody.created_at,FieldCustody.id))],
        })
    return out


def patch_me(db: Session, p: Principal, data: VolunteerPatchIn) -> Volunteer:
    if p.volunteer_profile_id is None:
        raise AppError(403, "forbidden", "volunteer access required")
    vol = db.execute(select(Volunteer).where(Volunteer.id == p.volunteer_profile_id).with_for_update()).scalar_one()
    check_version(vol, data.expected_version)
    if data.available is not None:
        vol.available = data.available
    for field in ("available_from", "available_until", "contact", "experience"):
        if field in data.model_fields_set:
            setattr(vol, field, getattr(data, field))
    if vol.available_from and vol.available_until and vol.available_from >= vol.available_until:
        raise invalid("Availability must end after its starting time.")
    if data.capacity is not None:
        vol.capacity = data.capacity
    if data.area_id is not None:
        if db.get(Area, data.area_id) is None:
            raise invalid("Unknown area", {"area_id": "unknown"})
        vol.area_id = data.area_id
    bump(vol)
    audit(db, p.user_id, "volunteer.update", "volunteer", vol.id, version=vol.version,
          available=vol.available, capacity=vol.capacity)
    return vol


def verify_skill(db: Session, p: Principal, volunteer_id: uuid.UUID, skill: str) -> VolunteerSkill:
    if skill not in SKILLS:
        raise invalid("Unknown skill", {"skill": ", ".join(SKILLS)})
    vol = db.execute(select(Volunteer).where(Volunteer.id == volunteer_id).with_for_update()).scalar_one_or_none()
    if vol is None:
        raise not_found("volunteer")
    p.require_coordinator(vol.org_id)
    if vol.user_id == p.user_id:
        raise AppError(403, "self_verification", "Another coordinator must verify the skill.")
    row = db.execute(
        select(VolunteerSkill).where(VolunteerSkill.volunteer_id == vol.id, VolunteerSkill.skill == skill)
    ).scalar_one_or_none()
    if row is None:
        row = VolunteerSkill(volunteer_id=vol.id, skill=skill)
        db.add(row)
    row.verified = True
    row.verified_by = p.user_id
    row.verified_at = utcnow()
    bump(vol)
    audit(db, p.user_id, "volunteer.verify_skill", "volunteer", vol.id, version=vol.version, skill=skill)
    return row
