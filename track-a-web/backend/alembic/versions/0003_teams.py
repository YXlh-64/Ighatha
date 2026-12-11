"""Scoped teams and suspension reason."""

from alembic import op
import sqlalchemy as sa

revision, down_revision = "0003", "0002"


def upgrade():
    op.add_column("organizations", sa.Column("suspension_reason", sa.String(300)))
    op.create_table(
        "teams",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column("org_id", sa.UUID, sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("org_id", "name", name="uq_team_name"),
    )
    op.create_table(
        "team_members",
        sa.Column("team_id", sa.UUID, sa.ForeignKey("teams.id"), primary_key=True),
        sa.Column("membership_id", sa.UUID, sa.ForeignKey("memberships.id"), primary_key=True),
    )


def downgrade():
    op.drop_table("team_members")
    op.drop_table("teams")
    op.drop_column("organizations", "suspension_reason")
