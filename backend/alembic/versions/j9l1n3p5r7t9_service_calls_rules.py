"""«קריאות שירות»: svc_settings.rules — VIP markers and the «nobody assigned yet» technician logins (production survey 2026-11-20)

Revision ID: j9l1n3p5r7t9
Revises: i8k0m2o4q6s8
Create Date: 2026-11-20
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "j9l1n3p5r7t9"
down_revision = "i8k0m2o4q6s8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_settings", sa.Column("rules", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False))


def downgrade():
    op.drop_column("svc_settings", "rules")
