"""Acronis integration (read-only): acronis_settings, acronis_requests

Revision ID: a6b8c0d2e4f6
Revises: f5a7b9c1d3e5
Create Date: 2026-10-03
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a6b8c0d2e4f6"
down_revision = "f5a7b9c1d3e5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "acronis_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("datacenter_url", sa.String(255)),
        sa.Column("client_id", sa.String(64)),
        sa.Column("client_secret_enc", sa.LargeBinary()),
        sa.Column("tenant_id", sa.String(64)),
        sa.Column("tenant_name", sa.String(255)),
        sa.Column("tenant_kind", sa.String(32)),
        sa.Column("last_check_at", sa.DateTime(timezone=True)),
        sa.Column("last_check_ok", sa.Boolean()),
        sa.Column("last_error", sa.Text()),
        sa.Column("options", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_by", sa.String(255)),
    )
    op.create_table(
        "acronis_requests",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("method", sa.String(8), nullable=False),
        sa.Column("path", sa.String(1000), nullable=False),
        sa.Column("status", sa.Integer()),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("tenant_scope", sa.String(64)),
        sa.Column("error", sa.Text()),
        sa.Column("source", sa.String(40)),
        sa.Column("user_name", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False, index=True),
    )


def downgrade():
    op.drop_table("acronis_requests")
    op.drop_table("acronis_settings")
