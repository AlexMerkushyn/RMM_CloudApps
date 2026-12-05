"""«קריאות שירות»: who closed a ticket — `svc_tickets.closed_by_id` (owner 2026-12-05: «סגורות» shows when and who closed).
NULL = closed in Priority (or before this column). Filled from the timeline for tickets closed already: the last «נסגרה» move /
«נפתר במקום» of a visit by a person; `closed_at` of a ticket closed only in Priority — the sync's «closed» event, else `state_since`.

Revision ID: d5f7h9j1l3n6
Revises: c4e6g8i0k2m5
Create Date: 2026-12-05
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d5f7h9j1l3n6"
down_revision = "c4e6g8i0k2m5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("svc_tickets", sa.Column("closed_by_id", postgresql.UUID(as_uuid=True),
                                           sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.execute("""
        UPDATE svc_tickets t SET closed_by_id = e.user_id
        FROM (SELECT DISTINCT ON (ticket_id) ticket_id, user_id FROM svc_events
              WHERE user_id IS NOT NULL AND ((kind = 'state' AND data->>'after' = 'נסגרה')
                                          OR (kind = 'visit_outcome' AND data->>'outcome' = 'נפתר במקום'))
              ORDER BY ticket_id, at DESC, id DESC) e
        WHERE e.ticket_id = t.id AND t.state = 'closed'
    """)
    op.execute("""
        UPDATE svc_tickets t SET closed_at = COALESCE(
            (SELECT max(at) FROM svc_events e WHERE e.ticket_id = t.id AND e.kind = 'closed'), t.state_since, t.prio_status_at)
        WHERE t.closed_at IS NULL AND (t.prio_active IS FALSE OR t.state IN ('closed', 'final', 'cancelled'))
    """)


def downgrade() -> None:
    op.drop_column("svc_tickets", "closed_by_id")
