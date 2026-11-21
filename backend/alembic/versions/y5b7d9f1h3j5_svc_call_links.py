"""«קריאות שירות» stage 4a: calls of the PBX in tickets (svc_call_links, svc_time_entries.call_id, svc_tasks.call_id)

Revision ID: y5b7d9f1h3j5
Revises: x4a6c8e0g2i4
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "y5b7d9f1h3j5"
down_revision = "x4a6c8e0g2i4"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "svc_call_links",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("call_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["ticket_id"], ["svc_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["call_id"], ["pbx_calls.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ticket_id", "call_id", name="uq_svc_call_link"),
    )
    op.create_index("ix_svc_call_links_ticket_id", "svc_call_links", ["ticket_id"])
    op.create_index("ix_svc_call_links_call_id", "svc_call_links", ["call_id"])
    op.add_column("svc_time_entries", sa.Column("call_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_svc_time_entries_call_id", "svc_time_entries", "pbx_calls", ["call_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_svc_time_entries_call_id", "svc_time_entries", ["call_id"])
    op.add_column("svc_tasks", sa.Column("call_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_svc_tasks_call_id", "svc_tasks", "pbx_calls", ["call_id"], ["id"], ondelete="SET NULL")
    op.create_unique_constraint("uq_svc_tasks_call_id", "svc_tasks", ["call_id"])


def downgrade():
    op.drop_constraint("uq_svc_tasks_call_id", "svc_tasks", type_="unique")
    op.drop_constraint("fk_svc_tasks_call_id", "svc_tasks", type_="foreignkey")
    op.drop_column("svc_tasks", "call_id")
    op.drop_index("ix_svc_time_entries_call_id", table_name="svc_time_entries")
    op.drop_constraint("fk_svc_time_entries_call_id", "svc_time_entries", type_="foreignkey")
    op.drop_column("svc_time_entries", "call_id")
    op.drop_index("ix_svc_call_links_call_id", table_name="svc_call_links")
    op.drop_index("ix_svc_call_links_ticket_id", table_name="svc_call_links")
    op.drop_table("svc_call_links")
