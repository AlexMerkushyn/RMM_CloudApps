"""SSL management of the portal's own site

Revision ID: b8e0a2c4d6f8
Revises: a7d9f1b3c5e7
Create Date: 2026-09-28
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "b8e0a2c4d6f8"
down_revision = "a7d9f1b3c5e7"
branch_labels = None
depends_on = None


def upgrade():
    UUID = postgresql.UUID(as_uuid=True)
    op.create_table(
        "tls_certificates",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="valid"),
        sa.Column("domains", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("issuer", sa.String(255)),
        sa.Column("subject", sa.String(255)),
        sa.Column("not_before", sa.DateTime()),
        sa.Column("not_after", sa.DateTime()),
        sa.Column("serial", sa.String(100)),
        sa.Column("fingerprint", sa.String(100)),
        sa.Column("key_type", sa.String(30)),
        sa.Column("acme_email", sa.String(255)),
        sa.Column("acme_challenge", sa.String(20)),
        sa.Column("acme_integration_id", UUID),
        sa.Column("acme_staging", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("auto_renew", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_renew_at", sa.DateTime()),
        sa.Column("last_error", sa.Text()),
        sa.Column("last_log", sa.Text()),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_table(
        "tls_events",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("certificate_id", UUID, sa.ForeignKey("tls_certificates.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("message", sa.Text()),
        sa.Column("user_name", sa.String(100)),
    )
    op.create_index("ix_tls_events_certificate_id", "tls_events", ["certificate_id"])
    op.create_index("ix_tls_events_created_at", "tls_events", ["created_at"])
    for name, type_, default in (("tls_https", sa.Boolean(), sa.false()), ("tls_redirect", sa.Boolean(), sa.true()),
                                 ("tls_hsts", sa.Boolean(), sa.false())):
        op.add_column("system_settings", sa.Column(name, type_, nullable=True, server_default=default))
    op.add_column("system_settings", sa.Column("tls_server_names", sa.Text(), nullable=True))
    op.add_column("system_settings", sa.Column("tls_active_cert_id", UUID, nullable=True))
    op.add_column("system_settings", sa.Column("tls_applied_at", sa.DateTime(), nullable=True))


def downgrade():
    for c in ("tls_applied_at", "tls_active_cert_id", "tls_server_names", "tls_hsts", "tls_redirect", "tls_https"):
        op.drop_column("system_settings", c)
    op.drop_table("tls_events")
    op.drop_table("tls_certificates")
