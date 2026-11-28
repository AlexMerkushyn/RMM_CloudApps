"""«משימות», 2nd round (owner 2026-11-28: «выполни все предложения, всё должно быть полностью настраиваемо»)

- svc_tasks: `status` (the board «חדשה / בעבודה / ממתינה» of an open task), `parent_id` (a sub-task), `checklist` (JSON items),
  `escalated_at` (the overdue task was escalated once), `recurrence_id` (made by a recurring task), `last_activity_at`.
- svc_task_notes: the task's comments and its history (who changed what) — never deleted, like the task.
- svc_task_recurrences: «משימות קבועות» — every day / week / month a new task.
- svc_task_templates: «תבניות משימה» — a ready title / description / checklist / due / priority / assignee.
- svc_task_prefs: a user's own choice — the morning digest e-mail on / off.
- svc_files.task_id: a file attached to a task (kind «task»).

Revision ID: w1a3c5e7g9i2
Revises: v9y1a3c5e7g9
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "w1a3c5e7g9i2"
down_revision = "v9y1a3c5e7g9"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB()


def upgrade() -> None:
    op.create_table(
        "svc_task_recurrences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("assignee_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("company_id", UUID, sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("priority", sa.String(8), nullable=False, server_default="normal"),
        sa.Column("every", sa.String(8), nullable=False, server_default="week"),          # day | week | month
        sa.Column("weekdays", JSONB, nullable=False, server_default="[]"),               # 0 = Sunday … 6 (every = week)
        sa.Column("month_day", sa.Integer(), nullable=True),                             # 1…28, or 0 = the last day (every = month)
        sa.Column("at_time", sa.String(5), nullable=False, server_default="08:00"),      # Israel time
        sa.Column("due_hours", sa.Integer(), nullable=False, server_default="8"),        # the task's due = made + hours (0 = none)
        sa.Column("checklist", JSONB, nullable=False, server_default="[]"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "svc_task_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("priority", sa.String(8), nullable=False, server_default="normal"),
        sa.Column("due_hours", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("assignee_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("checklist", JSONB, nullable=False, server_default="[]"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("updated_by", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.add_column("svc_tasks", sa.Column("status", sa.String(8), nullable=False, server_default="new"))
    op.add_column("svc_tasks", sa.Column("parent_id", sa.BigInteger(), sa.ForeignKey("svc_tasks.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_svc_tasks_parent_id", "svc_tasks", ["parent_id"])
    op.add_column("svc_tasks", sa.Column("checklist", JSONB, nullable=False, server_default="[]"))
    op.add_column("svc_tasks", sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("svc_tasks", sa.Column("recurrence_id", sa.Integer(), sa.ForeignKey("svc_task_recurrences.id", ondelete="SET NULL"), nullable=True))
    op.add_column("svc_tasks", sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "svc_task_notes",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("task_id", sa.BigInteger(), sa.ForeignKey("svc_tasks.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("kind", sa.String(12), nullable=False, server_default="comment"),     # comment | change
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("data", JSONB, nullable=False, server_default="{}"),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "svc_task_prefs",
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("digest", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.add_column("svc_files", sa.Column("task_id", sa.BigInteger(), sa.ForeignKey("svc_tasks.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_svc_files_task_id", "svc_files", ["task_id"])


def downgrade() -> None:
    op.drop_index("ix_svc_files_task_id", table_name="svc_files")
    op.drop_column("svc_files", "task_id")
    op.drop_table("svc_task_prefs")
    op.drop_table("svc_task_notes")
    for c in ("last_activity_at", "recurrence_id", "escalated_at", "checklist"):
        op.drop_column("svc_tasks", c)
    op.drop_index("ix_svc_tasks_parent_id", table_name="svc_tasks")
    op.drop_column("svc_tasks", "parent_id")
    op.drop_column("svc_tasks", "status")
    op.drop_table("svc_task_templates")
    op.drop_table("svc_task_recurrences")
