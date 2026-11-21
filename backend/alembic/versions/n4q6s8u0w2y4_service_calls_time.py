"""«קריאות שירות» stage 1B2b: svc_time_entries — the technicians' time on tickets, one running timer per technician

Revision ID: n4q6s8u0w2y4
Revises: m3p5r7t9v1x3
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "n4q6s8u0w2y4"
down_revision = "m3p5r7t9v1x3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "svc_time_entries",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("kind", sa.String(length=16), server_default="remote", nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source", sa.String(length=12), server_default="timer", nullable=False),
        sa.Column("edited_by", sa.String(length=255), nullable=True),
        sa.Column("edit_reason", sa.Text(), nullable=True),
        sa.Column("before", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_svc_time_entries_ticket_id"), "svc_time_entries", ["ticket_id"], unique=False)
    op.create_index(op.f("ix_svc_time_entries_user_id"), "svc_time_entries", ["user_id"], unique=False)
    # one running timer per technician
    op.create_index("uq_svc_time_running", "svc_time_entries", ["user_id"], unique=True, postgresql_where=sa.text("ended_at IS NULL"))


def downgrade():
    op.drop_table("svc_time_entries")
