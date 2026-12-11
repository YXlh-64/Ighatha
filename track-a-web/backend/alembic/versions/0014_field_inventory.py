"""Household members, warehouse location, stock limits, field losses and notification reads."""

from alembic import op
import sqlalchemy as sa

revision, down_revision = "0014", "0013"


def upgrade():
    op.create_table(
        "household_members",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column("family_id", sa.UUID, sa.ForeignKey("families.id"), nullable=False),
        sa.Column("label", sa.String(80), nullable=False),
        sa.Column("support", sa.String(160), nullable=False),
        sa.Column("registered_by", sa.UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "registered_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_household_member_family", "household_members", ["family_id"])
    op.create_table(
        "stock_thresholds",
        sa.Column(
            "warehouse_id", sa.UUID, sa.ForeignKey("warehouses.id"), primary_key=True
        ),
        sa.Column("item_id", sa.UUID, sa.ForeignKey("items.id"), primary_key=True),
        sa.Column("minimum", sa.Integer, nullable=False),
        sa.Column("maximum", sa.Integer, nullable=False),
        sa.CheckConstraint(
            "minimum >= 0 AND maximum >= minimum", name="ck_stock_threshold"
        ),
    )
    op.create_table(
        "notification_reads",
        sa.Column("user_id", sa.UUID, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column(
            "event_id", sa.UUID, sa.ForeignKey("audit_events.id"), primary_key=True
        ),
        sa.Column(
            "read_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    for name, typ in (
        ("address", sa.String(240)),
        ("latitude", sa.Float),
        ("longitude", sa.Float),
    ):
        op.add_column("warehouses", sa.Column(name, typ))
    op.create_check_constraint(
        "ck_warehouse_coordinates",
        "warehouses",
        "(latitude IS NULL AND longitude IS NULL) OR (latitude IS NOT NULL AND longitude IS NOT NULL AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)",
    )
    op.add_column(
        "field_custody",
        sa.Column("lost", sa.Integer, nullable=False, server_default="0"),
    )
    op.drop_constraint("ck_custody_balance", "field_custody")
    op.create_check_constraint(
        "ck_custody_balance",
        "field_custody",
        "issued > 0 AND delivered >= 0 AND returned >= 0 AND lost >= 0 AND delivered+returned+lost <= issued",
    )


def downgrade():
    op.drop_constraint("ck_custody_balance", "field_custody")
    op.create_check_constraint(
        "ck_custody_balance",
        "field_custody",
        "issued > 0 AND delivered >= 0 AND returned >= 0 AND delivered+returned <= issued",
    )
    op.drop_column("field_custody", "lost")
    op.drop_constraint("ck_warehouse_coordinates", "warehouses")
    for col in ("address", "latitude", "longitude"):
        op.drop_column("warehouses", col)
    for table in ("notification_reads", "stock_thresholds", "household_members"):
        op.drop_table(table)
