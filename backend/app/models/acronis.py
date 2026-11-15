"""
Acronis Cyber Protect Cloud integration (docs/acronis/). READ-ONLY: nothing is ever created / changed / deleted in Acronis.

acronis_settings  one row (id=1): data center URL, API client (secret encrypted), what the client belongs to
acronis_requests  every call made to the Acronis API (method, path, status, time) — shown on the portal
"""
from sqlalchemy import BigInteger, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB

from app.models.base import Base


class AcronisSettings(Base):
    """One connection to Acronis (an API client of one account / data center). Several are allowed (2026-10-06);
    every synced row carries its connection_id. The first one also holds the global options (sync interval, stale days)."""
    __tablename__ = "acronis_settings"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=True)                 # «Israel (il01)», «UK — DEBUG»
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
    connection_id = Column(Integer, nullable=True, index=True)       # acronis_settings.id it was read through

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
    connection_id = Column(Integer, nullable=True, index=True)       # acronis_settings.id it was read through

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
    connection_id = Column(Integer, nullable=True, index=True)       # acronis_settings.id it was read through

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
    connection_id = Column(Integer, nullable=True, index=True)       # acronis_settings.id it was read through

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
    connection_id = Column(Integer, nullable=True, index=True)       # acronis_settings.id it was read through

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
    connection_id = Column(Integer, nullable=True, index=True)       # acronis_settings.id it was read through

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
    connection_id = Column(Integer, nullable=True, index=True)       # acronis_settings.id it was read through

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
    infra_id = Column(String(64), nullable=True)                   # the storage location of infra usages


class AcrSyncRun(Base):
    __tablename__ = "acr_sync_runs"
    connection_id = Column(Integer, nullable=True, index=True)       # acronis_settings.id it was read through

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
    """A portal company ↔ Acronis customers (shown in «תיק לקוח», a card and tabs for each). A company may have several customers
    (owner 2026-10-30); a customer belongs to one company only."""
    __tablename__ = "acr_company_links"
    __table_args__ = (UniqueConstraint("tenant_uuid", name="uq_acr_link_customer"),)

    company_id = Column(String(64), primary_key=True)
    tenant_uuid = Column(String(64), primary_key=True, index=True)
    linked_by = Column(String(255), nullable=True)
    linked_at = Column(DateTime(timezone=True), server_default=func.now())


# ---------- billing (services/acronis/billing.py, docs/acronis/BILLING.md) ----------

