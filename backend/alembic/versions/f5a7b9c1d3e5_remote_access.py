"""system_settings.remote_access: Cloudflare Tunnel / Access settings (docs/REMOTE_ACCESS.md), off by default

Revision ID: f5a7b9c1d3e5
Revises: e3f5a7b9c1d3
Create Date: 2026-10-02
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f5a7b9c1d3e5"
down_revision = "e3f5a7b9c1d3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("system_settings", sa.Column("remote_access", postgresql.JSONB(), nullable=False, server_default="{}"))


def downgrade():
    op.drop_column("system_settings", "remote_access")
