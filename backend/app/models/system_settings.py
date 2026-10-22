from sqlalchemy import Column, String, Integer, Boolean, Text, LargeBinary, DateTime
from sqlalchemy.dialects.postgresql import JSONB, UUID
from app.models.base import Base

class SystemSettings(Base):
    """
    Global system settings, e.g. for backup paths.
    Using a single row strategy (id=1).
    """
    __tablename__ = "system_settings"

    id = Column(Integer, primary_key=True, index=True)
    backup_path = Column(String, default="data/backups")
    
    # Auto-backup settings
    auto_backup_enabled = Column(Boolean, default=False)
    auto_backup_day = Column(Integer, default=7)  # 0-6 (Mon-Sun), 7 (Daily)
    auto_backup_hour = Column(Integer, default=3) # 0-23 (UTC)

    # Feedback reports (routers/feedback.py): comma-separated e-mails; empty = all active Creator users
    feedback_recipients = Column(Text, nullable=True)
    # «שכחתי סיסמה» on the login page (routers/auth.forgot_password): e-mails to notify; empty = the Creator group
    password_help_recipients = Column(Text, nullable=True)

    # Duo two-factor login (Web SDK v4 / Universal Prompt); the secret is Fernet-encrypted
    duo_enabled = Column(Boolean, default=False)
    duo_client_id = Column(String(64), nullable=True)
    duo_client_secret_enc = Column(LargeBinary, nullable=True)
    duo_api_host = Column(String(255), nullable=True)
    duo_username_field = Column(String(20), default="username")   # username | email: the name sent to Duo
    portal_url = Column(String(255), nullable=True)               # base URL for the Duo redirect; empty = request Origin

    # SSL of the portal's own site (routers/tls.py): desired nginx state, applied by servicedesk-nginx
    tls_https = Column(Boolean, default=False)
    tls_redirect = Column(Boolean, default=True)
    tls_hsts = Column(Boolean, default=False)
    tls_server_names = Column(Text, nullable=True)       # space-separated; empty = taken from nginx
    tls_active_cert_id = Column(UUID(as_uuid=True), nullable=True)
    tls_applied_at = Column(DateTime, nullable=True)
    tls_https_port = Column(Integer, default=443)     # public HTTPS port (NAT, e.g. 11443); nginx listens on 443 and it
    # a risky change (HTTPS / redirect / HSTS) waits for confirmation from the browser at the new address;
    # {"token", "deadline", "previous": {...}} — tasks/tls_tasks.py reverts it when not confirmed in time
    tls_pending = Column(JSONB, nullable=True)

    # Remote access through Cloudflare Tunnel + Access (services/remote_access.py, docs/REMOTE_ACCESS.md); {} = off
    remote_access = Column(JSONB, nullable=False, default=dict, server_default="{}")
    release_mail = Column(JSONB, nullable=False, default=dict, server_default="{}")   # services/release_mail.normalize
    # «עובדים» column-view templates for every company (services/employee_view_templates.py)
    employee_view_templates = Column(JSONB, nullable=False, default=list, server_default="[]")

    # Excel import of companies (services/company_import.py): {normalized header: {target, label, type, section}}
    company_import_mapping = Column(JSONB, nullable=True)

    # Dynamic module settings
    module_settings = Column(JSONB, default=lambda: {
        "open_ticket": True,
        "domain_tracking": True,
        "internal_kms": True,
        "mail2priority": True,
        "whatsapp": True,
        "acronis": True,
        "portfolio": {
            "enabled": True,
            "submodules": {
                "employees": True,
                "kb": True,
                "network_map": True,
                "diagram": True
            }
        }
    })
