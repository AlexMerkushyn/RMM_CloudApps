"""
Microsoft 365 of the customers (docs/m365/README.md). READ-ONLY in Microsoft 365: the portal only reads Microsoft Graph.

m365_settings        one row (id=1): the portal's multi-tenant Entra app (client id, secret encrypted, secret expiry),
                     sync options and the field rules of the Priority push
m365_tenants         a customer's tenant linked to a portal company (admin consent of the multi-tenant app, or the
                     customer's own app registration); its last sync summary
m365_users / m365_skus / m365_subscriptions   the local copy of each tenant (refreshed by Celery)
m365_sync_runs       history of syncs
m365_requests        every call to Microsoft (method, path, status, time)
m365_consent_states  the one-time `state` of an admin-consent round trip (which company / user started it)
m365_push_runs       Priority pushes (who approved, what was created / updated / deactivated)
"""
from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models.base import Base


class M365Settings(Base):
    __tablename__ = "m365_settings"

    id = Column(Integer, primary_key=True, default=1)
    enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    client_id = Column(String(64), nullable=True)              # Application (client) ID of the multi-tenant app
    client_secret_enc = Column(LargeBinary, nullable=True)
    secret_expires = Column(DateTime(timezone=True), nullable=True)   # entered by the admin — a warning before it ends
    home_tenant_id = Column(String(64), nullable=True)         # the tenant where the app is registered (optional, info)
    options = Column(JSONB, nullable=False, default=dict, server_default="{}")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class M365Tenant(Base):
    __tablename__ = "m365_tenants"

    id = Column(Integer, primary_key=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, unique=True)
    tenant_id = Column(String(64), nullable=False, index=True)
    mode = Column(String(10), nullable=False, default="multi")   # multi (admin consent) | own (customer's app) | demo
    own_client_id = Column(String(64), nullable=True)
    own_secret_enc = Column(LargeBinary, nullable=True)
    display_name = Column(String(255), nullable=True)
    default_domain = Column(String(255), nullable=True)
    domains = Column(JSONB, nullable=False, default=list, server_default="[]")
    granted_roles = Column(JSONB, nullable=False, default=list, server_default="[]")   # `roles` of the last token
    status = Column(String(20), nullable=False, default="pending")   # pending | ok | error | revoked
    last_error = Column(Text, nullable=True)
    auto_sync = Column(Boolean, nullable=False, default=True, server_default="true")
    options = Column(JSONB, nullable=False, default=dict, server_default="{}")   # per company: import rules
    summary = Column(JSONB, nullable=False, default=dict, server_default="{}")   # counts of the last sync (overview)
    security = Column(JSONB, nullable=False, default=dict, server_default="{}")  # security defaults, CA, notes
    capabilities = Column(JSONB, nullable=False, default=dict, server_default="{}")  # what the tenant allowed (P1, reports…)
    organization = Column(JSONB, nullable=False, default=dict, server_default="{}")  # /organization: address, phones, domains (→ «בית»)
    connected_at = Column(DateTime(timezone=True), server_default=func.now())
    connected_by = Column(String(255), nullable=True)
    last_sync_at = Column(DateTime(timezone=True), nullable=True)
    last_sync_status = Column(String(20), nullable=True)


