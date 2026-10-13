"""
Microsoft 365 of the customers (docs/m365/README.md). Read-only in Microsoft 365; writes go only to the portal
(employees) and — after an approval — to Priority contacts.

settings        GET/PUT /m365/settings, GET /m365/requests                               m365.settings
connect         POST /m365/connect/start → the admin-consent URL; POST /m365/connect/finish (back from Microsoft);
                POST /m365/connect/own (the customer's app); POST /m365/connect/demo (Creator)  m365.settings
tenants         GET /m365/tenants, /m365/tenants/by-company/{id}, /m365/tenants/{id}/runs   m365.view
                POST /m365/tenants/{id}/sync, PUT …/options, DELETE /m365/tenants/{id}     m365.settings
data            GET /m365/overview, /m365/users, /m365/licenses, /m365/security             m365.view
reports         GET /m365/reports, /m365/reports/{key}, /m365/reports/{key}/export          m365.view
priority        GET /m365/priority/{company}/plan, /runs; POST …/push                      m365.priority
"""
import asyncio
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_password
from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, require_superuser, user_can
from app.models.company import Company
from app.models.m365 import M365ConsentState, M365PushRun, M365Request, M365SyncRun, M365Tenant
from app.models.user import User
from app.services.m365 import priority_push as pp
from app.services.m365 import reports as rp
from app.services.m365.graph import PERMISSIONS, GraphClient, GraphError
from app.services.m365.store import build_client, consent_url, get_or_create, options, redirect_uri
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/m365", tags=["m365"])
view = check_permission("m365.view", "read")
settings_read = check_permission("m365.settings", "read")
settings_write = check_permission("m365.settings", "write")
push_read = check_permission("m365.priority", "read")
push_write = check_permission("m365.priority", "write")
# «תיק לקוח» → Microsoft 365: `portfolio.m365` opens one company's tenant only (`_scope`); write = connect / sync / disconnect it
view_any = check_any_permission(["m365.view", "portfolio.m365"], "read")
manage_any = check_any_permission(["m365.settings", "portfolio.m365"], "write")


def _scope(user: User, tenant: Optional[int]) -> None:
    """Without m365.view (only portfolio.m365) the data of one tenant (= one company) only, never all of them."""
    if not tenant and not user_can(user, "m365.view", "read"):
        raise HTTPException(status_code=403, detail="אין הרשאה לנתוני כל הלקוחות ב-Microsoft 365")
GUID = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"


async def _audit(request: Request, user: User, action: str, details: dict, target: Optional[str] = None):
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="m365", target_id=target,
                          ip_address=client_ip(request), details=details)


def _iso(d):
    return d.isoformat() if d else None


# ---------- settings ----------

class SettingsIn(BaseModel):
    enabled: bool = False
    client_id: str = Field("", max_length=64)
    client_secret: Optional[str] = Field(None, max_length=255)     # empty = keep
    secret_expires: Optional[datetime] = None
    home_tenant_id: str = Field("", max_length=64)
    options: dict = {}


def _settings_out(row, redirect: str) -> dict:
    opts = options(row)
    days = (row.secret_expires - datetime.now(timezone.utc)).days if row.secret_expires else None
    return {"enabled": row.enabled, "client_id": row.client_id, "secret_set": bool(row.client_secret_enc),
            "secret_expires": _iso(row.secret_expires), "secret_days_left": days, "home_tenant_id": row.home_tenant_id,
            "options": {**opts, "priority_fields": pp.mapping_of(opts)}, "redirect_uri": redirect,
            "permissions": [{"name": n, "why": w} for n, w in PERMISSIONS],
            "priority_catalog": {"fields": [{"field": f, "label": l, "max": m} for f, (l, m) in pp.PRIORITY_FIELDS.items()],
                                 "sources": [{"key": k, "label": v} for k, v in pp.SOURCES.items()],
                                 "modes": [{"key": "always", "label": "תמיד לפי הפורטל"}, {"key": "empty", "label": "רק כשהשדה ריק ב-Priority"},
                                           {"key": "never", "label": "לא לשלוח"}]},
            "updated_at": _iso(row.updated_at), "updated_by": row.updated_by}


