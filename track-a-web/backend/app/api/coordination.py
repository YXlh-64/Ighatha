"""Authenticated routes. Thin: parse, call one application service inside one transaction."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..errors import AppError, conflict, invalid
from ..models import Family
from ..schemas import (
    AssignIn, DashboardSummary,
    CoverageIn,
    DeliveryIn,
    FamilyIn,
    FieldAssessmentIn,
    ItemIn,
    LotIn,
    NeedCreateIn,
    NeedPatchIn,
    PlanApproveIn,
    PlanPreviewIn,
    ReasonIn,
    ReceiptOut,
    ResolveIn,
    StockMovementIn,
    TaskTransitionIn,
    TriageIn,
    VolunteerPatchIn,
    WarehouseIn,
)
from ..services import incidents as inc_svc
from ..services import inventory as inv_svc
from ..services import people as ppl_svc
from ..services import planning as plan_svc
from ..services import reports as rep_svc
from ..services.auth import Principal, require_incident_coordinator
from ..services.common import audit, audit_sensitive_read, idempotent
from .deps import principal, tx

router = APIRouter()

INCIDENT_STATES = {"RECEIVED", "TRIAGED", "ASSIGNED", "ACCEPTED", "IN_PROGRESS", "RESOLVED", "CANCELLED", "OPEN"}
VIEWS = {"unassigned_urgent", "partially_met", "outstanding", "unknown_quantity"}


# --------------------------------------------------------------------------- incidents


@router.get("/incidents", tags=["incidents"])
def list_incidents(
    area_id: uuid.UUID | None = None,
    type: str | None = Query(default=None, pattern="^(AID|SOS|ASSESSMENT)$"),
    state: str | None = None,
    owner_org_id: uuid.UUID | None = None,
    org_id: uuid.UUID | None = None,
    min_age_minutes: int | None = Query(default=None, ge=0, le=525600),
    needs_review: bool | None = None,
    view: str | None = None,
    item_id: uuid.UUID | None = None,
    limit: int | None = None,
    offset: int | None = None,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if state and state not in INCIDENT_STATES:
        raise invalid("Unknown state filter", {"state": "unknown"})
    if view and view not in VIEWS:
        raise invalid("Unknown view", {"view": "unknown"})
    s = get_settings()
    return inc_svc.list_incidents(
        db, p.coordinator_scope(db, org_id), area_id=area_id, type_=type, state=state, owner_org_id=owner_org_id,
        min_age_minutes=min_age_minutes, needs_review=needs_review, view=view, item_id=item_id,
        limit=limit, offset=offset, default_page=s.default_page_size, max_page=s.max_page_size,
    )


@router.get("/incidents/{incident_id}", tags=["incidents"])
def get_incident(incident_id: uuid.UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        detail = inc_svc.get_incident(db, p, incident_id)
        if detail.get("reported_condition") or detail.get("lat") is not None or any(
                n["category"] == "health" for n in detail["needs"]):
            audit_sensitive_read(db, p.user_id, "incident", incident_id)
        return detail


@router.get("/incidents/{owner}/{request_id}", tags=["incidents", "mesh"])
def get_incident_by_mesh_key(owner: str, request_id: str, p: Principal = Depends(principal),
                             db: Session = Depends(get_db)):
    """Alias kept for mesh clients: incident identified by (owner_fingerprint, request_id)."""
    inc = inc_svc.resolve_mesh_alias(db, owner, request_id)
    return get_incident(inc.id, p, db)


def _ok(inc) -> dict[str, Any]:
    return {"id": inc.id, "state": inc.state, "version": inc.version}


@router.post("/incidents/{incident_id}/triage", tags=["incidents"])
def triage(incident_id: uuid.UUID, data: TriageIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        return _ok(inc_svc.triage(db, p, incident_id, data))


@router.post("/incidents/{incident_id}/assign", tags=["incidents"])
def assign(incident_id: uuid.UUID, data: AssignIn, p: Principal = Depends(principal), db: Session = Depends(get_db),
           idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
    with tx(db):
        require_incident_coordinator(db, p, inc_svc.lock_incident(db, incident_id))
        def apply():
            task = ppl_svc.assign(db, p, incident_id, data)
            return {"task_id": str(task.id), "state": task.state, "version": task.version}
        result, replayed = idempotent(db, scope=f"user:{p.user_id}", operation="incident.assign", key=idempotency_key,
                                      payload={"id":str(incident_id),**data.model_dump(mode="json")}, run=apply)
        return {**result, "replayed":replayed}


@router.post("/incidents/{incident_id}/reconcile", tags=["incidents"])
def reconcile(incident_id: uuid.UUID, data: ReasonIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        return _ok(inc_svc.reconcile(db, p, incident_id, data.expected_version, data.reason))


@router.post("/incidents/{incident_id}/cancel-confirm", tags=["incidents"])
def cancel_confirm(incident_id: uuid.UUID, data: ReasonIn, p: Principal = Depends(principal),
                   db: Session = Depends(get_db)):
    with tx(db):
        return _ok(inc_svc.confirm_cancellation(db, p, incident_id, data.expected_version, data.reason))


@router.post("/incidents/{incident_id}/resolve", tags=["incidents"])
def resolve(incident_id: uuid.UUID, data: ResolveIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        return _ok(inc_svc.resolve(db, p, incident_id, data))


@router.post("/incidents/{owner}/{request_id}/{action}", tags=["incidents", "mesh"])
def mesh_alias_action(owner: str, request_id: str, action: str, body: dict[str, Any],
                      p: Principal = Depends(principal), db: Session = Depends(get_db)):
    """Mesh-client aliases for the same coordinator actions."""
    inc = inc_svc.resolve_mesh_alias(db, owner, request_id)
    handlers = {
        "triage": lambda: triage(inc.id, TriageIn.model_validate(body), p, db),
        "assign": lambda: assign(inc.id, AssignIn.model_validate(body), p, db, None),
        "reconcile": lambda: reconcile(inc.id, ReasonIn.model_validate(body), p, db),
        "cancel-confirm": lambda: cancel_confirm(inc.id, ReasonIn.model_validate(body), p, db),
        "resolve": lambda: resolve(inc.id, ResolveIn.model_validate(body), p, db),
    }
    if action not in handlers:
        raise AppError(404, "not_found", "unknown action")
    return handlers[action]()


@router.post("/intake/field", response_model=ReceiptOut, status_code=201, tags=["intake"])
def field_assessment(data: FieldAssessmentIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        return inc_svc.create_field_assessment(db, p, data)


# --------------------------------------------------------------------------- needs & families


@router.get("/needs", tags=["needs"])
def list_needs(incident_id: uuid.UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return inc_svc.get_incident(db, p, incident_id)["needs"]


@router.post("/needs", status_code=201, tags=["needs"])
def create_need(data: NeedCreateIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        n = inc_svc.add_need(db, p, data)
        return {"id": n.id, "version": n.version}


@router.patch("/needs/{need_id}", tags=["needs"])
def patch_need(need_id: uuid.UUID, data: NeedPatchIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        n = inc_svc.patch_need(db, p, need_id, data)
        return {"id": n.id, "version": n.version, "review_status": n.review_status}


@router.get("/families", tags=["needs"])
def list_families(org_id: uuid.UUID | None = None, q: str | None = Query(default=None, max_length=40), p: Principal = Depends(principal),
                  db: Session = Depends(get_db)):
    p.require_field()
    stmt = select(Family).where(Family.org_id.in_(p.coordinator_orgs | p.field_orgs), Family.merged_into.is_(None)).order_by(Family.opaque_ref).limit(50)
    if org_id:
        stmt = stmt.where(Family.org_id == org_id)
    if q:
        stmt = stmt.where(Family.opaque_ref.ilike(f"%{q}%"))
    return [{"id": f.id, "opaque_ref": f.opaque_ref, "org_id": f.org_id, "household_size": f.household_size, "area_id": f.area_id}
            for f in db.execute(stmt).scalars()]


@router.post("/families", status_code=201, tags=["needs"])
def create_family(data: FamilyIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_field(data.org_id)
    with tx(db):
        if db.execute(select(Family.id).where(Family.opaque_ref == data.opaque_ref)).first():
            raise conflict("family_exists", "This family reference exists.")
        f = Family(**data.model_dump())
        db.add(f)
        db.flush()
        audit(db, p.user_id, "family.create", "family", f.id)
        return {"id": f.id}


# --------------------------------------------------------------------------- inventory


@router.get("/items", tags=["inventory"])
def items(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return inv_svc.list_items(db)


@router.post("/items", status_code=201, tags=["inventory"])
def create_item(data: ItemIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        return {"id": inv_svc.create_item(db, p, data).id}


@router.get("/warehouses", tags=["inventory"])
def warehouses(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return inv_svc.list_warehouses(db, p)


@router.post("/warehouses", status_code=201, tags=["inventory"])
def create_warehouse(data: WarehouseIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        return {"id": inv_svc.create_warehouse(db, p, data).id}


@router.post("/warehouses/{warehouse_id}/coverage", tags=["inventory"])
def set_coverage(warehouse_id: uuid.UUID, data: CoverageIn, p: Principal = Depends(principal),
                 db: Session = Depends(get_db)):
    with tx(db):
        inv_svc.set_coverage(db, p, warehouse_id, data)
    return {"status": "ok"}


@router.get("/lots", tags=["inventory"])
def lots(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return [lot for w in inv_svc.list_warehouses(db, p) for lot in w["lots"]]


@router.post("/lots", status_code=201, tags=["inventory"])
def create_lot(data: LotIn, key: str | None = Header(default=None,alias="Idempotency-Key",max_length=128), p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        from ..services.logistics import once
        p.require_stock(data.warehouse_id)
        return once(db,p,key,"stock.new_lot",data.model_dump(mode="json"),
                    lambda: {"id":str(inv_svc.create_lot(db,p,data).id)})


@router.post("/stock/movements", tags=["inventory"])
def stock_movement(data: StockMovementIn, p: Principal = Depends(principal), db: Session = Depends(get_db),
                   idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
    with tx(db):
        inv_svc.authorize_stock_movement(db,p,data)
        result, replayed = idempotent(
            db, scope=f"user:{p.user_id}", operation="stock_movement", key=idempotency_key,
            payload=data.model_dump(mode="json"), run=lambda: inv_svc.stock_movement(db, p, data),
        )
        return {**result, "replayed": replayed}


# --------------------------------------------------------------------------- volunteers & tasks


@router.get("/volunteers", tags=["people"])
def volunteers(incident_id: uuid.UUID | None = None, skill: str | None = Query(default=None, max_length=40),
               p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return ppl_svc.list_volunteers(db, p, incident_id, skill)


@router.patch("/volunteers/me", tags=["people"])
def patch_me(data: VolunteerPatchIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        v = ppl_svc.patch_me(db, p, data)
        return {"id": v.id, "available": v.available, "capacity": v.capacity, "version": v.version}


@router.get("/volunteers/me", tags=["people"])
def get_me_volunteer(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from ..models import Volunteer, VolunteerSkill

    if p.volunteer_profile_id is None:
        raise AppError(403, "forbidden", "volunteer access required")
    v = db.get(Volunteer, p.volunteer_profile_id)
    skills = [{"skill": row.skill, "verified": row.verified} for row in
              db.scalars(select(VolunteerSkill).where(VolunteerSkill.volunteer_id == v.id))]
    return {"id": v.id, "skills": skills, "contact":v.contact, "experience":v.experience, "available": v.available, "capacity": v.capacity, "area_id": v.area_id, "available_from":v.available_from, "available_until":v.available_until,
            "version": v.version}


@router.post("/volunteers/{volunteer_id}/skills/{skill}/verify", tags=["people"])
def verify_skill(volunteer_id: uuid.UUID, skill: str, p: Principal = Depends(principal),
                 db: Session = Depends(get_db)):
    with tx(db):
        row = ppl_svc.verify_skill(db, p, volunteer_id, skill)
        return {"skill": row.skill, "verified": row.verified}


@router.get("/tasks", tags=["people"])
def tasks(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    with tx(db):
        result = ppl_svc.my_tasks(db, p)
        for task in result:
            case = task["incident"]
            if case["condition"] or case["latitude"] is not None:
                audit_sensitive_read(db, p.user_id, "incident", case["id"])
        return result


@router.post("/tasks/{task_id}/transition", tags=["people"])
def task_transition(task_id: uuid.UUID, data: TaskTransitionIn, p: Principal = Depends(principal),
                    db: Session = Depends(get_db)):
    with tx(db):
        t = ppl_svc.transition(db, p, task_id, data)
        return {"id": t.id, "state": t.state, "version": t.version}


@router.post("/deliveries", status_code=201, tags=["people"])
def deliveries(data: DeliveryIn, p: Principal = Depends(principal), db: Session = Depends(get_db),
               idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
    expired = False
    result: dict[str, Any] = {}
    with tx(db):
        try:
            result = inv_svc.confirm_delivery(db, p, data, idempotency_key)
        except inv_svc.LotExpired:
            expired = True  # commit the needs_release flag, then report the conflict
    if expired:
        raise conflict("lot_expired", "This stock has expired. The reservation was flagged for release "
                       "and replanning.")
    return result


# --------------------------------------------------------------------------- planning & analytics


@router.post("/plans/preview", tags=["planning"])
def plan_preview(data: PlanPreviewIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return plan_svc.preview(db, p, data)


@router.get("/plans/{plan_id}", tags=["planning"])
def get_plan(plan_id: uuid.UUID, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return plan_svc.get_plan(db, p, plan_id)


@router.post("/plans/{plan_id}/approve", tags=["planning"])
def plan_approve(plan_id: uuid.UUID, data: PlanApproveIn, p: Principal = Depends(principal),
                 db: Session = Depends(get_db)):
    with tx(db):
        return plan_svc.approve(db, p, plan_id, data.expected_version, data.choice)


@router.get("/analytics", tags=["reports"])
def analytics(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return rep_svc.analytics(db, p)


@router.get("/dashboard/summary", tags=["reports"],response_model=DashboardSummary)
def dashboard(org_id: uuid.UUID | None = None, hours: int | None = Query(default=None, ge=1, le=8760),
              p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return rep_svc.dashboard(db, p.coordinator_scope(db, org_id), hours)
