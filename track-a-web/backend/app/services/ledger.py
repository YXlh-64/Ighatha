"""The quantities that must always agree (README §5). Each relation is summed at its own grain.

available stock     = usable on-hand stock − active reservations against that stock
confirmed delivered = sum of confirmed deliveries for this need, net of audited corrections
still needed        = max(requested − confirmed delivered, 0)
open to allocation  = max(still needed − active reservations for this need, 0)
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import FieldCustody, Delivery, Lot, Need, Reservation


@dataclass
class NeedQuantities:
    requested: int | None
    delivered: int
    reserved_active: int
    still_needed: int | None
    open_to_allocation: int | None


def delivered_by_need(db: Session, need_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, int]:
    ids = list(need_ids)
    if not ids:
        return {}
    rows = db.execute(
        select(Delivery.need_id, func.coalesce(func.sum(Delivery.quantity), 0))
        .where(Delivery.need_id.in_(ids))
        .group_by(Delivery.need_id)
    ).all()
    return {r[0]: int(r[1]) for r in rows}


def reserved_by_need(db: Session, need_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, int]:
    ids = list(need_ids)
    if not ids:
        return {}
    remaining = Reservation.allocated - Reservation.consumed - Reservation.released
    rows = db.execute(
        select(Reservation.need_id, func.coalesce(func.sum(remaining), 0))
        .where(Reservation.need_id.in_(ids), remaining > 0)
        .group_by(Reservation.need_id)
    ).all()
    return {r[0]: int(r[1]) for r in rows}


def compute(requested: int | None, delivered: int, reserved: int) -> NeedQuantities:
    if requested is None:
        return NeedQuantities(None, delivered, reserved, None, None)
    still = max(requested - delivered, 0)
    return NeedQuantities(requested, delivered, reserved, still, max(still - reserved, 0))


def quantities_for(db: Session, needs: list[Need]) -> dict[uuid.UUID, NeedQuantities]:
    ids = [n.id for n in needs]
    d = delivered_by_need(db, ids)
    r = reserved_by_need(db, ids)
    pending = dict(db.execute(select(Reservation.need_id, func.sum(
        FieldCustody.issued-FieldCustody.delivered-FieldCustody.returned-FieldCustody.lost))
        .join(Reservation, Reservation.id==FieldCustody.reservation_id)
        .where(Reservation.need_id.in_(ids)).group_by(Reservation.need_id)).all())
    quantities = {n.id: compute(n.quantity, d.get(n.id, 0), r.get(n.id, 0)) for n in needs}
    for key, in_field in pending.items():
        q = quantities[key]
        if q.open_to_allocation is not None:
            q.open_to_allocation = max(0, q.open_to_allocation - in_field)
    return quantities


def usable_lot_filter(now: datetime):
    return Lot.quarantined.is_(False) & or_(Lot.expires_at.is_(None), Lot.expires_at > now)


def lot_available(lot: Lot, now: datetime) -> int:
    if lot.quarantined or (lot.expires_at is not None and lot.expires_at <= now):
        return 0
    return lot.on_hand - lot.reserved
