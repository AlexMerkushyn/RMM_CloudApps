"""system.priority — the shared Priority connection has its own page (2026-10-09): groups that could edit it before
(mail2priority.settings, where it lived) or that run the sync with it (priority_sync.settings) keep that level

Revision ID: g8i0k2m4o6q8
Revises: f7h9j1l3n5p7
Create Date: 2026-10-09
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "g8i0k2m4o6q8"
down_revision = "f7h9j1l3n5p7"
branch_labels = None
depends_on = None

RANK = {"none": 0, "read": 1, "write": 2}
SOURCES = ("mail2priority.settings", "priority_sync.settings")


def upgrade():
    conn = op.get_bind()
    for gid, perms in conn.execute(sa.text("SELECT id, permissions FROM user_groups")).fetchall():
        perms = dict(perms if isinstance(perms, dict) else json.loads(perms or "{}"))
        level = max((perms.get(k, "none") for k in SOURCES), key=lambda v: RANK.get(v, 0))
        if RANK.get(level, 0) > RANK.get(perms.get("system.priority", "none"), 0):
            perms["system.priority"] = level
            conn.execute(sa.text("UPDATE user_groups SET permissions = CAST(:p AS JSONB) WHERE id = :id"), {"p": json.dumps(perms), "id": gid})


def downgrade():
    conn = op.get_bind()
    for gid, perms in conn.execute(sa.text("SELECT id, permissions FROM user_groups")).fetchall():
        perms = dict(perms if isinstance(perms, dict) else json.loads(perms or "{}"))
        if "system.priority" in perms:
            perms.pop("system.priority")
            conn.execute(sa.text("UPDATE user_groups SET permissions = CAST(:p AS JSONB) WHERE id = :id"), {"p": json.dumps(perms), "id": gid})
