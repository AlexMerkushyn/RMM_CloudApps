"""«טכנאים נוספים» of a ticket (owner 2026-11-29: «возможность присвоения тикета к нескольким техникам»)

- svc_tickets.helpers: up to two more technicians besides the owner (user ids as text) — Priority's TECHNICIANLOGIN2 / TECHNICIANLOGIN3,
  kept in step both ways (the portal writes them through the outbox; a change in Priority is followed by the sync).

Revision ID: z1d3f5h7j9l2
Revises: y3c5e7g9i1k4
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "z1d3f5h7j9l2"
down_revision = "y3c5e7g9i1k4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("svc_tickets", sa.Column("helpers", postgresql.JSONB(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("svc_tickets", "helpers")