@router.get("/settings")
async def get_settings(request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    row = await get_or_create(db)
    return _settings_out(row, await redirect_uri(db, row, request.headers.get("origin")))


@router.put("/settings")
async def save_settings(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    row = await get_or_create(db)
    import re
    cid = body.client_id.strip()
    if cid and not re.match(GUID, cid):
        raise HTTPException(status_code=422, detail="Application (client) ID צריך להיות מזהה GUID")
    row.client_id = cid or None
    if body.client_secret:
        row.client_secret_enc = encrypt_password(body.client_secret.strip())
    # one switch (docs/MODULES_HUB.md, 2026-10-08): the app works whenever it is set up; on / off is the module switch.
    # `body.enabled` is accepted from old clients and ignored.
    row.enabled = bool(row.client_id and row.client_secret_enc)
    row.secret_expires = body.secret_expires
    row.home_tenant_id = body.home_tenant_id.strip() or None
    opts = options(row)
    o = body.options or {}
    if "sync_hour" in o:
        opts["sync_hour"] = max(0, min(23, int(o["sync_hour"])))
    for k in ("import_unlicensed", "auto_deactivate", "fill_home"):
        if k in o:
            opts[k] = bool(o[k])
    for k, lo, hi in (("signin_days", 1, 30), ("failed_per_user", 3, 1000), ("spray_users", 2, 1000), ("travel_hours", 1, 48)):
        if k in o:
            opts[k] = max(lo, min(hi, int(o[k])))
    if "allowed_countries" in o:
        opts["allowed_countries"] = _countries(o["allowed_countries"])
    if "alert_recipients" in o:
        opts["alert_recipients"] = str(o["alert_recipients"] or "")[:2000]
    if o.get("admin_link") in ("partner", "direct"):
        opts["admin_link"] = o["admin_link"]
    if "redirect_base" in o:
        base = str(o["redirect_base"] or "").strip().rstrip("/")
        if base and not base.startswith("https://"):
            raise HTTPException(status_code=422, detail="כתובת הפורטל לחזרה מ-Microsoft חייבת להתחיל ב-https://")
        opts["redirect_base"] = base
    if "priority_fields" in o:
        opts["priority_fields"] = pp.mapping_of({"priority_fields": o["priority_fields"]})
    row.options = opts
    row.updated_by = user.username
    await db.commit()
    await db.refresh(row)
    await _audit(request, user, "M365_SETTINGS", {"enabled": row.enabled, "client_id": row.client_id, "secret_changed": bool(body.client_secret)})
    return _settings_out(row, await redirect_uri(db, row, request.headers.get("origin")))


@router.get("/requests")
async def requests_log(limit: int = Query(200, le=1000), tenant: Optional[str] = None, db: AsyncSession = Depends(get_db),
                       _u: User = Depends(settings_read)):
    q = select(M365Request).order_by(desc(M365Request.id)).limit(limit)
    if tenant:
        q = q.where(M365Request.tenant_id == tenant)
    rows = (await db.execute(q)).scalars().all()
    return [{"id": r.id, "tenant_id": r.tenant_id, "method": r.method, "path": r.path, "status": r.status, "duration_ms": r.duration_ms,
             "error": r.error, "at": _iso(r.created_at)} for r in rows]


# ---------- connect ----------

class StartIn(BaseModel):
    company_id: UUID


class FinishIn(BaseModel):
    state: str = Field(..., max_length=64)
    tenant: Optional[str] = Field(None, max_length=64)
    admin_consent: Optional[str] = None
    error: Optional[str] = Field(None, max_length=200)
    error_description: Optional[str] = Field(None, max_length=2000)


class OwnIn(BaseModel):
    company_id: UUID
    tenant_id: str = Field(..., max_length=64)
    client_id: str = Field(..., max_length=64)
    client_secret: str = Field(..., max_length=255)


async def _company(db: AsyncSession, cid) -> Company:
    c = await db.get(Company, cid)
    if not c:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    return c


async def _free_tenant(db: AsyncSession, tenant_id: str, company_id) -> None:
    other = (await db.execute(select(M365Tenant).where(M365Tenant.tenant_id == tenant_id, M365Tenant.company_id != company_id))).scalars().first()
    if other:
        name = (await db.get(Company, other.company_id)).name
        raise HTTPException(status_code=409, detail=f"הטננט הזה כבר מחובר לחברה «{name}»")


async def _probe(db: AsyncSession, tenant: M365Tenant, attempts: int = 1) -> None:
    """Token + organization right after connecting (a fresh consent can take a few seconds to apply)."""
    row = await get_or_create(db)
    for i in range(attempts):
        try:
            graph = build_client(row, tenant)
            await graph.token()
            org = ((await graph.get("/v1.0/organization", {"$select": "id,displayName,verifiedDomains"})) or {}).get("value") or [{}]
            tenant.display_name = org[0].get("displayName") or tenant.display_name
            doms = [d.get("name") for d in org[0].get("verifiedDomains") or [] if d.get("name")]
            tenant.domains = doms
            tenant.default_domain = next((d.get("name") for d in org[0].get("verifiedDomains") or [] if d.get("isDefault")), doms[0] if doms else None)
            tenant.granted_roles = list(getattr(graph, "roles", []) or [])
            tenant.status, tenant.last_error = "ok", None
            return
        except GraphError as e:
            tenant.status = "revoked" if e.state == "revoked" else "error"
            tenant.last_error = str(e)
            if i + 1 < attempts:
                await asyncio.sleep(5)


def _queue_sync(tenant_id: int) -> bool:
    try:
        from app.tasks.m365_tasks import m365_sync_now
        m365_sync_now.delay(tenant_id)
        return True
    except Exception:
        return False


@router.post("/connect/start")
async def connect_start(body: StartIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage_any)):
    await _company(db, body.company_id)
    row = await get_or_create(db)
    if not row.enabled or not row.client_id or not row.client_secret_enc:
        raise HTTPException(status_code=409, detail="קודם מגדירים את אפליקציית Microsoft של הפורטל (Microsoft 365 ← חיבור והגדרות)")
    redirect = await redirect_uri(db, row, request.headers.get("origin"))
    if not redirect.startswith("https://"):
        raise HTTPException(status_code=409, detail="כתובת החזרה מ-Microsoft חייבת להיות https — הגדירו את כתובת הפורטל בהגדרות")
    await db.execute(delete(M365ConsentState).where(M365ConsentState.created_at < datetime.now(timezone.utc) - timedelta(hours=1)))
    state = secrets.token_urlsafe(32)
    db.add(M365ConsentState(state=state, company_id=body.company_id, user_id=user.id))
    await db.commit()
    return {"url": consent_url(row.client_id, redirect, state), "redirect_uri": redirect}


@router.post("/connect/finish")
async def connect_finish(body: FinishIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage_any)):
    import re
    st = await db.get(M365ConsentState, body.state)
    if not st or st.user_id != user.id or st.created_at < datetime.now(timezone.utc) - timedelta(minutes=30):
        raise HTTPException(status_code=400, detail="קישור החזרה לא תקף או שפג תוקפו — התחילו את החיבור מחדש מדף החברה")
    company_id = st.company_id
    await db.delete(st)
    await db.commit()
    if body.error:
        msg = (body.error_description or body.error).split("\r\n")[0][:300]
        if body.error == "access_denied":
            msg = "האישור בוטל או נדחה במסך של Microsoft"
        raise HTTPException(status_code=400, detail=f"Microsoft לא אישר את החיבור: {msg}")
    if (body.admin_consent or "").lower() != "true" or not re.match(GUID, body.tenant or ""):
        raise HTTPException(status_code=400, detail="Microsoft לא החזיר אישור מנהל ומזהה טננט")
    company = await _company(db, company_id)
    await _free_tenant(db, body.tenant, company.id)
    tenant = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == company.id))).scalars().first()
    if tenant and tenant.tenant_id != body.tenant:
        await db.delete(tenant)          # another tenant was linked: its copy goes away
        await db.flush()
        tenant = None
    # the same tenant again = «עדכון הרשאות» (the app got new permissions): its data stays, only the consent is renewed
    refreshed = tenant is not None
    before = set(tenant.granted_roles or []) if tenant else set()
    if not tenant:
        tenant = M365Tenant(company_id=company.id, tenant_id=body.tenant, mode="multi")
        db.add(tenant)
        tenant.connected_by, tenant.connected_at = user.username, datetime.now(timezone.utc)
    tenant.mode = "multi"
    await db.flush()
    await _probe(db, tenant, attempts=3)
    wanted = {n for n, _ in PERMISSIONS}
    if refreshed and tenant.status == "ok" and wanted - set(tenant.granted_roles or []):
        await asyncio.sleep(5)          # a fresh consent can take a little longer to reach the token
        await _probe(db, tenant, attempts=3)
    await db.commit()
    queued = tenant.status == "ok" and _queue_sync(tenant.id)
    added = sorted(set(tenant.granted_roles or []) - before)
    await _audit(request, user, "M365_REFRESH_PERMISSIONS" if refreshed else "M365_CONNECT",
                 {"company": company.name, "tenant": body.tenant, "status": tenant.status, "added": added}, str(company.id))
    return {"company_id": str(company.id), "company": company.name, "tenant": await _tenant_out(db, tenant), "sync_queued": queued,
            "refreshed": refreshed, "added": added}


