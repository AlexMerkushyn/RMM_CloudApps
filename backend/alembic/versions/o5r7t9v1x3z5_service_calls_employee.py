"""«קריאות שירות»: svc_tickets.employee_id — the ticket's contact on «עובדים» (one match by phone / name inside the company)

Revision ID: o5r7t9v1x3z5
Revises: n4q6s8u0w2y4
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op

revision = "o5r7t9v1x3z5"
down_revision = "n4q6s8u0w2y4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("svc_tickets", sa.Column("employee_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_svc_tickets_employee", "svc_tickets", "employees", ["employee_id"], ["id"], ondelete="SET NULL")


def downgrade():
    op.drop_constraint("fk_svc_tickets_employee", "svc_tickets", type_="foreignkey")
    op.drop_column("svc_tickets", "employee_id")
