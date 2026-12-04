"""«משימות»: more people on one task — `svc_tasks.co_assignees` (owner 2026-12-04). `assignee_id` stays the main one; the task is
also «mine» for everyone in this list.

Revision ID: c4e6g8i0k2m5
Revises: b3d5f7h9j1l4
Create Date: 2026-12-04
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c4e6g8i0k2m5"
down_revision = "b3d5f7h9j1l4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("svc_tasks", sa.Column("co_assignees", postgresql.ARRAY(postgresql.UUID(as_uuid=True)), nullable=False, server_default="{}"))
    op.create_index("ix_svc_tasks_co_assignees", "svc_tasks", ["co_assignees"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_index("ix_svc_tasks_co_assignees", table_name="svc_tasks")
    op.drop_column("svc_tasks", "co_assignees")