@router.post("/connect/own")
async def connect_own(body: OwnIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage_any)):
    import re
    company = await _company(db, body.company_id)
    tid, cid = body.tenant_id.strip(), body.client_id.strip()
    if not re.match(GUID, tid) or not re.match(GUID, cid):
        raise HTTPException(status_code=422, detail="Tenant ID ו-Client ID צריכים להיות מזהי GUID")
    await _free_tenant(db, tid, company.id)
    try:
        g = GraphClient(tid, cid, body.client_secret.strip())
        await g.token()
    except GraphError as e:
        raise HTTPException(status_code=400, detail=f"ההתחברות נכשלה: {e}")
    tenant = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == company.id))).scalars().first()
    if tenant and tenant.tenant_id != tid:
        await db.delete(tenant)
        await db.flush()
        tenant = None
    if not tenant:
        tenant = M365Tenant(company_id=company.id, tenant_id=tid)
        db.add(tenant)
    tenant.mode, tenant.own_client_id, tenant.own_secret_enc = "own", cid, encrypt_password(body.client_secret.strip())
    tenant.connected_by, tenant.connected_at = user.username, datetime.now(timezone.utc)
    await db.flush()
    await _probe(db, tenant)
    await db.commit()
    queued = tenant.status == "ok" and _queue_sync(tenant.id)
    await _audit(request, user, "M365_CONNECT_OWN", {"company": company.name, "tenant": tid}, str(company.id))
    return {"tenant": await _tenant_out(db, tenant), "sync_queued": queued}


@router.post("/connect/demo")
async def connect_demo(body: StartIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """A demo tenant with generated data (Creator) — to see the module before a real customer is connected."""
    company = await _company(db, body.company_id)
    tenant = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == company.id))).scalars().first()
    if tenant and tenant.mode != "demo":
        raise HTTPException(status_code=409, detail="החברה כבר מחוברת לטננט אמיתי")
    if not tenant:
        tenant = M365Tenant(company_id=company.id, tenant_id=f"demo-{str(company.id)[:8]}.example", mode="demo",
                            connected_by=user.username)
        db.add(tenant)
        await db.flush()
    await _run_sync(db, tenant, "manual")
    await _audit(request, user, "M365_CONNECT_DEMO", {"company": company.name}, str(company.id))
    return {"tenant": await _tenant_out(db, await db.get(M365Tenant, tenant.id))}


async def _run_sync(db: AsyncSession, tenant: M365Tenant, trigger: str):
    from app.services.m365 import sync
    row = await get_or_create(db)
    try:
        graph = build_client(row, tenant)
    except GraphError as e:
        tenant.status, tenant.last_error = "error", str(e)
        await db.commit()
        raise HTTPException(status_code=409, detail=str(e))
    return await sync.run(db, tenant, graph, trigger, options(row))


# ---------- tenants ----------

