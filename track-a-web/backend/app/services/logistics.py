"""Manual movements only. One database transaction per action; retries reuse the original result."""

from uuid import UUID
from sqlalchemy import or_, select, func
from sqlalchemy.orm import Session
from ..errors import conflict, invalid, not_found
from ..models import (
    Delivery,
    FieldCustody,
    Incident,
    Item,
    Lot,
    Need,
    Organization,
    Reservation,
    StockMovement,
    Task,
    Transfer,
    Warehouse,
    utcnow,
)
from .auth import Principal, require_incident_coordinator
from .common import audit, bump, check_version, idempotent
from .incidents import lock_incident, touch
from .ledger import lot_available, quantities_for


def once(db, p, key, operation, payload, apply):
    result, replayed = idempotent(
        db, scope=f"user:{p.user_id}", key=key, operation=operation, payload=payload, run=apply
    )
    return {**result, "replayed": replayed}


def site(db, wid):
    wh = db.get(Warehouse, wid)
    if wh is None or not db.get(Organization, wh.org_id).approved:
        raise not_found("active warehouse")
    return wh


def transfer_view(row):
    return {
        "id": str(row.id),
        "state": row.state,
        "source_wh": str(row.source_wh),
        "destination_wh": str(row.destination_wh),
        "item_id": str(row.item_id),
        "requested": row.requested,
        "approved": row.approved,
        "dispatched": row.dispatched,
        "received": row.received,
        "lost": row.lost,
        "in_transit": row.dispatched - row.received - row.lost,
        "version": row.version,
    }


def transfer_query(p):
    p.require_stock()
    sites = select(Warehouse.id).where(Warehouse.id.in_(p.warehouse_ids))
    return select(Transfer).where(or_(Transfer.source_wh.in_(sites), Transfer.destination_wh.in_(sites)))


def transfers(db, p):
    return [
        transfer_view(t)
        for t in db.scalars(
            transfer_query(p)
            .order_by(Transfer.created_at.desc(), Transfer.id)
            .limit(100)
        )
    ]


def request_transfer(db, p, data, key):
    src, dest = site(db, data.source_wh), site(db, data.destination_wh)
    if not p.warehouse_ids.intersection([src.id,dest.id]):
        raise not_found("managed warehouse")
    if src.id == dest.id or not db.get(Item, data.item_id):
        raise invalid("Select distinct warehouses and a catalogued item.")

    def apply():
        row = Transfer(
            source_wh=src.id, destination_wh=dest.id, item_id=data.item_id, requested=data.quantity,
            state="requested" if dest.id in p.warehouse_ids else "awaiting_destination"
        )
        db.add(row)
        db.flush()
        audit(db, p.user_id, "transfer.request", "transfer", row.id, quantity=data.quantity)
        return transfer_view(row)

    return once(db, p, key, "transfer.request", data.model_dump(mode="json"), apply)


