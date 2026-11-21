"""«קריאות שירות» stage 5a-3: followers and mentions (svc_followers, svc_mentions)

Revision ID: b8e0g2i4k6m8
Revises: a7d9f1h3j5l7
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b8e0g2i4k6m8"
down_revision = "a7d9f1h3j5l7"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "svc_followers",
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("added_by", sa.String(length=255), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("ticket_id", "user_id"),
    )
    op.create_index("ix_svc_followers_user_id", "svc_followers", ["user_id"])
    op.create_table(
        "svc_mentions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.Column("from_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("to_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("state", sa.String(length=8), server_default="open", nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["message_id"], ["svc_messages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["from_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["to_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_svc_mentions_ticket_id", "svc_mentions", ["ticket_id"])
    op.create_index("ix_svc_mentions_to_id", "svc_mentions", ["to_id"])
    op.create_index("ix_svc_mentions_state", "svc_mentions", ["state"])


def downgrade():
    op.drop_index("ix_svc_mentions_state", table_name="svc_mentions")
    op.drop_index("ix_svc_mentions_to_id", table_name="svc_mentions")
    op.drop_index("ix_svc_mentions_ticket_id", table_name="svc_mentions")
    op.drop_table("svc_mentions")
    op.drop_index("ix_svc_followers_user_id", table_name="svc_followers")
    op.drop_table("svc_followers")
