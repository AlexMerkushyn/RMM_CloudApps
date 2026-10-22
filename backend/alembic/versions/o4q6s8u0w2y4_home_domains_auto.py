"""«מעקב דומיינים» ← the domains of the companies' «בית» pages (owner 2026-10-22): domains.auto_added (when / from which
company and field), domain_settings.auto_add (on by default) and auto_exclude (never added automatically; the defaults
onmicrosoft.com, .localhost, .inc, .local — a domain a person deletes from the monitoring joins it).

Revision ID: o4q6s8u0w2y4
Revises: n3p5r7t9v1x3
Create Date: 2026-10-22
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "o4q6s8u0w2y4"
down_revision = "n3p5r7t9v1x3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("domains", sa.Column("auto_added", JSONB, nullable=True))
    op.add_column("domain_settings", sa.Column("auto_add", sa.Boolean, nullable=False, server_default="true"))
    op.add_column("domain_settings", sa.Column("auto_exclude", JSONB, nullable=False,
                                               server_default='["onmicrosoft.com", ".localhost", ".inc", ".local"]'))


def downgrade() -> None:
    op.drop_column("domain_settings", "auto_exclude")
    op.drop_column("domain_settings", "auto_add")
    op.drop_column("domains", "auto_added")
