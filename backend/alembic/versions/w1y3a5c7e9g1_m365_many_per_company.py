"""several Microsoft 365 accounts (tenants) per company: company_id is no longer unique, the portal's own account name

Revision ID: w1y3a5c7e9g1
Revises: v1x3z5b7d9f1
"""
import sqlalchemy as sa
from alembic import op

revision = "w1y3a5c7e9g1"
down_revision = "v1x3z5b7d9f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("m365_tenants_company_id_key", "m365_tenants", type_="unique")
    op.create_index("ix_m365_tenants_company_id", "m365_tenants", ["company_id"])
    op.create_unique_constraint("uq_m365_company_tenant", "m365_tenants", ["company_id", "tenant_id"])
    op.add_column("m365_tenants", sa.Column("label", sa.String(120), nullable=True))


def downgrade() -> None:
    op.drop_column("m365_tenants", "label")
    op.drop_constraint("uq_m365_company_tenant", "m365_tenants", type_="unique")
    op.drop_index("ix_m365_tenants_company_id", table_name="m365_tenants")
    op.create_unique_constraint("m365_tenants_company_id_key", "m365_tenants", ["company_id"])      # fails when a company has several
