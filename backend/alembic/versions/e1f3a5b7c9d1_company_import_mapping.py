"""Excel import of companies: system_settings.company_import_mapping (remembered column → target choices, docs/PORTFOLIO_HOME.md)

Revision ID: e1f3a5b7c9d1
Revises: d9e1f3a5b7c9
Create Date: 2026-10-05
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e1f3a5b7c9d1"
down_revision = "d9e1f3a5b7c9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("system_settings", sa.Column("company_import_mapping", postgresql.JSONB(), nullable=True))


def downgrade():
    op.drop_column("system_settings", "company_import_mapping")
