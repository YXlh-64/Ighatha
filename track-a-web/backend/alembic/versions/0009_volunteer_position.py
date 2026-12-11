"""Voluntary coarse position with a short disclosure window."""

import sqlalchemy as sa
from alembic import op

revision, down_revision = "0009", "0008"


def upgrade():
    op.add_column("volunteers", sa.Column("area_lat", sa.Float))
    op.add_column("volunteers", sa.Column("area_lon", sa.Float))
    op.add_column("volunteers", sa.Column("position_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        "ck_vol_position",
        "volunteers",
        "(area_lat IS NULL AND area_lon IS NULL AND position_at IS NULL) OR (area_lat BETWEEN -90 AND 90 AND area_lon BETWEEN -180 AND 180 AND area_lat IS NOT NULL AND area_lon IS NOT NULL AND position_at IS NOT NULL)",
    )


def downgrade():
    op.drop_constraint("ck_vol_position", "volunteers")
    for field in ("position_at", "area_lon", "area_lat"):
        op.drop_column("volunteers", field)
