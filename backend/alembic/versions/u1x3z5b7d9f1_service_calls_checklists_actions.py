"""«קריאות שירות» stage 2f: svc_checklists (checklist templates), svc_action_templates («פעולות מוכנות»)

Revision ID: u1x3z5b7d9f1
Revises: t0w2y4a6c8e0
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "u1x3z5b7d9f1"
down_revision = "t0w2y4a6c8e0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "svc_checklists",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("items", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "svc_action_templates",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("reply", sa.Text(), nullable=True),
        sa.Column("wait_reason", sa.String(length=32), nullable=True),
        sa.Column("wait_hours", sa.Integer(), nullable=True),
        sa.Column("task_title", sa.String(length=300), nullable=True),
        sa.Column("task_hours", sa.Integer(), nullable=True),
        sa.Column("checklist_id", sa.BigInteger(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(["checklist_id"], ["svc_checklists.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade():
    op.drop_table("svc_action_templates")
    op.drop_table("svc_checklists")
