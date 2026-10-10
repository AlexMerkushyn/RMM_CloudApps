"""
Local Active Directory of the companies (services/ad_sync/, docs/AD_SYNC.md): a PowerShell script the portal generates runs on
a server in the customer's domain (Task Scheduler, as SYSTEM — no stored password, no software to install) and pushes the
users over outbound HTTPS to POST /api/integrations/ad/sync. Nothing on the portal ever connects into the customer's network.

ad_sync_sources   one per company: the token (only its SHA-256), the domain it is pinned to, the last push, options
ad_users          our copy of the users of the last full push (stable id: objectGUID)
"""
import uuid

from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models.base import Base


class AdSyncSource(Base):
    __tablename__ = "ad_sync_sources"

    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True)
    enabled = Column(Boolean, nullable=False, default=True)
    token_hash = Column(String(64), nullable=True, unique=True, index=True)     # sha256 hex; the token is shown once
    token_hint = Column(String(16), nullable=True)                              # its first characters (to recognise it)
    token_created_at = Column(DateTime(timezone=True), nullable=True)
    token_created_by = Column(String(255), nullable=True)
    pinned_domain = Column(String(255), nullable=True)          # the domain of the first push; another one is refused
    options = Column(JSONB, nullable=False, default=dict)       # services/ad_sync/settings.normalize
    last_push_at = Column(DateTime(timezone=True), nullable=True)
    last_ip = Column(String(64), nullable=True)
    last_host = Column(String(255), nullable=True)
    portal_host = Column(String(255), nullable=True)            # the portal address of the last push (Host)
    last_domain = Column(String(255), nullable=True)
    script_version = Column(String(20), nullable=True)
    last_counts = Column(JSONB, nullable=True)
    last_error = Column(Text, nullable=True)
    last_error_at = Column(DateTime(timezone=True), nullable=True)
    environment = Column(JSONB, nullable=True)               # domain / DCs / network of the pushing server (push.clean_env), sent on change
    environment_at = Column(DateTime(timezone=True), nullable=True)


class AdUser(Base):
    __tablename__ = "ad_users"
    __table_args__ = (UniqueConstraint("company_id", "object_guid", name="uq_ad_user"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    object_guid = Column(String(40), nullable=False)
    sam = Column(String(255), nullable=True)
    upn = Column(String(255), nullable=True)
    display_name = Column(String(255), nullable=True)
    given_name = Column(String(255), nullable=True)
    surname = Column(String(255), nullable=True)
    mail = Column(String(255), nullable=True)
    mobile = Column(String(80), nullable=True)
    phone = Column(String(80), nullable=True)
    title = Column(String(255), nullable=True)
    department = Column(String(255), nullable=True)
    company_name = Column(String(255), nullable=True)
    office = Column(String(255), nullable=True)
    city = Column(String(255), nullable=True)
    employee_id = Column(String(80), nullable=True)
    manager = Column(String(255), nullable=True)
    dn = Column(Text, nullable=True)
    enabled = Column(Boolean, nullable=False, default=True)
    when_changed = Column(DateTime(timezone=True), nullable=True)
    last_logon = Column(DateTime(timezone=True), nullable=True)
    seen_at = Column(DateTime(timezone=True), nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)   # missing from a full push
