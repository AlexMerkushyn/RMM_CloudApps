"""Duo two-factor login: per-user flag and Duo settings

Revision ID: a7d9f1b3c5e7
Revises: f6c8e0a2b4d5
Create Date: 2026-09-27
"""
from alembic import op
import sqlalchemy as sa

revision = "a7d9f1b3c5e7"
down_revision = "f6c8e0a2b4d5"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("users", sa.Column("mfa_enabled_at", sa.DateTime(), nullable=True))
    op.add_column("system_settings", sa.Column("duo_enabled", sa.Boolean(), nullable=True, server_default=sa.false()))
    op.add_column("system_settings", sa.Column("duo_client_id", sa.String(64), nullable=True))
    op.add_column("system_settings", sa.Column("duo_client_secret_enc", sa.LargeBinary(), nullable=True))
    op.add_column("system_settings", sa.Column("duo_api_host", sa.String(255), nullable=True))
    op.add_column("system_settings", sa.Column("duo_username_field", sa.String(20), nullable=True, server_default="username"))
    op.add_column("system_settings", sa.Column("portal_url", sa.String(255), nullable=True))


def downgrade():
    for c in ("portal_url", "duo_username_field", "duo_api_host", "duo_client_secret_enc", "duo_client_id", "duo_enabled"):
        op.drop_column("system_settings", c)
    op.drop_column("users", "mfa_enabled_at")
    op.drop_column("users", "mfa_enabled")