def progress_transfer(db, p, tid, action, data, key):
    row = db.get(Transfer, tid, with_for_update=True)
    if not row:
        raise not_found("transfer")
    src, dest = site(db, row.source_wh), site(db, row.destination_wh)
    if action in ("cancel", "reject"):
        if not p.warehouse_ids.intersection([src.id, dest.id]):
            raise not_found("transfer")
    else:
        p.require_stock(dest.id if action in ("receive", "loss","endorse") else src.id)

    def apply():
        check_version(row, data.expected_version)
        n = data.quantity
        movement = None
        if action == "endorse":
            if row.state != "awaiting_destination":
                raise conflict("invalid_transfer", "Destination approval is not pending.")
            row.state = "requested"
        elif action == "reject":
            if row.state not in ("requested","awaiting_destination") or not data.reason.strip():
                raise invalid("Reject a pending proposal with a reason.")
            row.state = "rejected"
        elif action == "approve":
            if row.state != "requested" or n is None or n > row.requested:
                raise conflict("invalid_transfer", "Check the requested quantity and state.")
            lot = db.get(Lot, data.lot_id, with_for_update=True) if data.lot_id else None
            if not lot or lot.warehouse_id != src.id or lot.item_id != row.item_id:
                raise not_found("source batch")
            if n > lot_available(lot, utcnow()):
                raise conflict("insufficient_stock", "Insufficient usable stock.")
            lot.reserved += n
            row.lot_id, row.approved, row.state = lot.id, n, "reserved"
            movement = "reserve"
        elif action == "cancel":
            if row.state not in ("requested","awaiting_destination", "reserved"):
                raise conflict("already_dispatched", "Only an undispatched transfer can be cancelled.")
            if row.lot_id:
                lot = db.get(Lot, row.lot_id, with_for_update=True)
                n = row.approved
                lot.reserved -= n
                movement = "release"
            row.state = "cancelled"
        elif action == "dispatch":
            if row.state != "reserved":
                raise conflict("not_reserved", "Reserve the transfer before dispatch.")
            lot = db.get(Lot, row.lot_id, with_for_update=True)
            if lot.quarantined or (lot.expires_at and lot.expires_at <= utcnow()):
                raise conflict("batch_unusable", "Batch is quarantined or expired.")
            n = row.approved
            lot.reserved -= n
            lot.on_hand -= n
            row.dispatched, row.state = n, "dispatched"
            movement = "transfer_dispatch"
        else:
            if (
                row.state not in ("dispatched", "partially_received", "discrepancy")
                or n is None
                or n > row.dispatched - row.received - row.lost
            ):
                raise conflict("invalid_transit", "Quantity exceeds stock in transit.")
            if action == "loss":
                if not data.reason.strip():
                    raise invalid("Document the loss or damage.")
                row.lost += n
            else:
                source = db.get(Lot, row.lot_id)
                lot = (
                    db.get(Lot, row.destination_lot, with_for_update=True) if row.destination_lot else None
                )
                if lot is None:
                    lot = Lot(
                        warehouse_id=dest.id,
                        item_id=row.item_id,
                        on_hand=0,
                        reserved=0,
                        expires_at=source.expires_at,
                        quarantined=source.quarantined,
                    )
                    db.add(lot)
                    db.flush()
                    row.destination_lot = lot.id
                lot.on_hand += n
                row.received += n
                movement = "transfer_receive"
            row.state = "discrepancy" if row.lost else "partially_received"
            if row.received + row.lost == row.dispatched:
                row.state = "closed_with_loss" if row.lost else "received"
        if movement:
            bump(lot)
            db.add(
                StockMovement(
                    lot_id=lot.id,
                    kind=movement,
                    quantity=n,
                    actor_id=p.user_id,
                    transfer_id=row.id,
                    reason=data.reason,
                )
            )
        bump(row)
        audit(
            db,
            p.user_id,
            "transfer." + action,
            "transfer",
            row.id,
            quantity=n,
            reason=data.reason,
            version=row.version,
        )
        return transfer_view(row)

    return once(db, p, key, "transfer." + action, {"id": str(tid), **data.model_dump(mode="json")}, apply)


def custody_action(db, p, res_id, task_id, action, data, key, cid=None):
    res0, task0 = db.get(Reservation, res_id), db.get(Task, task_id)
    if not res0 or not task0:
        raise not_found("reservation or task")
    inc = lock_incident(db, task0.incident_id)
    need = db.get(Need, res0.need_id, with_for_update=True)
    if need.incident_id != inc.id or (task0.need_id and task0.need_id != need.id):
        raise not_found("assigned need")
    lot = db.get(Lot, res0.lot_id, with_for_update=True)
    res = db.get(Reservation, res_id, with_for_update=True)
    task = db.get(Task, task_id, with_for_update=True)
    is_assignee = p.volunteer_id is not None and p.volunteer_id == task.assignee_id
    if not is_assignee:
        require_incident_coordinator(db, p, inc)
        p.require_stock(lot.warehouse_id)

    def apply():
        n = data.quantity
        if action not in ("return", "loss") and (
            inc.cancellation_status != "none" or task.state not in ("accepted", "in_progress")
        ):
            raise conflict("task_not_active", "The assignment requires review.")
        if action not in ("return", "loss") and (lot.quarantined or (lot.expires_at and lot.expires_at <= utcnow())):
            raise conflict("batch_unusable", "Batch is quarantined or expired.")
        if action == "issue":
            check_version(res, data.expected_version)
            if n > res.allocated - res.consumed - res.released:
                raise conflict("insufficient_reservation", "Insufficient reserved quantity.")
            lot.reserved -= n
            lot.on_hand -= n
            res.consumed += n
            bump(res)
            bump(lot)
            entry = FieldCustody(task_id=task.id, reservation_id=res.id, issued=n)
            db.add(entry)
            db.flush()
            db.add(
                StockMovement(
                    lot_id=lot.id,
                    kind="issue",
                    quantity=n,
                    custody_id=entry.id,
                    actor_id=p.user_id,
                    reservation_id=res.id,
                )
            )
        else:
            entry = db.get(FieldCustody, cid, with_for_update=True)
            if not entry or entry.task_id != task.id or entry.reservation_id != res.id:
                raise not_found("custody")
            check_version(entry, data.expected_version)
            if n > entry.issued - entry.delivered - entry.returned - entry.lost:
                raise conflict("insufficient_custody", "Insufficient remaining custody.")
            if action == "deliver":
                remaining = quantities_for(db, [need])[need.id].still_needed
                if remaining is None or n > remaining:
                    raise conflict("over_delivery", "Quantity exceeds confirmed remaining need.")
                entry.delivered += n
                db.add(
                    Delivery(
                        custody_id=entry.id,
                        need_id=need.id,
                        reservation_id=res.id,
                        task_id=task.id,
                        quantity=n,
                        actor_id=p.user_id,
                        note=data.reason,
                    )
                )
                if task.state == "accepted":
                    task.state, task.started_at = "in_progress", utcnow()
                    bump(task)
                if inc.state in ("ASSIGNED", "ACCEPTED"):
                    inc.state = "IN_PROGRESS"
            elif action == "loss":
                if not data.reason.strip():
                    raise invalid("Document the loss of dispatched goods.")
                entry.lost += n
            else:
                if not data.reason.strip():
                    raise invalid("Document the reason for return.")
                returned = Lot(
                    warehouse_id=lot.warehouse_id,
                    item_id=lot.item_id,
                    expires_at=lot.expires_at,
                    on_hand=n,
                    reserved=0,
                    quarantined=True,
                )
                db.add(returned)
                db.flush()
                db.add(
                    StockMovement(
                        lot_id=returned.id,
                        kind="return",
                        quantity=n,
                        actor_id=p.user_id,
                        custody_id=entry.id,
                        reservation_id=res.id,
                        reason=data.reason,
                    )
                )
                entry.returned += n
            bump(entry)
        bump(need)
        touch(db, inc, "custody_" + action)
        audit(
            db,
            p.user_id,
            "custody." + action,
            "custody",
            entry.id,
            incident_id=inc.id,
            quantity=n,
            reason=data.reason,
        )
        return {
            "id": str(entry.id),
            "issued": entry.issued,
            "delivered": entry.delivered,
            "returned": entry.returned,
            "remaining": entry.issued - entry.delivered - entry.returned - entry.lost,
            "version": entry.version,
        }

    return once(
        db,
        p,
        key,
        "custody." + action,
        {
            "reservation": str(res_id),
            "task": str(task_id),
            "custody": str(cid),
            **data.model_dump(mode="json"),
        },
        apply,
    )


