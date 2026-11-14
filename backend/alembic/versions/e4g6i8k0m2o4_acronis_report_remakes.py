"""Acronis: a new usage report for a period whose report Acronis removed — count and time (at most once a day) — 2026-11-14.

Revision ID: e4g6i8k0m2o4
Revises: d3f5h7j9l1n3
Create Date: 2026-11-14
"""
import sqlalchemy as sa
from alembic import op

revision = "e4g6i8k0m2o4"
down_revision = "d3f5h7j9l1n3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("acr_remote_reports", sa.Column("remakes", sa.Integer, nullable=False, server_default="0"))
    op.add_column("acr_remote_reports", sa.Column("remade_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("acr_remote_reports", "remade_at")
    op.drop_column("acr_remote_reports", "remakes")
