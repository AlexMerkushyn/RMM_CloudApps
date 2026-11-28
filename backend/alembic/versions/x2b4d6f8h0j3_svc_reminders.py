"""«תזכורת» — a pop-up at an exact date and time (owner 2026-11-28, 3rd round of «משימות»)

- svc_reminders: one reminder of a task or of a ticket in «ממתינה» — `remind_at` (the exact moment), `note`, `return_status` (the task's
  board column before «ממתינה»; it goes back there when the time comes), `fired_at` (the tick saw the time come), `cancelled_at` (replaced /
  removed / the task closed). Never deleted.
- svc_reminder_acks: who pressed «אישור» (the pop-up closes for him in every tab; with nobody responsible each recipient confirms his own).

Revision ID: x2b4d6f8h0j3
Revises: w1a3c5e7g9i2
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "x2b4d6f8h0j3"
down_revision = "w1a3c5e7g9i2"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "svc_reminders",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("task_id", sa.BigInteger(), sa.ForeignKey("svc_tasks.id", ondelete="CASCADE"), nullable=True),
        sa.Column("ticket_id", sa.BigInteger(), sa.ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=True),
        sa.Column("remind_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("return_status", sa.String(8), nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("fired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("(task_id IS NULL) <> (ticket_id IS NULL)", name="ck_svc_reminders_one_target"),
    )
    op.create_index("ix_svc_reminders_task", "svc_reminders", ["task_id"])
    op.create_index("ix_svc_reminders_ticket", "svc_reminders", ["ticket_id"])
    op.create_index("ix_svc_reminders_due", "svc_reminders", ["remind_at"], postgresql_where=sa.text("cancelled_at IS NULL"))
    op.create_table(
        "svc_reminder_acks",
        sa.Column("reminder_id", sa.BigInteger(), sa.ForeignKey("svc_reminders.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("acked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("svc_reminder_acks")
    op.drop_index("ix_svc_reminders_due", table_name="svc_reminders")
    op.drop_index("ix_svc_reminders_ticket", table_name="svc_reminders")
    op.drop_index("ix_svc_reminders_task", table_name="svc_reminders")
    op.drop_table("svc_reminders")