class AcrUsageHistory(Base):
    """Usage per day, customer and metric — from the API sync (source api, one row a day) or an imported Acronis
    «Current usage» CSV (source csv; also accounts the API client cannot see, e.g. another data center).
    `metric` is the Acronis report label ("Cloud Storage (<location>) used - Total", "Local Storage used total", …),
    so API and CSV rows line up; values are in the native unit (bytes / quantity)."""
    __tablename__ = "acr_usage_history"
    __table_args__ = (UniqueConstraint("day", "source_key", "tenant_path", "metric", "edition", name="uq_acr_usage_history"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    day = Column(Date, nullable=False, index=True)
    source = Column(String(10), nullable=False)               # api | csv
    source_key = Column(String(120), nullable=False)          # "api" or the import id ("csv:<id>")
    tenant_uuid = Column(String(64), nullable=True, index=True)
    tenant_path = Column(String(500), nullable=False)         # "/DEBUG/Abir Sport" or "T.A Comucenter Ltd. / …"
    tenant_name = Column(String(255), nullable=False)
    tenant_kind = Column(String(20), nullable=True)           # partner | customer | unit | folder
    partner = Column(String(255), nullable=True)              # the partner / account the customer belongs to
    service = Column(String(120), nullable=True)
    edition = Column(String(80), nullable=False, default="")
    metric = Column(String(300), nullable=False)
    location = Column(String(255), nullable=True)
    unit = Column(String(20), nullable=True)                  # bytes | quantity | GB (csv) | seconds
    value = Column(Float, nullable=False, default=0)
    sku = Column(String(40), nullable=True)                   # from Acronis reports that show SKUs
    # the other columns of Acronis's usage report (native units like `value`; quota None = Unlimited / N/A)
    storage_type = Column(String(60), nullable=True)          # «Location»: Acronis Cloud | Microsoft Azure | …
    period_begin = Column(Date, nullable=True)                # «Beginning of the billing period»
    quota = Column(Float, nullable=True)
    production = Column(Float, nullable=True)                 # «Production usage» (value = «Total usage»)
    trial = Column(Float, nullable=True)


class AcrBillingImport(Base):
    """An uploaded Acronis file: a «Current usage» CSV or a distributor invoice (xlsx)."""
    __tablename__ = "acr_billing_imports"

    id = Column(Integer, primary_key=True)
    kind = Column(String(20), nullable=False)                 # usage | invoice
    filename = Column(String(255), nullable=False)
    account = Column(String(255), nullable=True)              # usage: «Tenant name» of the report
    period_day = Column(Date, nullable=True)                  # usage: «Valid for»; invoice: invoice date
    rows = Column(Integer, nullable=False, default=0)
    uploaded_by = Column(String(255), nullable=True)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())


class AcrSku(Base):
    """Acronis SKUs as billed by the distributor (from imported invoices) — code, description, unit, last cost."""
    __tablename__ = "acr_skus"

    sku = Column(String(40), primary_key=True)
    description = Column(String(300), nullable=False)
    unit_type = Column(String(80), nullable=True)
    price = Column(Float, nullable=True)                      # the cost per unit on the latest invoice
    dc = Column(String(40), nullable=True)
    last_invoice = Column(Date, nullable=True)
    lines = Column(Integer, nullable=False, default=0)
    note = Column(Text, nullable=True)


class AcrInvoiceLine(Base):
    """One line of an imported Acronis (distributor) invoice — what each customer cost us."""
    __tablename__ = "acr_invoice_lines"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    import_id = Column(Integer, ForeignKey("acr_billing_imports.id", ondelete="CASCADE"), nullable=False, index=True)
    invoice_date = Column(Date, nullable=True, index=True)
    account = Column(String(40), nullable=True)
    customer = Column(String(255), nullable=False, index=True)
    sku = Column(String(40), nullable=True, index=True)
    description = Column(String(300), nullable=True)
    quantity = Column(Float, nullable=False, default=0)
    total = Column(Float, nullable=False, default=0)
    unit_type = Column(String(80), nullable=True)
    price = Column(Float, nullable=True)
    start = Column(Date, nullable=True)
    end = Column(Date, nullable=True)
    dc = Column(String(40), nullable=True)


class AcrUsageView(Base):
    """A saved usage-report setup (metrics, layout, period rule)."""
    __tablename__ = "acr_usage_views"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False, unique=True)
    config = Column(JSONB, nullable=False, default=dict)
    created_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AcrInfra(Base):
    """Storage / infrastructure names (GET /api/2/infra/{id}) — the «location» of cloud usage."""
    __tablename__ = "acr_infra"

    id = Column(String(64), primary_key=True)
    name = Column(String(255), nullable=False)
    capabilities = Column(JSONB, nullable=False, default=list)


class AcrRemoteReport(Base):
    """A one-time usage report the portal created in Acronis for a past period (owner's permission 2026-10-07), its
    download and import. One per connection, kind and period — never created twice."""
    __tablename__ = "acr_remote_reports"
    __table_args__ = (UniqueConstraint("connection_id", "kind", "period_start", "period_end", name="uq_acr_remote_report"),)

    id = Column(Integer, primary_key=True)
    connection_id = Column(Integer, nullable=False, index=True)
    kind = Column(String(30), nullable=False, default="usage_summary")
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    report_id = Column(String(64), nullable=True)            # the report in Acronis
    status = Column(String(20), nullable=False, default="queued")   # queued | creating | waiting | imported | error
    error = Column(Text, nullable=True)
    import_id = Column(Integer, nullable=True)
    rows = Column(Integer, nullable=True)
    requested_by = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())     # = when its report was made in Acronis
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    # a new report for the same period, only because Acronis removed the previous one (owner 2026-11-14), at most once a day
    remakes = Column(Integer, nullable=False, default=0, server_default="0")
    remade_at = Column(DateTime(timezone=True), nullable=True)


