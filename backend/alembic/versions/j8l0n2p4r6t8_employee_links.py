"""«עובדים» (owner 2026-10-19): matches between sources are only suggestions; deleted people are hidden, not removed.

- employees.hidden_at / hidden_by / hidden_reason: «הוסתר» — kept with its ids so no sync brings the person back; shown in
  the «מוסתרים» section of «עובדים» (restore there).
- employees.decisions: {field key: {source: value}} — a value a person turned down (in a merge); that source does not
  bring the same value again.
- employee_link_suggestions: «הצעת קישור» — two employees (a new M365 / AD row ↔ an existing one) or an employee ↔ a
  Priority contact that look like the same person (e-mail → phone → name); a person merges them or says «not the same».
- priority_sync_companies.contacts / contacts_at: our copy of the company's Priority contacts (without the site password)
  from the last read — the approval tabs and the suggestions read it instead of Priority (the API is paid per call).

Revision ID: j8l0n2p4r6t8
Revises: i7k9m1o3q5s7
Create Date: 2026-10-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "j8l0n2p4r6t8"
down_revision = "i7k9m1o3q5s7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("hidden_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("employees", sa.Column("hidden_by", sa.String(255), nullable=True))
    op.add_column("employees", sa.Column("hidden_reason", sa.String(40), nullable=True))
    op.add_column("employees", sa.Column("decisions", JSONB, nullable=True))
    op.create_index("ix_employees_hidden_at", "employees", ["hidden_at"])
    op.create_table(
        "employee_link_suggestions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("kind", sa.String(16), nullable=False),                 # employee | contact
        sa.Column("employee_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("other_id", UUID(as_uuid=True), nullable=True, index=True),
        sa.Column("contact", JSONB, nullable=True),
        sa.Column("matched_by", sa.String(16), nullable=False),           # email | phone | name
        sa.Column("status", sa.String(16), nullable=False, server_default="open", index=True),   # open | merged | rejected
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", sa.String(255), nullable=True),
    )
    op.add_column("priority_sync_companies", sa.Column("contacts", JSONB, nullable=True))
    op.add_column("priority_sync_companies", sa.Column("contacts_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("priority_sync_companies", "contacts_at")
    op.drop_column("priority_sync_companies", "contacts")
    op.drop_table("employee_link_suggestions")
    op.drop_index("ix_employees_hidden_at", "employees")
    for c in ("decisions", "hidden_reason", "hidden_by", "hidden_at"):
        op.drop_column("employees", c)
