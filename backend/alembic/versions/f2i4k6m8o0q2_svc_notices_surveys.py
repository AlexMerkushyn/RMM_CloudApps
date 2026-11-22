"""«קריאות שירות» stage 5c-3: «עדכון ללקוח» (svc_notices) and the satisfaction survey (svc_surveys)

Revision ID: f2i4k6m8o0q2
Revises: e1h3j5l7n9p1
Create Date: 2026-11-22
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f2i4k6m8o0q2"
down_revision = "e1h3j5l7n9p1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "svc_surveys",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), sa.ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ticket_id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_svc_surveys_answered_at", "svc_surveys", ["answered_at"])
    op.create_table(
        "svc_notices",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), sa.ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("to_email", sa.String(length=255), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("survey_id", sa.BigInteger(), sa.ForeignKey("svc_surveys.id", ondelete="SET NULL"), nullable=True),
        sa.Column("state", sa.String(length=10), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("sent_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_svc_notices_ticket_id", "svc_notices", ["ticket_id"])


def downgrade():
    op.drop_index("ix_svc_notices_ticket_id", table_name="svc_notices")
    op.drop_table("svc_notices")
    op.drop_index("ix_svc_surveys_answered_at", table_name="svc_surveys")
    op.drop_table("svc_surveys")
