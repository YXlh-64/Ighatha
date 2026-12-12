"""Warehouses, items, lots, stock movements, manual reservations and confirmed deliveries."""
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..errors import AppError, conflict, invalid, not_found
from ..models import (
    Area,
    Delivery,
    IdempotencyKey,
    Incident,
    Item,
    Lot,
    Need,
    Organization,
    Reservation,
    StockMovement,
    Task,
    Warehouse,
    WarehouseArea,
    utcnow,
)
from ..schemas import CoverageIn, DeliveryIn, ItemIn, LotIn, StockMovementIn, WarehouseIn
from .auth import Principal, require_incident_coordinator
from .common import audit, bump, check_version, idempotent
from .incidents import lock_incident, release_reservation, touch
from .ledger import lot_available, quantities_for

# --------------------------------------------------------------------------- reads


def list_items(db: Session, search: str | None = None) -> list[dict[str, Any]]:
    query = select(Item)
    if search is not None:
        # Match the model's catalogue label against current names, product codes and categories.
        document = func.concat_ws(" ", Item.name, Item.name_ar, func.replace(Item.code, "_", " "), Item.category)
        query = query.where(func.to_tsvector("english", document).bool_op("@@")(
            func.plainto_tsquery("english", search.replace("_", " "))
        ))
    return [
        {"id": i.id, "code": i.code, "name": i.name, "name_ar": i.name_ar, "category": i.category,
         "unit": i.unit}
        for i in db.scalars(query.order_by(Item.code))
    ]


def list_warehouses(db: Session, p: Principal) -> list[dict[str, Any]]:
    p.require_stock()
    now = utcnow()
    soon = now + timedelta(days=7)
    whs = db.execute(
        select(Warehouse).where(Warehouse.id.in_(p.warehouse_ids)).order_by(Warehouse.name)
    ).scalars().all()
    orgs = {o.id: o.name for o in db.execute(select(Organization)).scalars()}
    areas = {a.id: a for a in db.execute(select(Area)).scalars()}
    items = {i.id: i for i in db.execute(select(Item)).scalars()}
    out = []
    for w in whs:
        cov = db.execute(select(WarehouseArea).where(WarehouseArea.warehouse_id == w.id)).scalars().all()
        lots = db.execute(select(Lot).where(Lot.warehouse_id == w.id).order_by(Lot.expires_at.nulls_last())).scalars().all()
        stock: dict[uuid.UUID, dict[str, Any]] = {}
        for lot in lots:
            it = items[lot.item_id]
            s = stock.setdefault(it.id, {"item_id": it.id, "code": it.code, "name": it.name,
                                         "name_ar": it.name_ar, "unit": it.unit, "on_hand": 0,
                                         "reserved": 0, "available": 0, "expiring_7d": 0, "expired": 0})
            s["on_hand"] += lot.on_hand
            s["reserved"] += lot.reserved
            s["available"] += lot_available(lot, now)
            if lot.expires_at is not None and lot.expires_at <= now:
                s["expired"] += lot.on_hand
            elif lot.expires_at is not None and lot.expires_at <= soon:
                s["expiring_7d"] += lot.on_hand - lot.reserved
        out.append({
            "id": w.id, "name": w.name, "org_id": w.org_id, "org": orgs.get(w.org_id),
            "area": {"id": w.area_id, "name": areas[w.area_id].name} if w.area_id in areas else None,
            "operational_status": w.operational_status, "capacity_note": w.capacity_note,
            "address":w.address, "latitude":w.latitude, "longitude":w.longitude,
            "coverage": [{"area_id": c.area_id, "area": areas[c.area_id].name, "travel_cost": c.travel_cost,
                          "reachable": c.reachable} for c in cov],
            "stock": list(stock.values()),
            "lots": [{"id": lot.id, "item_id": lot.item_id, "item": items[lot.item_id].code,
                      "expires_at": lot.expires_at, "quarantined":lot.quarantined, "on_hand": lot.on_hand, "reserved": lot.reserved,
                      "available": lot_available(lot, now), "version": lot.version} for lot in lots],
            "version": w.version,
        })
    return out


# --------------------------------------------------------------------------- writes


