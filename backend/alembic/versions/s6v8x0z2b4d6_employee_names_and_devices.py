"""«שם מלא» = «שם פרטי» + «שם משפחה» in every company; employees ↔ ScreenConnect computers; ScreenConnect ↔ Acronis (owner 2026-11-26)

- employee_devices: an employee ↔ a ScreenConnect computer (session). A computer may be shared by several employees, an employee
  may have several computers. Only the portal's own link — nothing is written to ScreenConnect.
- device_pairs: a ScreenConnect computer ↔ the Acronis machine of the same computer (one to one).
- Every company's employee settings get the two name fields (services/employee_fields.NAME_PARTS) and the name of every employee
  who is not a Priority contact and has both parts is rebuilt as «first last» (a history row says so). A Priority contact keeps
  Priority's NAME (the sync owns it).

Revision ID: s6v8x0z2b4d6
Revises: r5u7w9y1a3c5
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s6v8x0z2b4d6"
down_revision = "r5u7w9y1a3c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "employee_devices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("sc_session_id", sa.String(36), nullable=False, index=True),
        sa.Column("linked_by", sa.String(255), nullable=True),
        sa.Column("linked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("employee_id", "sc_session_id", name="uq_employee_device"),
    )
    op.create_table(
        "device_pairs",
        sa.Column("sc_session_id", sa.String(36), primary_key=True),
        sa.Column("acr_resource_id", sa.String(64), nullable=False, unique=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("linked_by", sa.String(255), nullable=True),
        sa.Column("linked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    from app.services import employee_fields as ef
    conn = op.get_bind()
    for cid, raw in conn.execute(sa.text("SELECT id, employee_settings FROM companies")).fetchall():
        settings = ef.normalize_settings(raw)
        conn.execute(sa.text("UPDATE companies SET employee_settings = CAST(:s AS jsonb) WHERE id = :id"),
                     {"s": json.dumps(settings, ensure_ascii=False), "id": cid})
        rows = conn.execute(sa.text("SELECT id, full_name, extra_data, priority_key FROM employees WHERE company_id = :c"), {"c": cid}).fetchall()
        for eid, full_name, extra, pkey in rows:
            if (pkey or {}).get("NAME"):
                continue
            name = ef.display_name(settings, dict(extra or {}))
            if not name or name == (full_name or "").strip():
                continue
            conn.execute(sa.text("UPDATE employees SET full_name = :n WHERE id = :id"), {"n": name, "id": eid})
            conn.execute(sa.text("INSERT INTO employee_history (company_id, employee_id, source, actor, action, changes, note) "
                                 "VALUES (:c, :e, 'manual', 'מערכת', 'update', CAST(:ch AS jsonb), :note)"),
                         {"c": cid, "e": eid, "ch": json.dumps([{"field": "full_name", "label": "שם מלא", "old": full_name or "", "new": name}],
                                                               ensure_ascii=False),
                          "note": "«שם מלא» נבנה מ«שם פרטי» + «שם משפחה» (כלל חדש, 26.11.2026)"})


def downgrade() -> None:
    op.drop_table("device_pairs")
    op.drop_table("employee_devices")
