import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, Text, Boolean, LargeBinary
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.models.base import Base


class DomainScan(Base):
    """One full scan: the whole report (app/services/domain_intel/scanner.py) as JSONB."""
    __tablename__ = "domain_scans"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    domain_id = Column(UUID(as_uuid=True), ForeignKey("domains.id", ondelete="CASCADE"), nullable=False, index=True)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    trigger = Column(String(20), nullable=False, default="manual")   # manual | scheduled
    health = Column(String(10), nullable=True)
    counts = Column(JSONB, nullable=True)
    result = Column(JSONB, nullable=True)
    error = Column(Text, nullable=True)


class DomainChange(Base):
    """A difference between two consecutive scans (app/services/domain_intel/diff.py)."""
    __tablename__ = "domain_changes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    domain_id = Column(UUID(as_uuid=True), ForeignKey("domains.id", ondelete="CASCADE"), nullable=False, index=True)
    scan_id = Column(UUID(as_uuid=True), ForeignKey("domain_scans.id", ondelete="SET NULL"), nullable=True)
    detected_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    category = Column(String(30), nullable=False)    # ns | mx | dns | hosts | registration | ssl | ssl_status | blacklist
    kind = Column(String(10), nullable=False)        # added | removed | changed
    subject = Column(Text, nullable=True)
    old_value = Column(Text, nullable=True)
    new_value = Column(Text, nullable=True)
    severity = Column(String(10), nullable=False, default="info")
    notified = Column(Boolean, nullable=False, default=False)


class DomainIntegration(Base):
    """Optional external service (app/services/domain_intel/integrations.py PROVIDERS); secret is Fernet-encrypted."""
    __tablename__ = "domain_integrations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider = Column(String(30), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    secret_enc = Column(LargeBinary, nullable=True)
    config = Column(JSONB, nullable=False, default=dict)
    last_test_at = Column(DateTime, nullable=True)
    last_test_ok = Column(Boolean, nullable=True)
    last_test_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
