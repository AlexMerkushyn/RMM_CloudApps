"""WhatsApp bot: buttons and the «are you there?» check (2026-10-09) — when to send the «finish / cancel» buttons after the
customer's pause, when to ask whether they are still there, and when it was asked

Revision ID: m4o6q8s0u2w4
Revises: l3n5p7r9t1v3
Create Date: 2026-10-09
"""
import sqlalchemy as sa
from alembic import op

revision = "m4o6q8s0u2w4"
down_revision = "l3n5p7r9t1v3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("wa_conversations", sa.Column("nudge_due_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("wa_conversations", sa.Column("presence_due_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("wa_conversations", sa.Column("presence_asked_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_wa_conversations_timers", "wa_conversations", ["status", "nudge_due_at", "presence_due_at"])


def downgrade() -> None:
    op.drop_index("ix_wa_conversations_timers", table_name="wa_conversations")
    for c in ("presence_asked_at", "presence_due_at", "nudge_due_at"):
        op.drop_column("wa_conversations", c)
