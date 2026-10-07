"""Acronis billing stage 2: the columns of Acronis's usage report in acr_usage_history (Location, Beginning of the
billing period, Quota, Production / Trial usage); tariffs, billing plans of partners and invoice drafts

Revision ID: e8a0c2d4f6b8
Revises: d7f9b1c3e5a7
Create Date: 2026-10-07
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "e8a0c2d4f6b8"
down_revision = "d7f9b1c3e5a7"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("acr_usage_history", sa.Column("storage_type", sa.String(60)))
    op.add_column("acr_usage_history", sa.Column("period_begin", sa.Date()))
    op.add_column("acr_usage_history", sa.Column("quota", sa.Float()))
    op.add_column("acr_usage_history", sa.Column("production", sa.Float()))
    op.add_column("acr_usage_history", sa.Column("trial", sa.Float()))
    op.create_table(
        "acr_tariffs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("settings", JSONB(), nullable=False, server_default="{}"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_by", sa.String(255)),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "acr_billing_plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_path", sa.String(500), nullable=False, unique=True),
        sa.Column("tenant_name", sa.String(255), nullable=False),
        sa.Column("tariff_id", sa.Integer(), sa.ForeignKey("acr_tariffs.id", ondelete="SET NULL")),
        sa.Column("custom", JSONB()),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("bill_to", sa.String(255)),
        sa.Column("notes", sa.Text()),
        sa.Column("updated_by", sa.String(255)),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "acr_invoices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_path", sa.String(500), nullable=False, index=True),
        sa.Column("tenant_name", sa.String(255), nullable=False),
        sa.Column("period_from", sa.Date(), nullable=False), sa.Column("period_to", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("data", JSONB(), nullable=False, server_default="{}"),
        sa.Column("net", sa.Float(), nullable=False, server_default="0"), sa.Column("vat", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total", sa.Float(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("notes", sa.Text()),
        sa.Column("created_by", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_path", "period_from", "period_to", name="uq_acr_invoice_period"),
    )


def downgrade():
    op.drop_table("acr_invoices")
    op.drop_table("acr_billing_plans")
    op.drop_table("acr_tariffs")
    for c in ("trial", "production", "quota", "period_begin", "storage_type"):
        op.drop_column("acr_usage_history", c)
