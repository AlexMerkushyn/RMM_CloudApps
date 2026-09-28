import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, Text, Boolean
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.models.base import Base


class TlsCertificate(Base):
    """A certificate for the portal's own site (docs/PROJECT_STATE.md §5.14). Files: backend/data/tls/store/<id>/."""
    __tablename__ = "tls_certificates"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(200), nullable=False)
    source = Column(String(20), nullable=False)          # letsencrypt | upload | self_signed
    status = Column(String(20), nullable=False, default="valid")   # pending | valid | error
    domains = Column(JSONB, nullable=False, default=list)
    issuer = Column(String(255), nullable=True)
    subject = Column(String(255), nullable=True)
    not_before = Column(DateTime, nullable=True)
    not_after = Column(DateTime, nullable=True)
    serial = Column(String(100), nullable=True)
    fingerprint = Column(String(100), nullable=True)
    key_type = Column(String(30), nullable=True)
    # Let's Encrypt
    acme_email = Column(String(255), nullable=True)
    acme_challenge = Column(String(20), nullable=True)   # http-01 | dns-cloudflare
    acme_integration_id = Column(UUID(as_uuid=True), nullable=True)   # domain_integrations (Cloudflare) for DNS-01
    acme_staging = Column(Boolean, nullable=False, default=False)
    auto_renew = Column(Boolean, nullable=False, default=False)
    last_renew_at = Column(DateTime, nullable=True)
    last_error = Column(Text, nullable=True)
    last_log = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class TlsEvent(Base):
    __tablename__ = "tls_events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    certificate_id = Column(UUID(as_uuid=True), ForeignKey("tls_certificates.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    action = Column(String(40), nullable=False)          # issue | renew | upload | self_signed | apply | delete | check
    ok = Column(Boolean, nullable=False, default=True)
    message = Column(Text, nullable=True)
    user_name = Column(String(100), nullable=True)
