"""Explicit field and emergency permissions, and volunteer declarations."""

from alembic import op
import sqlalchemy as sa

revision, down_revision = "0012", "0011"


def upgrade():
    for field in ("field_authorized", "responder_authorized"):
        op.add_column(
            "memberships",
            sa.Column(field, sa.Boolean, server_default=sa.false(), nullable=False),
        )
    for field, size in (("contact", 160), ("experience", 300)):
        op.add_column("volunteers", sa.Column(field, sa.String(size)))
    op.add_column("volunteer_skills", sa.Column("qualification_ref", sa.String(160)))


def downgrade():
    op.drop_column("volunteer_skills", "qualification_ref")
    for field in ("contact", "experience"):
        op.drop_column("volunteers", field)
    for field in ("field_authorized", "responder_authorized"):
        op.drop_column("memberships", field)
