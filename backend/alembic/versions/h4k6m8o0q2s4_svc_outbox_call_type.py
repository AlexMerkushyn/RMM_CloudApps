"""«קריאות שירות»: a write to Priority expects the call type («סוג קריאה»), not the status (owner 2026-11-23)

Revision ID: h4k6m8o0q2s4
Revises: g3j5l7n9p1r3
Create Date: 2026-11-23
"""
import sqlalchemy as sa
from alembic import op

revision = "h4k6m8o0q2s4"
down_revision = "g3j5l7n9p1r3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_outbox", sa.Column("expect_call_type", sa.String(length=32), nullable=True))


def downgrade():
    op.drop_column("svc_outbox", "expect_call_type")
