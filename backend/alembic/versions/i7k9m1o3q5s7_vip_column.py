"""«עובדים»: «קוד תפקיד» (Priority POSITIONCODE) is the VIP mark — in the table by default for every company
(owner 2026-10-18); a click on «עובדים» writes VIP / empty to Priority at once (routers/employee_site.py).

Revision ID: i7k9m1o3q5s7
Revises: h6j8l0n2p4r6
Create Date: 2026-10-18
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "i7k9m1o3q5s7"
down_revision = "h6j8l0n2p4r6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    for cid, s in conn.execute(sa.text("SELECT id, employee_settings FROM companies WHERE employee_settings IS NOT NULL")).fetchall():
        if not isinstance(s, dict) or not isinstance(s.get("fields"), list):
            continue
        changed = False
        for f in s["fields"]:
            if isinstance(f, dict) and f.get("priority") == "POSITIONCODE" and (not f.get("in_table") or not f.get("visible", True)):
                f["in_table"], f["visible"] = True, True
                changed = True
        if changed:
            conn.execute(sa.text("UPDATE companies SET employee_settings = CAST(:s AS JSONB) WHERE id = :id"), {"s": json.dumps(s), "id": cid})


def downgrade() -> None:
    pass
