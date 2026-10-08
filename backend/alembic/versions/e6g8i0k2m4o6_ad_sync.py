"""Local Active Directory push of the companies: ad_sync_sources, ad_users

Revision ID: e6g8i0k2m4o6
Revises: d5f7h9j1l3n5
Create Date: 2026-10-08
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "e6g8i0k2m4o6"
down_revision = "d5f7h9j1l3n5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ad_sync_sources",
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("token_hash", sa.String(64), unique=True, index=True), sa.Column("token_hint", sa.String(16)),
        sa.Column("token_created_at", sa.DateTime(timezone=True)), sa.Column("token_created_by", sa.String(255)),
        sa.Column("pinned_domain", sa.String(255)), sa.Column("options", JSONB(), nullable=False, server_default="{}"),
        sa.Column("last_push_at", sa.DateTime(timezone=True)), sa.Column("last_ip", sa.String(64)), sa.Column("last_host", sa.String(255)),
        sa.Column("last_domain", sa.String(255)), sa.Column("script_version", sa.String(20)), sa.Column("last_counts", JSONB()),
        sa.Column("last_error", sa.Text()), sa.Column("last_error_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "ad_users",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("object_guid", sa.String(40), nullable=False),
        *[sa.Column(n, sa.String(255)) for n in ("sam", "upn", "display_name", "given_name", "surname", "mail")],
        sa.Column("mobile", sa.String(80)), sa.Column("phone", sa.String(80)),
        *[sa.Column(n, sa.String(255)) for n in ("title", "department", "company_name", "office", "city")],
        sa.Column("employee_id", sa.String(80)), sa.Column("manager", sa.String(255)), sa.Column("dn", sa.Text()),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("when_changed", sa.DateTime(timezone=True)), sa.Column("last_logon", sa.DateTime(timezone=True)),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False), sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("company_id", "object_guid", name="uq_ad_user"),
    )


def downgrade():
    op.drop_table("ad_users")
    op.drop_table("ad_sync_sources")
