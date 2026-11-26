"""«קריאות שירות» — tickets are kept forever (owner 2026-11-26): the portal never deletes a ticket. The database refuses a DELETE or a
TRUNCATE of `svc_tickets` (a ticket's messages, events, files and time hang on it by ON DELETE CASCADE, so they are kept with it).
The only way through is the session setting `svc.allow_ticket_delete = on` — used by the test suite to remove its own «SVT…» tickets.

Revision ID: r5u7w9y1a3c5
Revises: q4t6v8x0z2b4
Create Date: 2026-11-26
"""
from alembic import op

revision = "r5u7w9y1a3c5"
down_revision = "q4t6v8x0z2b4"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE OR REPLACE FUNCTION svc_tickets_keep() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF coalesce(current_setting('svc.allow_ticket_delete', true), '') = 'on' THEN
                RETURN CASE WHEN TG_LEVEL = 'ROW' THEN OLD ELSE NULL END;
            END IF;
            RAISE EXCEPTION 'svc_tickets: tickets are kept forever and are never deleted';
        END $$;
    """)
    op.execute("CREATE TRIGGER svc_tickets_no_delete BEFORE DELETE ON svc_tickets FOR EACH ROW EXECUTE FUNCTION svc_tickets_keep()")
    op.execute("CREATE TRIGGER svc_tickets_no_truncate BEFORE TRUNCATE ON svc_tickets FOR EACH STATEMENT EXECUTE FUNCTION svc_tickets_keep()")


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS svc_tickets_no_truncate ON svc_tickets")
    op.execute("DROP TRIGGER IF EXISTS svc_tickets_no_delete ON svc_tickets")
    op.execute("DROP FUNCTION IF EXISTS svc_tickets_keep()")
