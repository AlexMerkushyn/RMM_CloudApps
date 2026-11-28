"""«מועד קבוע מראש» (owner 2026-11-28): a task is done either by a date («עד תאריך», the old due) or at an exact date and time
(«מועד קבוע מראש» — e.g. restart the terminal server on 10.12.26 at 18:30).

- svc_tasks.due_mode: 'by' (until — the default, every existing task) | 'at' (at that moment exactly);
- svc_reminders.auto: the pop-up the portal itself sets at the moment of an 'at' task (kept in step with the task's due; a person's
  own «תזכורת» is separate and never replaces it).

Revision ID: y3c5e7g9i1k4
Revises: x2b4d6f8h0j3
"""
import sqlalchemy as sa
from alembic import op

revision = "y3c5e7g9i1k4"
down_revision = "x2b4d6f8h0j3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("svc_tasks", sa.Column("due_mode", sa.String(4), nullable=False, server_default="by"))
    op.add_column("svc_reminders", sa.Column("auto", sa.Boolean(), nullable=False, server_default="false"))


def downgrade() -> None:
    op.drop_column("svc_reminders", "auto")
    op.drop_column("svc_tasks", "due_mode")
