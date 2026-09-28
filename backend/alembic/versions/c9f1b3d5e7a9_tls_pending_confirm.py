"""Portal SSL: pending confirmation with automatic revert

Revision ID: c9f1b3d5e7a9
Revises: b8e0a2c4d6f8
Create Date: 2026-09-28
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c9f1b3d5e7a9"
down_revision = "b8e0a2c4d6f8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("system_settings", sa.Column("tls_pending", postgresql.JSONB(), nullable=True))


def downgrade():
    op.drop_column("system_settings", "tls_pending")