async def _tenant_out(db: AsyncSession, t: M365Tenant, company_name: Optional[str] = None) -> dict:
    if company_name is None:
        c = await db.get(Company, t.company_id)
        company_name = c.name if c else "—"
    missing = [n for n, _ in PERMISSIONS if t.granted_roles and n not in t.granted_roles and t.mode != "demo"]
    from app.services.m365.store import admin_url
    link = None if t.mode == "demo" else admin_url(t.tenant_id, options(await get_or_create(db)).get("admin_link"))
    return {"id": t.id, "admin_url": link, "company_id": str(t.company_id), "company": company_name, "tenant_id": t.tenant_id, "mode": t.mode,
            "display_name": t.display_name, "default_domain": t.default_domain, "domains": t.domains or [], "status": t.status,
            "last_error": t.last_error, "auto_sync": t.auto_sync, "options": t.options or {}, "summary": t.summary or {},
            "security": t.security or {}, "capabilities": t.capabilities or {}, "granted_roles": t.granted_roles or [],
            "missing_permissions": missing, "connected_at": _iso(t.connected_at), "connected_by": t.connected_by,
            "last_sync_at": _iso(t.last_sync_at), "last_sync_status": t.last_sync_status}


async def _tenant(db: AsyncSession, tid: int) -> M365Tenant:
    t = await db.get(M365Tenant, tid)
    if not t:
        raise HTTPException(status_code=404, detail="החיבור לא נמצא")
    return t


@router.get("/tenants")
async def tenants(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    """Every active company with its Microsoft 365 connection (or none)."""
    companies = (await db.execute(select(Company).where(Company.is_active.isnot(False)).order_by(Company.name))).scalars().all()
    linked = {t.company_id: t for t in (await db.execute(select(M365Tenant))).scalars().all()}
    from app.services import portfolio_home as ph
    out = []
    for c in companies:
        t = linked.get(c.id)
        out.append({"company_id": str(c.id), "company": c.name, "custname": ph.custname_of(c.portfolio_data) or None,
                    "tenant": await _tenant_out(db, t, c.name) if t else None})
    return out


@router.get("/tenants/by-company/{company_id}")
async def tenant_by_company(company_id: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(view_any)):
    company = await _company(db, company_id)
    t = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == company_id))).scalars().first()
    from app.services import portfolio_home as ph
    return {"company_id": str(company.id), "company": company.name, "custname": ph.custname_of(company.portfolio_data) or None,
            "tenant": await _tenant_out(db, t, company.name) if t else None}


@router.get("/tenants/{tid}/runs")
async def tenant_runs(tid: int, db: AsyncSession = Depends(get_db), _u: User = Depends(view_any)):
    rows = (await db.execute(select(M365SyncRun).where(M365SyncRun.tenant_ref == tid).order_by(desc(M365SyncRun.id)).limit(30))).scalars().all()
    return [{"id": r.id, "trigger": r.trigger, "started_at": _iso(r.started_at), "finished_at": _iso(r.finished_at), "status": r.status,
             "counts": r.counts, "notes": r.notes, "error": r.error} for r in rows]


@router.post("/tenants/{tid}/sync")
async def tenant_sync(tid: int, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage_any)):
    t = await _tenant(db, tid)
    if t.mode == "demo":
        rec = await _run_sync(db, t, "manual")
        return {"queued": False, "status": rec.status}
    if not _queue_sync(t.id):
        raise HTTPException(status_code=503, detail="שירות הרקע לא זמין — נסו שוב בעוד דקה")
    await _audit(request, user, "M365_SYNC", {"tenant": t.tenant_id}, str(t.company_id))
    return {"queued": True}


class TenantOptionsIn(BaseModel):
    auto_sync: bool = True
    import_unlicensed: Optional[bool] = None
    allowed_countries: Optional[list[str]] = None     # None = the global list (m365_settings.options)


def _countries(v) -> list[str]:
    import re
    return sorted({c.strip().upper() for c in v or [] if re.fullmatch(r"[A-Za-z]{2}", c.strip())})


@router.put("/tenants/{tid}/options")
async def tenant_options(tid: int, body: TenantOptionsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    t = await _tenant(db, tid)
    t.auto_sync = body.auto_sync
    opts = dict(t.options or {})
    if body.import_unlicensed is None:
        opts.pop("import_unlicensed", None)
    else:
        opts["import_unlicensed"] = body.import_unlicensed
    if body.allowed_countries is None:
        opts.pop("allowed_countries", None)
    else:
        opts["allowed_countries"] = _countries(body.allowed_countries)
    t.options = opts
    await db.commit()
    await _audit(request, user, "M365_TENANT_OPTIONS", {"tenant": t.tenant_id, "auto_sync": t.auto_sync, "options": opts}, str(t.company_id))
    return await _tenant_out(db, t)


@router.delete("/tenants/{tid}")
async def tenant_delete(tid: int, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage_any)):
    """Unlinks the tenant and drops its local copy. Nothing changes in Microsoft 365 (the customer removes the app
    under Enterprise applications); the company's employees stay."""
    t = await _tenant(db, tid)
    await _audit(request, user, "M365_DISCONNECT", {"tenant": t.tenant_id}, str(t.company_id))
    await db.delete(t)
    await db.commit()
    return {"ok": True}


# ---------- data ----------

