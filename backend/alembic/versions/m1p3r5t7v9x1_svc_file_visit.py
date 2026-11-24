"""«קריאות שירות» (owner 2026-11-24): the signed delivery note («תעודת משלוח חתומה») of a visit — the technician of the visit uploads
it; a file of kind «delivery» belongs to the visit (svc_files.visit_id) and to its ticket.

Revision ID: m1p3r5t7v9x1
Revises: k7n9p1r3t5v7
Create Date: 2026-11-24
"""
import sqlalchemy as sa
from alembic import op

revision = "m1p3r5t7v9x1"
down_revision = "k7n9p1r3t5v7"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_files", sa.Column("visit_id", sa.BigInteger(), sa.ForeignKey("svc_visits.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_svc_files_visit_id", "svc_files", ["visit_id"])


def downgrade():
    op.drop_index("ix_svc_files_visit_id", table_name="svc_files")
    op.drop_column("svc_files", "visit_id")
