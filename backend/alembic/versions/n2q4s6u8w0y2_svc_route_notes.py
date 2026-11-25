"""«קריאות שירות» (owner 2026-11-25): «הערות» of a visit / a quote / a lab job — typed when the ticket moves to «יציאות לשטח» /
«הצעת מחיר» / «מעבדה», or any time after (also after the technician is chosen).

Revision ID: n2q4s6u8w0y2
Revises: m1p3r5t7v9x1
Create Date: 2026-11-25
"""
import sqlalchemy as sa
from alembic import op

revision = "n2q4s6u8w0y2"
down_revision = "m1p3r5t7v9x1"
branch_labels = None
depends_on = None

TABLES = ("svc_visits", "svc_quotes", "svc_lab_jobs")


def upgrade():
    for t in TABLES:
        op.add_column(t, sa.Column("notes", sa.Text(), nullable=True))


def downgrade():
    for t in TABLES:
        op.drop_column(t, "notes")
