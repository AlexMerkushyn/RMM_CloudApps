"""«קריאות שירות» stage 3d: the history import (svc_settings.history, svc_tickets.imported)

Revision ID: x4a6c8e0g2i4
Revises: w3z5b7d9f1h3
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "x4a6c8e0g2i4"
down_revision = "w3z5b7d9f1h3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_settings", sa.Column("history", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False))
    op.add_column("svc_tickets", sa.Column("imported", sa.Boolean(), server_default="false", nullable=False))


def downgrade():
    op.drop_column("svc_tickets", "imported")
    op.drop_column("svc_settings", "history")
