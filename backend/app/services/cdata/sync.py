"""
Reading C-Data into our copy (cdata_*) — only READ_METHODS, in Celery (tasks/cdata_tasks.py). Three parts, each on its
own interval (store.normalize):
  customers   GetReseller → GetCompanies → GetSubscriptions per customer (the tenant id comes from its tenant subscription)
  invoices    the closed month, the preview of the current one, closed months back (each once — they never change),
              credit limits of the customers, credit orders waiting for approval
  catalog     marketplaces and their prices (≈2 MB), the report list, the security roles, our users, and Microsoft's public
              list of what each licence includes (plans.py — download.microsoft.com, not C-Data)
A customer / subscription missing from a list is marked removed (removed_at), never deleted; a list much shorter than
the last one marks nothing (SHRINK_GUARD) until the same short list comes twice in a row. Every difference against the
copy is written to cdata_changes (services/cdata/changes.py — not on the very first read).
"""
import logging
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cdata import CdCache, CdCatalogItem, CdCustomer, CdInvoice, CdSettings, CdSubscription
from app.services.cdata import changes
from app.services.cdata.client import CdClient, CdError
from app.services.cdata.sanitize import clean, fields_dict

log = logging.getLogger(__name__)
SHRINK_GUARD = 0.5
TENANT_HINT = "organizationtenant"


def _now():
    return datetime.now(timezone.utc)


def ts(v) -> Optional[datetime]:
    if not v or not isinstance(v, str) or v.startswith("0001"):
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _int(v) -> Optional[int]:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _dec(v) -> Optional[Decimal]:
    try:
        return None if v is None else Decimal(str(v))
    except Exception:
        return None


async def cache_put(db: AsyncSession, key: str, value) -> None:
    row = await db.get(CdCache, key)
    if row is None:
        db.add(CdCache(key=key, value=clean(value), fetched_at=_now()))
    else:
        row.value, row.fetched_at = clean(value), _now()


async def cache_get(db: AsyncSession, key: str, default=None):
    row = await db.get(CdCache, key)
    return row.value if row else default


def kind_of(s: dict, fields: dict) -> str:
    name = (s.get("ServiceName") or "").lower()
    if TENANT_HINT in name or ("Primarydomainname" in fields and "Quantity" not in fields):
        return "tenant"
    if (s.get("ParentType") or "").lower() == "product" and not s.get("DependencyAccountId"):
        return "addon"
    return "licence" if "Quantity" in fields else "other"


def apply_subscription(row: CdSubscription, s: dict) -> None:
    f = fields_dict(s.get("Fields"))
    price = next((p for p in s.get("PriceableItems") or [] if p.get("IsUDRCField")), None) or (s.get("PriceableItems") or [None])[0] or {}
    row.customer_id = s.get("CompanyAccountId") or row.customer_id or s.get("ParentAccountId")
    row.parent_id = s.get("ParentAccountId")
    row.dependency_id = _int(s.get("DependencyAccountId"))
    row.service_name = s.get("ServiceName") or ""
    row.display_name = s.get("ServiceDisplayName") or f.get("SubscriptionName")
    row.vendor = s.get("VendorDisplayName")
    row.kind = kind_of(s, f)
    row.state = s.get("AccountState")
    row.provisioning = s.get("ProvisioningStatus") or s.get("Status")
    row.error = s.get("ErrorDetails") or None
    row.quantity = _int(f.get("Quantity"))
    row.billing_type = f.get("BillingType")
    row.offer_id = f.get("OfferId")
    row.tenant_id = (f.get("MicrosoftTenantId") or "").lower() or None
    row.ocp_id = (str(f.get("OcpSubscriptionId") or s.get("VendorReferenceId") or "")).lower() or None
    row.billing_start, row.contract_end = ts(s.get("BillingStartDate")), ts(s.get("ContractEndDate"))
    row.price_protection_end, row.grace_end = ts(s.get("PriceProtectionEndDate")), ts(s.get("GracePeriodEndDate"))
    row.full_refund_end, row.scheduled_termination = ts(s.get("FullRefundEndDate")), ts(s.get("ScheduledTerminationDate"))
    row.end_action = s.get("AdvancePeriodEndAction")
    row.commitment_months = _int(price.get("CommitementPeriodInMonths"))
    row.currency = price.get("Currency")
    row.unit_cost, row.unit_price, row.unit_msrp = _dec(price.get("PurchasePrice")), _dec(price.get("SalesPrice")), _dec(price.get("SuggestedRetailPrice"))
    row.data = clean({"fields": f, "priceable_items": s.get("PriceableItems") or [], "addons": s.get("Addons") or [],
                      "renew_configured": s.get("HasRenewActionValuesConfigured"), "purchase_order": s.get("PurchaseOrderNumber"),
                      "contract_id": s.get("ContractId"), "quote_id": s.get("QuoteId"), "po_commitment": s.get("PurchaseOrderCommitment"),
                      "dependency_service": s.get("DependencyServiceName"), "parent_type": s.get("ParentType"),
                      "raw": {k: v for k, v in s.items() if k not in ("Fields", "PriceableItems", "Addons")}})        # «כל השדות» of the drawer
    row.synced_at, row.removed_at = _now(), None


