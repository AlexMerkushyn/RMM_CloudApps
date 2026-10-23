"""
C-Data — the Microsoft CSP marketplace we buy licences from (docs/cdata/). Our reseller account is LIVE: reading is
free; every change (a purchase, a quantity, a termination, prices, credit…) goes only through services/cdata/ops.py —
a person's click, its own permission, the safety switch `cdata_settings.writes_enabled` (off by default, Creator only),
a reason, a confirmation, the audit and cdata_operations.

cdata_settings      one row: the API address, user, password (Fernet), the safety switch, sync intervals, alert rules
cdata_customers     our customers in C-Data (Company accounts) — the card, cleaned (no bank details)
cdata_links         a C-Data customer ↔ a portal company (one-to-one, chosen by a person)
cdata_subscriptions every subscription of every customer (licences, the Microsoft tenant, add-ons) with dates and prices
cdata_invoices      the invoice of a customer for a month (closed / preview) with its lines
cdata_catalog       the services of our marketplaces with their prices (purchase, MSRP, ours)
cdata_cache         small read-only lists (marketplaces, reports, roles, credit orders, users…) by key
cdata_operations    every change a person asked for: what, why, the request (without secrets), the answer, the result
cdata_requests      every call to C-Data (method, read / write, status, time, size) — never the password or the token
cdata_activity      everything done in the module and by whom (services/cdata/activity.py) — every request, the system's own steps
cdata_changes       what changed in the account between two reads (services/cdata/changes.py) — and whether a portal
                    operation explains it («outside» = someone changed it elsewhere: the bell and an e-mail)
"""
from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models.base import Base


class CdSettings(Base):
    __tablename__ = "cdata_settings"

    id = Column(Integer, primary_key=True)
    base_url = Column(String(255), nullable=True)
    username = Column(String(255), nullable=True)
    password_enc = Column(LargeBinary, nullable=True)
    sync_enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    # the safety switch: no change reaches C-Data while it is off (ops.py refuses before any request)
    writes_enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    writes_changed_at = Column(DateTime(timezone=True), nullable=True)
    writes_changed_by = Column(String(255), nullable=True)
    options = Column(JSONB, nullable=False, default=dict, server_default="{}")     # intervals, alerts (store.normalize)
    reseller_id = Column(BigInteger, nullable=True)
    reseller_name = Column(String(255), nullable=True)
    last_check_at = Column(DateTime(timezone=True), nullable=True)
    last_check_ok = Column(Boolean, nullable=True)
    last_error = Column(Text, nullable=True)
    last_sync = Column(JSONB, nullable=False, default=dict, server_default="{}")   # per part: at, ok, counts, error
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class CdCustomer(Base):
    __tablename__ = "cdata_customers"

    account_id = Column(BigInteger, primary_key=True)
    name = Column(String(255), nullable=False, default="")
    vat_id = Column(String(64), nullable=True, index=True)
    numeric_id = Column(String(64), nullable=True)
    domains = Column(JSONB, nullable=False, default=list, server_default="[]")
    tenant_id = Column(String(64), nullable=True, index=True)        # the Microsoft tenant (from its tenant subscription)
    state = Column(String(20), nullable=True)
    email = Column(String(255), nullable=True)
    city = Column(String(120), nullable=True)
    currency = Column(String(8), nullable=True)
    credit = Column(JSONB, nullable=False, default=dict, server_default="{}")      # GetCreditLimit (no own company)
    data = Column(JSONB, nullable=False, default=dict, server_default="{}")        # the whole card, cleaned
    synced_at = Column(DateTime(timezone=True), nullable=True)
    removed_at = Column(DateTime(timezone=True), nullable=True)


class CdLink(Base):
    __tablename__ = "cdata_links"

    account_id = Column(BigInteger, ForeignKey("cdata_customers.account_id", ondelete="CASCADE"), primary_key=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, unique=True)
    linked_by = Column(String(255), nullable=True)
    linked_at = Column(DateTime(timezone=True), server_default=func.now())


class CdSubscription(Base):
    __tablename__ = "cdata_subscriptions"

    account_id = Column(BigInteger, primary_key=True)
    customer_id = Column(BigInteger, nullable=False, index=True)      # CompanyAccountId
    parent_id = Column(BigInteger, nullable=True)
    dependency_id = Column(BigInteger, nullable=True, index=True)     # the tenant subscription a licence hangs on
    service_name = Column(String(255), nullable=False, default="")
    display_name = Column(String(255), nullable=True)
    vendor = Column(String(120), nullable=True)
    kind = Column(String(20), nullable=False, default="licence")      # tenant | licence | addon | other
    state = Column(String(20), nullable=True)                         # Active | Terminated
    provisioning = Column(String(40), nullable=True)                  # Completed | Failed | InProgress…
    error = Column(Text, nullable=True)
    quantity = Column(Integer, nullable=True)
    billing_type = Column(String(120), nullable=True)
    offer_id = Column(String(120), nullable=True)
    tenant_id = Column(String(64), nullable=True, index=True)
    ocp_id = Column(String(64), nullable=True, index=True)            # the subscription at Microsoft (commerce id)
    billing_start = Column(DateTime(timezone=True), nullable=True)
    contract_end = Column(DateTime(timezone=True), nullable=True)
    price_protection_end = Column(DateTime(timezone=True), nullable=True)
    grace_end = Column(DateTime(timezone=True), nullable=True)
    full_refund_end = Column(DateTime(timezone=True), nullable=True)
    scheduled_termination = Column(DateTime(timezone=True), nullable=True)
    end_action = Column(String(20), nullable=True)                    # AdvancePeriodEndAction: Renew | Terminate
    commitment_months = Column(Integer, nullable=True)
    currency = Column(String(8), nullable=True)
    unit_cost = Column(Numeric(14, 4), nullable=True)
    unit_price = Column(Numeric(14, 4), nullable=True)
    unit_msrp = Column(Numeric(14, 4), nullable=True)
    data = Column(JSONB, nullable=False, default=dict, server_default="{}")        # fields + priceable items, cleaned
    synced_at = Column(DateTime(timezone=True), nullable=True)
    removed_at = Column(DateTime(timezone=True), nullable=True)


