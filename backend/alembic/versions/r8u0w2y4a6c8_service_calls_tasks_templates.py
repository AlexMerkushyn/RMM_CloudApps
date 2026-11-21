"""«קריאות שירות» stage 2c: svc_templates (reply templates), svc_tasks (tasks inside a ticket)

Revision ID: r8u0w2y4a6c8
Revises: q7t9v1x3z5b7
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op

revision = "r8u0w2y4a6c8"
down_revision = "q7t9v1x3z5b7"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "svc_templates",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "svc_tasks",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("assignee_id", sa.UUID(), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("required", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("done_by", sa.String(length=255), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assignee_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_svc_tasks_ticket_id"), "svc_tasks", ["ticket_id"], unique=False)
    op.create_index(op.f("ix_svc_tasks_assignee_id"), "svc_tasks", ["assignee_id"], unique=False)


def downgrade():
    op.drop_table("svc_tasks")
    op.drop_table("svc_templates")
