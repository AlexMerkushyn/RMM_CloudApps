"""Mail2Priority: pause scanning from the panel

Revision ID: f4d6a8c0e2b3
Revises: e2b4d6f8a0c1
Create Date: 2026-09-30
"""
from alembic import op
import sqlalchemy as sa

revision = "f4d6a8c0e2b3"
down_revision = "e2b4d6f8a0c1"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("m2p_settings", sa.Column("scanning_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("m2p_settings", sa.Column("scanning_paused_at", sa.DateTime(), nullable=True))
    op.add_column("m2p_settings", sa.Column("scanning_paused_by", sa.String(150), nullable=True))


def downgrade():
    op.drop_column("m2p_settings", "scanning_paused_by")
    op.drop_column("m2p_settings", "scanning_paused_at")
    op.drop_column("m2p_settings", "scanning_enabled")
