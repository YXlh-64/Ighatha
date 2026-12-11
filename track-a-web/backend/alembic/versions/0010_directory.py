"""Organization contact, service areas and expiring account-bound invitations."""

from alembic import op
import sqlalchemy as sa

revision, down_revision = "0010", "0009"


def upgrade():
    op.add_column("organizations", sa.Column("contact", sa.String(160)))
    op.add_column("organizations", sa.Column("legal_name", sa.String(200)))
    op.add_column("organizations", sa.Column("version", sa.Integer, nullable=False, server_default="1"))
    op.create_table(
        "organization_areas",
        sa.Column("org_id", sa.UUID, sa.ForeignKey("organizations.id"), primary_key=True),
        sa.Column("area_id", sa.UUID, sa.ForeignKey("areas.id"), primary_key=True),
    )
    op.create_table(
        "membership_invitations",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column("membership_id", sa.UUID, sa.ForeignKey("memberships.id"), nullable=False),
        sa.Column("digest", sa.String(64), unique=True, nullable=False),
        sa.Column("issuer", sa.UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("membership_invitations")
    op.drop_table("organization_areas")
    for field in ("version", "contact", "legal_name"):
        op.drop_column("organizations", field)
