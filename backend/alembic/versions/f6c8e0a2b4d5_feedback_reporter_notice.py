"""Feedback: closing e-mail to the reporter

Revision ID: f6c8e0a2b4d5
Revises: e5b7d9f1a3c4
Create Date: 2026-09-27
"""
from alembic import op
import sqlalchemy as sa

revision = "f6c8e0a2b4d5"
down_revision = "e5b7d9f1a3c4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("feedback_reports", sa.Column("reporter_notified_at", sa.DateTime(), nullable=True))
    op.add_column("feedback_reports", sa.Column("reporter_notified_by", sa.String(100), nullable=True))
    op.add_column("feedback_reports", sa.Column("reporter_message", sa.Text(), nullable=True))


def downgrade():
    for c in ("reporter_message", "reporter_notified_by", "reporter_notified_at"):
        op.drop_column("feedback_reports", c)
