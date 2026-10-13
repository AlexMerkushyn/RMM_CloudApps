"""The release e-mail (2026-10-13): settings and history in system_settings.release_mail.

Revision ID: w5y7a9c1e3g5
Revises: v4x6z8b0d2f4
Create Date: 2026-10-13
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "w5y7a9c1e3g5"
down_revision = "v4x6z8b0d2f4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("system_settings", sa.Column("release_mail", JSONB, nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("system_settings", "release_mail")
