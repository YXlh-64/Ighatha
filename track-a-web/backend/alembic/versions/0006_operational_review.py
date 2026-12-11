"""Human verification, cross-association handoff and canonical need subjects."""

import sqlalchemy as sa
from alembic import op

revision, down_revision = "0006", "0005"


def upgrade():
    op.add_column("families", sa.Column("verified_at", sa.DateTime(timezone=True)))
    op.create_table(
        "case_handoffs",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column("incident_id", sa.UUID, sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column("source_org", sa.UUID, sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("target_org", sa.UUID, sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("offered_by", sa.UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "source_org <> target_org AND state IN ('pending','accepted','declined')", name="ck_handoff"
        ),
    )
    op.create_index(
        "uq_pending_handoff",
        "case_handoffs",
        ["incident_id"],
        unique=True,
        postgresql_where=sa.text("state = 'pending'"),
    )
    op.create_table(
        "need_sources",
        sa.Column("need_id", sa.UUID, sa.ForeignKey("needs.id"), primary_key=True),
        sa.Column("incident_id", sa.UUID, sa.ForeignKey("incidents.id"), primary_key=True),
        sa.Column("linked_by", sa.UUID, sa.ForeignKey("users.id"), nullable=False),
    )
    # A source line without a subject can remain in the intake queue. Verified, attributable needs
    # always resolve to one subject. Relinking or merging a household updates this view atomically.
    op.execute("""CREATE VIEW assessed_need_subjects AS
                  SELECT n.id AS need_id, i.family_id AS household_id,
                    CASE WHEN i.family_id IS NULL THEN i.area_id END AS area_id
                  FROM needs n JOIN incidents i ON n.incident_id = i.id
                  WHERE n.review_status = 'confirmed' AND (i.family_id IS NOT NULL OR i.area_id IS NOT NULL)""")


def downgrade():
    op.execute("DROP VIEW assessed_need_subjects")
    op.drop_table("need_sources")
    op.drop_table("case_handoffs")
    op.drop_column("families", "verified_at")
