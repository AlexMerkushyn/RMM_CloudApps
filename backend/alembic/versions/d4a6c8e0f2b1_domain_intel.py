"""Domain monitoring: full scans, change history, integrations, encrypted SMTP password

- domain_scans, domain_changes, domain_integrations
- domains: quick-check fields (ssl_host/status/issuer, check times, registrant) and scan summary
- domain_settings: smtp_source, notify_types, sources; smtp_password -> smtp_password_enc (Fernet)
- existing domain URLs normalized (lower case, no scheme/path)

Revision ID: d4a6c8e0f2b1
Revises: c3e8f1a2d4b6
Create Date: 2026-09-27
"""
import re

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "d4a6c8e0f2b1"
down_revision = "c3e8f1a2d4b6"
branch_labels = None
depends_on = None


def _fernet():
    from cryptography.fernet import Fernet
    from app.core.config import settings
    return Fernet(settings.ENCRYPTION_KEY.encode())


def _norm(url: str) -> str:
    v = (url or "").strip().lower()
    v = re.sub(r"^[a-z][a-z0-9+.-]*://", "", v)
    return v.split("/")[0].split("?")[0].strip(".")


def upgrade():
    conn = op.get_bind()
    UUID = postgresql.UUID(as_uuid=True)
    JSONB = postgresql.JSONB()

    op.create_table(
        "domain_scans",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("domain_id", UUID, sa.ForeignKey("domains.id", ondelete="CASCADE"), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime()),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("trigger", sa.String(20), nullable=False, server_default="manual"),
        sa.Column("health", sa.String(10)),
        sa.Column("counts", JSONB),
        sa.Column("result", JSONB),
        sa.Column("error", sa.Text()),
    )
    op.create_index("ix_domain_scans_domain_id", "domain_scans", ["domain_id"])
    op.create_table(
        "domain_changes",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("domain_id", UUID, sa.ForeignKey("domains.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scan_id", UUID, sa.ForeignKey("domain_scans.id", ondelete="SET NULL")),
        sa.Column("detected_at", sa.DateTime(), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("subject", sa.Text()),
        sa.Column("old_value", sa.Text()),
        sa.Column("new_value", sa.Text()),
        sa.Column("severity", sa.String(10), nullable=False, server_default="info"),
        sa.Column("notified", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_domain_changes_domain_id", "domain_changes", ["domain_id"])
    op.create_index("ix_domain_changes_detected_at", "domain_changes", ["detected_at"])
    op.create_table(
        "domain_integrations",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("provider", sa.String(30), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("secret_enc", sa.LargeBinary()),
        sa.Column("config", JSONB, nullable=False, server_default="{}"),
        sa.Column("last_test_at", sa.DateTime()),
        sa.Column("last_test_ok", sa.Boolean()),
        sa.Column("last_test_message", sa.Text()),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_index("ix_domain_integrations_provider", "domain_integrations", ["provider"])

    for name, type_ in (("ssl_host", sa.String(255)), ("ssl_status", sa.String(30)), ("ssl_issuer", sa.String(255)),
                        ("ssl_checked_at", sa.DateTime()), ("registration_checked_at", sa.DateTime()),
                        ("registrant_name", sa.String(255)), ("dns_provider", sa.String(100)),
                        ("mail_provider", sa.String(255)), ("health", sa.String(10)), ("health_counts", JSONB),
                        ("last_scan_at", sa.DateTime()), ("scan_error", sa.Text())):
        op.add_column("domains", sa.Column(name, type_, nullable=True))
    op.add_column("domains", sa.Column("scan_status", sa.String(20), nullable=False, server_default="idle"))

    op.add_column("domain_settings", sa.Column("smtp_source", sa.String(10), nullable=False, server_default="module"))
    op.add_column("domain_settings", sa.Column("smtp_password_enc", sa.LargeBinary(), nullable=True))
    op.add_column("domain_settings", sa.Column("notify_types", JSONB, nullable=True))
    op.add_column("domain_settings", sa.Column("sources", JSONB, nullable=True))
    rows = conn.execute(sa.text("SELECT id, smtp_password FROM domain_settings WHERE smtp_password IS NOT NULL AND smtp_password <> ''")).fetchall()
    if rows:
        f = _fernet()
        for sid, pwd in rows:
            conn.execute(sa.text("UPDATE domain_settings SET smtp_password_enc = :p WHERE id = :id"),
                         {"p": f.encrypt(pwd.encode()), "id": sid})
    op.drop_column("domain_settings", "smtp_password")

    # normalize stored URLs; keep a row as is when normalizing would collide with another
    existing = {u for (u,) in conn.execute(sa.text("SELECT url FROM domains")).fetchall()}
    for did, url in conn.execute(sa.text("SELECT id, url FROM domains")).fetchall():
        n = _norm(url)
        if n and n != url and n not in existing:
            conn.execute(sa.text("UPDATE domains SET url = :u WHERE id = :id"), {"u": n, "id": did})
            existing.discard(url)
            existing.add(n)


def downgrade():
    conn = op.get_bind()
    op.add_column("domain_settings", sa.Column("smtp_password", sa.String(255), nullable=True))
    rows = conn.execute(sa.text("SELECT id, smtp_password_enc FROM domain_settings WHERE smtp_password_enc IS NOT NULL")).fetchall()
    if rows:
        f = _fernet()
        for sid, enc in rows:
            conn.execute(sa.text("UPDATE domain_settings SET smtp_password = :p WHERE id = :id"),
                         {"p": f.decrypt(bytes(enc)).decode(), "id": sid})
    for c in ("sources", "notify_types", "smtp_password_enc", "smtp_source"):
        op.drop_column("domain_settings", c)
    for c in ("scan_status", "scan_error", "last_scan_at", "health_counts", "health", "mail_provider", "dns_provider",
              "registrant_name", "registration_checked_at", "ssl_checked_at", "ssl_issuer", "ssl_status", "ssl_host"):
        op.drop_column("domains", c)
    op.drop_table("domain_integrations")
    op.drop_table("domain_changes")
    op.drop_table("domain_scans")
