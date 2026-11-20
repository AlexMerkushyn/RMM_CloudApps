"""Remove the old «פתיחת קריאה» module (open_ticket) completely — owner 2026-11-20, docs/service_calls/CONCEPT.md §17 stage 0.1.

Drops `tickets` and `form_schemas`, the per-company rows of `smtp_configs` (recipients / a server of the company's own for
those forms' notifications — the system row, company_id NULL, stays: «עוזר קולי» reads its recipients), the permission keys
`tickets.submit` / `tickets.forms` from the groups and the `open_ticket` switch.

Nothing is lost silently: when any of those rows exist they are first written to
backend/data/archive/open_ticket-<UTC time>.json (0600; SMTP passwords are not copied). If that file cannot be written the
migration stops before anything is deleted.

Revision ID: h7j9l1n3p5r7
Revises: g6i8k0m2o4q6
Create Date: 2026-11-20
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "h7j9l1n3p5r7"
down_revision = "g6i8k0m2o4q6"
branch_labels = None
depends_on = None

KEYS = ("tickets.submit", "tickets.forms")
ARCHIVE_DIR = Path(__file__).resolve().parents[2] / "data" / "archive"


def _rows(conn, sql):
    return [dict(r._mapping) for r in conn.execute(sa.text(sql))]


def _archive(conn) -> None:
    insp = sa.inspect(conn)
    data = {}
    if insp.has_table("tickets"):
        data["tickets"] = _rows(conn, "SELECT id, company_id, ticket_type, form_data, status, created_at FROM tickets")
    if insp.has_table("form_schemas"):
        data["form_schemas"] = _rows(conn, "SELECT * FROM form_schemas")
    data["company_smtp"] = _rows(conn, "SELECT id, company_id, recipients, host, port, username, sender_email, sender_name "
                                       "FROM smtp_configs WHERE company_id IS NOT NULL")
    if not any(data.values()):
        return
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    path = ARCHIVE_DIR / f"open_ticket-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, default=str)
    print(f"open_ticket: archived {', '.join(f'{k}={len(v)}' for k, v in data.items())} to {path}")


def upgrade():
    conn = op.get_bind()
    _archive(conn)
    op.execute("DELETE FROM smtp_configs WHERE company_id IS NOT NULL")
    op.execute("DROP TABLE IF EXISTS tickets")
    op.execute("DROP TABLE IF EXISTS form_schemas")
    for gid, perms in conn.execute(sa.text("SELECT id, permissions FROM user_groups")).fetchall():
        perms = dict(perms if isinstance(perms, dict) else json.loads(perms or "{}"))
        if any(k in perms for k in KEYS):
            for k in KEYS:
                perms.pop(k, None)
            conn.execute(sa.text("UPDATE user_groups SET permissions = CAST(:p AS JSONB) WHERE id = :id"), {"p": json.dumps(perms), "id": gid})
    op.execute("UPDATE system_settings SET module_settings = module_settings - 'open_ticket' WHERE module_settings ? 'open_ticket'")


def downgrade():
    # The structure only; the data is in the archive file (if there was any).
    op.create_table(
        "form_schemas",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id"), nullable=True),
        sa.Column("schema_type", sa.String(), nullable=False),
        sa.Column("json_schema", postgresql.JSONB(), nullable=False),
        sa.Column("ui_schema", postgresql.JSONB(), nullable=False),
        sa.Column("excel_export_config", postgresql.JSONB(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("company_id", "schema_type", "version", name="uq_company_schema_version"),
    )
    op.create_table(
        "tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("ticket_type", sa.String(), nullable=False),
        sa.Column("form_data", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
