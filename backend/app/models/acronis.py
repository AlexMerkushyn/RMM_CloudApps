"""
Acronis Cyber Protect Cloud integration (docs/acronis/). READ-ONLY: nothing is ever created / changed / deleted in Acronis.

acronis_settings  one row (id=1): data center URL, API client (secret encrypted), what the client belongs to
acronis_requests  every call made to the Acronis API (method, path, status, time) — shown on the portal
"""
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB

from app.models.base import Base


class AcronisSettings(Base):
    __tablename__ = "acronis_settings"

    id = Column(Integer, primary_key=True, default=1)
    enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    datacenter_url = Column(String(255), nullable=True)      # e.g. https://eu2-cloud.acronis.com
    client_id = Column(String(64), nullable=True)
    client_secret_enc = Column(LargeBinary, nullable=True)
    tenant_id = Column(String(64), nullable=True)            # the API client's tenant (detected on check)
    tenant_name = Column(String(255), nullable=True)
    tenant_kind = Column(String(32), nullable=True)
    last_check_at = Column(DateTime(timezone=True), nullable=True)
    last_check_ok = Column(Boolean, nullable=True)
    last_error = Column(Text, nullable=True)
    options = Column(JSONB, nullable=False, default=dict, server_default="{}")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class AcronisRequest(Base):
    __tablename__ = "acronis_requests"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    method = Column(String(8), nullable=False)
    path = Column(String(1000), nullable=False)
    status = Column(Integer, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    tenant_scope = Column(String(64), nullable=True)
    error = Column(Text, nullable=True)
    source = Column(String(40), nullable=True)               # check | explorer | tenants | ...
    user_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)


# ---------- local read-only copy of Acronis data (services/acronis/sync.py, refreshed by Celery) ----------

class AcrTenant(Base):
    __tablename__ = "acr_tenants"

    uuid = Column(String(64), primary_key=True)
    numeric_id = Column(BigInteger, nullable=True, index=True)     # the v1 id used by alert / resource / vault APIs
    name = Column(String(255), nullable=False)
    kind = Column(String(20), nullable=False, index=True)          # root | partner | folder | customer | unit
    parent_uuid = Column(String(64), nullable=True, index=True)
    customer_uuid = Column(String(64), nullable=True, index=True)  # nearest customer (self for a customer, its customer for a unit)
    path = Column(Text, nullable=True)                             # "Partner / Folder / Customer"
    enabled = Column(Boolean, nullable=True)
    raw = Column(JSONB, nullable=True)
    synced_at = Column(DateTime(timezone=True), server_default=func.now())


class AcrDevice(Base):
    __tablename__ = "acr_devices"

    resource_id = Column(String(64), primary_key=True)             # lower-case UUID
    tenant_uuid = Column(String(64), nullable=True, index=True)
    customer_uuid = Column(String(64), nullable=True, index=True)
    tenant_numeric = Column(BigInteger, nullable=True)
    tenant_name = Column(String(255), nullable=True)
    name = Column(String(255), nullable=False)
    type = Column(String(80), nullable=False, index=True)
    agent_id = Column(String(64), nullable=True, index=True)
    online = Column(Boolean, nullable=True)
    agent_version = Column(String(40), nullable=True)
    os_name = Column(String(255), nullable=True)
    ip = Column(String(255), nullable=True)
    status = Column(String(32), nullable=True, index=True)          # aggregate status
    plan_names = Column(Text, nullable=True)
    last_backup = Column(DateTime(timezone=True), nullable=True)
    last_success = Column(DateTime(timezone=True), nullable=True)
    next_backup = Column(DateTime(timezone=True), nullable=True)
    cyberfit = Column(Integer, nullable=True)
    license = Column(String(80), nullable=True)
    hardware = Column(JSONB, nullable=True)                         # cpu, cores, memory, disk_size, used_disk_size, domain …
    policies = Column(JSONB, nullable=True)
    attributes = Column(JSONB, nullable=True)
    acr_updated_at = Column(DateTime(timezone=True), nullable=True)
    synced_at = Column(DateTime(timezone=True), server_default=func.now())


class AcrVault(Base):
    __tablename__ = "acr_vaults"

    id = Column(String(64), primary_key=True)
    customer_uuid = Column(String(64), nullable=True, index=True)
    tenant_numeric = Column(BigInteger, nullable=True)
    tenant_name = Column(String(255), nullable=True)
    name = Column(String(255), nullable=True)
    storage_type = Column(String(40), nullable=True)
    archive_count = Column(Integer, nullable=True)
    backups_count = Column(Integer, nullable=True)
    occupied_size = Column(BigInteger, nullable=True)
    backed_up_size = Column(BigInteger, nullable=True)
    original_size = Column(BigInteger, nullable=True)
    last_backup = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(40), nullable=True)
    raw = Column(JSONB, nullable=True)
    synced_at = Column(DateTime(timezone=True), server_default=func.now())


