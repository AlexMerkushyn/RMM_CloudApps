"""home page auto-fill: m365_tenants.organization, ad_sync_sources.environment

Revision ID: f7h9j1l3n5p7
Revises: e6g8i0k2m4o6
Create Date: 2026-10-08
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "f7h9j1l3n5p7"
down_revision = "e6g8i0k2m4o6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("m365_tenants", sa.Column("organization", JSONB, nullable=False, server_default="{}"))
    op.add_column("ad_sync_sources", sa.Column("environment", JSONB, nullable=True))
    op.add_column("ad_sync_sources", sa.Column("environment_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("ad_sync_sources", "environment_at")
    op.drop_column("ad_sync_sources", "environment")
    op.drop_column("m365_tenants", "organization")
