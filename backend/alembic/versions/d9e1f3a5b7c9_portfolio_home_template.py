"""«דף הבית» of a company: system_settings.portfolio_home_template (the template of new pages, docs/PORTFOLIO_HOME.md)

Revision ID: d9e1f3a5b7c9
Revises: c8d0e2f4a6b8
Create Date: 2026-10-05
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d9e1f3a5b7c9"
down_revision = "c8d0e2f4a6b8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("system_settings", sa.Column("portfolio_home_template", postgresql.JSONB(), nullable=True))


def downgrade():
    op.drop_column("system_settings", "portfolio_home_template")
