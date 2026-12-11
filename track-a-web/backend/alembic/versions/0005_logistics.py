"""In-transit stock, custody and quarantine. All existing quantities retain their meaning."""

from alembic import op
import sqlalchemy as sa

revision, down_revision = "0005", "0004"
old = "'receipt','reserve','release','distribution','correction'"
extra = ",'issue','return','transfer_dispatch','transfer_receive'"


def fk(name, table, nullable=False):
    return sa.Column(name, sa.UUID, sa.ForeignKey(table + ".id"), nullable=nullable)


def qty(name, default=None):
    return sa.Column(name, sa.Integer, server_default=default, nullable=False)


def base():
    return [
        sa.Column("id", sa.UUID, primary_key=True),
        qty("version", "1"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade():
    op.drop_constraint("ck_membership_role", "memberships")
    op.create_check_constraint(
        "ck_membership_role", "memberships", "role IN ('volunteer','coordinator','warehouse_manager')"
    )
    op.add_column("lots", sa.Column("quarantined", sa.Boolean, server_default=sa.false(), nullable=False))
    op.create_table(
        "transfers",
        *base(),
        fk("source_wh", "warehouses"),
        fk("destination_wh", "warehouses"),
        fk("item_id", "items"),
        fk("lot_id", "lots", True),
        fk("destination_lot", "lots", True),
        qty("requested"),
        qty("approved", "0"),
        qty("dispatched", "0"),
        qty("received", "0"),
        qty("lost", "0"),
        sa.Column("state", sa.String(24), nullable=False),
        sa.CheckConstraint(
            "source_wh <> destination_wh AND requested > 0 AND approved BETWEEN 0 AND requested AND dispatched BETWEEN 0 AND approved AND received >= 0 AND lost >= 0 AND received+lost <= dispatched",
            name="ck_transfer_balance",
        ),
    )
    op.create_table(
        "field_custody",
        *base(),
        fk("reservation_id", "reservations"),
        fk("task_id", "tasks"),
        qty("issued"),
        qty("delivered", "0"),
        qty("returned", "0"),
        sa.CheckConstraint(
            "issued > 0 AND delivered >= 0 AND returned >= 0 AND delivered+returned <= issued",
            name="ck_custody_balance",
        ),
    )
    op.create_index("ix_custody_res", "field_custody", ["reservation_id"])
    op.create_index("ix_transfer_src", "transfers", ["source_wh", "created_at"])
    op.create_index("ix_transfer_dest", "transfers", ["destination_wh", "created_at"])
    op.add_column("stock_movements", fk("transfer_id", "transfers", True))
    op.add_column("stock_movements", fk("custody_id", "field_custody", True))
    op.drop_constraint("ck_movement_kind", "stock_movements")
    op.create_check_constraint("ck_movement_kind", "stock_movements", f"kind in ({old + extra})")


def downgrade():
    op.drop_constraint("ck_membership_role", "memberships")
    op.create_check_constraint("ck_membership_role", "memberships", "role IN ('volunteer','coordinator')")
    op.drop_constraint("ck_movement_kind", "stock_movements")
    op.create_check_constraint("ck_movement_kind", "stock_movements", f"kind in ({old})")
    op.drop_column("stock_movements", "custody_id")
    op.drop_column("stock_movements", "transfer_id")
    op.drop_table("field_custody")
    op.drop_table("transfers")
    op.drop_column("lots", "quarantined")
