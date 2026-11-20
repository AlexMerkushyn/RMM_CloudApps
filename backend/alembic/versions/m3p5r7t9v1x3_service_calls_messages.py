"""«קריאות שירות» stage 1B2: svc_messages (the correspondence: Priority body entries + internal notes), svc_body_snapshots,
reading times of a ticket's text and of the last customer / technician activity, svc_settings.body_minutes

Revision ID: m3p5r7t9v1x3
Revises: k0m2o4q6s8u0
Create Date: 2026-11-20
"""
import sqlalchemy as sa
from alembic import op

revision = "m3p5r7t9v1x3"
down_revision = "k0m2o4q6s8u0"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_settings", sa.Column("body_minutes", sa.Integer(), server_default="60", nullable=False))
    for c in ("body_read_at", "last_customer_at", "last_tech_at"):
        op.add_column("svc_tickets", sa.Column(c, sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "svc_messages",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("author", sa.String(length=120), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("header_key", sa.String(length=255), nullable=True),
        sa.Column("history", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("outbox_id", sa.BigInteger(), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_svc_messages_ticket_id"), "svc_messages", ["ticket_id"], unique=False)
    op.create_index(op.f("ix_svc_messages_header_key"), "svc_messages", ["header_key"], unique=False)
    op.create_index(op.f("ix_svc_messages_at"), "svc_messages", ["at"], unique=False)
    op.create_table(
        "svc_body_snapshots",
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("hash", sa.String(length=64), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("ticket_id"),
    )


def downgrade():
    op.drop_table("svc_body_snapshots")
    op.drop_table("svc_messages")
    for c in ("last_tech_at", "last_customer_at", "body_read_at"):
        op.drop_column("svc_tickets", c)
    op.drop_column("svc_settings", "body_minutes")
