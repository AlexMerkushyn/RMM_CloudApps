"""Feedback reports (bug / suggestion form) with screenshots

Revision ID: e5b7d9f1a3c4
Revises: d4a6c8e0f2b1
Create Date: 2026-09-27
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e5b7d9f1a3c4"
down_revision = "d4a6c8e0f2b1"
branch_labels = None
depends_on = None


def upgrade():
    UUID = postgresql.UUID(as_uuid=True)
    op.create_table(
        "feedback_reports",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("number", sa.Integer(), sa.Identity(start=1), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime()),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("user_name", sa.String(100)),
        sa.Column("user_email", sa.String(255)),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("steps", sa.Text()),
        sa.Column("expected", sa.Text()),
        sa.Column("actual", sa.Text()),
        sa.Column("page_url", sa.Text()),
        sa.Column("page_title", sa.String(300)),
        sa.Column("user_agent", sa.Text()),
        sa.Column("app_version", sa.String(30)),
        sa.Column("diagnostics", postgresql.JSONB()),
        sa.Column("status", sa.String(20), nullable=False, server_default="new"),
        sa.Column("admin_note", sa.Text()),
        sa.Column("email_status", sa.String(20)),
        sa.Column("email_error", sa.Text()),
    )
    op.create_index("ix_feedback_reports_created_at", "feedback_reports", ["created_at"])
    op.create_table(
        "feedback_attachments",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("report_id", UUID, sa.ForeignKey("feedback_reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("stored_name", sa.String(100), nullable=False),
        sa.Column("mime_type", sa.String(50), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer()),
        sa.Column("height", sa.Integer()),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_index("ix_feedback_attachments_report_id", "feedback_attachments", ["report_id"])
    op.add_column("system_settings", sa.Column("feedback_recipients", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("system_settings", "feedback_recipients")
    op.drop_table("feedback_attachments")
    op.drop_table("feedback_reports")
