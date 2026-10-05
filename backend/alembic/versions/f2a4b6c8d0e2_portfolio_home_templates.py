"""«דף הבית»: named templates (portfolio_home_templates), the widgets off by default, «רבע» width (docs/PORTFOLIO_HOME.md)

- the single system_settings.portfolio_home_template moves into the table as the default template
  (when it was never saved, the built-in one is seeded); the column is dropped;
- the tiles / Acronis / KB / hide-empty switches are turned off in every saved page and in the template (owner's choice
  2026-10-05: new default — only the notes board is on).

Revision ID: f2a4b6c8d0e2
Revises: e1f3a5b7c9d1
Create Date: 2026-10-05
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f2a4b6c8d0e2"
down_revision = "e1f3a5b7c9d1"
branch_labels = None
depends_on = None

OFF = {"stats": False, "acronis": False, "kb": False, "hide_empty": False}


def _f(label, type_="text"):
    return {"id": None, "label": label, "value": "", "type": type_}


# frozen copy of the built-in template at this revision (ids are filled below)
BUILTIN = {
    "version": 2, "about": "", "tags": [],
    "sections": [
        {"title": "מידע כללי", "kind": "fields", "width": "third", "fields": [_f("טלפון", "phone"), _f("כתובת"), _f("אימייל מרכזי", "email"), _f("אתר", "url"), _f("שעות פעילות")]},
        {"title": "רשת ואינטרנט", "kind": "fields", "width": "third", "fields": [_f("ספק אינטרנט"), _f("קו אינטרנט"), _f("כתובת IP חיצונית", "ip"), _f("חומת אש")]},
        {"title": "מיקום שירותים", "kind": "fields", "width": "third", "fields": [_f("דואר"), _f("שרתים"), _f("גיבוי"), _f("דומיין")]},
        {"title": "שירותים בשימוש", "kind": "fields", "width": "half", "fields": [_f(n, "yesno") for n in ("Acronis", "Threatlocker", "Eset", "DUO", "Antispam")]},
        {"title": "אנשי קשר", "kind": "contacts", "width": "half", "contacts": []},
    ],
    "widgets": {"stats": False, "acronis": False, "kb": False, "notes": True, "hide_empty": False},
}


def _ids(t):
    import uuid
    for s in t["sections"]:
        s["id"] = s.get("id") or uuid.uuid4().hex[:10]
        for f in s.get("fields", []):
            f["id"] = f.get("id") or uuid.uuid4().hex[:10]
    return t


def upgrade():
    op.create_table(
        "portfolio_home_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("data", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.String(255), nullable=True),
        sa.Column("updated_by", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    conn = op.get_bind()
    saved = conn.execute(sa.text("SELECT portfolio_home_template FROM system_settings WHERE portfolio_home_template IS NOT NULL ORDER BY id LIMIT 1")).scalar()
    data = saved if isinstance(saved, dict) and saved.get("sections") is not None else _ids(json.loads(json.dumps(BUILTIN)))
    data["widgets"] = {**(data.get("widgets") or {}), **OFF, "notes": (data.get("widgets") or {}).get("notes", True)}
    conn.execute(sa.text("INSERT INTO portfolio_home_templates (name, data, is_default, created_by) VALUES (:n, CAST(:d AS jsonb), true, 'migration')"),
                 {"n": "תבנית ברירת מחדל", "d": json.dumps(data, ensure_ascii=False)})
    op.drop_column("system_settings", "portfolio_home_template")
    conn.execute(sa.text("""UPDATE companies SET portfolio_data = jsonb_set(portfolio_data, '{widgets}',
                            COALESCE(portfolio_data->'widgets', '{}'::jsonb) || CAST(:off AS jsonb))
                            WHERE portfolio_data->>'version' = '2'"""), {"off": json.dumps(OFF)})


def downgrade():
    op.add_column("system_settings", sa.Column("portfolio_home_template", postgresql.JSONB(), nullable=True))
    conn = op.get_bind()
    conn.execute(sa.text("""UPDATE system_settings SET portfolio_home_template =
                            (SELECT data FROM portfolio_home_templates WHERE is_default ORDER BY id LIMIT 1)"""))
    op.drop_table("portfolio_home_templates")
