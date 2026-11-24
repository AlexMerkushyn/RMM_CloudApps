"""«קריאות שירות» (owner 2026-11-24): «החזרה ללקוח» from the lab goes to «יציאות לשטח» — the visit knows the lab job whose device
it takes back (svc_visits.lab_job_id); the technician closes the ticket when it is delivered.

Revision ID: k7n9p1r3t5v7
Revises: j6m8o0q2s4u6
Create Date: 2026-11-24
"""
import sqlalchemy as sa
from alembic import op

revision = "k7n9p1r3t5v7"
down_revision = "j6m8o0q2s4u6"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_visits", sa.Column("lab_job_id", sa.BigInteger(), sa.ForeignKey("svc_lab_jobs.id", ondelete="SET NULL"), nullable=True))


def downgrade():
    op.drop_column("svc_visits", "lab_job_id")
