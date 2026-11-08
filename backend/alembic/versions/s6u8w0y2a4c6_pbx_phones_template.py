"""Telephony stage 2: pbx_phones (MAC → extension) and pbx_template_versions — 2026-11-08.

Revision ID: s6u8w0y2a4c6
Revises: r5t7v9x1z3b5
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s6u8w0y2a4c6"
down_revision = "r5t7v9x1z3b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pbx_phones",
        sa.Column("mac", sa.String(12), primary_key=True),
        sa.Column("ext", sa.String(10), nullable=False),
        sa.Column("model", sa.String(80)),
        sa.Column("note", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_by", sa.String(255)),
    )
    op.create_table(
        "pbx_template_versions",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("xml", sa.Text, nullable=False),
        sa.Column("settings", sa.Integer, nullable=False, server_default="0"),
        sa.Column("dropped", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("source", sa.String(16), nullable=False, server_default="portal"),
        sa.Column("created_by", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("pbx_template_versions")
    op.drop_table("pbx_phones")
