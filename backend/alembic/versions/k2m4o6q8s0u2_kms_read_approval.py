"""«מאגר מידע פנימי»: read & approve requests (2026-10-09) — the answer of each user (confirmed / question + comment),
reminders, a due date per article, and the permission kms.confirm_request (granted to groups that write the general zone,
which could request confirmations until now)

Revision ID: k2m4o6q8s0u2
Revises: j1l3n5p7r9t1
Create Date: 2026-10-09
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "k2m4o6q8s0u2"
down_revision = "j1l3n5p7r9t1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("kms_read_confirmations", sa.Column("status", sa.String(12), nullable=False, server_default="pending"))
    op.add_column("kms_read_confirmations", sa.Column("comment", sa.Text(), nullable=True))
    op.add_column("kms_read_confirmations", sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("kms_read_confirmations", sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE kms_read_confirmations SET status = 'confirmed', responded_at = confirmed_at WHERE confirmed_at IS NOT NULL")
    op.add_column("kms_articles", sa.Column("confirm_due_at", sa.Date(), nullable=True))
    conn = op.get_bind()
    for gid, perms in conn.execute(sa.text("SELECT id, permissions FROM user_groups")).fetchall():
        perms = dict(perms if isinstance(perms, dict) else json.loads(perms or "{}"))
        if perms.get("kms.general") == "write" and perms.get("kms.confirm_request", "none") == "none":
            perms["kms.confirm_request"] = "write"
            conn.execute(sa.text("UPDATE user_groups SET permissions = CAST(:p AS JSONB) WHERE id = :id"), {"p": json.dumps(perms), "id": gid})


def downgrade() -> None:
    op.drop_column("kms_articles", "confirm_due_at")
    for c in ("reminded_at", "responded_at", "comment", "status"):
        op.drop_column("kms_read_confirmations", c)