class AcrArchive(Base):
    __tablename__ = "acr_archives"

    id = Column(String(64), primary_key=True)
    customer_uuid = Column(String(64), nullable=True, index=True)
    tenant_numeric = Column(BigInteger, nullable=True)
    vault_id = Column(String(64), nullable=True, index=True)
    resource_id = Column(String(64), nullable=True, index=True)     # lower-case
    resource_name = Column(String(255), nullable=True)
    resource_type = Column(String(40), nullable=True)
    agent_name = Column(String(255), nullable=True)
    plan_id = Column(String(64), nullable=True)
    plan_name = Column(String(255), nullable=True)
    name = Column(String(500), nullable=True)
    type = Column(String(40), nullable=True)
    size = Column(BigInteger, nullable=True)                         # occupied in the storage
    data_size = Column(BigInteger, nullable=True)
    original_size = Column(BigInteger, nullable=True)
    backup_count = Column(Integer, nullable=True)
    first_backup = Column(DateTime(timezone=True), nullable=True)
    last_backup = Column(DateTime(timezone=True), nullable=True)
    last_backup_size = Column(BigInteger, nullable=True)
    encrypted = Column(Boolean, nullable=True)
    malware_found = Column(Boolean, nullable=True)
    deleted = Column(Boolean, nullable=True)
    raw = Column(JSONB, nullable=True)
    synced_at = Column(DateTime(timezone=True), server_default=func.now())


class AcrAlert(Base):
    __tablename__ = "acr_alerts"

    id = Column(String(64), primary_key=True)
    tenant_uuid = Column(String(64), nullable=True, index=True)
    customer_uuid = Column(String(64), nullable=True, index=True)
    type = Column(String(500), nullable=True)
    category = Column(String(255), nullable=True, index=True)
    severity = Column(String(20), nullable=True, index=True)
    title = Column(String(500), nullable=True)
    description = Column(Text, nullable=True)
    resource_id = Column(String(64), nullable=True, index=True)
    resource_name = Column(String(255), nullable=True)
    plan_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=True, index=True)
    updated_at = Column(DateTime(timezone=True), nullable=True, index=True)
    raw = Column(JSONB, nullable=True)


class AcrUsage(Base):
    __tablename__ = "acr_usages"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_uuid = Column(String(64), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    usage_name = Column(String(120), nullable=True)
    type = Column(String(20), nullable=True)
    edition = Column(String(80), nullable=True)
    value = Column(BigInteger, nullable=True)
    unit = Column(String(20), nullable=True)
    quota = Column(BigInteger, nullable=True)
    range_start = Column(DateTime(timezone=True), nullable=True)


class AcrSyncRun(Base):
    __tablename__ = "acr_sync_runs"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(20), nullable=False, default="running")   # running | ok | partial | error
    trigger = Column(String(20), nullable=True)                      # schedule | manual
    counts = Column(JSONB, nullable=True)
    errors = Column(JSONB, nullable=True)
    log = Column(Text, nullable=True)


class AcrReportTemplate(Base):
    __tablename__ = "acr_report_templates"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    name = Column(String(200), nullable=False)
    kind = Column(String(40), nullable=False, default="backups")
    config = Column(JSONB, nullable=False)
    # {"enabled", "frequency": daily|weekly|monthly, "weekday": 0-6, "monthday": 1-28, "hour": 0-23, "recipients", "format": xlsx|csv,
    #  "title", "last_sent_at", "last_status", "last_error"} — sent by acronis_tick through the system SMTP
    schedule = Column(JSONB, nullable=True)
    created_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AcrDaily(Base):
    """One snapshot per day after the full sync (customer_uuid "" = the whole account) — trends."""
    __tablename__ = "acr_daily"

    day = Column(DateTime(timezone=False), primary_key=True)        # date at 00:00 (Israel)
    customer_uuid = Column(String(64), primary_key=True, default="")
    devices = Column(Integer, nullable=False, default=0)
    ok = Column(Integer, nullable=False, default=0)
    warning = Column(Integer, nullable=False, default=0)
    error = Column(Integer, nullable=False, default=0)
    critical = Column(Integer, nullable=False, default=0)
    no_plan = Column(Integer, nullable=False, default=0)
    stale = Column(Integer, nullable=False, default=0)
    offline = Column(Integer, nullable=False, default=0)
    storage = Column(BigInteger, nullable=False, default=0)
    backups = Column(Integer, nullable=False, default=0)
    taken_at = Column(DateTime(timezone=True), server_default=func.now())


class AcrCompanyLink(Base):
    """A portal company ↔ an Acronis customer (shown in «תיק לקוח»)."""
    __tablename__ = "acr_company_links"

    company_id = Column(String(64), primary_key=True)
    tenant_uuid = Column(String(64), nullable=False, index=True)
    linked_by = Column(String(255), nullable=True)
    linked_at = Column(DateTime(timezone=True), server_default=func.now())
