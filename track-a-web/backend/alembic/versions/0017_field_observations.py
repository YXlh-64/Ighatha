"""Optional field observations and warehouse operating details."""

from alembic import op
import sqlalchemy as sa

revision, down_revision = "0017", "0016"


def upgrade():
    op.add_column("families", sa.Column("contact", sa.String(160)))
    op.add_column("families", sa.Column("support", sa.String(300)))
    op.add_column("incidents", sa.Column("accessibility", sa.String(200)))
    op.add_column("warehouses", sa.Column("capacity_note", sa.String(200)))
    op.add_column(
        "warehouses",
        sa.Column(
            "operational_status",
            sa.String(16),
            nullable=False,
            server_default="unknown",
        ),
    )
    op.create_check_constraint(
        "ck_site_status",
        "warehouses",
        "operational_status IN ('unknown','open','limited','closed')",
    )


def downgrade():
    op.drop_constraint("ck_site_status", "warehouses", type_="check")
    op.drop_column("warehouses", "operational_status")
    op.drop_column("warehouses", "capacity_note")
    op.drop_column("incidents", "accessibility")
    op.drop_column("families", "support")
    op.drop_column("families", "contact")