def create_warehouse(db: Session, p: Principal, data: WarehouseIn) -> Warehouse:
    p.require_coordinator(data.org_id)
    w = Warehouse(org_id=data.org_id, name=data.name, area_id=data.area_id)
    db.add(w)
    db.flush()
    audit(db, p.user_id, "warehouse.create", "warehouse", w.id, version=1)
    return w


def set_coverage(db: Session, p: Principal, warehouse_id: uuid.UUID, data: CoverageIn) -> None:
    w = db.execute(select(Warehouse).where(Warehouse.id == warehouse_id).with_for_update()).scalar_one_or_none()
    if w is None:
        raise not_found("warehouse")
    p.require_stock(w.id)
    if db.get(Area, data.area_id) is None:
        raise invalid("Unknown area", {"area_id": "unknown"})
    row = db.get(WarehouseArea, (w.id, data.area_id))
    if row is None:
        db.add(WarehouseArea(warehouse_id=w.id, area_id=data.area_id, travel_cost=data.travel_cost,
                             reachable=data.reachable))
    else:
        row.travel_cost = data.travel_cost
        row.reachable = data.reachable
    bump(w)
    audit(db, p.user_id, "warehouse.coverage", "warehouse", w.id, version=w.version,
          area_id=str(data.area_id), cost=data.travel_cost, reachable=data.reachable)


def create_item(db: Session, p: Principal, data: ItemIn) -> Item:
    if not p.coordinator_orgs:
        p.require_stock()
    if db.execute(select(Item.id).where(Item.code == data.code)).first():
        raise conflict("item_exists", "An item with this code exists.")
    it = Item(**data.model_dump())
    db.add(it)
    db.flush()
    audit(db, p.user_id, "item.create", "item", it.id)
    return it


def create_lot(db: Session, p: Principal, data: LotIn) -> Lot:
    w = db.get(Warehouse, data.warehouse_id)
    if w is None:
        raise not_found("warehouse")
    p.require_stock(w.id)
    if db.get(Item, data.item_id) is None:
        raise invalid("Unknown item", {"item_id": "unknown"})
    lot = Lot(warehouse_id=w.id, item_id=data.item_id, expires_at=data.expires_at, on_hand=data.quantity)
    db.add(lot)
    db.flush()
    db.add(StockMovement(lot_id=lot.id, kind="receipt", quantity=data.quantity, actor_id=p.user_id,
                         reason="lot received"))
    audit(db, p.user_id, "lot.create", "lot", lot.id, version=1, quantity=data.quantity)
    return lot


def _lock_lot(db: Session, lot_id: uuid.UUID) -> Lot:
    lot = db.execute(select(Lot).where(Lot.id == lot_id).with_for_update()).scalar_one_or_none()
    if lot is None:
        raise not_found("lot")
    return lot


def authorize_stock_movement(db, p, data):
    """Apply current warehouse and case grants before replaying a saved operation."""
    p.require_stock()
    lot_id, need_id = data.lot_id, data.need_id
    if data.kind == "release" and data.reservation_id:
        reservation = db.get(Reservation, data.reservation_id)
        if reservation is None: raise not_found("reservation")
        lot_id, need_id = reservation.lot_id, reservation.need_id
    if lot_id:
        lot = db.get(Lot, lot_id)
        if lot is None: raise not_found("lot")
        p.require_stock(lot.warehouse_id)
    if need_id:
        need = db.get(Need, need_id)
        if need is None: raise not_found("need")
        require_incident_coordinator(db, p, db.get(Incident, need.incident_id))