class M365User(Base):
    __tablename__ = "m365_users"
    __table_args__ = (UniqueConstraint("tenant_ref", "object_id", name="uq_m365_user"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_ref = Column(Integer, ForeignKey("m365_tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    object_id = Column(String(64), nullable=False)
    upn = Column(String(255), nullable=True, index=True)
    mail = Column(String(255), nullable=True)
    display_name = Column(String(255), nullable=True)
    given_name = Column(String(120), nullable=True)
    surname = Column(String(120), nullable=True)
    job_title = Column(String(255), nullable=True)
    department = Column(String(255), nullable=True)
    office = Column(String(255), nullable=True)
    company_name = Column(String(255), nullable=True)
    employee_no = Column(String(64), nullable=True)
    mobile_phone = Column(String(64), nullable=True)
    business_phones = Column(JSONB, nullable=False, default=list, server_default="[]")
    fax = Column(String(64), nullable=True)
    city = Column(String(120), nullable=True)
    country = Column(String(120), nullable=True)
    street = Column(String(255), nullable=True)
    usage_location = Column(String(8), nullable=True)
    language = Column(String(16), nullable=True)
    manager = Column(String(255), nullable=True)
    enabled = Column(Boolean, nullable=True)
    user_type = Column(String(20), nullable=True)            # Member | Guest
    kind = Column(String(20), nullable=True)                  # person | shared | room | service | guest (derived)
    created = Column(DateTime(timezone=True), nullable=True)
    password_changed = Column(DateTime(timezone=True), nullable=True)
    on_prem_sync = Column(Boolean, nullable=True)
    licenses = Column(JSONB, nullable=False, default=list, server_default="[]")   # [sku_id, ...]
    mfa = Column(JSONB, nullable=False, default=dict, server_default="{}")        # {registered, methods[], default, per_user, source}
    admin_roles = Column(JSONB, nullable=False, default=list, server_default="[]")
    last_sign_in = Column(DateTime(timezone=True), nullable=True)
    last_activity = Column(JSONB, nullable=False, default=dict, server_default="{}")  # {exchange, onedrive, sharepoint, teams}
    mailbox = Column(JSONB, nullable=False, default=dict, server_default="{}")        # {used, quota, items, type}
    onedrive = Column(JSONB, nullable=False, default=dict, server_default="{}")       # {used, allocated, files}
    deleted_at = Column(DateTime(timezone=True), nullable=True)                       # gone from Microsoft 365
    first_seen = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class M365Sku(Base):
    __tablename__ = "m365_skus"
    __table_args__ = (UniqueConstraint("tenant_ref", "sku_id", name="uq_m365_sku"),)

    id = Column(Integer, primary_key=True)
    tenant_ref = Column(Integer, ForeignKey("m365_tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    sku_id = Column(String(64), nullable=False)
    part_number = Column(String(120), nullable=True)
    name = Column(String(255), nullable=True)
    free = Column(Boolean, nullable=False, default=False)
    status = Column(String(20), nullable=True)           # capabilityStatus: Enabled | Warning | Suspended | Deleted | LockedOut
    enabled_units = Column(Integer, nullable=False, default=0)
    warning_units = Column(Integer, nullable=False, default=0)
    suspended_units = Column(Integer, nullable=False, default=0)
    consumed_units = Column(Integer, nullable=False, default=0)
    applies_to = Column(String(20), nullable=True)
    next_date = Column(DateTime(timezone=True), nullable=True)   # earliest renewal / end of its subscriptions


class M365Subscription(Base):
    __tablename__ = "m365_subscriptions"
    __table_args__ = (UniqueConstraint("tenant_ref", "sub_id", name="uq_m365_subscription"),)

    id = Column(Integer, primary_key=True)
    tenant_ref = Column(Integer, ForeignKey("m365_tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    sub_id = Column(String(64), nullable=False)
    sku_id = Column(String(64), nullable=True)
    part_number = Column(String(120), nullable=True)
    name = Column(String(255), nullable=True)
    status = Column(String(20), nullable=True)            # Enabled | Expired | Suspended | Warning | LockedOut | Deleted
    total = Column(Integer, nullable=False, default=0)
    trial = Column(Boolean, nullable=False, default=False)
    created = Column(DateTime(timezone=True), nullable=True)
    next_date = Column(DateTime(timezone=True), nullable=True)   # nextLifecycleDateTime: renewal or end


class M365SyncRun(Base):
    __tablename__ = "m365_sync_runs"

    id = Column(Integer, primary_key=True)
    tenant_ref = Column(Integer, ForeignKey("m365_tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    trigger = Column(String(20), nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    finished_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(20), nullable=False, default="running")   # running | ok | partial | error
    counts = Column(JSONB, nullable=False, default=dict, server_default="{}")
    notes = Column(JSONB, nullable=False, default=list, server_default="[]")   # parts that could not be read and why
    error = Column(Text, nullable=True)


class M365Request(Base):
    __tablename__ = "m365_requests"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(String(64), nullable=True, index=True)
    method = Column(String(8), nullable=False)
    path = Column(String(1000), nullable=False)
    status = Column(Integer, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)


class M365ConsentState(Base):
    __tablename__ = "m365_consent_states"

    state = Column(String(64), primary_key=True)
    company_id = Column(UUID(as_uuid=True), nullable=False)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class M365PushRun(Base):
    __tablename__ = "m365_push_runs"

    id = Column(Integer, primary_key=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    custname = Column(String(32), nullable=True)
    trigger = Column(String(20), nullable=False)            # approved | auto-deactivate
    user_name = Column(String(255), nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    counts = Column(JSONB, nullable=False, default=dict, server_default="{}")
    rows = Column(JSONB, nullable=False, default=list, server_default="[]")   # [{name, action, status, message}]