class AcrTariff(Base):
    """A price list for invoicing partners (docs/acronis/BILLING.md «Тарифы и счета»); `settings` is read only through
    services/acronis/invoicing.normalize."""
    __tablename__ = "acr_tariffs"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False, unique=True)
    settings = Column(JSONB, nullable=False, default=dict)
    is_default = Column(Boolean, nullable=False, default=False)
    updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AcrBillingPlan(Base):
    """How one partner / customer is billed: a tariff, or its own settings (`custom`, a whole tariff)."""
    __tablename__ = "acr_billing_plans"

    id = Column(Integer, primary_key=True)
    tenant_path = Column(String(500), nullable=False, unique=True)
    tenant_name = Column(String(255), nullable=False)
    tariff_id = Column(Integer, ForeignKey("acr_tariffs.id", ondelete="SET NULL"), nullable=True)
    custom = Column(JSONB, nullable=True)
    enabled = Column(Boolean, nullable=False, default=True)
    bill_to = Column(String(255), nullable=True)             # the name on the invoice (default: the tenant name)
    notes = Column(Text, nullable=True)
    updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AcrInvoice(Base):
    """An invoice draft of a partner for a period — a frozen calculation (`data`: settings, lines, totals) that can be
    edited by hand. One per tenant and period."""
    __tablename__ = "acr_invoices"
    __table_args__ = (UniqueConstraint("tenant_path", "period_from", "period_to", name="uq_acr_invoice_period"),)

    id = Column(Integer, primary_key=True)
    tenant_path = Column(String(500), nullable=False, index=True)
    tenant_name = Column(String(255), nullable=False)
    period_from = Column(Date, nullable=False)
    period_to = Column(Date, nullable=False)
    currency = Column(String(3), nullable=False)
    data = Column(JSONB, nullable=False, default=dict)
    net = Column(Float, nullable=False, default=0)
    vat = Column(Float, nullable=False, default=0)
    total = Column(Float, nullable=False, default=0)
    status = Column(String(20), nullable=False, default="draft")    # draft | approved | sent | cancelled
    notes = Column(Text, nullable=True)
    created_by = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ---------- finance: what each customer / partner costs us and pays (services/acronis/finance.py, docs/acronis/FINANCE.md) ----------

class AcrPriceList(Base):
    """One uploaded price list, kept as a version: `cost` = Acronis's price list (each SKU at every commitment tier,
    `tiers` = the tiers with their monthly thresholds); `sale` = our price to customers and partners (one per SKU — the
    «Unit cost» of Acronis's Billing report). A month is priced by the version with the latest `effective_month` ≤ it."""
    __tablename__ = "acr_price_lists"
    __table_args__ = (UniqueConstraint("kind", "effective_month", name="uq_acr_price_list_month"),)

    id = Column(Integer, primary_key=True)
    kind = Column(String(10), nullable=False)                 # cost | sale
    effective_month = Column(Date, nullable=False)            # the first day of the month it applies from
    filename = Column(String(255), nullable=True)
    tiers = Column(JSONB, nullable=False, default=list)       # cost: [{key: "C7", label, threshold}]
    items = Column(JSONB, nullable=False, default=dict)       # cost: {sku: {name, dc_group, prices: {C7: …}}}; sale: {sku: {name, price}}
    rows = Column(Integer, nullable=False, default=0)
    uploaded_by = Column(String(255), nullable=True)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())


class AcrPriceItem(Base):
    """The current price of a SKU: Acronis's prices per tier (from the latest cost list) and our sale price."""
    __tablename__ = "acr_price_items"

    sku = Column(String(40), primary_key=True)
    name = Column(String(300), nullable=True)
    dc_group = Column(String(20), nullable=True)              # G1 | G2 | All
    category = Column(String(120), nullable=True)             # «Backup», «Disaster Recovery», …
    model = Column(String(20), nullable=True)                 # WL | GB | solution | bundle | other
    prices = Column(JSONB, nullable=False, default=dict)      # {C7: 1.5, C8: 1.47}
    in_cost_list = Column(Boolean, nullable=False, default=False)   # in the latest uploaded Acronis price list
    sale_price = Column(Float, nullable=True)
    sale_source = Column(String(20), nullable=True)           # file | manual
    sale_updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AcrFinanceSettings(Base):
    """One row (id=1): the commitment tier we are on now and the options of the profitability page."""
    __tablename__ = "acr_finance_settings"

    id = Column(Integer, primary_key=True)
    settings = Column(JSONB, nullable=False, default=dict)    # {tier: "C7", no_backup_days: 7}
    updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