class CdInvoice(Base):
    __tablename__ = "cdata_invoices"

    id = Column(Integer, primary_key=True)
    period = Column(String(7), nullable=False, index=True)            # YYYY-MM
    kind = Column(String(10), nullable=False, default="closed")       # closed | preview
    customer_id = Column(BigInteger, nullable=False, index=True)
    customer_name = Column(String(255), nullable=True)
    invoice_number = Column(String(64), nullable=True)
    currency = Column(String(8), nullable=True)
    cost = Column(Numeric(14, 2), nullable=False, default=0)
    sales = Column(Numeric(14, 2), nullable=False, default=0)
    lines = Column(JSONB, nullable=False, default=list, server_default="[]")
    fetched_at = Column(DateTime(timezone=True), server_default=func.now())


class CdCatalogItem(Base):
    __tablename__ = "cdata_catalog"

    id = Column(Integer, primary_key=True)
    marketplace_id = Column(BigInteger, nullable=False, index=True)
    product_name = Column(String(255), nullable=False, index=True)
    display_name = Column(String(255), nullable=True)
    vendor = Column(String(120), nullable=True)
    status = Column(String(20), nullable=True)
    charges = Column(JSONB, nullable=False, default=list, server_default="[]")
    fetched_at = Column(DateTime(timezone=True), server_default=func.now())


class CdCache(Base):
    __tablename__ = "cdata_cache"

    key = Column(String(120), primary_key=True)
    value = Column(JSONB, nullable=False, default=dict, server_default="{}")
    fetched_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CdOperation(Base):
    __tablename__ = "cdata_operations"

    id = Column(Integer, primary_key=True)
    kind = Column(String(40), nullable=False)                         # ops.OPERATIONS key
    method = Column(String(60), nullable=False)
    target_id = Column(BigInteger, nullable=True, index=True)         # the account it changes
    customer_id = Column(BigInteger, nullable=True, index=True)
    summary = Column(Text, nullable=False, default="")                # Hebrew: what it does
    reason = Column(Text, nullable=True)
    request = Column(JSONB, nullable=False, default=dict, server_default="{}")     # cleaned
    response = Column(JSONB, nullable=True)
    before = Column(JSONB, nullable=True)
    status = Column(String(20), nullable=False, default="pending")   # pending | done | failed | refused
    error = Column(Text, nullable=True)
    user_id = Column(UUID(as_uuid=True), nullable=True)
    user_name = Column(String(255), nullable=True)
    ip = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class CdRequest(Base):
    __tablename__ = "cdata_requests"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    method = Column(String(60), nullable=False)
    write = Column(Boolean, nullable=False, default=False)
    status = Column(Integer, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    size = Column(Integer, nullable=True)
    error = Column(Text, nullable=True)
    source = Column(String(30), nullable=True)                        # sync | live | operation | check
    user_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class CdAlertLog(Base):
    __tablename__ = "cdata_alert_log"

    id = Column(Integer, primary_key=True)
    key = Column(String(255), nullable=False, unique=True)            # kind:subscription:date — sent once
    sent_at = Column(DateTime(timezone=True), server_default=func.now())


class CdChange(Base):
    __tablename__ = "cdata_changes"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    entity = Column(String(20), nullable=False)                       # subscription | customer
    account_id = Column(BigInteger, nullable=False, index=True)       # the subscription / the customer
    customer_id = Column(BigInteger, nullable=True, index=True)
    name = Column(String(255), nullable=True)                         # the product / the customer at the time
    customer_name = Column(String(255), nullable=True)
    event = Column(String(20), nullable=False)                        # new | changed | removed | returned
    changes = Column(JSONB, nullable=False, default=list, server_default="[]")    # [{field, old, new, how}]
    source = Column(String(20), nullable=False, index=True)           # portal | outside | auto
    operation_id = Column(Integer, nullable=True)                     # the portal operation that explains it
    detected_by = Column(String(20), nullable=False, default="sync")  # sync | operation
    reviewed_at = Column(DateTime(timezone=True), nullable=True)      # «outside»: a person looked at it
    reviewed_by = Column(String(255), nullable=True)
    review_note = Column(Text, nullable=True)


class CdActivity(Base):
    __tablename__ = "cdata_activity"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    user_id = Column(UUID(as_uuid=True), nullable=True)
    user_name = Column(String(255), nullable=True, index=True)        # «מערכת» for the schedule / e-mails
    ip = Column(String(64), nullable=True)
    category = Column(String(20), nullable=False, index=True)         # view | live | preview | change | export | settings | link | review | system
    action = Column(String(255), nullable=False)                      # Hebrew: what was done
    target = Column(String(255), nullable=True)                       # on what: the subscription / customer / company by name
    detail = Column(Text, nullable=True)                              # a summary, a report name, query values, the refusal
    method = Column(String(10), nullable=True)
    path = Column(String(255), nullable=True)                         # the route template (/cdata/subscriptions/{account_id})
    status = Column(Integer, nullable=True)                           # HTTP status (403 = refused for lack of permission)
    duration_ms = Column(Integer, nullable=True)