async def store_subscriptions(db: AsyncSession, customer_id: int, subs: list, tracker: Optional[changes.Tracker] = None,
                              customer_name: Optional[str] = None) -> dict:
    existing = {r.account_id: r for r in (await db.execute(select(CdSubscription).where(CdSubscription.customer_id == customer_id))).scalars()}
    seen = set()
    for s in subs or []:
        aid = _int(s.get("AccountId"))
        if not aid:
            continue
        row = existing.get(aid) or await db.get(CdSubscription, aid)
        before, since, was_removed = None, None, False
        if row is None:
            row = CdSubscription(account_id=aid, customer_id=customer_id)
            db.add(row)
        else:
            before, since, was_removed = changes.sub_snapshot(row), row.synced_at, row.removed_at is not None
        apply_subscription(row, s)
        row.customer_id = customer_id
        if tracker:
            tracker.subscription(row, before, since, customer_name, was_removed)
        seen.add(aid)
    gone = 0
    for aid, row in existing.items():
        if aid not in seen and row.removed_at is None:
            if tracker:
                tracker.subscription_removed(row, row.synced_at, customer_name)
            row.removed_at, gone = _now(), gone + 1
    return {"subscriptions": len(seen), "removed": gone}


def apply_customer(cust: CdCustomer, c: dict) -> None:
    cust.name = c.get("CompanyName") or ""
    cust.vat_id = (c.get("VATID") or "").strip() or None
    cust.numeric_id = str(c.get("NumericId") or c.get("CustomerId") or "") or None
    cust.domains = [d.lower() for d in c.get("Domain") or [] if d]
    cust.state, cust.email, cust.city, cust.currency = c.get("AccountState"), c.get("Email"), c.get("City"), c.get("Currency")
    cust.data = clean(c)                                       # never the bank details
    cust.synced_at, cust.removed_at = _now(), None


