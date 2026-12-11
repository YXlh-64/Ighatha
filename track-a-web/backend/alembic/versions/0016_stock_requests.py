"""Warehouse approval before reservations and persistent stock alert changes."""

from alembic import op
import sqlalchemy as sa

revision, down_revision = "0016", "0015"


def upgrade():
    op.create_table(
        "reservation_requests",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column("need_id", sa.UUID, sa.ForeignKey("needs.id"), nullable=False),
        sa.Column("item_id", sa.UUID, sa.ForeignKey("items.id"), nullable=False),
        sa.Column(
            "warehouse_id", sa.UUID, sa.ForeignKey("warehouses.id"), nullable=False
        ),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.Column("requested_by", sa.UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("decided_by", sa.UUID, sa.ForeignKey("users.id")),
        sa.Column(
            "reservation_id", sa.UUID, sa.ForeignKey("reservations.id"), unique=True
        ),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "quantity > 0 AND status IN ('pending','approved','rejected','cancelled')",
            name="ck_res_request",
        ),
    )
    op.create_index(
        "ix_res_request_site", "reservation_requests", ["warehouse_id", "status"]
    )
    op.create_table(
        "stock_alert_states",
        sa.Column(
            "warehouse_id", sa.UUID, sa.ForeignKey("warehouses.id"), primary_key=True
        ),
        sa.Column("subject_id", sa.UUID, primary_key=True),
        sa.Column("kind", sa.String(16), primary_key=True),
    )


def downgrade():
    op.drop_table("stock_alert_states")
    op.drop_table("reservation_requests")
