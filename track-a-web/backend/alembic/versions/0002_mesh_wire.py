"""Keep original signed bytes and the public return address beside existing projections."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"


def upgrade():
    op.add_column("mesh_events", sa.Column("wire_bytes", sa.LargeBinary()))
    op.add_column("incidents", sa.Column("mesh_reply_key", sa.LargeBinary()))
    op.add_column("incidents", sa.Column("reported_condition", sa.String(16)))
    op.add_column("outbox", sa.Column("wire_id", sa.String(32)))
    op.add_column("outbox", sa.Column("expires_at", sa.DateTime(timezone=True)))
    op.create_unique_constraint("uq_outbox_wire_id", "outbox", ["wire_id"])
    op.create_index(
        "ix_mesh_wire_revision",
        "mesh_events",
        ["owner_fp", "request_id", "source_revision"],
        unique=True,
        postgresql_where=sa.text("wire_bytes IS NOT NULL AND kind IN ('snapshot','cancel')"),
    )
    op.create_index("ix_mesh_outbox_poll", "outbox", ["incident_id", "seq"])


def downgrade():
    op.drop_index("ix_mesh_outbox_poll")
    op.drop_index("ix_mesh_wire_revision")
    op.drop_constraint("uq_outbox_wire_id", "outbox")
    for table, col in [
        ("outbox", "expires_at"),
        ("outbox", "wire_id"),
        ("incidents", "reported_condition"),
        ("incidents", "mesh_reply_key"),
        ("mesh_events", "wire_bytes"),
    ]:
        op.drop_column(table, col)
