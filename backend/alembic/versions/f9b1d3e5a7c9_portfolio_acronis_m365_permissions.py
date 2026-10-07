"""«תיק לקוח» permissions for the Acronis and Microsoft 365 tabs (portfolio.acronis, portfolio.m365): groups that saw
the tabs keep them — acronis.view → portfolio.acronis (write with acronis.settings:write), m365.view → portfolio.m365
(write with m365.settings:write)

Revision ID: f9b1d3e5a7c9
Revises: e8a0c2d4f6b8
Create Date: 2026-10-07
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "f9b1d3e5a7c9"
down_revision = "e8a0c2d4f6b8"
branch_labels = None
depends_on = None

PAIRS = (("portfolio.acronis", "acronis.view", "acronis.settings"), ("portfolio.m365", "m365.view", "m365.settings"))


def upgrade():
    conn = op.get_bind()
    for gid, perms in conn.execute(sa.text("SELECT id, permissions FROM user_groups")).fetchall():
        perms = dict(perms if isinstance(perms, dict) else json.loads(perms or "{}"))
        changed = False
        for new, view, settings in PAIRS:
            if perms.get(new, "none") == "none" and perms.get(view) in ("read", "write"):
                perms[new] = "write" if perms.get(settings) == "write" else "read"
                changed = True
        if changed:
            conn.execute(sa.text("UPDATE user_groups SET permissions = CAST(:p AS JSONB) WHERE id = :id"), {"p": json.dumps(perms), "id": gid})


def downgrade():
    conn = op.get_bind()
    for gid, perms in conn.execute(sa.text("SELECT id, permissions FROM user_groups")).fetchall():
        perms = dict(perms if isinstance(perms, dict) else json.loads(perms or "{}"))
        if any(k in perms for k, _, _ in PAIRS):
            for k, _, _ in PAIRS:
                perms.pop(k, None)
            conn.execute(sa.text("UPDATE user_groups SET permissions = CAST(:p AS JSONB) WHERE id = :id"), {"p": json.dumps(perms), "id": gid})
