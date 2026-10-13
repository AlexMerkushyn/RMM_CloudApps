"""«עובדים» column-view templates for all companies — 2026-10-13.

Revision ID: z8b0d2f4h6j8
Revises: y7a9c1e3g5i7
Create Date: 2026-10-13
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "z8b0d2f4h6j8"
down_revision = "y7a9c1e3g5i7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("system_settings", sa.Column("employee_view_templates", JSONB, nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("system_settings", "employee_view_templates")
