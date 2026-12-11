"""Keep source timestamps separate from server time and allow bounded volunteer availability."""

from alembic import op
import sqlalchemy as sa

revision, down_revision = "0008", "0007"


def upgrade():
    for table, field in (
        ("incidents", "fix_at"),
        ("mesh_events", "expires_at"),
        ("volunteers", "available_from"),
        ("volunteers", "available_until"),
    ):
        op.add_column(table, sa.Column(field, sa.DateTime(timezone=True)))
    op.create_check_constraint(
        "ck_available_interval",
        "volunteers",
        "available_from IS NULL OR available_until IS NULL OR available_from < available_until",
    )
    op.create_index("ix_mesh_expiry", "mesh_events", ["expires_at"])
    op.create_index("ix_mesh_scope_revision", "mesh_events", ["owner_fp", "request_id", "source_revision"])


def downgrade():
    op.drop_index("ix_mesh_scope_revision")
    op.drop_index("ix_mesh_expiry")
    op.drop_constraint("ck_available_interval", "volunteers")
    op.drop_column("volunteers", "available_until")
    op.drop_column("volunteers", "available_from")
    op.drop_column("mesh_events", "expires_at")
    op.drop_column("incidents", "fix_at")
