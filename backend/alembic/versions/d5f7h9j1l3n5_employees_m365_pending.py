"""employees.m365_pending: what Microsoft 365 brought and waits for an approval before it goes to Priority

Revision ID: d5f7h9j1l3n5
Revises: c4e6g8i0k2m4
Create Date: 2026-10-08
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "d5f7h9j1l3n5"
down_revision = "c4e6g8i0k2m4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("employees", sa.Column("m365_pending", JSONB()))
    # employees that came from M365 and are not in Priority yet wait for an approval (the M365 push asked for one before)
    op.execute("UPDATE employees SET m365_pending = '{\"new\": true}'::jsonb WHERE source = 'm365' AND priority_key IS NULL")


def downgrade():
    op.drop_column("employees", "m365_pending")
