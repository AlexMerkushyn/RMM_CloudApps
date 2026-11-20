"""«קריאות שירות» stage 1B: svc_outbox (writes to Priority), the «כתיבה ל-Priority» switch, wait / close fields of a ticket

Revision ID: k0m2o4q6s8u0
Revises: j9l1n3p5r7t9
Create Date: 2026-11-20
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "k0m2o4q6s8u0"
down_revision = "j9l1n3p5r7t9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_settings", sa.Column("writes_enabled", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("svc_tickets", sa.Column("wait_reason", sa.String(length=32), nullable=True))
    op.add_column("svc_tickets", sa.Column("follow_up_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("svc_tickets", sa.Column("close_code", sa.String(length=32), nullable=True))
    op.add_column("svc_tickets", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "svc_outbox",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("expect_status", sa.String(length=32), nullable=True),
        sa.Column("idem_key", sa.String(length=64), nullable=False),
        sa.Column("state", sa.String(length=12), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idem_key"),
    )
    op.create_index(op.f("ix_svc_outbox_ticket_id"), "svc_outbox", ["ticket_id"], unique=False)
    op.create_index(op.f("ix_svc_outbox_state"), "svc_outbox", ["state"], unique=False)


def downgrade():
    op.drop_table("svc_outbox")
    for c in ("closed_at", "close_code", "follow_up_at", "wait_reason"):
        op.drop_column("svc_tickets", c)
    op.drop_column("svc_settings", "writes_enabled")
