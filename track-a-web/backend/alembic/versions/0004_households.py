"""Manual household identity, revocable QR and explicit aid-history grants."""

from alembic import op
import sqlalchemy as sa

revision, down_revision = "0004", "0003"


def upgrade():
    op.add_column("families", sa.Column("qr_digest", sa.String(64), unique=True))
    op.add_column("families", sa.Column("merged_into", sa.UUID, sa.ForeignKey("families.id")))
    op.add_column("families", sa.Column("version", sa.Integer, server_default="1", nullable=False))
    op.create_check_constraint(
        "ck_family_merge_other", "families", "merged_into IS NULL OR merged_into <> id"
    )
    op.create_table(
        "family_grants",
        sa.Column("family_id", sa.UUID, sa.ForeignKey("families.id"), primary_key=True),
        sa.Column("org_id", sa.UUID, sa.ForeignKey("organizations.id"), primary_key=True),
        sa.Column("granted_by", sa.UUID, sa.ForeignKey("users.id"), nullable=False),
    )


def downgrade():
    op.drop_table("family_grants")
    op.drop_constraint("ck_family_merge_other", "families")
    for name in ("version", "merged_into", "qr_digest"):
        op.drop_column("families", name)
