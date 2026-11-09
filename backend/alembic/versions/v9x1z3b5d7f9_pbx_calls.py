"""Telephony stage 6: pbx_calls, pbx_numbers, users.pbx_popup_mode — 2026-11-08.

Revision ID: v9x1z3b5d7f9
Revises: u8w0y2a4c6e8
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "v9x1z3b5d7f9"
down_revision = "u8w0y2a4c6e8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pbx_calls",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("linkedid", sa.String(64), nullable=False, unique=True),
        sa.Column("direction", sa.String(10), nullable=False, server_default="in"),
        sa.Column("state", sa.String(10), nullable=False, server_default="ringing"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("answered_at", sa.DateTime(timezone=True)),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("duration_s", sa.Integer),
        sa.Column("external_number", sa.String(40)),
        sa.Column("number_key", sa.String(12)),
        sa.Column("ext", sa.String(10)),
        sa.Column("rang_exts", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL")),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True)),
        sa.Column("match", sa.String(10), nullable=False, server_default="none"),
        sa.Column("candidates", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("disposition", sa.String(10)),
        sa.Column("trunk", sa.String(40)),
        sa.Column("path", sa.String(16)),
        sa.Column("callback_at", sa.DateTime(timezone=True)),
        sa.Column("callback_by", sa.String(255)),
        sa.Column("source", sa.String(8), nullable=False, server_default="ami"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    for col in ("state", "started_at", "number_key", "ext", "company_id"):
        op.create_index(f"ix_pbx_calls_{col}", "pbx_calls", [col])
    op.create_table(
        "pbx_numbers",
        sa.Column("number_key", sa.String(12), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True)),
        sa.Column("note", sa.String(255)),
        sa.Column("created_by", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_pbx_numbers_company_id", "pbx_numbers", ["company_id"])
    op.add_column("users", sa.Column("pbx_popup_mode", sa.String(8)))


def downgrade() -> None:
    op.drop_column("users", "pbx_popup_mode")
    op.drop_table("pbx_numbers")
    op.drop_table("pbx_calls")
