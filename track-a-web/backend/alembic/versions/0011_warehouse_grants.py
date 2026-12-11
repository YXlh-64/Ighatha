"""Preserve existing site access as individual grants. New warehouses start undelegated."""

from alembic import op
import sqlalchemy as sa

revision, down_revision = "0011", "0010"


def upgrade():
    op.create_table(
        "warehouse_grants",
        sa.Column(
            "warehouse_id", sa.UUID, sa.ForeignKey("warehouses.id"), primary_key=True
        ),
        sa.Column(
            "membership_id", sa.UUID, sa.ForeignKey("memberships.id"), primary_key=True
        ),
    )
    op.execute("""INSERT INTO warehouse_grants (warehouse_id, membership_id)
        SELECT w.id, m.id FROM warehouses w JOIN memberships m ON m.org_id=w.org_id
        WHERE m.status='approved' AND m.role IN ('coordinator','warehouse_manager')""")


def downgrade():
    op.drop_table("warehouse_grants")