async def sync_customers(db: AsyncSession, client: CdClient, row: CdSettings) -> dict:
    res = await client.read("GetReseller", {})
    me = (res[0] if isinstance(res, list) and res else res) or {}
    rid = _int(me.get("AccountId"))
    if not rid:
        raise CdError("C-Data לא החזיר את חשבון המשווק")
    row.reseller_id, row.reseller_name = rid, me.get("CompanyName")
    await cache_put(db, "reseller", me)
    companies = await client.read("GetCompanies", {"parentAccountId": rid}) or []
    existing = {c.account_id: c for c in (await db.execute(select(CdCustomer))).scalars()}
    active_before = sum(1 for c in existing.values() if c.removed_at is None)
    # the very first read is the starting point — nothing to compare with
    tracker = await changes.Tracker.load(db, min((c.synced_at for c in existing.values() if c.synced_at), default=None)) if existing else None
    guard = bool(active_before and len(companies) < SHRINK_GUARD * active_before)
    if guard and await cache_get(db, "customers_short") == len(companies):
        guard = False                                          # the same short list twice in a row — it is real
    await cache_put(db, "customers_short", len(companies) if guard else -1)
    seen, counts = set(), {"customers": 0, "subscriptions": 0, "removed": 0, "errors": 0}
    for c in companies:
        aid = _int(c.get("AccountId"))
        if not aid:
            continue
        cust = existing.get(aid)
        before, since, was_removed = None, None, False
        if cust is None:
            cust = CdCustomer(account_id=aid)
            db.add(cust)
        else:
            before, since, was_removed = changes.cust_snapshot(cust), cust.synced_at, cust.removed_at is not None
        apply_customer(cust, c)
        if tracker:
            tracker.customer(cust, before, since, was_removed)
        seen.add(aid)
        counts["customers"] += 1
        try:
            subs = await client.read("GetSubscriptions", {"parentAccountId": aid}) or []
        except CdError as e:
            counts["errors"] += 1
            log.warning("cdata subscriptions of %s: %s", aid, e)
            continue
        r = await store_subscriptions(db, aid, subs, tracker, cust.name)
        counts["subscriptions"] += r["subscriptions"]
        counts["removed"] += r["removed"]
        tenant = next((fields_dict(s.get("Fields")).get("MicrosoftTenantId") for s in subs
                       if TENANT_HINT in (s.get("ServiceName") or "").lower() and s.get("AccountState") == "Active"), None)
        cust.tenant_id = (tenant or "").lower() or cust.tenant_id
        await db.flush()
    if not guard:
        for aid, cust in existing.items():
            if aid not in seen and cust.removed_at is None:
                if tracker:
                    tracker.customer_removed(cust, cust.synced_at)
                cust.removed_at = _now()
                counts["removed"] += 1
    counts["guard"] = bool(guard)
    counts["changes"], counts["outside"] = (tracker.added, tracker.outside) if tracker else (0, 0)
    return counts


def _period(interval: str) -> Optional[str]:
    """«09/2026» → «2026-09»."""
    try:
        m, y = (interval or "").split("/")
        return f"{int(y):04d}-{int(m):02d}"
    except ValueError:
        return None


async def store_invoices(db: AsyncSession, invoices: list, kind: str) -> int:
    n = 0
    for inv in invoices or []:
        period = _period(inv.get("BillingInterval"))
        cid = _int(inv.get("CompanyAccountId"))
        if not period or not cid:
            continue
        lines = clean(inv.get("Charges") or [])
        row = (await db.execute(select(CdInvoice).where(CdInvoice.period == period, CdInvoice.kind == kind, CdInvoice.customer_id == cid))).scalars().first()
        if row is None:
            row = CdInvoice(period=period, kind=kind, customer_id=cid)
            db.add(row)
        row.customer_name, row.invoice_number = inv.get("CompanyName"), inv.get("InvoiceNumber")
        row.currency = next((ln.get("Currency") for ln in lines if ln.get("Currency")), None)
        row.cost = sum((_dec(ln.get("Costs")) or 0) for ln in lines)
        row.sales = sum((_dec(ln.get("SalesPrice")) or 0) for ln in lines)
        row.lines, row.fetched_at = lines, _now()
        n += 1
    return n


def months_back(n: int, today: Optional[date] = None) -> list[tuple[int, int]]:
    """The n closed months before this one, newest first."""
    d = today or date.today()
    y, m = d.year, d.month
    out = []
    for _ in range(n):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        out.append((y, m))
    return out


