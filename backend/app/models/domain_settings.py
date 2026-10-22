import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, DateTime, Text, ARRAY, LargeBinary, Boolean
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.models.base import Base

DEFAULT_NOTIFY_TYPES = {
    "domain_expiry": True, "ssl_expiry": True, "ssl_invalid": True, "ns_change": True, "mx_change": True,
    "registration_change": True, "blacklist": True, "dns_change": False, "new_host": False,
}


# never added automatically: «x.y» = that domain and its subdomains, «.x» = every name ending so (owner 2026-10-22)
DEFAULT_AUTO_EXCLUDE = ("onmicrosoft.com", ".localhost", ".inc", ".local")


class DomainSettings(Base):
    __tablename__ = "domain_settings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    smtp_source = Column(String(10), nullable=False, default="module", server_default="module")  # module | system
    smtp_host = Column(String(255), nullable=True)
    smtp_port = Column(Integer, nullable=True)
    smtp_username = Column(String(255), nullable=True)
    smtp_password_enc = Column(LargeBinary, nullable=True)   # Fernet (app.core.security), never returned by the API
    sender_email = Column(String(255), nullable=True)
    email_template = Column(Text, nullable=True)
    notify_days_before = Column(ARRAY(Integer), default=lambda: [1, 2, 7])
    notify_types = Column(JSONB, nullable=True)   # keys of DEFAULT_NOTIFY_TYPES; missing key = default
    sources = Column(JSONB, nullable=True)        # keyless sources on/off (integrations.KEYLESS_SOURCES); missing = on
    # one e-mail a day with everything (domain_digest.py) instead of a mail per event; the hour is Israel time
    digest_enabled = Column(Boolean, nullable=False, default=True, server_default="true")
    digest_hour = Column(Integer, nullable=False, default=8, server_default="8")
    digest_last_at = Column(DateTime, nullable=True)
    # the domains of the companies' «בית» pages join the monitoring by themselves (services/home_domains.py, owner 2026-10-22)
    auto_add = Column(Boolean, nullable=False, default=True, server_default="true")
    auto_exclude = Column(JSONB, nullable=False, default=lambda: list(DEFAULT_AUTO_EXCLUDE),
                          server_default='["onmicrosoft.com", ".localhost", ".inc", ".local"]')
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
