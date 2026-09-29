"""Portal SSL: public HTTPS port (when the firewall forwards a non-standard port)

Revision ID: d1a3c5e7f9b2
Revises: c9f1b3d5e7a9
Create Date: 2026-09-29
"""
from alembic import op
import sqlalchemy as sa

revision = "d1a3c5e7f9b2"
down_revision = "c9f1b3d5e7a9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("system_settings", sa.Column("tls_https_port", sa.Integer(), nullable=True, server_default="443"))


def downgrade():
    op.drop_column("system_settings", "tls_https_port")
