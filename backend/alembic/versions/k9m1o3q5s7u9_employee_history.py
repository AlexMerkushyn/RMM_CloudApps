"""«עובדים» (owner 2026-10-20): the history of every employee, and an Excel row as a «הצעת קישור».

- employee_history: what changed in an employee, when, by whom and from where (the portal, Excel, Microsoft 365, AD,
  Priority, a merge, a sending to Priority…) — field by field (old → new); passwords are never written, only «נוצרה /
  נשלחה». Kept when the employee is hidden; removed with it only by «מחיקה לצמיתות».
- employee_link_suggestions.values: the values of an Excel row (kind «import») that looks like an existing employee — the
  comparison / merge reads them (the row is not a new employee until a person decides).

Revision ID: k9m1o3q5s7u9
Revises: j8l0n2p4r6t8
Create Date: 2026-10-20
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "k9m1o3q5s7u9"
down_revision = "j8l0n2p4r6t8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "employee_history",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("employee_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),      # manual | excel | m365 | ad | priority | merge | system
        sa.Column("actor", sa.String(255), nullable=True),
        sa.Column("action", sa.String(24), nullable=False),
        sa.Column("changes", JSONB, nullable=True),              # [{field, label, old, new}]
        sa.Column("note", sa.Text, nullable=True),
    )
    op.add_column("employee_link_suggestions", sa.Column("values", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("employee_link_suggestions", "values")
    op.drop_table("employee_history")
