"""Acronis finance: price lists (Acronis's cost per commitment tier, our sale price), current SKU prices, settings — 2026-11-13.

Revision ID: d3f5h7j9l1n3
Revises: c2e4g6i8k0m2
Create Date: 2026-11-13
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "d3f5h7j9l1n3"
down_revision = "c2e4g6i8k0m2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "acr_price_lists",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("effective_month", sa.Date, nullable=False),
        sa.Column("filename", sa.String(255), nullable=True),
        sa.Column("tiers", JSONB, nullable=False, server_default="[]"),
        sa.Column("items", JSONB, nullable=False, server_default="{}"),
        sa.Column("rows", sa.Integer, nullable=False, server_default="0"),
        sa.Column("uploaded_by", sa.String(255), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("kind", "effective_month", name="uq_acr_price_list_month"),
    )
    op.create_table(
        "acr_price_items",
        sa.Column("sku", sa.String(40), primary_key=True),
        sa.Column("name", sa.String(300), nullable=True),
        sa.Column("dc_group", sa.String(20), nullable=True),
        sa.Column("category", sa.String(120), nullable=True),
        sa.Column("model", sa.String(20), nullable=True),
        sa.Column("prices", JSONB, nullable=False, server_default="{}"),
        sa.Column("in_cost_list", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("sale_price", sa.Float, nullable=True),
        sa.Column("sale_source", sa.String(20), nullable=True),
        sa.Column("sale_updated_by", sa.String(255), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "acr_finance_settings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("settings", JSONB, nullable=False, server_default="{}"),
        sa.Column("updated_by", sa.String(255), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("acr_finance_settings")
    op.drop_table("acr_price_items")
    op.drop_table("acr_price_lists")
