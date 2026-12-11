"""Persist proposed missions before nomination, assignment time and reasoned failures."""

from alembic import op
import sqlalchemy as sa

revision, down_revision = "0015", "0014"
previous = "state IN ('assigned','accepted','in_progress','reassign_requested','declined','done','cancelled')"


def upgrade():
    op.alter_column("tasks", "assignee_id", existing_type=sa.UUID, nullable=True)
    op.add_column("tasks", sa.Column("assigned_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE tasks SET assigned_at=created_at WHERE assignee_id IS NOT NULL")
    op.drop_constraint("ck_task_state", "tasks")
    op.create_check_constraint(
        "ck_task_state",
        "tasks",
        "state IN ('proposed','assigned','accepted','in_progress','reassign_requested','declined','done','cancelled','failed')",
    )
    op.create_check_constraint(
        "ck_task_assignee",
        "tasks",
        "assignee_id IS NOT NULL OR state IN ('proposed','cancelled')",
    )


def downgrade():
    # Existing proposals and failed missions require explicit archival before reverting the schema.
    op.drop_constraint("ck_task_assignee", "tasks")
    op.drop_constraint("ck_task_state", "tasks")
    op.create_check_constraint("ck_task_state", "tasks", previous)
    op.alter_column("tasks", "assignee_id", existing_type=sa.UUID, nullable=False)
    op.drop_column("tasks", "assigned_at")
