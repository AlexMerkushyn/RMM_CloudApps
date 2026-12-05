"""«נהלי עבודה»: adding and deleting a procedure get their own permissions (owner 2026-12-04) —
portfolio.work_procedures_add and portfolio.work_procedures_delete (none / write). Until now both were part of
portfolio.work_procedures:write, so every group that has that level gets both — nothing is taken away on deploy.
Data only (user_groups.permissions); prints how many groups were given them.

Revision ID: b3d5f7h9j1l4
Revises: a2c4e6g8i0k3
Create Date: 2026-12-04
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "b3d5f7h9j1l4"
down_revision = "a2c4e6g8i0k3"
branch_labels = None
depends_on = None

NEW_KEYS = ("portfolio.work_procedures_add", "portfolio.work_procedures_delete")


def _groups(conn):
    for gid, perms in conn.execute(sa.text("SELECT id, permissions FROM user_groups")).fetchall():
        yield gid, dict(perms if isinstance(perms, dict) else json.loads(perms or "{}"))


def _save(conn, gid, perms) -> None:
    conn.execute(sa.text("UPDATE user_groups SET permissions = CAST(:p AS JSONB) WHERE id = :id"), {"p": json.dumps(perms), "id": gid})


def upgrade() -> None:
    conn = op.get_bind()
    given = 0
    for gid, perms in _groups(conn):
        if perms.get("portfolio.work_procedures") != "write":
            continue
        changed = False
        for key in NEW_KEYS:
            if perms.get(key, "none") == "none":
                perms[key] = "write"
                changed = True
        if changed:
            _save(conn, gid, perms)
            given += 1
    print(f"work procedures add / delete: given to {given} group(s) with portfolio.work_procedures:write")


def downgrade() -> None:
    conn = op.get_bind()
    for gid, perms in _groups(conn):
        if any(k in perms for k in NEW_KEYS):
            for key in NEW_KEYS:
                perms.pop(key, None)
            _save(conn, gid, perms)