@router.get("/overview")
async def overview(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    data = await rp.load(db)
    row = await get_or_create(db)
    now = datetime.now(timezone.utc)
    tlist = []
    totals = {k: 0 for k in ("tenants", "ok", "problems", "users", "people", "enabled", "mfa_missing", "admins", "admins_no_mfa",
                             "licenses_total", "licenses_used", "licenses_free", "licenses_warning", "expiring_30", "expired",
                             "inactive_30", "guests", "shared", "disabled_licensed", "mailbox_near_quota")}
    for t in data["tenants"].values():
        s = t.summary or {}
        totals["tenants"] += 1
        totals["ok" if t.status == "ok" else "problems"] += 1
        for k in totals:
            if k not in ("tenants", "ok", "problems") and isinstance(s.get(k), int):
                totals[k] += s[k]
        tlist.append(await _tenant_out(db, t, data["company"][t.id]))
    tlist.sort(key=lambda x: x["company"])
    expiring = []
    for s in data["subs"]:
        if s.next_date and (s.next_date <= now + timedelta(days=60) or s.status not in ("Enabled",)):
            expiring.append({"company": data["company"][s.tenant_ref], "company_id": str(data["tenants"][s.tenant_ref].company_id),
                             "product": s.name, "total": s.total, "status": s.status, "status_he": rp.SUB_STATUS_HE.get(s.status or "", s.status),
                             "trial": s.trial, "date": _iso(s.next_date), "days": (s.next_date - now).days})
    expiring.sort(key=lambda x: x["date"] or "")
    admins = [rp.user_row(u, data) for u in data["users"]
              if u.deleted_at is None and u.enabled and u.admin_roles and (u.mfa or {}).get("status") == "missing"]
    by_product: dict = {}
    for s in data["skus"]:
        if s.free:
            continue
        p = by_product.setdefault(s.name, {"product": s.name, "total": 0, "used": 0, "companies": 0})
        p["total"] += s.enabled_units
        p["used"] += s.consumed_units
        p["companies"] += 1
    mfa_dist = {"protected": 0, "registered": 0, "missing": 0, "unknown": 0}
    for u in data["users"]:
        if u.deleted_at is None and u.enabled and u.kind == "person":
            mfa_dist[(u.mfa or {}).get("status", "unknown")] = mfa_dist.get((u.mfa or {}).get("status", "unknown"), 0) + 1
    days = (row.secret_expires - now).days if row.secret_expires else None
    return {"totals": totals, "tenants": tlist, "expiring": expiring[:100], "admins_no_mfa": admins,
            "products": sorted(by_product.values(), key=lambda p: -p["total"]), "mfa": mfa_dist,
            "app": {"configured": bool(row.enabled and row.client_id and row.client_secret_enc), "secret_expires": _iso(row.secret_expires),
                    "secret_days_left": days}}


@router.get("/users")
async def users(tenant: Optional[int] = None, include_deleted: bool = False, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    _scope(user, tenant)
    data = await rp.load(db, tenant)
    return [rp.user_row(u, data) for u in data["users"] if include_deleted or u.deleted_at is None]


@router.get("/licenses")
async def licenses(tenant: Optional[int] = None, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    _scope(user, tenant)
    data = await rp.load(db, tenant)
    now = datetime.now(timezone.utc)
    subs_by = {}
    for s in data["subs"]:
        subs_by.setdefault((s.tenant_ref, s.sku_id), []).append(
            {"id": s.sub_id, "status": s.status, "status_he": rp.SUB_STATUS_HE.get(s.status or "", s.status), "total": s.total, "trial": s.trial,
             "created": _iso(s.created), "date": _iso(s.next_date), "days": (s.next_date - now).days if s.next_date else None})
    holders: dict = {}
    for u in data["users"]:
        if u.deleted_at is None:
            for l in u.licenses or []:
                holders.setdefault((u.tenant_ref, l), []).append(u.display_name or u.upn)
    out = []
    for s in data["skus"]:
        out.append({"tenant_ref": s.tenant_ref, "company": data["company"][s.tenant_ref], "company_id": str(data["tenants"][s.tenant_ref].company_id),
                    "sku_id": s.sku_id, "part_number": s.part_number, "name": s.name, "free": s.free, "status": s.status,
                    "status_he": rp.SUB_STATUS_HE.get(s.status or "", s.status), "enabled": s.enabled_units, "warning": s.warning_units,
                    "suspended": s.suspended_units, "used": s.consumed_units, "available": max(0, s.enabled_units - s.consumed_units),
                    "next_date": _iso(s.next_date), "days": (s.next_date - now).days if s.next_date else None,
                    "subscriptions": sorted(subs_by.get((s.tenant_ref, s.sku_id), []), key=lambda x: x["date"] or ""),
                    "holders": sorted(holders.get((s.tenant_ref, s.sku_id), []))})
    out.sort(key=lambda x: (x["company"], x["free"], -x["enabled"]))
    return out


@router.get("/security")
async def security(tenant: Optional[int] = None, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    _scope(user, tenant)
    data = await rp.load(db, tenant)
    out = []
    for t in data["tenants"].values():
        us = [u for u in data["users"] if u.tenant_ref == t.id and u.deleted_at is None]
        out.append({"tenant_ref": t.id, "company": data["company"][t.id], "company_id": str(t.company_id), "security": t.security or {},
                    "summary": t.summary or {}, "capabilities": t.capabilities or {},
                    "admins": [rp.user_row(u, data) for u in us if u.admin_roles],
                    "no_mfa": [rp.user_row(u, data) for u in us if u.kind == "person" and u.enabled and (u.mfa or {}).get("status") == "missing"]})
    return out


# ---------- reports ----------

@router.get("/reports")
async def reports_catalog(_u: User = Depends(view_any)):
    return [{"key": k, "title": v["title"], "group": v["group"], "description": v["description"], "columns": v["columns"]} for k, v in rp.REPORTS.items()]


@router.get("/reports/{key}")
async def report(key: str, tenant: Optional[int] = None, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    _scope(user, tenant)
    if key not in rp.REPORTS:
        raise HTTPException(status_code=404, detail="דוח לא מוכר")
    return rp.build(key, await rp.load(db, tenant))


@router.get("/reports/{key}/export")
async def report_export(key: str, fmt: str = Query("xlsx", pattern="^(xlsx|csv)$"), tenant: Optional[int] = None,
                        db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    _scope(user, tenant)
    if key not in rp.REPORTS:
        raise HTTPException(status_code=404, detail="דוח לא מוכר")
    data = await rp.load(db, tenant)
    rep = rp.build(key, data)
    scope = next(iter(data["company"].values())) if tenant and data["company"] else "כל הלקוחות"
    name = f"{rep['title']} - {scope} - {datetime.now().strftime('%Y-%m-%d')}"
    if fmt == "csv":
        body, media = rp.to_csv(rep), "text/csv; charset=utf-8"
    else:
        body, media = rp.to_xlsx(rep, scope), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(body, media_type=media, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.{fmt}"})


# ---------- Priority ----------

class PushIn(BaseModel):
    employee_ids: list[UUID]


async def _approval_ctx(db: AsyncSession):
    """The one Priority writer (the employees ↔ Priority sync, docs/PRIORITY_SYNC.md): its port and options."""
    from app.services.priority_sync.port import SyncError, port_for
    from app.services.priority_sync.settings import load as load_priority
    try:
        port = await port_for(db)
    except SyncError as e:
        raise HTTPException(status_code=409, detail=str(e))
    _row, popts = await load_priority(db)
    return port, popts


@router.get("/priority/{company_id}/plan")
async def priority_plan(company_id: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(push_read)):
    """What waits for the approval (the people M365 brought — this tab's own) and what it would write to Priority.
    A company without Priority: the approval only adds them to «עובדים»."""
    from app.services import employee_identity as ident
    from app.services.priority_sync import approval
    from app.services.priority_sync.port import SyncError
    company = await _company(db, company_id)
    if not await ident.uses_priority(db, company):
        return await approval.local_plan(db, company, "m365")
    tenant = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == company_id))).scalars().first()
    port, popts = await _approval_ctx(db)
    try:
        return await approval.plan(db, company, port, popts, demo=bool(tenant and tenant.mode == "demo"), source="m365")
    except SyncError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.post("/priority/{company_id}/push")
async def priority_push(company_id: UUID, body: PushIn, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(push_write)):
    company = await _company(db, company_id)
    if not body.employee_ids:
        raise HTTPException(status_code=422, detail="לא נבחרו שורות לשליחה")
    from app.services import employee_identity as ident
    from app.services.priority_sync import approval
    from app.services.priority_sync.port import SyncError
    if not await ident.uses_priority(db, company):
        res = await approval.approve_local(db, company, {str(i) for i in body.employee_ids})
        await _audit(request, user, "EMPLOYEES_APPROVE_LOCAL", {"company": company.name, "counts": res["counts"]}, str(company.id))
        return {"id": None, "custname": None, **res}
    tenant = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == company_id))).scalars().first()
    port, popts = await _approval_ctx(db)
    if tenant is not None and tenant.mode == "demo" and not port.mock:
        raise HTTPException(status_code=409, detail="נתוני הדגמה לא נשלחים ל-Priority אמיתי")
    try:
        run = await approval.execute(db, company, port, popts, {str(i) for i in body.employee_ids}, user.username)
    except SyncError as e:
        raise HTTPException(status_code=409, detail=str(e))
    await _audit(request, user, "M365_PRIORITY_PUSH", {"company": company.name, "custname": run.custname, "counts": run.counts}, str(company.id))
    return {"id": run.id, "custname": run.custname, "counts": run.counts, "rows": run.rows}


@router.get("/priority/{company_id}/runs")
async def priority_runs(company_id: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(push_read)):
    rows = (await db.execute(select(M365PushRun).where(M365PushRun.company_id == company_id).order_by(desc(M365PushRun.id)).limit(30))).scalars().all()
    return [{"id": r.id, "custname": r.custname, "trigger": r.trigger, "user_name": r.user_name, "at": _iso(r.started_at),
             "counts": r.counts, "rows": r.rows} for r in rows]


# ---------- insights: findings, health, history, events, devices (docs/m365/SECURITY.md) ----------

async def _insight(db: AsyncSession, t: M365Tenant, company: str, full: bool) -> dict:
    from app.models.m365 import M365Daily, M365Device, M365Event, M365Sku, M365Subscription, M365User
    from app.services.m365 import findings as fnd
    now = datetime.now(timezone.utc)
    q = lambda m: select(m).where(m.tenant_ref == t.id)  # noqa: E731
    users = (await db.execute(q(M365User))).scalars().all()
    skus = (await db.execute(q(M365Sku))).scalars().all()
    subs = (await db.execute(q(M365Subscription))).scalars().all()
    devices = (await db.execute(q(M365Device))).scalars().all()
    events = (await db.execute(q(M365Event).where(M365Event.last_seen >= now - timedelta(days=30)))).scalars().all()
    found = fnd.compute(t, users, skus, subs, devices, events, now) if t.last_sync_at else []
    out = {"tenant_ref": t.id, "company": company, "company_id": str(t.company_id), "status": t.status, "mode": t.mode,
           "health": fnd.health(found) if t.last_sync_at else None, "findings": found if full else None,
           "findings_count": len(found), "summary": t.summary or {}}
    if full:
        hist = (await db.execute(q(M365Daily).where(M365Daily.day >= now - timedelta(days=120)).order_by(M365Daily.day))).scalars().all()
        out.update({"history": [{"day": h.day.date().isoformat(), **(h.metrics or {})} for h in hist], "security": t.security or {},
                    "capabilities": t.capabilities or {}, "organization": t.organization or {}, "domains": t.domains or [],
                    "allowed_countries": (t.options or {}).get("allowed_countries"), "tenant_id": t.tenant_id,
                    "missing_permissions": [n for n, _ in PERMISSIONS if t.granted_roles and n not in t.granted_roles and t.mode != "demo"]})
    return out


@router.get("/insights")
async def insights(tenant: Optional[int] = None, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    """One tenant: findings, health score, trends, every security part. Without `tenant` (m365.view): the score and the
    number of findings of every tenant."""
    _scope(user, tenant)
    if tenant:
        t = await _tenant(db, tenant)
        c = await db.get(Company, t.company_id)
        return await _insight(db, t, c.name if c else "—", True)
    names = {c.id: c.name for c in (await db.execute(select(Company))).scalars()}
    return [await _insight(db, t, names.get(t.company_id, "—"), False) for t in (await db.execute(select(M365Tenant))).scalars().all()]


def _event_out(e, company: str) -> dict:
    from app.services.m365.security import EVENT_KINDS
    return {"id": e.id, "tenant_ref": e.tenant_ref, "company": company, "kind": e.kind, "kind_he": EVENT_KINDS.get(e.kind, e.kind),
            "severity": e.severity, "title": e.title, "user": e.user_upn, "details": e.details or {}, "occurred_at": _iso(e.occurred_at),
            "first_seen": _iso(e.first_seen), "last_seen": _iso(e.last_seen)}


@router.get("/events")
async def events(tenant: Optional[int] = None, days: int = Query(30, ge=1, le=180), kind: Optional[str] = None, severity: Optional[str] = None,
                 limit: int = Query(500, ge=1, le=5000), db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    """Security events (suspicious sign-ins, risky users, Defender, mail rules, apps, admin changes), newest first."""
    from app.models.m365 import M365Event
    _scope(user, tenant)
    since = datetime.now(timezone.utc) - timedelta(days=days)
    stmt = select(M365Event).where(M365Event.first_seen >= since)
    if tenant:
        stmt = stmt.where(M365Event.tenant_ref == tenant)
    if kind:
        stmt = stmt.where(M365Event.kind.in_(kind.split(",")))
    if severity:
        stmt = stmt.where(M365Event.severity.in_(severity.split(",")))
    rows = (await db.execute(stmt.order_by(desc(M365Event.occurred_at).nulls_last(), desc(M365Event.id)).limit(limit))).scalars().all()
    names = {t.id: n for t, n in (await db.execute(select(M365Tenant, Company.name).join(Company, Company.id == M365Tenant.company_id))).all()}
    return [_event_out(e, names.get(e.tenant_ref, "—")) for e in rows]


@router.get("/devices")
async def devices(tenant: Optional[int] = None, db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    from app.models.m365 import M365Device
    _scope(user, tenant)
    stmt = select(M365Device)
    if tenant:
        stmt = stmt.where(M365Device.tenant_ref == tenant)
    names = {t.id: n for t, n in (await db.execute(select(M365Tenant, Company.name).join(Company, Company.id == M365Tenant.company_id))).all()}
    return [{"id": d.id, "tenant_ref": d.tenant_ref, "company": names.get(d.tenant_ref, "—"), "name": d.name, "os": d.os, "os_version": d.os_version,
             "compliance": d.compliance, "owner": d.owner_upn, "owner_type": d.owner_type, "model": d.model, "manufacturer": d.manufacturer,
             "serial": d.serial, "encrypted": d.encrypted, "jailbroken": d.jailbroken, "last_sync": _iso(d.last_sync), "enrolled": _iso(d.enrolled)}
            for d in (await db.execute(stmt.order_by(M365Device.name))).scalars().all()]


# ---------- e-mail alerts (services/m365/alerts.py) ----------

class AlertRuleIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    kind: str
    enabled: bool = True
    params: dict = {}
    tenants: Optional[list[int]] = None
    recipients: Optional[str] = Field(None, max_length=2000)
    repeat_days: Optional[int] = Field(None, ge=0, le=365)


def _rule_out(r) -> dict:
    from app.services.m365 import alerts as al
    return {"id": r.id, "name": r.name, "kind": r.kind, "label": al.KINDS.get(r.kind, {}).get("label", r.kind), "enabled": r.enabled,
            "params": al.normalize_params(r.kind, r.params or {}) if r.kind in al.KINDS else r.params, "tenants": r.tenants,
            "recipients": r.recipients, "repeat_days": r.repeat_days, "created_by": r.created_by, "updated_at": _iso(r.updated_at)}


@router.get("/alerts")
async def alerts_page(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    from app.models.m365 import M365AlertRule, M365AlertSend
    from app.services.m365 import alerts as al
    row = await get_or_create(db)
    opts = options(row)
    rules = (await db.execute(select(M365AlertRule).order_by(M365AlertRule.id))).scalars().all()
    sends = (await db.execute(select(M365AlertSend).order_by(desc(M365AlertSend.id)).limit(200))).scalars().all()
    tlist = (await db.execute(select(M365Tenant.id, Company.name, M365Tenant.mode).join(Company, Company.id == M365Tenant.company_id).order_by(Company.name))).all()
    from app.services.system_mail import system_config, is_server
    return {"catalog": al.catalog(), "rules": [_rule_out(r) for r in rules],
            "settings": {k: opts.get(k) for k in ("alert_recipients", "allowed_countries", "signin_days", "failed_per_user", "spray_users", "travel_hours")},
            "tenants": [{"id": i, "company": n, "demo": m == "demo"} for i, n, m in tlist], "smtp_ready": is_server(await system_config(db)),
            "sends": [{"id": x.id, "rule_id": x.rule_id, "rule": x.rule_name, "company": x.company, "subject": x.subject, "recipients": x.recipients,
                       "items": x.items, "status": x.status, "error": x.error, "sent_at": _iso(x.sent_at)} for x in sends]}


def _check_rule(body: AlertRuleIn) -> None:
    from app.services.m365 import alerts as al
    from app.services.system_mail import split_recipients
    if body.kind not in al.KINDS:
        raise HTTPException(status_code=422, detail="סוג התראה לא מוכר")
    bad = [r for r in split_recipients(body.recipients) if "@" not in r or " " in r]
    if bad:
        raise HTTPException(status_code=422, detail=f"כתובת לא תקינה: {bad[0]}")


@router.post("/alerts/rules")
async def alert_create(body: AlertRuleIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    from app.models.m365 import M365AlertRule
    from app.services.m365 import alerts as al
    _check_rule(body)
    r = M365AlertRule(name=body.name.strip(), kind=body.kind, enabled=body.enabled, params=al.normalize_params(body.kind, body.params),
                      tenants=body.tenants, recipients=(body.recipients or "").strip() or None, repeat_days=body.repeat_days, created_by=user.username)
    db.add(r)
    await db.commit()
    await db.refresh(r)
    await _audit(request, user, "M365_ALERT_CREATE", {"rule": r.name, "kind": r.kind})
    return _rule_out(r)


@router.put("/alerts/rules/{rid}")
async def alert_update(rid: int, body: AlertRuleIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    from app.models.m365 import M365AlertRule
    from app.services.m365 import alerts as al
    _check_rule(body)
    r = await db.get(M365AlertRule, rid)
    if not r:
        raise HTTPException(status_code=404, detail="הכלל לא נמצא")
    r.name, r.kind, r.enabled = body.name.strip(), body.kind, body.enabled
    r.params, r.tenants = al.normalize_params(body.kind, body.params), body.tenants
    r.recipients, r.repeat_days = (body.recipients or "").strip() or None, body.repeat_days
    await db.commit()
    await db.refresh(r)
    await _audit(request, user, "M365_ALERT_UPDATE", {"rule": r.name, "enabled": r.enabled})
    return _rule_out(r)


@router.delete("/alerts/rules/{rid}")
async def alert_delete(rid: int, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    from app.models.m365 import M365AlertRule
    r = await db.get(M365AlertRule, rid)
    if not r:
        raise HTTPException(status_code=404, detail="הכלל לא נמצא")
    await db.delete(r)
    await db.commit()
    await _audit(request, user, "M365_ALERT_DELETE", {"rule": r.name})
    return {"ok": True}


@router.post("/alerts/preview")
async def alert_preview(body: AlertRuleIn, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read), rule_id: Optional[int] = None):
    """What the rule (saved or as typed) finds right now in each tenant, and what of it would still be sent."""
    from app.models.m365 import M365AlertRule
    from app.services.m365 import alerts as al
    _check_rule(body)
    r = M365AlertRule(id=rule_id, name=body.name, kind=body.kind, enabled=True, params=al.normalize_params(body.kind, body.params),
                      tenants=body.tenants, recipients=body.recipients, repeat_days=body.repeat_days)
    res = await al.preview(db, r)
    db.expunge_all()
    return {"tenants": res, "recipients": await al.recipients_of(db, r)}


@router.post("/alerts/rules/{rid}/test")
async def alert_test(rid: int, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """A test e-mail with what the rule finds now (or a sample line), to its recipients; nothing is marked as sent."""
    from app.models.m365 import M365AlertRule
    from app.services.m365 import alerts as al
    r = await db.get(M365AlertRule, rid)
    if not r:
        raise HTTPException(status_code=404, detail="הכלל לא נמצא")
    found = await al.preview(db, r)
    first = next((x for x in found if x["items"]), None)
    items = first["items"][:20] if first else [{"key": "test", "title": "שורת דוגמה — כרגע אין פריטים לכלל הזה", "detail": "", "severity": "info"}]
    t = await db.get(M365Tenant, first["tenant_ref"]) if first and first.get("tenant_ref") else None
    res = await al.send(db, r, t, first["company"] if first else "דוגמה", items, datetime.now(timezone.utc), test=True)
    await _audit(request, user, "M365_ALERT_TEST", {"rule": r.name, "status": res["status"]})
    return res


class AlertSettingsIn(BaseModel):
    alert_recipients: str = Field("", max_length=2000)
    allowed_countries: list[str] = ["IL"]
    signin_days: int = Field(7, ge=1, le=30)
    failed_per_user: int = Field(10, ge=3, le=1000)
    spray_users: int = Field(5, ge=2, le=1000)
    travel_hours: int = Field(3, ge=1, le=48)


@router.put("/alerts/settings")
async def alert_settings(body: AlertSettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """Default recipients of the alerts and the thresholds of the sign-in analysis (used from the next sync)."""
    from app.services.system_mail import split_recipients
    bad = [r for r in split_recipients(body.alert_recipients) if "@" not in r or " " in r]
    if bad:
        raise HTTPException(status_code=422, detail=f"כתובת לא תקינה: {bad[0]}")
    row = await get_or_create(db)
    opts = options(row)
    opts.update({"alert_recipients": body.alert_recipients.strip(), "allowed_countries": _countries(body.allowed_countries) or ["IL"],
                 "signin_days": body.signin_days, "failed_per_user": body.failed_per_user, "spray_users": body.spray_users, "travel_hours": body.travel_hours})
    row.options = opts
    await db.commit()
    await _audit(request, user, "M365_ALERT_SETTINGS", {k: opts[k] for k in ("allowed_countries", "signin_days", "failed_per_user", "spray_users", "travel_hours")})
    return {k: opts[k] for k in ("alert_recipients", "allowed_countries", "signin_days", "failed_per_user", "spray_users", "travel_hours")}
