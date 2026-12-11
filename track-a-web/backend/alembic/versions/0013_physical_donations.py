"""Offers, item-level receipts, inspections and inventory provenance."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision, down_revision = "0013", "0012"


def upgrade():
    op.create_table(
        "donations",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column("donor_id", sa.UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("org_id", sa.UUID, sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("warehouse_id", sa.UUID, sa.ForeignKey("warehouses.id")),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("location", sa.String(240), nullable=False),
        sa.Column("availability", sa.String(160), nullable=False),
        sa.Column("notes", sa.String(500), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("method IN ('pickup','dropoff')", name="ck_donation_method"),
        sa.CheckConstraint(
            "status IN ('SUBMITTED','UNDER_REVIEW','ACCEPTED','AWAITING_HANDOVER','RECEIVED','PARTIALLY_RECEIVED','INSPECTED','PARTIALLY_ACCEPTED','STOCKED','CANCELLED','REJECTED')",
            name="ck_donation_status",
        ),
    )
    op.create_index("ix_donation_donor", "donations", ["donor_id", "created_at"])
    op.create_index("ix_donation_org", "donations", ["org_id", "created_at"])
    op.create_table(
        "donation_items",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column(
            "donation_id", sa.UUID, sa.ForeignKey("donations.id"), nullable=False
        ),
        sa.Column("item_id", sa.UUID, sa.ForeignKey("items.id"), nullable=False),
        sa.Column("offered", sa.Integer, nullable=False),
        sa.Column("received", sa.Integer, nullable=False),
        sa.Column("accepted", sa.Integer, nullable=False),
        sa.Column("condition", sa.String(16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("batch", sa.String(80), nullable=False),
        sa.Column("lot_id", sa.UUID, sa.ForeignKey("lots.id"), unique=True),
        sa.CheckConstraint(
            "offered > 0 AND received BETWEEN 0 AND offered AND accepted BETWEEN 0 AND received",
            name="ck_donation_quantities",
        ),
    )
    op.create_index("ix_donation_lines", "donation_items", ["donation_id"])
    op.create_table(
        "donation_events",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column(
            "donation_id", sa.UUID, sa.ForeignKey("donations.id"), nullable=False
        ),
        sa.Column("actor_id", sa.UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("note", sa.String(300), nullable=False),
        sa.Column("quantities", JSONB, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_donation_history", "donation_events", ["donation_id", "created_at"]
    )


def downgrade():
    for table in ("donation_events", "donation_items", "donations"):
        op.drop_table(table)
