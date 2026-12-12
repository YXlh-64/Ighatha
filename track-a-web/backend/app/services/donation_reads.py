"""Shared donation visibility and catalogue lines for read views."""

from sqlalchemy import or_, select
from ..models import Donation, DonationItem, Item


def lines(db, row):
    return db.execute(
        select(DonationItem, Item)
        .join(Item, Item.id == DonationItem.item_id)
        .where(DonationItem.donation_id == row.id)
        .order_by(DonationItem.id)
    ).all()


def donation_scope(p, view, org_id=None, warehouse_id=None, queue=None):
    scope = (
        Donation.donor_id == p.user_id
        if view == "mine"
        else or_(
            Donation.org_id.in_(p.coordinator_orgs),
            Donation.warehouse_id.in_(p.warehouse_ids),
        )
    )
    if org_id:
        scope = scope & (Donation.org_id == org_id)
    if warehouse_id:
        scope = scope & (Donation.warehouse_id == warehouse_id)
    if queue:
        states = (
            ("SUBMITTED", "UNDER_REVIEW")
            if queue == "review"
            else ("RECEIVED", "PARTIALLY_RECEIVED")
        )
        scope = scope & Donation.status.in_(states)
    return scope
