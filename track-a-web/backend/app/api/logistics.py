"""Role-scoped endpoints for custody and manual warehouse transfers."""

from typing import Annotated, Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Header
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..db import get_db
from ..errors import not_found
from ..models import FieldCustody, Lot, Organization, Warehouse
from ..schemas import Strict, TransferResult, TransferView, CustodyResult
from ..services import logistics as service
from ..services.auth import Principal
from ..services.common import audit, bump, check_version
from .deps import principal, tx

router = APIRouter(tags=["logistics"])
OperationKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]


class TransferIn(Strict):
    item_id: UUID
    source_wh: UUID
    destination_wh: UUID
    quantity: int = Field(gt=0, le=1_000_000)


class Step(Strict):
    expected_version: int = Field(ge=1)
    quantity: int | None = Field(default=None, gt=0, le=1_000_000)
    lot_id: UUID | None = None
    reason: str = Field(default="", max_length=300)


class Issue(Strict):
    quantity: int = Field(gt=0, le=1_000_000)
    expected_version: int = Field(ge=1)
    reason: str = Field(default="", max_length=300)


class BatchStatus(Strict):
    expected_version: int = Field(ge=1)
    quarantined: bool
    reason: str = Field(min_length=1, max_length=300, pattern=r"\S")


@router.get("/transfer-sites")
def sites(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    p.require_stock()
    return [
        {"id": w.id, "name": w.name, "managed": w.org_id in p.stock_orgs}
        for w in db.scalars(
            select(Warehouse)
            .join(Organization)
            .where(Organization.approved.is_(True))
            .order_by(Warehouse.name)
            .limit(100)
        )
    ]


@router.get("/transfers", response_model=list[TransferView])
def transfers(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return service.transfers(db, p)


@router.post("/transfers", status_code=201, response_model=TransferResult)
def request(
    data: TransferIn, key: OperationKey, p: Principal = Depends(principal), db: Session = Depends(get_db)
):
    with tx(db):
        return service.request_transfer(db, p, data, key)


@router.post("/transfers/{tid}/{action}", response_model=TransferResult)
def progress(
    tid: UUID,
    action: Literal["approve", "dispatch", "cancel", "receive", "loss"],
    data: Step,
    key: OperationKey,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    with tx(db):
        return service.progress_transfer(db, p, tid, action, data, key)


@router.post("/stock/lots/{lid}/quarantine")
def quarantine(
    lid: UUID, data: BatchStatus, p: Principal = Depends(principal), db: Session = Depends(get_db)
):
    with tx(db):
        lot = db.get(Lot, lid, with_for_update=True)
        if not lot:
            raise not_found("lot")
        p.require_stock(service.site(db, lot.warehouse_id).org_id)
        check_version(lot, data.expected_version)
        lot.quarantined = data.quarantined
        bump(lot)
        audit(
            db, p.user_id, "stock.quarantine", "lot", lid, reason=data.reason, quarantined=lot.quarantined
        )
        return {"id": lid, "version": lot.version, "quarantined": lot.quarantined}


@router.post("/tasks/{task_id}/reservations/{rid}/issue", response_model=CustodyResult)
def issue(
    task_id: UUID,
    rid: UUID,
    data: Issue,
    key: OperationKey,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    with tx(db):
        return service.custody_action(db, p, rid, task_id, "issue", data, key)


@router.post("/custody/{cid}/{action}", response_model=CustodyResult)
def record(
    cid: UUID,
    action: Literal["deliver", "return"],
    data: Issue,
    key: OperationKey,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    with tx(db):
        entry = db.get(FieldCustody, cid)
        if not entry:
            raise not_found("custody")
        return service.custody_action(db, p, entry.reservation_id, entry.task_id, action, data, key, cid)


@router.post("/deliveries/{did}/correct")
def correct(
    did: UUID,
    data: Issue,
    key: OperationKey,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    with tx(db):
        return service.reverse_delivery(db, p, did, data, key)


@router.get("/warehouses/{wid}/movements")
def movements(
    wid: UUID,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
    limit: int = 25,
    offset: int = 0,
):
    from ..models import StockMovement, Item
    from ..services.common import page_bounds
    from sqlalchemy import func

    p.require_stock(service.site(db, wid).org_id)
    limit, offset = page_bounds(limit, offset, 25, 100)
    q = (
        select(StockMovement, Item)
        .select_from(StockMovement)
        .join(Lot, Lot.id == StockMovement.lot_id)
        .join(Item, Item.id == Lot.item_id)
        .where(Lot.warehouse_id == wid)
    )
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.execute(
        q.order_by(StockMovement.created_at.desc(), StockMovement.id.desc()).limit(limit).offset(offset)
    )
    return {
        "items": [
            {
                "id": m.id,
                "lot": m.lot_id,
                "kind": m.kind,
                "quantity": m.quantity,
                "unit": i.unit,
                "item": i.name,
                "item_ar": i.name_ar,
                "at": m.created_at,
            }
            for m, i in rows
        ],
        "limit": limit,
        "offset": offset,
        "total": total,
    }


@router.get("/incidents/{iid}/deliveries")
def posted_deliveries(
    iid: UUID,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
    limit: int = 25,
    offset: int = 0,
):
    from sqlalchemy import func
    from ..models import Delivery, Incident, Need, Reservation
    from ..services.auth import require_incident_coordinator
    from ..services.common import page_bounds

    inc = db.get(Incident, iid)
    if inc is None:
        raise not_found("incident")
    require_incident_coordinator(db, p, inc)
    limit, offset = page_bounds(limit, offset, 25, 100)
    base = (
        select(Delivery, Need, Warehouse.org_id)
        .select_from(Delivery)
        .join(Need, Need.id == Delivery.need_id)
        .join(Reservation, Reservation.id == Delivery.reservation_id)
        .join(Lot, Lot.id == Reservation.lot_id)
        .join(Warehouse, Warehouse.id == Lot.warehouse_id)
        .where(Need.incident_id == iid)
    )
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.execute(
        base.order_by(Delivery.created_at.desc(), Delivery.id.desc()).limit(limit).offset(offset)
    ).all()
    corrections = dict(
        db.execute(
            select(Delivery.correction_of, func.sum(Delivery.quantity))
            .where(Delivery.correction_of.in_([delivery.id for delivery, _, _ in rows]))
            .group_by(Delivery.correction_of)
        ).all()
    )
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "items": [
            {
                "id": d.id,
                "label": need.original_label,
                "unit": need.unit,
                "quantity": d.quantity,
                "at": d.created_at,
                "correctable": max(0, d.quantity + corrections.get(d.id, 0)) if org in p.stock_orgs else 0,
                "need_version": need.version,
            }
            for d, need, org in rows
        ],
    }
