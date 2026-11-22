"""«קריאות שירות» stage 5c-2: svc_settings.options — the stage-5 options (Claude for a ticket; later customer notices and the survey)

Revision ID: e1h3j5l7n9p1
Revises: d0g2i4k6m8o0
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e1h3j5l7n9p1"
down_revision = "d0g2i4k6m8o0"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_settings", sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False))


def downgrade():
    op.drop_column("svc_settings", "options")