def reverse_delivery(db, p, delivery_id, data, key):
    """Reverse a mistaken posted quantity to field custody. Stock returns require physical check-in."""
    original = db.get(Delivery, delivery_id)
    if not original or original.correction_of is not None:
        raise not_found("posted delivery")
    inc = lock_incident(db, db.get(Task, original.task_id).incident_id)
    require_incident_coordinator(db, p, inc)
    need = db.get(Need, original.need_id, with_for_update=True)
    res = db.get(Reservation, original.reservation_id)
    p.require_stock(db.get(Lot, res.lot_id).warehouse_id)

    def apply():
        check_version(need, data.expected_version)
        if not data.reason.strip():
            raise invalid("Document why the posted quantity is being corrected.")
        already = db.scalar(
            select(func.coalesce(func.sum(Delivery.quantity), 0)).where(
                Delivery.correction_of == delivery_id
            )
        )
        if data.quantity > original.quantity + already:
            raise conflict("over_correction", "Quantity exceeds posted delivery.")
        if original.custody_id:
            held = db.get(FieldCustody, original.custody_id, with_for_update=True)
            held.delivered -= data.quantity
            bump(held)
        else:
            held = FieldCustody(task_id=original.task_id, reservation_id=res.id, issued=data.quantity)
            db.add(held)
            db.flush()
        row = Delivery(
            need_id=need.id,
            reservation_id=res.id,
            task_id=original.task_id,
            custody_id=held.id,
            quantity=-data.quantity,
            actor_id=p.user_id,
            correction_of=delivery_id,
            note=data.reason,
        )
        db.add(row)
        db.flush()
        bump(need)
        inc.needs_review = True
        touch(db, inc, "delivery_corrected")
        audit(
            db,
            p.user_id,
            "delivery.correct",
            "delivery",
            row.id,
            incident_id=inc.id,
            reason=data.reason,
            quantity=data.quantity,
        )
        return {"id": str(row.id), "custody_id": str(held.id), "need_version": need.version}

    return once(
        db, p, key, "delivery.correct", {"id": str(delivery_id), **data.model_dump(mode="json")}, apply
    )


def transfer_sites(db, p):
    p.require_stock()
    return [
        {"id": w.id, "name": w.name, "managed": w.id in p.warehouse_ids}
        for w in db.scalars(
            select(Warehouse)
            .join(Organization)
            .where(Organization.approved.is_(True))
            .order_by(Warehouse.name)
            .limit(100)
        )
    ]
