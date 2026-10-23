"""
C-Data — Microsoft licences (docs/cdata/README.md). Screens read our copy (cdata_*); a few details are read live on
request (only READ_METHODS). Every change goes through POST /cdata/ops/{kind}/preview → /execute (services/cdata/ops.py:
the safety switch, the permission of the operation, a reason, the confirmation, the log, an e-mail).

GET  /cdata/settings | PUT | POST /settings/check | PUT /settings/writes (Creator)    cdata.settings
POST /cdata/sync  GET /cdata/sync/status  GET /cdata/requests                          cdata.settings
GET  /cdata/overview  /alerts  /customers  /customers/{id}  /customers/{id}/live       cdata.view
PUT|DELETE /cdata/customers/{id}/link  POST /cdata/links/accept                        cdata.settings write
GET  /cdata/subscriptions  /subscriptions/{id}  /subscriptions/{id}/enum  /upgrade-fields   cdata.view
GET  /cdata/invoices  /invoices/periods  /invoices/export.xlsx  /aggregation           cdata.view
GET  /cdata/catalog  /catalog/info  /marketplaces  /marketplaces/{id}/available|services   cdata.view
GET  /cdata/purchase/products  /purchase/form  POST /purchase/enum  /purchase/validate  cdata.view
GET  /cdata/reports  POST /reports/run  /reports/export.xlsx  GET /product-accounts      cdata.view
GET  /cdata/admin/credit-orders  /admin/roles  /admin/users  /reseller                  cdata.view
GET  /cdata/operations  /changes  /unused                                                cdata.view
GET  /cdata/plans                                                                        portfolio.licenses | cdata.view
GET  /cdata/activity                                                                     cdata.settings
Every request is written to cdata_activity by the router's dependency (services/cdata/activity.track).
POST /cdata/changes/review                                                               cdata.orders | customers | admin | settings write
POST /cdata/ops/{kind}/preview  /ops/{kind}/execute                                      cdata.orders | customers | admin write
GET  /cdata/company/{company_id}                                                         portfolio.licenses | cdata.view
"""
import io
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, require_superuser
from app.models.cdata import CdActivity, CdCatalogItem, CdChange, CdCustomer, CdInvoice, CdLink, CdOperation, CdRequest, CdSubscription
from app.models.company import Company
from app.models.user import User
from app.services.cdata import activity as cd_activity, alerts as cd_alerts, changes as cd_changes, links as cd_links, ops, plans as cd_plans, reconcile, store, sync
from app.services.cdata.client import CdError, clean_base
from app.services.cdata.sanitize import clean
from app.utils.audit_logger import log_audit_event

# every request of the module is written to cdata_activity — who, what, on what, the result (services/cdata/activity.py)
router = APIRouter(prefix="/cdata", tags=["cdata"], dependencies=[Depends(cd_activity.track)])
view = check_permission("cdata.view", "read")
settings_read = check_permission("cdata.settings", "read")
settings_write = check_permission("cdata.settings", "write")
any_change = check_any_permission(["cdata.orders", "cdata.customers", "cdata.admin"], "write")
reviewer = check_any_permission(["cdata.orders", "cdata.customers", "cdata.admin", "cdata.settings"], "write")
portfolio = check_any_permission(["portfolio.licenses", "cdata.view"], "read")


def _iso(v):
    return v.isoformat() if v else None


def _f(v):
    return float(v) if v is not None else None


def _fail(e: CdError):
    return HTTPException(status_code=502, detail=f"C-Data: {e}")


@asynccontextmanager
async def live(db: AsyncSession, user: User, source: str = "live"):
    row = await store.get_or_create(db)
    if not store.configured(row):
        raise HTTPException(status_code=409, detail="החיבור ל-C-Data לא הוגדר (ניהול ← מודולים ← C-Data)")
    client = store.build_client(row, source, user.username)
    try:
        yield client
    except CdError as e:
        raise _fail(e)
    finally:
        await client.close()


# ---------- settings ----------

def _settings_out(row) -> dict:
    return {"base_url": row.base_url, "username": row.username, "password_set": bool(row.password_enc), "sync_enabled": row.sync_enabled,
            "writes_enabled": row.writes_enabled, "writes_changed_at": _iso(row.writes_changed_at), "writes_changed_by": row.writes_changed_by,
            "options": store.normalize(row.options), "reseller_id": row.reseller_id, "reseller_name": row.reseller_name,
            "last_check_at": _iso(row.last_check_at), "last_check_ok": row.last_check_ok, "last_error": row.last_error,
            "last_sync": row.last_sync or {}, "updated_at": _iso(row.updated_at), "updated_by": row.updated_by, "configured": store.configured(row)}


class SettingsIn(BaseModel):
    base_url: str = Field("", max_length=255)
    username: str = Field("", max_length=255)
    password: Optional[str] = Field(None, max_length=255)      # empty / None = keep the stored one
    sync_enabled: bool = False
    options: dict = {}


