"""Microsoft 365 of the customers (docs/m365/README.md): m365_* tables, employees ↔ M365 / Priority link columns,
the «מספר לקוח ב-Priority» field (type priority) in «מידע כללי» of the «דף הבית» templates and pages

Revision ID: a3c5e7f9b1d3
Revises: f2a4b6c8d0e2
Create Date: 2026-10-05
"""
import json
import re
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a3c5e7f9b1d3"
down_revision = "f2a4b6c8d0e2"
branch_labels = None
depends_on = None

JSONB = postgresql.JSONB
UUIDT = postgresql.UUID(as_uuid=True)
TZ = sa.DateTime(timezone=True)
PRIORITY_LABEL = "מספר לקוח ב-Priority"
ALIASES = {"מספר לקוח", "קוד לקוח", "מס לקוח", "מס' לקוח", "custname", "קוד priority", "מספר לקוח בפריוריטי", "מספר לקוח priority",
           "מספר לקוח ב-priority", "מספר לקוח בפריורטי"}


def _n(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def _with_priority_field(data):
    """The page / template with a priority field in «מידע כללי» (first fields section for a template). None = unchanged."""
    if not isinstance(data, dict) or data.get("version") != 2:
        return None
    sections = [s for s in data.get("sections") or [] if isinstance(s, dict) and s.get("kind", "fields") == "fields"]
    if any(f.get("type") == "priority" for s in sections for f in s.get("fields") or []):
        return None
    for s in sections:                       # an existing «מספר לקוח» field becomes the priority field
        for f in s.get("fields") or []:
            if _n(f.get("label")) in ALIASES:
                f["type"] = "priority"
                return data
    target = next((s for s in sections if _n(s.get("title")) == "מידע כללי"), None)
    if target is None:
        return None
    target.setdefault("fields", []).insert(0, {"id": uuid.uuid4().hex[:10], "label": PRIORITY_LABEL, "value": "", "type": "priority"})
    return data


def upgrade():
    op.create_table(
        "m365_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("client_id", sa.String(64)), sa.Column("client_secret_enc", sa.LargeBinary()),
        sa.Column("secret_expires", TZ), sa.Column("home_tenant_id", sa.String(64)),
        sa.Column("options", JSONB, nullable=False, server_default="{}"),
        sa.Column("updated_at", TZ, server_default=sa.func.now()), sa.Column("updated_by", sa.String(255)),
    )
    op.create_table(
        "m365_tenants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", UUIDT, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("tenant_id", sa.String(64), nullable=False, index=True),
        sa.Column("mode", sa.String(10), nullable=False, server_default="multi"),
        sa.Column("own_client_id", sa.String(64)), sa.Column("own_secret_enc", sa.LargeBinary()),
        sa.Column("display_name", sa.String(255)), sa.Column("default_domain", sa.String(255)),
        sa.Column("domains", JSONB, nullable=False, server_default="[]"),
        sa.Column("granted_roles", JSONB, nullable=False, server_default="[]"),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("last_error", sa.Text()),
        sa.Column("auto_sync", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("options", JSONB, nullable=False, server_default="{}"),
        sa.Column("summary", JSONB, nullable=False, server_default="{}"),
        sa.Column("security", JSONB, nullable=False, server_default="{}"),
        sa.Column("capabilities", JSONB, nullable=False, server_default="{}"),
        sa.Column("connected_at", TZ, server_default=sa.func.now()), sa.Column("connected_by", sa.String(255)),
        sa.Column("last_sync_at", TZ), sa.Column("last_sync_status", sa.String(20)),
    )
    op.create_table(
        "m365_users",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_ref", sa.Integer(), sa.ForeignKey("m365_tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("object_id", sa.String(64), nullable=False),
        sa.Column("upn", sa.String(255), index=True), sa.Column("mail", sa.String(255)),
        sa.Column("display_name", sa.String(255)), sa.Column("given_name", sa.String(120)), sa.Column("surname", sa.String(120)),
        sa.Column("job_title", sa.String(255)), sa.Column("department", sa.String(255)), sa.Column("office", sa.String(255)),
        sa.Column("company_name", sa.String(255)), sa.Column("employee_no", sa.String(64)),
        sa.Column("mobile_phone", sa.String(64)), sa.Column("business_phones", JSONB, nullable=False, server_default="[]"),
        sa.Column("fax", sa.String(64)), sa.Column("city", sa.String(120)), sa.Column("country", sa.String(120)),
        sa.Column("street", sa.String(255)), sa.Column("usage_location", sa.String(8)), sa.Column("language", sa.String(16)),
        sa.Column("manager", sa.String(255)), sa.Column("enabled", sa.Boolean()), sa.Column("user_type", sa.String(20)),
        sa.Column("kind", sa.String(20)), sa.Column("created", TZ), sa.Column("password_changed", TZ), sa.Column("on_prem_sync", sa.Boolean()),
        sa.Column("licenses", JSONB, nullable=False, server_default="[]"),
        sa.Column("mfa", JSONB, nullable=False, server_default="{}"),
        sa.Column("admin_roles", JSONB, nullable=False, server_default="[]"),
        sa.Column("last_sign_in", TZ),
        sa.Column("last_activity", JSONB, nullable=False, server_default="{}"),
        sa.Column("mailbox", JSONB, nullable=False, server_default="{}"),
        sa.Column("onedrive", JSONB, nullable=False, server_default="{}"),
        sa.Column("deleted_at", TZ), sa.Column("first_seen", TZ, server_default=sa.func.now()),
        sa.Column("updated_at", TZ, server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_ref", "object_id", name="uq_m365_user"),
    )
    op.create_table(
        "m365_skus",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_ref", sa.Integer(), sa.ForeignKey("m365_tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("sku_id", sa.String(64), nullable=False), sa.Column("part_number", sa.String(120)), sa.Column("name", sa.String(255)),
        sa.Column("free", sa.Boolean(), nullable=False, server_default="false"), sa.Column("status", sa.String(20)),
        *[sa.Column(c, sa.Integer(), nullable=False, server_default="0") for c in ("enabled_units", "warning_units", "suspended_units", "consumed_units")],
        sa.Column("applies_to", sa.String(20)), sa.Column("next_date", TZ),
        sa.UniqueConstraint("tenant_ref", "sku_id", name="uq_m365_sku"),
    )
    op.create_table(
        "m365_subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_ref", sa.Integer(), sa.ForeignKey("m365_tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("sub_id", sa.String(64), nullable=False), sa.Column("sku_id", sa.String(64)), sa.Column("part_number", sa.String(120)),
        sa.Column("name", sa.String(255)), sa.Column("status", sa.String(20)),
        sa.Column("total", sa.Integer(), nullable=False, server_default="0"), sa.Column("trial", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created", TZ), sa.Column("next_date", TZ),
        sa.UniqueConstraint("tenant_ref", "sub_id", name="uq_m365_subscription"),
    )
    op.create_table(
        "m365_sync_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_ref", sa.Integer(), sa.ForeignKey("m365_tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("trigger", sa.String(20)), sa.Column("started_at", TZ, server_default=sa.func.now()), sa.Column("finished_at", TZ),
        sa.Column("status", sa.String(20), nullable=False, server_default="running"),
        sa.Column("counts", JSONB, nullable=False, server_default="{}"), sa.Column("notes", JSONB, nullable=False, server_default="[]"),
        sa.Column("error", sa.Text()),
    )
    op.create_table(
        "m365_requests",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.String(64), index=True), sa.Column("method", sa.String(8), nullable=False),
        sa.Column("path", sa.String(1000), nullable=False), sa.Column("status", sa.Integer()), sa.Column("duration_ms", sa.Integer()),
        sa.Column("error", sa.Text()), sa.Column("created_at", TZ, server_default=sa.func.now(), nullable=False, index=True),
    )
    op.create_table(
        "m365_consent_states",
        sa.Column("state", sa.String(64), primary_key=True), sa.Column("company_id", UUIDT, nullable=False),
        sa.Column("user_id", UUIDT, nullable=False), sa.Column("created_at", TZ, server_default=sa.func.now()),
    )
    op.create_table(
        "m365_push_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", UUIDT, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("custname", sa.String(32)), sa.Column("trigger", sa.String(20), nullable=False), sa.Column("user_name", sa.String(255)),
        sa.Column("started_at", TZ, server_default=sa.func.now()),
        sa.Column("counts", JSONB, nullable=False, server_default="{}"), sa.Column("rows", JSONB, nullable=False, server_default="[]"),
    )
    op.add_column("employees", sa.Column("source", sa.String(16)))
    op.add_column("employees", sa.Column("external_id", sa.String(64)))
    op.create_index("ix_employees_external_id", "employees", ["external_id"])
    op.add_column("employees", sa.Column("synced_at", TZ))
    op.add_column("employees", sa.Column("priority_key", JSONB))
    op.add_column("employees", sa.Column("priority_fields", JSONB))
    op.add_column("employees", sa.Column("priority_synced_at", TZ))

    conn = op.get_bind()
    for table in ("portfolio_home_templates", "companies"):
        col = "data" if table == "portfolio_home_templates" else "portfolio_data"
        for rid, data in conn.execute(sa.text(f"SELECT id, {col} FROM {table}")).all():
            new = _with_priority_field(data)
            if new is not None:
                conn.execute(sa.text(f"UPDATE {table} SET {col} = CAST(:d AS jsonb) WHERE id = :id"),
                             {"d": json.dumps(new, ensure_ascii=False), "id": rid})


def downgrade():
    for c in ("priority_synced_at", "priority_fields", "priority_key", "synced_at"):
        op.drop_column("employees", c)
    op.drop_index("ix_employees_external_id", "employees")
    op.drop_column("employees", "external_id")
    op.drop_column("employees", "source")
    for t in ("m365_push_runs", "m365_consent_states", "m365_requests", "m365_sync_runs", "m365_subscriptions", "m365_skus",
              "m365_users", "m365_tenants", "m365_settings"):
        op.drop_table(t)
