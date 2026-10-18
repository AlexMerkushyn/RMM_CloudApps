"""«עובדים»: the customer-site columns get the owner's names and are in the table by default (owner 2026-10-18):
EPIL_SITESERVMAIN «איש קשר ראשי לשירות» → «משתמש ראשי באתר הלקוחות», EPIL_SITESERV «איש קשר לאתר שירות» → «גישה לאתר
הלקוחות». Only fields still carrying the old default name are renamed (a name a person chose stays); keys never change.
The sync settings' own labels are renamed the same way.

Revision ID: h6j8l0n2p4r6
Revises: g5i7k9m1o3q5
Create Date: 2026-10-18
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "h6j8l0n2p4r6"
down_revision = "g5i7k9m1o3q5"
branch_labels = None
depends_on = None
NAMES = {"EPIL_SITESERVMAIN": ("איש קשר ראשי לשירות", "משתמש ראשי באתר הלקוחות"),
         "EPIL_SITESERV": ("איש קשר לאתר שירות", "גישה לאתר הלקוחות")}


def upgrade() -> None:
    conn = op.get_bind()
    for cid, s in conn.execute(sa.text("SELECT id, employee_settings FROM companies WHERE employee_settings IS NOT NULL")).fetchall():
        if not isinstance(s, dict) or not isinstance(s.get("fields"), list):
            continue
        changed = False
        for f in s["fields"]:
            if isinstance(f, dict) and f.get("priority") in NAMES:
                old, new = NAMES[f["priority"]]
                if f.get("label") in (old, f"{old} (Priority)"):
                    f["label"] = new
                    changed = True
                if not f.get("in_table") or not f.get("visible", True):
                    f["in_table"], f["visible"] = True, True
                    changed = True
        if changed:
            conn.execute(sa.text("UPDATE companies SET employee_settings = CAST(:s AS JSONB) WHERE id = :id"), {"s": json.dumps(s), "id": cid})
    for rid, o in conn.execute(sa.text("SELECT id, options FROM priority_sync_settings")).fetchall():
        o = dict(o or {})
        fields = o.get("fields") if isinstance(o.get("fields"), dict) else None
        if not fields:
            continue
        changed = False
        for col, (old, new) in NAMES.items():
            if isinstance(fields.get(col), dict) and fields[col].get("label") == old:
                fields[col]["label"] = new
                changed = True
        if changed:
            conn.execute(sa.text("UPDATE priority_sync_settings SET options = CAST(:o AS JSONB) WHERE id = :id"), {"o": json.dumps(o), "id": rid})


def downgrade() -> None:
    pass