def stock_movement(db: Session, p: Principal, data: StockMovementIn) -> dict[str, Any]:
    p.require_stock()
    if data.kind == "receipt":
        if not data.lot_id or data.quantity <= 0:
            raise invalid("receipt needs lot_id and a positive quantity")
        lot = _lock_lot(db, data.lot_id)
        p.require_stock(lot.warehouse_id)
        check_version(lot, data.expected_version)
        lot.on_hand += data.quantity
        bump(lot)
        db.add(StockMovement(lot_id=lot.id, kind="receipt", quantity=data.quantity, actor_id=p.user_id,
                             reason=data.reason))
        audit(db, p.user_id, "stock.receipt", "lot", lot.id, version=lot.version, quantity=data.quantity)
        return {"lot_id": lot.id, "version": lot.version}
    if data.kind == "correction":
        if not data.lot_id or not data.reason:
            raise invalid("correction needs lot_id and a reason", {"reason": "required"})
        lot = _lock_lot(db, data.lot_id)
        p.require_stock(lot.warehouse_id)
        check_version(lot, data.expected_version)
        if lot.on_hand + data.quantity < lot.reserved:
            raise conflict("insufficient_stock", "A correction cannot drop on-hand below reserved stock.")
        lot.on_hand += data.quantity
        bump(lot)
        db.add(StockMovement(lot_id=lot.id, kind="correction", quantity=data.quantity, actor_id=p.user_id,
                             reason=data.reason))
        audit(db, p.user_id, "stock.correction", "lot", lot.id, version=lot.version,
              quantity=data.quantity, reason=data.reason)
        return {"lot_id": lot.id, "version": lot.version}
    if data.kind == "reserve":
        if not data.lot_id or not data.need_id or data.quantity <= 0:
            raise invalid("reserve needs lot_id, need_id and a positive quantity")
        return manual_reserve(db, p, data.need_id, data.lot_id, data.quantity, data.reason)
    # release
    if not data.reservation_id:
        raise invalid("release needs reservation_id")
    res = db.get(Reservation, data.reservation_id)
    if res is None:
        raise not_found("reservation")
    need = db.get(Need, res.need_id)
    inc = lock_incident(db, need.incident_id)  # type: ignore[union-attr]
    require_incident_coordinator(db, p, inc)
    res = db.execute(select(Reservation).where(Reservation.id == res.id).with_for_update()).scalar_one()
    released = release_reservation(db, p.user_id, res, data.reason or "released by coordinator", data.quantity)
    touch(db, inc, "reservation_released")
    audit(db, p.user_id, "stock.release", "reservation", res.id, version=res.version, incident_id=inc.id,
          quantity=released, reason=data.reason)
    return {"reservation_id": res.id, "released": released}


def manual_reserve(db: Session, p: Principal, need_id: uuid.UUID, lot_id: uuid.UUID, quantity: int,
                   reason: str | None, *, requester: Principal | None = None) -> dict[str, Any]:
    """Same checks as plan approval: scope, item match, open demand, usable available stock."""
    need = db.get(Need, need_id)
    if need is None:
        raise not_found("need")
    inc = lock_incident(db, need.incident_id)
    require_incident_coordinator(db, requester or p, inc)
    need = db.execute(select(Need).where(Need.id == need_id).with_for_update()).scalar_one()
    lot = _lock_lot(db, lot_id)
    p.require_stock(lot.warehouse_id)
    now = utcnow()
    if inc.state in ("RESOLVED", "CANCELLED") or inc.cancellation_status != "none":
        raise conflict("incident_closed", "This incident is closed or being cancelled.")
    if inc.needs_reconcile:
        raise conflict("reconciliation_required", "Reconcile the updated request before allocating.")
    if need.review_status != "confirmed" or need.item_id is None or need.quantity is None:
        raise conflict("need_not_ready", "Confirm the item and quantity of this line first.")
    if need.item_id != lot.item_id:
        raise invalid("This lot holds a different item.", {"lot_id": "item mismatch"})
    open_qty = quantities_for(db, [need])[need.id].open_to_allocation or 0
    if quantity > open_qty:
        raise conflict("over_allocation", f"Only {open_qty} units are open to allocation.")
    if quantity > lot_available(lot, now):
        raise conflict("insufficient_stock", "Not enough usable stock in this lot.",
                       available=lot_available(lot, now))
    res = Reservation(need_id=need.id, lot_id=lot.id, allocated=quantity, created_by=p.user_id)
    db.add(res)
    db.flush()
    lot.reserved += quantity
    bump(lot)
    bump(need)
    db.add(StockMovement(lot_id=lot.id, kind="reserve", quantity=quantity, reservation_id=res.id,
                         actor_id=p.user_id, reason=reason or "manual reservation"))
    touch(db, inc, "reserved")
    audit(db, p.user_id, "stock.reserve", "reservation", res.id, version=1, incident_id=inc.id,
          quantity=quantity, reason=reason)
    return {"reservation_id": res.id, "allocated": quantity}


