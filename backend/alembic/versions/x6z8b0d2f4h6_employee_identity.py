"""One person = one employee row (2026-10-13): employees.m365_id / ad_guid (both systems' ids, filled from external_id),
m365_users.on_prem_guid (the AD objectGUID of a user synced from AD — the exact link between the two).

Revision ID: x6z8b0d2f4h6
Revises: w5y7a9c1e3g5
Create Date: 2026-10-13
"""
import sqlalchemy as sa
from alembic import op

revision = "x6z8b0d2f4h6"
down_revision = "w5y7a9c1e3g5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("m365_id", sa.String(64)))
    op.add_column("employees", sa.Column("ad_guid", sa.String(64)))
    op.create_index("ix_employees_m365_id", "employees", ["m365_id"])
    op.create_index("ix_employees_ad_guid", "employees", ["ad_guid"])
    op.execute("UPDATE employees SET m365_id = external_id WHERE source = 'm365' AND external_id IS NOT NULL")
    op.execute("UPDATE employees SET ad_guid = lower(external_id) WHERE source = 'ad' AND external_id IS NOT NULL")
    op.add_column("m365_users", sa.Column("on_prem_guid", sa.String(64)))
    op.create_index("ix_m365_users_on_prem_guid", "m365_users", ["on_prem_guid"])


def downgrade() -> None:
    op.drop_index("ix_m365_users_on_prem_guid", "m365_users")
    op.drop_column("m365_users", "on_prem_guid")
    op.drop_index("ix_employees_ad_guid", "employees")
    op.drop_index("ix_employees_m365_id", "employees")
    op.drop_column("employees", "ad_guid")
    op.drop_column("employees", "m365_id")
