"""Reference issued goods when posting a delivery or a compensating entry."""

from alembic import op
import sqlalchemy as sa

revision, down_revision = "0007", "0006"


def upgrade():
    op.add_column("deliveries", sa.Column("custody_id", sa.UUID, sa.ForeignKey("field_custody.id")))
    op.create_index("ix_delivery_correction", "deliveries", ["correction_of"])
    op.create_index("ix_stock_movement_lot_time", "stock_movements", ["lot_id", "created_at"])


def downgrade():
    op.drop_index("ix_stock_movement_lot_time")
    op.drop_index("ix_delivery_correction")
    op.drop_column("deliveries", "custody_id")
