"""«נהלי החברה» removed (owner 2026-10-22 — «נהלי עבודה» replaces it): the articles stay as ordinary KB articles; the column
knowledge_articles.is_procedure and the permission portfolio.procedures go.

Revision ID: n3p5r7t9v1x3
Revises: m2o4q6s8u0w2
Create Date: 2026-10-22
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "n3p5r7t9v1x3"
down_revision = "m2o4q6s8u0w2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("knowledge_articles", "is_procedure")
    conn = op.get_bind()
    for gid, perms in conn.execute(sa.text("SELECT id, permissions FROM user_groups")).fetchall():
        perms = dict(perms if isinstance(perms, dict) else json.loads(perms or "{}"))
        if perms.pop("portfolio.procedures", None) is not None:
            conn.execute(sa.text("UPDATE user_groups SET permissions = CAST(:p AS JSONB) WHERE id = :id"), {"p": json.dumps(perms), "id": gid})


def downgrade() -> None:
    op.add_column("knowledge_articles", sa.Column("is_procedure", sa.Boolean, nullable=False, server_default="false"))
