"""«קריאות שירות» (owner 2026-11-25):
* «דחיפות» set by hand — `svc_tickets.urgency` (1 / 2 / 3, NULL = automatic), who and when. The automatic level is computed on
  read (services/service_calls/urgency.py), never stored.
* files attached to a reply to the customer (`svc_files` kind «reply») belong to that reply — `svc_files.message_id`; each goes to
  the ticket's attachments in Priority through the outbox (action «file»).

Revision ID: q4t6v8x0z2b4
Revises: p3s5u7w9y1a3
Create Date: 2026-11-25
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "q4t6v8x0z2b4"
down_revision = "p3s5u7w9y1a3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_tickets", sa.Column("urgency", sa.SmallInteger(), nullable=True))
    op.add_column("svc_tickets", sa.Column("urgency_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("svc_tickets", sa.Column("urgency_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint("ck_svc_tickets_urgency", "svc_tickets", "urgency IS NULL OR urgency BETWEEN 1 AND 3")
    op.add_column("svc_files", sa.Column("message_id", sa.BigInteger(), sa.ForeignKey("svc_messages.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_svc_files_message_id", "svc_files", ["message_id"])


def downgrade():
    op.drop_index("ix_svc_files_message_id", table_name="svc_files")
    op.drop_column("svc_files", "message_id")
    op.drop_constraint("ck_svc_tickets_urgency", "svc_tickets", type_="check")
    op.drop_column("svc_tickets", "urgency_at")
    op.drop_column("svc_tickets", "urgency_by")
    op.drop_column("svc_tickets", "urgency")
