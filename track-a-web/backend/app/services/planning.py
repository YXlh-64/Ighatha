"""Plan preview (snapshot → solver → stored proposal) and atomic approval into reservations."""
from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..errors import AppError, conflict, invalid, not_found
from ..models import (
    Area,
    Incident,
    Item,
    Lot,
    Need,
    Organization,
    Plan,
    Reservation,
    StockMovement,
    Warehouse,
    WarehouseArea,
    utcnow,
)
from ..schemas import PlanPreviewIn
from ..solver import NeedIn, RouteIn, Snapshot, WarehouseIn, plan as solve
from .auth import Principal, visible_incident_filter
from .common import audit, bump, check_version, payload_digest
from .incidents import touch
from .ledger import lot_available, quantities_for

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="planner")
_slots = threading.BoundedSemaphore(4)


def _coverage_digest(rows: list[WarehouseArea]) -> str:
    return payload_digest(sorted(
        [str(r.warehouse_id), str(r.area_id), r.travel_cost, r.reachable] for r in rows
    ))


def build_snapshot(db: Session, p: Principal, data: PlanPreviewIn) -> dict[str, Any]:
    """Load every planning input from PostgreSQL. The caller supplies only scope filters."""
    p.require_coordinator()
    item = db.get(Item, data.item_id)
    if item is None:
        raise invalid("Unknown item", {"item_id": "unknown"})
    if data.unit != item.unit:
        raise invalid(f"Plans for this item use the unit '{item.unit}'", {"unit": item.unit})
    now = utcnow()

    q = (
        select(Need, Incident)
        .join(Incident, Incident.id == Need.incident_id)
        .where(Need.item_id == item.id, visible_incident_filter(p),
               Incident.state.notin_(("RESOLVED", "CANCELLED")),
               Need.review_status.notin_(("rejected", "closed")))
    )
    if data.area_ids:
        q = q.where(Incident.area_id.in_(data.area_ids))
    if data.need_ids:
        q = q.where(Need.id.in_(data.need_ids))
    rows = db.execute(q.order_by(Need.id)).all()
    qty = quantities_for(db, [n for n, _ in rows])

    needs: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for need, inc in rows:
        reason = None
        if inc.cancellation_status != "none":
            reason = "cancellation_pending"
        elif inc.needs_reconcile:
            reason = "reconciliation_required"
        elif inc.stale:
            reason = "stale_source"
        elif need.review_status != "confirmed":
            reason = "line_not_reviewed"
        elif inc.needs_review or inc.reviewed_severity is None:
            reason = "priority_not_reviewed"
        elif inc.area_id is None:
            reason = "no_service_area"
        elif need.quantity is None:
            reason = "unknown_quantity"
        elif need.unit not in (None, item.unit):
            reason = "unit_mismatch"
        elif (qty[need.id].open_to_allocation or 0) <= 0:
            reason = "nothing_open_to_allocate"
        base = {"need_id": str(need.id), "incident_id": str(inc.id), "public_ref": inc.public_ref,
                "label": need.original_label}
        if reason:
            excluded.append({**base, "reason": reason})
            continue
        waited_from = min(t for t in (inc.source_created_at, inc.arrived_at) if t is not None)
        age = max(0, min(int((now - waited_from).total_seconds() // 60), 525_600))
        needs.append({
            **base,
            "version": need.version,
            "demand": qty[need.id].open_to_allocation,
            "still_needed": qty[need.id].still_needed,
            "priority": inc.reviewed_severity,
            "age_minutes": age,
            "area_id": str(inc.area_id),
        })

    warehouses = db.execute(
        select(Warehouse).where(Warehouse.id.in_(p.warehouse_ids), Warehouse.org_id.in_(p.coordinator_orgs)).order_by(Warehouse.id)
    ).scalars().all()
    wh_ids = [w.id for w in warehouses]
    lots = db.execute(
        select(Lot).where(Lot.warehouse_id.in_(wh_ids), Lot.item_id == item.id).order_by(Lot.id)
    ).scalars().all() if wh_ids else []
    supply: dict[uuid.UUID, int] = {w.id: 0 for w in warehouses}
    for lot in lots:
        supply[lot.warehouse_id] += lot_available(lot, now)
    coverage = db.execute(
        select(WarehouseArea).where(WarehouseArea.warehouse_id.in_(wh_ids))
    ).scalars().all() if wh_ids else []
    routes = []
    cov = {(c.warehouse_id, c.area_id): c for c in coverage}
    for n in needs:
        for w in warehouses:
            c = cov.get((w.id, uuid.UUID(n["area_id"])))
            if c is not None and c.reachable:
                routes.append({"warehouse_id": str(w.id), "need_id": n["need_id"], "cost": c.travel_cost})
    orgs = {o.id: o.name for o in db.execute(select(Organization)).scalars()}
    areas = {a.id: a for a in db.execute(select(Area)).scalars()}
    return {
        "taken_at": now.isoformat(),
        "item": {"id": str(item.id), "code": item.code, "name": item.name, "name_ar": item.name_ar,
                 "unit": item.unit},
        "needs": needs,
        "excluded": excluded,
        "warehouses": [
            {"id": str(w.id), "name": w.name, "org": orgs.get(w.org_id, ""), "org_id": str(w.org_id),
             "area": areas[w.area_id].name if w.area_id in areas else None, "supply": supply[w.id]}
            for w in warehouses
        ],
        "routes": routes,
        "lot_versions": {str(lot.id): lot.version for lot in lots},
        "coverage_digest": _coverage_digest(list(coverage)),
        "area_names": {str(k): {"name": v.name, "name_ar": v.name_ar} for k, v in areas.items()},
    }


def _run_solver(snap: dict[str, Any]):
    s = Snapshot(
        needs=[NeedIn(n["need_id"], n["demand"], n["priority"], n["age_minutes"]) for n in snap["needs"]],
        warehouses=[WarehouseIn(w["id"], w["supply"]) for w in snap["warehouses"]],
        routes=[RouteIn(r["warehouse_id"], r["need_id"], r["cost"]) for r in snap["routes"]],
        time_budget_s=get_settings().planner_time_budget_s,
    )
    if not _slots.acquire(timeout=5):
        raise AppError(503, "planner_busy", "The planner is busy. Retry in a moment.")
    try:
        return _executor.submit(solve, s).result(timeout=get_settings().planner_time_budget_s + 10)
    finally:
        _slots.release()


def _describe(snap: dict[str, Any], cand) -> dict[str, Any]:
    wh = {w["id"]: w for w in snap["warehouses"]}
    nd = {n["need_id"]: n for n in snap["needs"]}
    lines = []
    for a in cand.allocations:
        n = nd[a.need_id]
        lines.append({
            "need_id": a.need_id, "incident_id": n["incident_id"], "public_ref": n["public_ref"],
            "label": n["label"], "area": snap["area_names"].get(n["area_id"]),
            "warehouse_id": a.warehouse_id, "warehouse": wh[a.warehouse_id]["name"],
            "org": wh[a.warehouse_id]["org"], "item_id": snap["item"]["id"], "unit": snap["item"]["unit"],
            "quantity": a.quantity,
        })
    uncovered = []
    for u in cand.uncovered:
        n = nd[u["need_id"]]
        uncovered.append({**u, "public_ref": n["public_ref"], "label": n["label"],
                          "area": snap["area_names"].get(n["area_id"])})
    planned = sum(1 for n in snap["needs"] if not any(u["need_id"] == n["need_id"] for u in cand.uncovered))
    return {
        "lines": lines,
        "objective": list(cand.objective),
        "units_planned": sum(a.quantity for a in cand.allocations),
        "units_open": sum(n["demand"] for n in snap["needs"]),
        "needs_fully_planned": planned,
        "needs_total": len(snap["needs"]),
        "uncovered": uncovered,
    }


def preview(db: Session, p: Principal, data: PlanPreviewIn) -> dict[str, Any]:
    """Read snapshot, end the read transaction, solve outside locks, then store the proposal."""
    snap = build_snapshot(db, p, data)
    db.rollback()  # no locks or open transaction while solving
    result = _run_solver(snap)
    proposed = _describe(snap, result.proposed)
    baseline = _describe(snap, result.baseline)
    now = utcnow()
    with db.begin():
        row = Plan(
            item_id=uuid.UUID(snap["item"]["id"]),
            unit=snap["item"]["unit"],
            scope={"area_ids": [str(a) for a in data.area_ids or []],
                   "need_ids": [str(n) for n in data.need_ids or []],
                   "org_ids": [str(o) for o in sorted(p.coordinator_orgs, key=str)]},
            snapshot=snap,
            baseline=baseline,
            proposed={**proposed, "chosen": result.chosen},
            uncovered=proposed["uncovered"],
            excluded=snap["excluded"],
            status="proposed",
            solver_status=result.status,
            elapsed_ms=result.elapsed_ms,
            author_id=p.user_id,
            created_at=now,
            expires_at=now + timedelta(minutes=get_settings().plan_ttl_minutes),
        )
        db.add(row)
        db.flush()
        audit(db, p.user_id, "plan.preview", "plan", row.id, version=1, item=snap["item"]["code"],
              status=result.status)
    return plan_view(row)


def plan_view(row: Plan) -> dict[str, Any]:
    return {
        "plan_id": row.id,
        "version": row.version,
        "expires_at": row.expires_at,
        "status": row.status,
        "solution_status": row.solver_status,
        "elapsed_ms": row.elapsed_ms,
        "item": row.snapshot.get("item"),
        "baseline": row.baseline,
        "proposed": row.proposed,
        "uncovered": row.uncovered,
        "excluded": row.excluded,
        "warehouses": row.snapshot.get("warehouses", []),
        "approved_at": row.approved_at,
    }


def get_plan(db: Session, p: Principal, plan_id: uuid.UUID) -> dict[str, Any]:
    p.require_coordinator()
    row = db.get(Plan, plan_id)
    if row is None or not set(row.scope.get("org_ids", [])) <= {str(o) for o in p.coordinator_orgs}:
        raise not_found("plan")
    if any(uuid.UUID(w["id"]) not in p.warehouse_ids for w in row.snapshot["warehouses"]):
        raise not_found("plan")
    return plan_view(row)


def approve(db: Session, p: Principal, plan_id: uuid.UUID, expected_version: int, choice: str) -> dict[str, Any]:
    """Recheck everything under lock; reserve lots earliest-expiry first; all-or-nothing."""
    p.require_coordinator()
    row = db.execute(select(Plan).where(Plan.id == plan_id).with_for_update()).scalar_one_or_none()
    if row is None or not set(row.scope.get("org_ids", [])) <= {str(o) for o in p.coordinator_orgs}:
        raise not_found("plan")
    check_version(row, expected_version)
    now = utcnow()
    if row.status != "proposed":
        raise conflict("plan_not_open", f"This plan is {row.status}.")
    if row.expires_at <= now:
        raise conflict("plan_outdated", "This plan expired. Recalculate.", reason="expired")
    snap = row.snapshot
    lines = (row.baseline if choice == "baseline" else row.proposed)["lines"]
    if not lines:
        raise conflict("plan_empty", "This plan allocates nothing.")
    need_versions = {n["need_id"]: n["version"] for n in snap["needs"]}
    item_id = row.item_id

    def outdated(reason: str, **extra: Any) -> AppError:
        return conflict("plan_outdated", "Stock, coverage or requests changed since this plan was "
                        "calculated. Nothing was reserved. Recalculate.", reason=reason, **extra)

    # Stable lock order: incidents → needs → lots.
    need_ids = sorted({uuid.UUID(l["need_id"]) for l in lines}, key=str)
    incident_ids = sorted({uuid.UUID(l["incident_id"]) for l in lines}, key=str)
    incidents = {
        i.id: i for i in db.execute(
            select(Incident).where(Incident.id.in_(incident_ids)).order_by(Incident.id).with_for_update()
        ).scalars()
    }
    needs = {
        n.id: n for n in db.execute(
            select(Need).where(Need.id.in_(need_ids)).order_by(Need.id).with_for_update()
        ).scalars()
    }
    for nid in need_ids:
        n = needs.get(nid)
        inc = incidents.get(n.incident_id) if n else None
        if n is None or inc is None or n.version != need_versions.get(str(nid)):
            raise outdated("need_changed", need_id=str(nid))
        if inc.state in ("RESOLVED", "CANCELLED") or inc.cancellation_status != "none" or inc.needs_reconcile:
            raise outdated("incident_changed", incident_id=str(inc.id))
        if n.review_status != "confirmed" or n.item_id != item_id:
            raise outdated("need_changed", need_id=str(nid))
    lot_ids = sorted((uuid.UUID(k) for k in snap["lot_versions"]), key=str)
    lots = {
        l.id: l for l in db.execute(
            select(Lot).where(Lot.id.in_(lot_ids)).order_by(Lot.id).with_for_update()
        ).scalars()
    } if lot_ids else {}
    for lid in lot_ids:
        lot = lots.get(lid)
        if lot is None or lot.version != snap["lot_versions"][str(lid)]:
            raise outdated("stock_changed")
    # New lots for this item since the snapshot do not invalidate (they only add supply).
    wh_ids = [uuid.UUID(w["id"]) for w in snap["warehouses"]]
    coverage = db.execute(
        select(WarehouseArea).where(WarehouseArea.warehouse_id.in_(wh_ids))
    ).scalars().all() if wh_ids else []
    if _coverage_digest(list(coverage)) != snap["coverage_digest"]:
        raise outdated("coverage_changed")
    wh_orgs = {uuid.UUID(w["id"]): uuid.UUID(w["org_id"]) for w in snap["warehouses"]}
    if not wh_orgs.keys() <= p.warehouse_ids or any(o not in p.coordinator_orgs for o in wh_orgs.values()):
        raise AppError(403, "forbidden", "You no longer coordinate every warehouse in this plan.")

    qty = quantities_for(db, list(needs.values()))
    per_need: dict[uuid.UUID, int] = {}
    for l in lines:
        per_need[uuid.UUID(l["need_id"])] = per_need.get(uuid.UUID(l["need_id"]), 0) + l["quantity"]
    for nid, total in per_need.items():
        if total > (qty[nid].open_to_allocation or 0):
            raise outdated("demand_changed", need_id=str(nid))

    reservations = []
    for l in sorted(lines, key=lambda l: (l["need_id"], l["warehouse_id"])):
        wid = uuid.UUID(l["warehouse_id"])
        need = needs[uuid.UUID(l["need_id"])]
        inc = incidents[need.incident_id]
        cov = next((c for c in coverage if c.warehouse_id == wid and c.area_id == inc.area_id), None)
        if cov is None or not cov.reachable:
            raise outdated("route_unavailable")
        candidates = sorted(
            (lot for lot in lots.values() if lot.warehouse_id == wid and lot_available(lot, now) > 0),
            key=lambda lot: (lot.expires_at is None, lot.expires_at or now, str(lot.id)),
        )
        left = l["quantity"]
        for lot in candidates:
            take = min(left, lot_available(lot, now))
            if take <= 0:
                continue
            res = Reservation(need_id=need.id, lot_id=lot.id, plan_id=row.id, allocated=take,
                              created_by=p.user_id)
            db.add(res)
            db.flush()
            lot.reserved += take
            bump(lot)
            db.add(StockMovement(lot_id=lot.id, kind="reserve", quantity=take, reservation_id=res.id,
                                 actor_id=p.user_id, reason=f"plan {row.id}"))
            reservations.append({"reservation_id": str(res.id), "need_id": str(need.id),
                                 "lot_id": str(lot.id), "quantity": take})
            left -= take
            if left == 0:
                break
        if left > 0:
            raise outdated("stock_changed")
    for need in needs.values():
        bump(need)
    for inc in incidents.values():
        touch(db, inc, "allocation_approved")
    row.status = "approved"
    row.approved_by = p.user_id
    row.approved_at = now
    bump(row)
    audit(db, p.user_id, "plan.approve", "plan", row.id, version=row.version, choice=choice,
          reservations=len(reservations))
    for inc in incidents.values():
        audit(db, p.user_id, "allocation.reserved", "incident", inc.id, version=inc.version,
              incident_id=inc.id, plan_id=str(row.id))
    return {"plan_id": row.id, "status": row.status, "version": row.version, "reservations": reservations}