@router.get("/settings")
async def get_settings(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    return _settings_out(await store.get_or_create(db))


@router.put("/settings")
async def save_settings(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    from app.core.security import encrypt_password
    row = await store.get_or_create(db)
    try:
        row.base_url = clean_base(body.base_url) if body.base_url.strip() else None
    except CdError as e:
        raise HTTPException(status_code=422, detail=str(e))
    row.username = body.username.strip() or None
    if body.password:
        row.password_enc = encrypt_password(body.password)
    row.sync_enabled = body.sync_enabled
    row.options = store.normalize(body.options)
    row.updated_by = user.username
    await db.commit()
    await db.refresh(row)                                       # updated_at is set by the database
    request.state.cd_detail = f"סנכרון אוטומטי: {'פעיל' if row.sync_enabled else 'כבוי'}" + (" · נשמרה סיסמה חדשה" if body.password else "")
    await log_audit_event(user_id=user.id, user_name=user.username, action="CDATA_SETTINGS", module="cdata", status=200, ip_address=client_ip(request),
                          details={"base_url": row.base_url, "username": row.username, "password_changed": bool(body.password), "sync_enabled": row.sync_enabled})
    return _settings_out(row)


class CheckIn(BaseModel):
    base_url: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None


@router.post("/settings/check")
async def check_settings(body: CheckIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """Signs in and reads the reseller card (GetSessionToken + PingPong + GetReseller) — nothing else."""
    row = await store.get_or_create(db)
    try:
        client = store.build_client(row, "check", user.username, base_url=body.base_url or None, username=body.username or None, password=body.password or None)
    except CdError as e:
        raise HTTPException(status_code=422, detail=str(e))
    ok, err, me = False, None, {}
    try:
        await client.read("PingPong", {})
        res = await client.read("GetReseller", {})
        me = (res[0] if isinstance(res, list) and res else res) or {}
        ok = True
    except CdError as e:
        err = str(e)
    finally:
        await client.close()
    if not (body.base_url or body.username or body.password):
        row.last_check_at, row.last_check_ok, row.last_error = datetime.now(timezone.utc), ok, err
        if ok:
            row.reseller_id, row.reseller_name = me.get("AccountId"), me.get("CompanyName")
        await db.commit()
    request.state.cd_detail = f"תקין — {me.get('CompanyName')}" if ok else f"נכשל: {err}"
    await log_audit_event(user_id=user.id, user_name=user.username, action="CDATA_CHECK", module="cdata", status=200 if ok else 502,
                          ip_address=client_ip(request), details={"ok": ok, "error": err})
    return {"ok": ok, "error": err, "reseller": me.get("CompanyName"), "reseller_id": me.get("AccountId"), "currency": me.get("Currency")}


class WritesIn(BaseModel):
    enabled: bool
    confirm: str = ""


@router.put("/settings/writes")
async def set_writes(body: WritesIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """The safety switch — Creator only; turning it on needs the word «מאשר»."""
    row = await store.get_or_create(db)
    if body.enabled and body.confirm.strip() != "מאשר":
        raise HTTPException(status_code=422, detail="כדי להפעיל שינויים בחשבון החי הקלידו «מאשר»")
    row.writes_enabled = body.enabled
    row.writes_changed_at, row.writes_changed_by = datetime.now(timezone.utc), user.username
    await db.commit()
    await db.refresh(row)
    request.state.cd_detail = "הופעל — שינויים בחשבון החי מותרים" if body.enabled else "כובה — שינויים בחשבון החי חסומים"
    await log_audit_event(user_id=user.id, user_name=user.username, action="CDATA_WRITES_ON" if body.enabled else "CDATA_WRITES_OFF", module="cdata",
                          status=200, ip_address=client_ip(request), details={})
    return _settings_out(row)


class SyncIn(BaseModel):
    part: Optional[str] = None


@router.post("/sync")
async def sync_now(body: SyncIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    from app.tasks.cdata_tasks import cdata_sync_now, is_running
    if not store.configured(await store.get_or_create(db)):
        raise HTTPException(status_code=409, detail="קודם מגדירים כתובת, משתמש וסיסמה")
    if is_running():
        raise HTTPException(status_code=409, detail="סנכרון כבר רץ")
    cdata_sync_now.delay(body.part, user.username)
    request.state.cd_detail = {"customers": "לקוחות ומנויים", "invoices": "חשבוניות", "catalog": "מחירון"}.get(body.part or "", "הכול")
    await log_audit_event(user_id=user.id, user_name=user.username, action="CDATA_SYNC", module="cdata", status=202, ip_address=client_ip(request),
                          details={"part": body.part})
    return {"queued": True}


@router.get("/sync/status")
async def sync_status(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    from app.tasks.cdata_tasks import is_running
    row = await store.get_or_create(db)
    return {"running": is_running(), "last_sync": row.last_sync or {}}


@router.get("/requests")
async def requests_log(limit: int = Query(200, ge=1, le=1000), db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    rows = (await db.execute(select(CdRequest).order_by(desc(CdRequest.id)).limit(limit))).scalars().all()
    return [{"id": r.id, "method": r.method, "write": r.write, "status": r.status, "duration_ms": r.duration_ms, "size": r.size, "error": r.error,
             "source": r.source, "user_name": r.user_name, "created_at": _iso(r.created_at)} for r in rows]


# ---------- overview / customers ----------

def _sub_out(s: CdSubscription, names: Optional[dict] = None) -> dict:
    margin = (s.unit_price - s.unit_cost) * (s.quantity or 0) if s.unit_price is not None and s.unit_cost is not None and s.quantity else None
    return {"account_id": s.account_id, "customer_id": s.customer_id, "customer": (names or {}).get(s.customer_id), "service_name": s.service_name,
            "display_name": s.display_name, "vendor": s.vendor, "kind": s.kind, "state": s.state, "provisioning": s.provisioning, "error": s.error,
            "quantity": s.quantity, "billing_type": s.billing_type, "offer_id": s.offer_id, "tenant_id": s.tenant_id, "dependency_id": s.dependency_id,
            "billing_start": _iso(s.billing_start), "contract_end": _iso(s.contract_end), "price_protection_end": _iso(s.price_protection_end),
            "grace_end": _iso(s.grace_end), "full_refund_end": _iso(s.full_refund_end), "scheduled_termination": _iso(s.scheduled_termination),
            "end_action": s.end_action, "commitment_months": s.commitment_months, "currency": s.currency, "unit_cost": _f(s.unit_cost),
            "unit_price": _f(s.unit_price), "unit_msrp": _f(s.unit_msrp), "monthly_margin": _f(margin),
            "removed_at": _iso(s.removed_at), "synced_at": _iso(s.synced_at)}


async def _names(db: AsyncSession) -> dict:
    return {c.account_id: c.name for c in (await db.execute(select(CdCustomer))).scalars()}


@router.get("/overview")
async def overview(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    row = await store.get_or_create(db)
    subs = (await db.execute(select(CdSubscription).where(CdSubscription.removed_at.is_(None), CdSubscription.state == "Active"))).scalars().all()
    lic = [s for s in subs if s.kind == "licence"]
    cur = next(iter(sorted({s.currency for s in lic if s.currency})), "USD")
    monthly_sales = sum((s.unit_price or 0) * (s.quantity or 0) for s in lic)
    monthly_cost = sum((s.unit_cost or 0) * (s.quantity or 0) for s in lic)
    last_closed = (await db.execute(select(CdInvoice.period).where(CdInvoice.kind == "closed").order_by(desc(CdInvoice.period)).limit(1))).scalar()
    inv = {}
    for kind, period in (("closed", last_closed), ("preview", None)):
        q = select(func.sum(CdInvoice.cost), func.sum(CdInvoice.sales), func.count(), func.max(CdInvoice.period)).where(CdInvoice.kind == kind)
        if period:
            q = q.where(CdInvoice.period == period)
        c, s_, n, p = (await db.execute(q)).one()
        inv[kind] = {"period": p, "cost": _f(c), "sales": _f(s_), "customers": n}
    linked = (await db.execute(select(func.count()).select_from(CdLink))).scalar() or 0
    customers = (await db.execute(select(func.count()).select_from(CdCustomer).where(CdCustomer.removed_at.is_(None)))).scalar() or 0
    al = await cd_alerts.compute(db)
    unused = await reconcile.unused_all(db)
    top = {}
    for s in lic:
        t = top.setdefault(s.display_name or s.service_name, {"name": s.display_name or s.service_name, "quantity": 0, "subscriptions": 0})
        t["quantity"] += s.quantity or 0
        t["subscriptions"] += 1
    return {"configured": store.configured(row), "writes_enabled": row.writes_enabled, "reseller": row.reseller_name, "last_sync": row.last_sync or {},
            "totals": {"customers": customers, "linked": linked, "subscriptions": len(lic), "licences": sum(s.quantity or 0 for s in lic),
                       "tenants": sum(1 for s in subs if s.kind == "tenant"), "currency": cur, "monthly_sales": _f(monthly_sales),
                       "monthly_cost": _f(monthly_cost), "monthly_margin": _f(monthly_sales - monthly_cost)},
            "invoices": inv, "alerts": al[:50], "alert_counts": {k: sum(1 for a in al if a["kind"] == k) for k in {a["kind"] for a in al}},
            "top_products": sorted(top.values(), key=lambda t: -t["quantity"])[:12],
            "unused": {**unused, "rows": unused["rows"][:50]}}


@router.get("/alerts")
async def alerts_list(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    return await cd_alerts.compute(db)


@router.get("/customers")
async def customers(include_removed: bool = False, db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    q = select(CdCustomer)
    if not include_removed:
        q = q.where(CdCustomer.removed_at.is_(None))
    rows = (await db.execute(q.order_by(CdCustomer.name))).scalars().all()
    links = await cd_links.links_map(db)
    ev = await cd_links.evidence(db)
    taken = {ln.company_id for ln in links.values()}
    stats = {cid: (n, q_, s_) for cid, n, q_, s_ in (await db.execute(
        select(CdSubscription.customer_id, func.count(), func.sum(CdSubscription.quantity), func.sum(CdSubscription.unit_price * CdSubscription.quantity))
        .where(CdSubscription.removed_at.is_(None), CdSubscription.state == "Active", CdSubscription.kind == "licence")
        .group_by(CdSubscription.customer_id))).all()}
    out = []
    for c in rows:
        ln = links.get(c.account_id)
        n, qty, sales = stats.get(c.account_id, (0, 0, None))
        out.append({"account_id": c.account_id, "name": c.name, "vat_id": c.vat_id, "numeric_id": c.numeric_id, "domains": c.domains, "tenant_id": c.tenant_id,
                    "state": c.state, "email": c.email, "city": c.city, "currency": c.currency, "removed_at": _iso(c.removed_at),
                    "subscriptions": n, "licences": int(qty or 0), "monthly_sales": _f(sales), "credit": c.credit or {},
                    "company_id": str(ln.company_id) if ln else None, "company": ev["companies"].get(ln.company_id) if ln else None,
                    "suggestion": None if ln else cd_links.suggest_one(c, ev, taken)})
    return out


@router.get("/customers/{account_id}")
async def customer(account_id: int, db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    c = await db.get(CdCustomer, account_id)
    if not c:
        raise HTTPException(status_code=404, detail="הלקוח לא נמצא")
    subs = (await db.execute(select(CdSubscription).where(CdSubscription.customer_id == account_id).order_by(CdSubscription.kind, CdSubscription.display_name))).scalars().all()
    invs = (await db.execute(select(CdInvoice).where(CdInvoice.customer_id == account_id).order_by(desc(CdInvoice.period)).limit(36))).scalars().all()
    ln = await db.get(CdLink, account_id)
    company = await db.get(Company, ln.company_id) if ln else None
    hist = (await db.execute(select(CdChange).where(CdChange.customer_id == account_id).order_by(desc(CdChange.id)).limit(50))).scalars().all()
    return {"account_id": c.account_id, "name": c.name, "card": c.data, "credit": c.credit, "tenant_id": c.tenant_id, "domains": c.domains,
            "changes": [cd_changes.out(h) for h in hist],
            "company_id": str(ln.company_id) if ln else None, "company": company.name if company else None, "linked_by": ln.linked_by if ln else None,
            "subscriptions": [_sub_out(s) for s in subs],
            "invoices": [{"period": i.period, "kind": i.kind, "invoice_number": i.invoice_number, "cost": _f(i.cost), "sales": _f(i.sales),
                          "currency": i.currency, "lines": len(i.lines or [])} for i in invs]}


@router.get("/customers/{account_id}/live")
async def customer_live(account_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    """The customer's store users and departments, read now."""
    out = {}
    async with live(db, user) as client:
        for key, method, body in (("users", "GetUsers", {"companyAccountId": account_id}), ("departments", "GetDepartments", {"parentAccountId": account_id}),
                                  ("credit", "GetCreditLimit", {"accountId": account_id})):
            try:
                out[key] = clean(await client.read(method, body))
            except CdError as e:
                out[key + "_error"] = str(e)
    return out


class LinkIn(BaseModel):
    company_id: UUID


@router.put("/customers/{account_id}/link")
async def set_link(account_id: int, body: LinkIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    co = await db.get(Company, body.company_id)
    if not await db.get(CdCustomer, account_id) or not co:
        raise HTTPException(status_code=404, detail="הלקוח או החברה לא נמצאו")
    request.state.cd_detail = f"לחברה «{co.name}»"
    try:
        await cd_links.link(db, account_id, body.company_id, user.username)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    await log_audit_event(user_id=user.id, user_name=user.username, action="CDATA_LINK", module="cdata", status=200, ip_address=client_ip(request),
                          target_id=str(body.company_id), details={"account_id": account_id})
    return {"ok": True}


@router.delete("/customers/{account_id}/link")
async def drop_link(account_id: int, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    ln = await db.get(CdLink, account_id)
    if ln:
        co = await db.get(Company, ln.company_id)
        request.state.cd_detail = f"מהחברה «{co.name if co else ln.company_id}»"
        await db.delete(ln)
        await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="CDATA_UNLINK", module="cdata", status=200, ip_address=client_ip(request),
                          details={"account_id": account_id})
    return {"ok": True}


class AcceptIn(BaseModel):
    account_ids: list[int] = []
    confidence: Optional[str] = None          # "high": every high suggestion


@router.post("/links/accept")
async def accept_suggestions(body: AcceptIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    links = await cd_links.links_map(db)
    ev = await cd_links.evidence(db)
    taken = {ln.company_id for ln in links.values()}
    done = 0
    for c in (await db.execute(select(CdCustomer).where(CdCustomer.removed_at.is_(None)))).scalars().all():
        if c.account_id in links or (body.account_ids and c.account_id not in body.account_ids):
            continue
        s = cd_links.suggest_one(c, ev, taken)
        if not s or (body.confidence and s["confidence"] != body.confidence) or (not body.account_ids and not body.confidence):
            continue
        try:
            await cd_links.link(db, c.account_id, UUID(s["company_id"]), user.username)
            taken.add(UUID(s["company_id"]))
            done += 1
        except ValueError:
            continue
    request.state.cd_detail = f"שויכו {done} לקוחות" + (f" (הצעות «{body.confidence}»)" if body.confidence else "")
    await log_audit_event(user_id=user.id, user_name=user.username, action="CDATA_LINK_ACCEPT", module="cdata", status=200, ip_address=client_ip(request),
                          details={"linked": done})
    return {"linked": done}


# ---------- subscriptions ----------

@router.get("/subscriptions")
async def subscriptions(kind: Optional[str] = None, state: Optional[str] = "Active", customer_id: Optional[int] = None,
                        include_removed: bool = False, db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    q = select(CdSubscription)
    if not include_removed:
        q = q.where(CdSubscription.removed_at.is_(None))
    if kind:
        q = q.where(CdSubscription.kind == kind)
    if state:
        q = q.where(CdSubscription.state == state)
    if customer_id:
        q = q.where(CdSubscription.customer_id == customer_id)
    names = await _names(db)
    return [_sub_out(s, names) for s in (await db.execute(q.order_by(CdSubscription.contract_end.asc().nulls_last()))).scalars().all()]


@router.get("/subscriptions/{account_id}")
async def subscription(account_id: int, live_details: bool = True, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    s = await db.get(CdSubscription, account_id)
    if not s:
        raise HTTPException(status_code=404, detail="המנוי לא נמצא")
    out = {**_sub_out(s, await _names(db)), "fields": (s.data or {}).get("fields") or {}, "priceable_items": (s.data or {}).get("priceable_items") or [],
           "extra": {k: v for k, v in (s.data or {}).items() if k not in ("fields", "priceable_items")}}
    ops_rows = (await db.execute(select(CdOperation).where(CdOperation.target_id == account_id).order_by(desc(CdOperation.id)).limit(30))).scalars().all()
    out["operations"] = [_op_out(o) for o in ops_rows]
    hist = (await db.execute(select(CdChange).where(CdChange.entity == "subscription", CdChange.account_id == account_id)
                             .order_by(desc(CdChange.id)).limit(50))).scalars().all()
    out["changes"] = [cd_changes.out(h) for h in hist]
    if not live_details:
        return out
    async with live(db, user) as client:
        for key, method, body, only in (
            ("actions", "GetAccountCustomActionsWithFields", {"accountId": account_id}, None),
            ("renew", "GetSubscriptionFieldsForRenew", {"accountId": account_id}, "licence"),
            ("upgrades", "GetPossibleServicesForUpgrade", {"accountId": account_id}, "licence"),
            ("special_deal", "GetSpecialDeal", {"accountId": account_id}, "licence"),
            ("addons", "GetSubscriptionWithAddons", {"accountId": account_id}, None),
            ("dependencies", "GetSubscriptionDependencies", {"accountId": account_id}, "tenant"),
        ):
            if only and s.kind != only:
                continue
            try:
                v = clean(await client.read(method, body))
                out[key] = (v or {}).get("Addons") if key == "addons" and isinstance(v, dict) else v
            except CdError as e:
                out[key + "_error"] = str(e)
    return out


@router.get("/subscriptions/{account_id}/enum")
async def action_enum(account_id: int, action: str, field: str, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    async with live(db, user) as client:
        return clean(await client.read("GetRemoteEnumValuesForCustomAction", {"accountId": account_id, "action": action, "fieldName": field}))


@router.get("/subscriptions/{account_id}/upgrade-fields")
async def upgrade_fields(account_id: int, target: str, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    async with live(db, user) as client:
        return clean(await client.read("GetSubscriptionFieldsForUpgrade", {"accountId": account_id, "targetProductName": target}))


# ---------- invoices ----------

@router.get("/invoices/periods")
async def invoice_periods(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    rows = (await db.execute(select(CdInvoice.period, CdInvoice.kind, func.count(), func.sum(CdInvoice.cost), func.sum(CdInvoice.sales))
                             .group_by(CdInvoice.period, CdInvoice.kind).order_by(desc(CdInvoice.period)))).all()
    return [{"period": p, "kind": k, "customers": n, "cost": _f(c), "sales": _f(s)} for p, k, n, c, s in rows]


@router.get("/invoices")
async def invoices(period: Optional[str] = None, kind: str = "closed", customer_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                   _u: User = Depends(view)):
    q = select(CdInvoice).where(CdInvoice.kind == kind)
    if period:
        q = q.where(CdInvoice.period == period)
    if customer_id:
        q = q.where(CdInvoice.customer_id == customer_id)
    rows = (await db.execute(q.order_by(desc(CdInvoice.period), CdInvoice.customer_name).limit(2000))).scalars().all()
    return [{"id": i.id, "period": i.period, "kind": i.kind, "customer_id": i.customer_id, "customer": i.customer_name, "invoice_number": i.invoice_number,
             "currency": i.currency, "cost": _f(i.cost), "sales": _f(i.sales), "lines": i.lines} for i in rows]


def _xlsx(rows: list[dict], columns: list[tuple[str, str]], filename: str) -> Response:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.sheet_view.rightToLeft = True
    ws.append([label for _, label in columns])
    for r in rows:
        ws.append([_safe_cell(r.get(k)) for k, _ in columns])
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _safe_cell(v):
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):       # no formulas from outside data
        return "'" + v
    return v if isinstance(v, (int, float)) or v is None else str(v)


@router.get("/invoices/export.xlsx")
async def invoices_export(period: str = Query(..., pattern=r"^\d{4}-\d{2}$"), kind: str = Query("closed", pattern="^(closed|preview)$"),
                          db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    rows = []
    for i in (await db.execute(select(CdInvoice).where(CdInvoice.period == period, CdInvoice.kind == kind).order_by(CdInvoice.customer_name))).scalars():
        for ln in i.lines or []:
            rows.append({"customer": i.customer_name, "invoice": i.invoice_number, **ln})
    cols = [("customer", "לקוח"), ("invoice", "חשבונית"), ("ServiceName", "מוצר"), ("BillableParameter", "פרמטרים"), ("UDRCValue", "כמות"),
            ("ActualChargeInterval", "תקופה"), ("CostsOfUnit", "עלות ליחידה"), ("Costs", "עלות"), ("SalesPriceOfUnit", "מחיר ליחידה"),
            ("SalesPrice", "מחיר"), ("Currency", "מטבע"), ("ProductNumber", "SKU"), ("VendorReference", "מזהה אצל Microsoft")]
    return _xlsx(rows, cols, f"cdata-invoices-{period}-{kind}.xlsx")


@router.get("/aggregation")
async def aggregation(year: Optional[int] = None, month: Optional[int] = None, refresh: bool = False, db: AsyncSession = Depends(get_db),
                      user: User = Depends(view)):
    """Invoice aggregation lines of a month (closed months kept, the current one at most once an hour)."""
    key = f"agg:{year or 'current'}-{month or ''}"
    row = await sync.cache_get(db, key)
    cached = await db.get(sync.CdCache, key)
    fresh = cached and (year or (datetime.now(timezone.utc) - cached.fetched_at).total_seconds() < 3600)
    if row is not None and fresh and not refresh:
        return row
    body = {k: v for k, v in (("year", year), ("month", month)) if v}
    async with live(db, user) as client:
        res = await client.read("GetInvoiceAggregationReport", body)
    lines = (res or {}).get("InvoiceAggregation") if isinstance(res, dict) else res
    await sync.cache_put(db, key, lines or [])
    await db.commit()
    return clean(lines or [])


# ---------- catalog, marketplaces, purchase ----------

@router.get("/catalog")
async def catalog(q: str = "", marketplace_id: Optional[int] = None, limit: int = Query(300, ge=1, le=2000), db: AsyncSession = Depends(get_db),
                  _u: User = Depends(view)):
    s = select(CdCatalogItem)
    if marketplace_id:
        s = s.where(CdCatalogItem.marketplace_id == marketplace_id)
    if q.strip():
        like = f"%{q.strip()}%"
        s = s.where((CdCatalogItem.display_name.ilike(like)) | (CdCatalogItem.product_name.ilike(like)))
    rows = (await db.execute(s.order_by(CdCatalogItem.display_name).limit(limit))).scalars().all()
    return [{"id": r.id, "marketplace_id": r.marketplace_id, "product_name": r.product_name, "display_name": r.display_name, "vendor": r.vendor,
             "status": r.status, "charges": r.charges} for r in rows]


@router.get("/catalog/info")
async def catalog_info(product: str, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    async with live(db, user) as client:
        info = clean(await client.read("GetServiceInformation", {"serviceName": product}))
        try:
            terms = clean(await client.read("GetSpecialProductTermsForService", {"productName": product}))
        except CdError:
            terms = []
    return {"info": info, "terms": terms}


@router.get("/marketplaces")
async def marketplaces(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    return await sync.cache_get(db, "marketplaces", [])


@router.get("/marketplaces/{marketplace_id}/available")
async def marketplace_available(marketplace_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    async with live(db, user) as client:
        return clean(await client.read("GetAvailableServicesForMarketplace", {"marketplaceId": marketplace_id}))


@router.get("/marketplaces/{marketplace_id}/services")
async def marketplace_services(marketplace_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    async with live(db, user) as client:
        return clean(await client.read("ListMarketplaceServices", {"marketplaceId": marketplace_id}))


@router.get("/purchase/products")
async def purchase_products(customer_id: int, refresh: bool = False, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    """What a customer can buy (GetPossibleServicesForParent, ≈0.7 MB) — kept a day per customer."""
    key = f"possible:{customer_id}"
    cached = await db.get(sync.CdCache, key)
    if cached and not refresh and (datetime.now(timezone.utc) - cached.fetched_at).total_seconds() < 86400:
        items = cached.value
    else:
        async with live(db, user) as client:
            items = await client.read("GetPossibleServicesForParent", {"parentAccountId": customer_id}) or []
        await sync.cache_put(db, key, items)
        await db.commit()
        items = clean(items)
    return [{"product_name": p.get("ProductName"), "display_name": p.get("DisplayName"), "owner": p.get("OwnerName"),
             "tc_accepted": p.get("IsTCAccepted"), "billing": p.get("SimpleProductBillingInfo") or [], "dependencies": p.get("DependencyInfo") or [],
             "description": (p.get("Description") or "")[:4000]} for p in items or []]


@router.get("/purchase/form")
async def purchase_form(customer_id: int, product: str, secondary_parent_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                        user: User = Depends(view)):
    body: dict[str, Any] = {"parentAccountId": customer_id, "productName": product}
    if secondary_parent_id:
        body["secondaryParentId"] = secondary_parent_id
    async with live(db, user) as client:
        return clean(await client.read("GetFieldsForService", body))


class EnumIn(BaseModel):
    request: dict


@router.post("/purchase/enum")
async def purchase_enum(body: EnumIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    request.state.cd_detail = f"{body.request.get('AccountViewName') or ''} · {body.request.get('FieldName') or ''}"[:200]
    async with live(db, user) as client:
        return clean(await client.read("GetRemoteEnums", {"remoteEnumRequest": body.request}))


class ValidateIn(BaseModel):
    subscription: dict


@router.post("/purchase/validate")
async def purchase_validate(body: ValidateIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    """C-Data's validation of a purchase / change form — nothing is created."""
    request.state.cd_detail = str(body.subscription.get("ServiceName") or "")[:200]
    async with live(db, user) as client:
        return clean(await client.read("ValidateFields", {"subscriptionAccount": body.subscription}))


# ---------- reports and admin reads ----------

@router.get("/reports")
async def reports(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    return await sync.cache_get(db, "reports", [])


class ReportIn(BaseModel):
    name: str = Field(..., max_length=120)
    parameters: dict = {}


async def _known_report(db: AsyncSession, name: str) -> None:
    known = {r.get("Name") for r in await sync.cache_get(db, "reports", [])}
    if name not in known:                       # only the reports C-Data listed (the catalog sync reads them)
        raise HTTPException(status_code=404, detail="דוח לא מוכר — הריצו סנכרון «מחירון» לרשימת הדוחות")


@router.post("/reports/run")
async def run_report(body: ReportIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    request.state.cd_detail = f"«{body.name}»"
    await _known_report(db, body.name)
    async with live(db, user) as client:
        res = await client.read("ExecuteReport", {"reportName": body.name, "parameters": body.parameters})
    await log_audit_event(user_id=user.id, user_name=user.username, action="CDATA_REPORT", module="cdata", status=200, ip_address=client_ip(request),
                          details={"report": body.name})
    res = clean(res or {})
    cols = [c.get("Name") for c in sorted(res.get("Columns") or [], key=lambda c: c.get("CellIndex", 0))]
    return {"columns": cols, "rows": res.get("Rows") or []}


@router.post("/reports/export.xlsx")
async def report_export(body: ReportIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    request.state.cd_detail = f"«{body.name}»"
    await _known_report(db, body.name)
    async with live(db, user) as client:
        res = clean(await client.read("ExecuteReport", {"reportName": body.name, "parameters": body.parameters}) or {})
    await log_audit_event(user_id=user.id, user_name=user.username, action="CDATA_REPORT", module="cdata", status=200, ip_address=client_ip(request),
                          details={"report": body.name, "export": True})
    cols = [c.get("Name") for c in sorted(res.get("Columns") or [], key=lambda c: c.get("CellIndex", 0))]
    rows = [{c: (r[i] if isinstance(r, list) and i < len(r) else None) for i, c in enumerate(cols)} for r in res.get("Rows") or []]
    return _xlsx(rows, [(c, c) for c in cols], "cdata-" + (re.sub(r"[^A-Za-z0-9_-]+", "_", body.name)[:40] or "report") + ".xlsx")


@router.get("/product-accounts")
async def product_accounts(product: str, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    """«All Product Accounts with fields» of one product — cleaned (the tenant admin's initial password never comes out)."""
    async with live(db, user) as client:
        res = await client.read("GetAllProductAccountsWithFieldsReport", {"productName": product})
    rows = (res or {}).get("AllProductAccountsWithFields") if isinstance(res, dict) else res
    return clean(rows or [])


@router.get("/admin/credit-orders")
async def credit_orders(refresh: bool = False, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    if refresh:
        async with live(db, user) as client:
            await sync.cache_put(db, "credit_orders", await client.read("ListCreditCheckOrdersForApproval", {}) or [])
        await db.commit()
    return await sync.cache_get(db, "credit_orders", [])


@router.get("/admin/roles")
async def roles(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    return await sync.cache_get(db, "roles", [])


@router.get("/admin/users")
async def own_users(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    return await sync.cache_get(db, "own_users", [])


@router.get("/reseller")
async def reseller(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    return await sync.cache_get(db, "reseller", {})


# ---------- operations ----------

def _op_out(o: CdOperation) -> dict:
    return {"id": o.id, "kind": o.kind, "label": ops.OPERATIONS[o.kind].label if o.kind in ops.OPERATIONS else o.kind, "method": o.method,
            "target_id": o.target_id, "customer_id": o.customer_id, "summary": o.summary, "reason": o.reason, "status": o.status, "error": o.error,
            "user_name": o.user_name, "created_at": _iso(o.created_at), "finished_at": _iso(o.finished_at), "request": o.request, "response": o.response}


@router.get("/operations")
async def operations(limit: int = Query(200, ge=1, le=1000), db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    return [_op_out(o) for o in (await db.execute(select(CdOperation).order_by(desc(CdOperation.id)).limit(limit))).scalars()]


@router.get("/changes")
async def changes_list(source: Optional[str] = Query(None, pattern="^(portal|outside|auto)$"), entity: Optional[str] = Query(None, pattern="^(subscription|customer)$"),
                       customer_id: Optional[int] = None, account_id: Optional[int] = None, unreviewed: bool = False, days: int = Query(365, ge=1, le=3650),
                       limit: int = Query(500, ge=1, le=2000), db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    """what changed in the account between reads (services/cdata/changes.py), newest first"""
    q = select(CdChange).where(CdChange.at >= datetime.now(timezone.utc) - timedelta(days=days))
    if source:
        q = q.where(CdChange.source == source)
    if entity:
        q = q.where(CdChange.entity == entity)
    if customer_id:
        q = q.where(CdChange.customer_id == customer_id)
    if account_id:
        q = q.where(CdChange.account_id == account_id)
    if unreviewed:
        q = q.where(CdChange.source == "outside", CdChange.reviewed_at.is_(None))
    rows = (await db.execute(q.order_by(desc(CdChange.id)).limit(limit))).scalars().all()
    counts = dict((await db.execute(select(CdChange.source, func.count()).where(CdChange.at >= datetime.now(timezone.utc) - timedelta(days=days))
                                    .group_by(CdChange.source))).all())
    open_n = (await db.execute(select(func.count()).select_from(CdChange).where(CdChange.source == "outside", CdChange.reviewed_at.is_(None)))).scalar() or 0
    return {"items": [cd_changes.out(r) for r in rows], "counts": counts, "unreviewed": open_n}


class ReviewIn(BaseModel):
    ids: list[int] = Field(..., min_length=1, max_length=500)
    note: str = Field("", max_length=1000)


@router.post("/changes/review")
async def changes_review(body: ReviewIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(reviewer)):
    """a person looked at changes made outside the portal: they leave the bell / the overview (kept in the history)"""
    rows = (await db.execute(select(CdChange).where(CdChange.id.in_(body.ids), CdChange.source == "outside", CdChange.reviewed_at.is_(None)))).scalars().all()
    now = datetime.now(timezone.utc)
    for r in rows:
        r.reviewed_at, r.reviewed_by, r.review_note = now, user.username, body.note.strip() or None
    await db.commit()
    request.state.cd_detail = f"{len(rows)} שינויים" + (f" · «{body.note.strip()[:200]}»" if body.note.strip() else "")
    await log_audit_event(user_id=user.id, user_name=user.username, action="CDATA_CHANGE_REVIEW", module="cdata", target_id=",".join(str(r.id) for r in rows)[:200],
                          status=200, ip_address=client_ip(request), details={"changes": [cd_changes.describe(r)[:200] for r in rows[:20]], "note": body.note[:300]})
    return {"reviewed": len(rows)}


@router.get("/unused")
async def unused(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    """licences bought through C-Data and not assigned, over every linked company with Microsoft 365"""
    return await reconcile.unused_all(db)


@router.get("/plans")
async def product_plans(name: str = Query("", max_length=255), part: str = Query("", max_length=120), db: AsyncSession = Depends(get_db),
                        _u: User = Depends(portfolio)):
    """what a product includes (Microsoft's licensing list, services/cdata/plans.py) — the hover of every product name"""
    return await cd_plans.lookup(db, name=name, part=part)


@router.get("/activity")
async def activity_log(category: Optional[str] = Query(None, max_length=20), user: Optional[str] = Query(None, max_length=255),
                       q: str = Query("", max_length=200), failed: bool = False, days: int = Query(30, ge=1, le=3650),
                       limit: int = Query(2000, ge=1, le=10000), db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    """everything done in the module and by whom (services/cdata/activity.py), newest first"""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    base = select(CdActivity).where(CdActivity.at >= since)
    if user:
        base = base.where(CdActivity.user_name == user)
    if failed:
        base = base.where(CdActivity.status >= 400)
    if q.strip():
        like = f"%{q.strip()}%"
        base = base.where(CdActivity.action.ilike(like) | CdActivity.target.ilike(like) | CdActivity.detail.ilike(like) | CdActivity.ip.ilike(like))
    rows_q = base.where(CdActivity.category == category) if category else base
    rows = (await db.execute(rows_q.order_by(desc(CdActivity.id)).limit(limit))).scalars().all()
    counts = dict((await db.execute(select(CdActivity.category, func.count()).where(CdActivity.at >= since).group_by(CdActivity.category))).all())
    users = [{"name": n, "count": c} for n, c in (await db.execute(select(CdActivity.user_name, func.count()).where(CdActivity.at >= since)
                                                                     .group_by(CdActivity.user_name).order_by(desc(func.count())))).all()]
    failed_n = (await db.execute(select(func.count()).select_from(CdActivity).where(CdActivity.at >= since, CdActivity.status >= 400))).scalar() or 0
    return {"items": [cd_activity.out(a) for a in rows], "counts": counts, "users": users, "failed": failed_n, "categories": cd_activity.CATEGORY}


class OpIn(BaseModel):
    payload: dict = {}
    reason: str = Field("", max_length=1000)
    confirm: Any = None


@router.post("/ops/{kind}/preview")
async def op_preview(kind: str, body: OpIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(any_change)):
    from app.dependencies import user_can
    try:
        perm = ops.permission_of(kind)
    except ops.OpError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    if not user_can(user, perm, "write"):
        raise HTTPException(status_code=403, detail="אין לך הרשאה לפעולה הזו")
    row = await store.get_or_create(db)
    async with live(db, user, "preview") as client:
        try:
            p = await ops.plan(db, client, kind, body.payload)
        except ops.OpError as e:
            raise HTTPException(status_code=e.status, detail=str(e))
    request.state.cd_detail = p.summary + (f" · {p.cost}" if p.cost else "") + ("" if row.writes_enabled else " · השינויים חסומים (מתג הבטיחות)")
    return ops.preview_out(kind, p, row.writes_enabled)


@router.post("/ops/{kind}/execute")
async def op_execute(kind: str, body: OpIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(any_change)):
    try:
        res = await ops.execute(db, user, kind, body.payload, body.reason, body.confirm, client_ip(request))
        request.state.cd_detail = (f"{res['summary']} · {'בוצע' if res['status'] == 'done' else 'נכשל'} (פעולה #{res['id']})"
                                   + (f" · {res['error']}" if res.get("error") else "") + f" · סיבה: {body.reason.strip()[:200]}")
        return res
    except ops.OpError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    except CdError as e:
        raise _fail(e)


# ---------- «תיק לקוח» ----------

@router.get("/company/{company_id}")
async def company_view(company_id: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(portfolio)):
    ln = (await db.execute(select(CdLink).where(CdLink.company_id == company_id))).scalars().first()
    if not ln:
        return {"linked": False}
    c = await db.get(CdCustomer, ln.account_id)
    subs = (await db.execute(select(CdSubscription).where(CdSubscription.customer_id == ln.account_id, CdSubscription.removed_at.is_(None))
                             .order_by(CdSubscription.kind, CdSubscription.display_name))).scalars().all()
    invs = (await db.execute(select(CdInvoice).where(CdInvoice.customer_id == ln.account_id).order_by(desc(CdInvoice.period)).limit(13))).scalars().all()
    al = [a for a in await cd_alerts.compute(db) if a.get("customer_id") == ln.account_id or any(a.get("account_id") == s.account_id for s in subs)]
    return {"linked": True, "account_id": ln.account_id, "name": c.name if c else None, "tenant_id": c.tenant_id if c else None,
            "credit": (c.credit if c else {}) or {}, "subscriptions": [_sub_out(s) for s in subs],
            "invoices": [{"period": i.period, "kind": i.kind, "invoice_number": i.invoice_number, "cost": _f(i.cost), "sales": _f(i.sales),
                          "currency": i.currency, "lines": i.lines} for i in invs],
            "reconcile": await reconcile.for_company(db, company_id), "alerts": al}
