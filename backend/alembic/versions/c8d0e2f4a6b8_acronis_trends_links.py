"""Acronis: acr_daily (trends), acr_company_links (portal company ↔ Acronis customer), acr_report_templates.schedule

Revision ID: c8d0e2f4a6b8
Revises: b7c9d1e3f5a7
Create Date: 2026-10-03
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c8d0e2f4a6b8"
down_revision = "b7c9d1e3f5a7"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "acr_daily",
        sa.Column("day", sa.DateTime(timezone=False), primary_key=True),
        sa.Column("customer_uuid", sa.String(64), primary_key=True),
        *[sa.Column(c, sa.Integer(), nullable=False, server_default="0") for c in
          ("devices", "ok", "warning", "error", "critical", "no_plan", "stale", "offline")],
        sa.Column("storage", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("backups", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("taken_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "acr_company_links",
        sa.Column("company_id", sa.String(64), primary_key=True),
        sa.Column("tenant_uuid", sa.String(64), nullable=False, index=True),
        sa.Column("linked_by", sa.String(255)),
        sa.Column("linked_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.add_column("acr_report_templates", sa.Column("schedule", postgresql.JSONB()))


def downgrade():
    op.drop_column("acr_report_templates", "schedule")
    op.drop_table("acr_company_links")
    op.drop_table("acr_daily")
