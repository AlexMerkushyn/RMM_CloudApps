import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Enum, Text, Integer, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from app.models.base import Base


class Domain(Base):
    __tablename__ = "domains"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    url = Column(String(255), unique=True, nullable=False, index=True)   # normalized host name
    ssl_expiry_date = Column(DateTime, nullable=True)
    domain_expiry_date = Column(DateTime, nullable=True)
    registrar_name = Column(String(255), nullable=True)
    last_check_at = Column(DateTime, nullable=True)
    last_check_status = Column(
        Enum('success', 'error', 'pending', name='domain_check_status'),
        default='pending'
    )
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # quick check (every 5 hours): the certificate of the host or www.<host>, read even when invalid
    ssl_host = Column(String(255), nullable=True)
    ssl_status = Column(String(30), nullable=True)      # valid | expired | hostname_mismatch | ... | none
    ssl_issuer = Column(String(255), nullable=True)
    ssl_checked_at = Column(DateTime, nullable=True)
    registration_checked_at = Column(DateTime, nullable=True)
    registrant_name = Column(String(255), nullable=True)

    # full scan (daily / on demand): summary of the latest domain_scans row
    dns_provider = Column(String(100), nullable=True)
    mail_provider = Column(String(255), nullable=True)
    health = Column(String(10), nullable=True)           # ok | warn | fail
    health_counts = Column(JSONB, nullable=True)
    last_scan_at = Column(DateTime, nullable=True)
    scan_status = Column(String(20), nullable=False, default="idle", server_default="idle")  # idle | queued | running
    scan_error = Column(Text, nullable=True)
    score = Column(Integer, nullable=True)               # 0–100 (domain_intel/scoring.py)
    top_issue = Column(String(500), nullable=True)       # the first «action» / «improve» finding
    summary = Column(JSONB, nullable=True)               # scanner.summary: dmarc / spf / dnssec / https for the list
    # the customer (תיק לקוח); company_suggestion = {company_id, company, reason, confidence} until a person decides
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    company_suggestion = Column(JSONB, nullable=True)
    # a person's word on a finding (owner 2026-10-17, services/domain_overrides.py): {fingerprint: {mode accepted|level|mute,
    # level, note, until, title, id, by, at}} — applied by scanner.finish; a finding whose text changed is a new one
    finding_overrides = Column(JSONB, nullable=False, default=dict, server_default="{}")
    # e-mails not to send: {"ssl_expiry" / "domain_expiry": {date} — until the date changes (renewal), "chg:<category>:<hash>": {subject}}
    mail_mutes = Column(JSONB, nullable=False, default=dict, server_default="{}")
    # added by itself from a company's «בית» (services/home_domains.py, owner 2026-10-22): {at, company_id, company, field}
    auto_added = Column(JSONB, nullable=True)

    logs = relationship("DomainNotificationLog", back_populates="domain", cascade="all, delete-orphan")
