"""«תיק לקוח» → «מחשבים» is read-only (owner 2026-10-18: groups are linked only on the module page «מחשבים»):
portfolio.screenconnect has the levels none / read — groups that had write get read.

Revision ID: f4h6j8l0n2p4
Revises: e3g5i7k9m1o3
Create Date: 2026-10-18
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "f4h6j8l0n2p4"
down_revision = "e3g5i7k9m1o3"
branch_labels = None
depends_on = None
KEY = "portfolio.screenconnect"


def upgrade() -> None:
    conn = op.get_bind()
    for gid, perms in conn.execute(sa.text("SELECT id, permissions FROM user_groups")).fetchall():
        perms = dict(perms or {})
        if perms.get(KEY) == "write":
            perms[KEY] = "read"
            conn.execute(sa.text("UPDATE user_groups SET permissions = CAST(:p AS JSONB) WHERE id = :id"), {"p": json.dumps(perms), "id": gid})


def downgrade() -> None:
    pass        # read stays read
