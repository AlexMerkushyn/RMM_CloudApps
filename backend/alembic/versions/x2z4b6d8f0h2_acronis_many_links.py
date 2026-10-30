"""several Acronis customers (accounts) per portal company: the primary key of acr_company_links is (company, customer);
an Acronis customer stays linked to one company only (unique tenant_uuid)

Revision ID: x2z4b6d8f0h2
Revises: w1y3a5c7e9g1
"""
import sqlalchemy as sa
from alembic import op

revision = "x2z4b6d8f0h2"
down_revision = "w1y3a5c7e9g1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # before 2026-10-21 one customer could be linked to two companies; now it is one company only — the NEWEST link of such a
    # customer stays (a later choice of a person), the older ones are dropped (only portal links; nothing changes in Acronis)
    dropped = op.get_bind().execute(sa.text(
        "DELETE FROM acr_company_links l USING acr_company_links n WHERE l.tenant_uuid = n.tenant_uuid AND l.company_id <> n.company_id "
        "AND (l.linked_at < n.linked_at OR (l.linked_at = n.linked_at AND l.company_id < n.company_id)) RETURNING l.tenant_uuid, l.company_id")).fetchall()
    for tenant, company in dropped:
        print(f"acr_company_links: older link of customer {tenant} to company {company} dropped (the customer is linked to one company only)")
    op.drop_constraint("acr_company_links_pkey", "acr_company_links", type_="primary")
    op.create_primary_key("acr_company_links_pkey", "acr_company_links", ["company_id", "tenant_uuid"])
    op.create_unique_constraint("uq_acr_link_customer", "acr_company_links", ["tenant_uuid"])


def downgrade() -> None:
    op.drop_constraint("uq_acr_link_customer", "acr_company_links", type_="unique")
    op.drop_constraint("acr_company_links_pkey", "acr_company_links", type_="primary")
    op.create_primary_key("acr_company_links_pkey", "acr_company_links", ["company_id"])        # fails when a company has several
