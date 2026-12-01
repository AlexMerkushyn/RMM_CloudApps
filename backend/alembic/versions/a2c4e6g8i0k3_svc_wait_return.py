"""«ממתינה» more than a day → back to «ממתינה להקצאה» with a mark; the «אין מענה מהלקוח» e-mail (owner 2026-12-01)

- svc_tickets.wait_returned: the mark of a ticket the portal returned from «ממתינה» to the pool by itself (`actions.return_from_wait`):
  when, the wait reason, since when it waited and who had it. Shown while the ticket is still in the pool since that moment.
- A ready reply template for the «אין מענה מהלקוח» e-mail, made the default of that e-mail (`options.wait.template_id`).

Revision ID: a2c4e6g8i0k3
Revises: z1d3f5h7j9l2
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a2c4e6g8i0k3"
down_revision = "z1d3f5h7j9l2"
branch_labels = None
depends_on = None

TITLE = "אין מענה מהלקוח"
BODY = ("שלום {contact},\n\n"
        "ניסינו ליצור איתך קשר בנוגע לקריאה {docno} ({details}) ולא הצלחנו להשיג אותך.\n"
        "נשמח שתחזרו אלינו בטלפון או בתשובה למייל הזה, כדי שנוכל להמשיך בטיפול.")


def upgrade() -> None:
    op.add_column("svc_tickets", sa.Column("wait_returned", postgresql.JSONB(), nullable=True))
    conn = op.get_bind()
    tid = conn.execute(sa.text("INSERT INTO svc_templates (title, body, active, updated_by) VALUES (:t, :b, true, 'system') RETURNING id"),
                       {"t": TITLE, "b": BODY}).scalar()
    conn.execute(sa.text("UPDATE svc_settings SET options = jsonb_set(COALESCE(options, '{}'::jsonb), '{wait}', "
                         "COALESCE(options->'wait', '{}'::jsonb) || CAST(:w AS jsonb)) WHERE id = 1"),
                 {"w": json.dumps({"template_id": tid})})


def downgrade() -> None:
    op.drop_column("svc_tickets", "wait_returned")