# --------------------------------------------------------------------------- deliveries


class LotExpired(Exception):
    pass


def confirm_delivery(db: Session, p: Principal, data: DeliveryIn, idem_key: str | None) -> dict[str, Any]:
    """Append a confirmed delivery once. Reduces on-hand and reserved; never exceeds reservation or need.

    Raises LotExpired after flagging the reservation; the caller commits the flag and returns 409.
    """
    task0 = db.get(Task, data.task_id)
    res0 = db.get(Reservation, data.reservation_id)
    if task0 is None or res0 is None:
        raise not_found("task or reservation")
    # Stable lock order: incident → need → lot → reservation → task.
    inc = lock_incident(db, task0.incident_id)
    is_assignee = p.volunteer_id is not None and task0.assignee_id == p.volunteer_id
    if not is_assignee:
        require_incident_coordinator(db, p, inc)
    need = db.execute(select(Need).where(Need.id == res0.need_id).with_for_update()).scalar_one()
    lot = _lock_lot(db, res0.lot_id)
    if not is_assignee:
        p.require_stock(lot.warehouse_id)
    res = db.execute(select(Reservation).where(Reservation.id == res0.id).with_for_update()).scalar_one()
    task = db.execute(select(Task).where(Task.id == task0.id).with_for_update()).scalar_one()

    def run() -> dict[str, Any]:
        if need.incident_id != task.incident_id:
            raise invalid("This reservation belongs to another incident.")
        if task.need_id is not None and task.need_id != need.id:
            raise invalid("This task covers another need line.")
        if task.state not in ("accepted", "in_progress"):
            raise conflict("task_not_active", "Accept or start the task before recording deliveries.")
        remaining = res.allocated - res.consumed - res.released
        still = quantities_for(db, [need])[need.id].still_needed
        if data.quantity > remaining:
            raise conflict("over_delivery", f"Only {remaining} reserved units remain.", remaining=remaining)
        if still is not None and data.quantity > still:
            raise conflict("over_delivery", f"Only {still} units are still needed.", remaining=still)
        now = utcnow()
        delivery = Delivery(need_id=need.id, reservation_id=res.id, task_id=task.id,
                            quantity=data.quantity, actor_id=p.user_id, note=data.note)
        db.add(delivery)
        db.flush()
        lot.on_hand -= data.quantity
        lot.reserved -= data.quantity
        bump(lot)
        res.consumed += data.quantity
        bump(res)
        bump(need)
        db.add(StockMovement(lot_id=lot.id, kind="distribution", quantity=data.quantity,
                             reservation_id=res.id, delivery_id=delivery.id, actor_id=p.user_id))
        if inc.state in ("ASSIGNED", "ACCEPTED"):
            inc.state = "IN_PROGRESS"
        if task.state == "accepted":
            task.state = "in_progress"
            task.started_at = now
            bump(task)
        touch(db, inc, "delivery_confirmed")
        audit(db, p.user_id, "delivery.confirm", "delivery", delivery.id, incident_id=inc.id,
              version=inc.version, quantity=data.quantity, need_id=str(need.id))
        return {"delivery_id": str(delivery.id), "need_id": str(need.id), "quantity": data.quantity}

    already = idem_key and db.execute(
        select(IdempotencyKey.id).where(IdempotencyKey.scope == f"user:{p.user_id}",
                                        IdempotencyKey.operation == "delivery",
                                        IdempotencyKey.key == idem_key)
    ).first()
    if not already and (lot.quarantined or (lot.expires_at is not None and lot.expires_at <= utcnow())):
        # Unusable stock: flag the reservation for release and replanning (committed by caller).
        res.needs_release = True
        bump(res)
        raise LotExpired()
    result, replayed = idempotent(db, scope=f"user:{p.user_id}", operation="delivery", key=idem_key,
                                  payload=data.model_dump(mode="json"), run=run)
    return {**result, "replayed": replayed}
