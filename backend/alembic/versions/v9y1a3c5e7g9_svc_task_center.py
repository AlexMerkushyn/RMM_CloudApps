"""«משימות» — the tasks module of «קריאות שירות» (owner 2026-11-28)

- svc_tasks becomes every task of the portal: `ticket_id` may be empty (a task made on the tasks page), `kind` (where it came from —
  services/service_calls/tasks.KINDS), `source_key` (an automatic task is made once per its key), `description`, `company_id`,
  `priority`, `follow` (an automatic task belongs to whoever has the ticket — 'owner' — or to the manager of the day — 'manager'),
  `outcome` / `resolution` / `done_by_id` (the archive: «טופל», «בוטלה», «נסגרה אוטומטית»), `updated_at`.
- tasks are never deleted (owner 2026-11-28): the database refuses a DELETE / TRUNCATE of svc_tasks, like svc_tickets — the same
  session setting `svc.allow_ticket_delete = on` (the test suite, for its own «SVT…» tickets) lets it through.
- svc_tickets.wait_note: the description / reason typed with «המתנה».

Revision ID: v9y1a3c5e7g9
Revises: u8x0z2b4d6f8
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "v9y1a3c5e7g9"
down_revision = "u8x0z2b4d6f8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("svc_tasks", "ticket_id", existing_type=sa.BigInteger(), nullable=True)
    op.add_column("svc_tasks", sa.Column("kind", sa.String(16), nullable=False, server_default="ticket"))
    op.add_column("svc_tasks", sa.Column("source_key", sa.String(120), nullable=True))
    op.create_index("ix_svc_tasks_source_key", "svc_tasks", ["source_key"], unique=True)
    op.add_column("svc_tasks", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("svc_tasks", sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_svc_tasks_company_id", "svc_tasks", ["company_id"])
    op.add_column("svc_tasks", sa.Column("priority", sa.String(8), nullable=False, server_default="normal"))
    op.add_column("svc_tasks", sa.Column("follow", sa.String(8), nullable=False, server_default=""))
    op.add_column("svc_tasks", sa.Column("outcome", sa.String(12), nullable=True))
    op.add_column("svc_tasks", sa.Column("resolution", sa.Text(), nullable=True))
    op.add_column("svc_tasks", sa.Column("done_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("svc_tasks", sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    op.create_index("ix_svc_tasks_open", "svc_tasks", ["done_at", "kind"])
    op.execute("UPDATE svc_tasks SET kind = 'call' WHERE call_id IS NOT NULL")
    op.execute("UPDATE svc_tasks SET outcome = 'done' WHERE done_at IS NOT NULL")
    op.add_column("svc_tickets", sa.Column("wait_note", sa.Text(), nullable=True))
    op.execute("""
        CREATE OR REPLACE FUNCTION svc_tasks_keep() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF coalesce(current_setting('svc.allow_ticket_delete', true), '') = 'on' THEN
                RETURN CASE WHEN TG_LEVEL = 'ROW' THEN OLD ELSE NULL END;
            END IF;
            RAISE EXCEPTION 'svc_tasks: tasks are kept forever and are never deleted';
        END $$;
    """)
    op.execute("CREATE TRIGGER svc_tasks_no_delete BEFORE DELETE ON svc_tasks FOR EACH ROW EXECUTE FUNCTION svc_tasks_keep()")
    op.execute("CREATE TRIGGER svc_tasks_no_truncate BEFORE TRUNCATE ON svc_tasks FOR EACH STATEMENT EXECUTE FUNCTION svc_tasks_keep()")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS svc_tasks_no_truncate ON svc_tasks")
    op.execute("DROP TRIGGER IF EXISTS svc_tasks_no_delete ON svc_tasks")
    op.execute("DROP FUNCTION IF EXISTS svc_tasks_keep()")
    op.drop_column("svc_tickets", "wait_note")
    op.drop_index("ix_svc_tasks_open", table_name="svc_tasks")
    for c in ("updated_at", "done_by_id", "resolution", "outcome", "follow", "priority"):
        op.drop_column("svc_tasks", c)
    op.drop_index("ix_svc_tasks_company_id", table_name="svc_tasks")
    op.drop_column("svc_tasks", "company_id")
    op.drop_column("svc_tasks", "description")
    op.drop_index("ix_svc_tasks_source_key", table_name="svc_tasks")
    op.drop_column("svc_tasks", "source_key")
    op.drop_column("svc_tasks", "kind")
    op.alter_column("svc_tasks", "ticket_id", existing_type=sa.BigInteger(), nullable=False)