async def sync_invoices(db: AsyncSession, client: CdClient, row: CdSettings, history_months: int) -> dict:
    counts = {"closed": 0, "preview": 0, "history": 0, "credit": 0}
    counts["closed"] = await store_invoices(db, await client.read("GetLatestInvoices", {}) or [], "closed")
    await db.execute(delete(CdInvoice).where(CdInvoice.kind == "preview"))
    counts["preview"] = await store_invoices(db, await client.read("GetPreviewInvoices", {}) or [], "preview")
    have = set((await db.execute(select(CdInvoice.period).where(CdInvoice.kind == "closed").distinct())).scalars())
    for y, m in months_back(history_months):
        if f"{y:04d}-{m:02d}" in have:
            continue
        try:
            got = await client.read("GetLatestInvoicesForPeriod", {"year": y, "month": m}) or []
        except CdError as e:
            log.info("cdata invoices %s-%s: %s", y, m, e)
            continue
        counts["history"] += await store_invoices(db, got, "closed")
    last = ((row.last_sync or {}).get("invoices") or {}).get("at")
    tracker = await changes.Tracker.load(db, ts(last))
    for cust in (await db.execute(select(CdCustomer).where(CdCustomer.removed_at.is_(None)))).scalars():
        try:
            before = changes.cust_snapshot(cust) if cust.credit else None          # never read before: nothing to compare
            cust.credit = clean(await client.read("GetCreditLimit", {"accountId": cust.account_id}) or {})
            if before:
                tracker.customer(cust, before, ts(last))
            counts["credit"] += 1
        except CdError:
            pass
    counts["changes"], counts["outside"] = tracker.added, tracker.outside
    await cache_put(db, "credit_orders", await client.read("ListCreditCheckOrdersForApproval", {}) or [])
    return counts


async def store_marketplace(db: AsyncSession, client: CdClient, mid: int) -> int:
    """the prices of one marketplace replace its rows in cdata_catalog"""
    services = await client.read("GetMarketplaceServiceCharges", {"marketplaceId": mid}) or []
    await db.execute(delete(CdCatalogItem).where(CdCatalogItem.marketplace_id == mid))
    for s in services:
        db.add(CdCatalogItem(marketplace_id=mid, product_name=s.get("ServiceId") or "", display_name=s.get("DisplayName"),
                             vendor=s.get("VendorDisplayName"), status=s.get("Status"), charges=clean(s.get("Charges") or []), fetched_at=_now()))
    return len(services)


async def refresh_marketplaces(db: AsyncSession, client: CdClient, mid: Optional[int] = None) -> None:
    """after a marketplace operation: the list, and the prices of that marketplace (a deleted one loses its rows)"""
    mps = await client.read("GetMarketplaces", {}) or []
    await cache_put(db, "marketplaces", mps)
    ids = {_int(m.get("Id")) for m in mps}
    if mid and mid in ids:
        await store_marketplace(db, client, mid)
    elif mid:
        await db.execute(delete(CdCatalogItem).where(CdCatalogItem.marketplace_id == mid))


async def sync_catalog(db: AsyncSession, client: CdClient, row: CdSettings) -> dict:
    mps = await client.read("GetMarketplaces", {}) or []
    await cache_put(db, "marketplaces", mps)
    n = 0
    for mp in mps:
        mid = _int(mp.get("Id"))
        if not mid:
            continue
        n += await store_marketplace(db, client, mid)
    await cache_put(db, "reports", await client.read("GetReports", {}) or [])
    try:
        await cache_put(db, "roles", await client.read("GetSecurityRoles", {}) or [])
    except CdError:
        pass
    me = await client.read("GetCompany", {})
    me = (me[0] if isinstance(me, list) and me else me) or {}
    if me.get("AccountId"):
        await cache_put(db, "own_users", await client.read("GetUsers", {"companyAccountId": me["AccountId"]}) or [])
    out = {"marketplaces": len(mps), "services": n}
    # what each licence includes — Microsoft's public list, not C-Data (services/cdata/plans.py); a failure keeps the last one
    from app.services.cdata import plans
    try:
        out["ms_products"] = await plans.refresh(db)
    except Exception as e:
        out["ms_products_error"] = str(e)[:200]
    return out
