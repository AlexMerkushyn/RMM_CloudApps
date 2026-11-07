"""
Employees ↔ Priority contacts (services/priority_sync/, docs/PRIORITY_SYNC.md).

GET/PUT /priority-sync/settings                    the options and the Priority columns            priority_sync.settings
GET     /priority-sync/companies                   companies, whether they sync, last run          priority_sync.run read
PUT     /priority-sync/companies/{id}              turn the automatic sync of a company on / off   priority_sync.run write
GET     /priority-sync/company/{id}                state for the employees page                    run read or portfolio.employees read
POST    /priority-sync/company/{id}/check          a dry run: what would change (nothing written)  priority_sync.run read
POST    /priority-sync/company/{id}/run            «סנכרון עכשיו» (Celery)                         priority_sync.run write
GET     /priority-sync/runs, /runs/{id}            the log                                         priority_sync.run read
GET     /priority-sync/deletions                   waiting / done / cancelled deletions            cancel, run read or employees read
POST    /priority-sync/deletions/{id}/cancel       bring a waiting employee back                    priority_sync.cancel (Creator always)
Companies ↔ Priority customers (services/priority_sync/customers.py):
GET     /priority-sync/customers?q=                the Priority customers (picker, cached 10 min)  run or customers read
PUT     /priority-sync/companies/{id}/custname     the company's customer number («דף הבית»)      run or customers write
GET     /priority-sync/customers/match             every customer ↔ portal company (wizard)        customers read
POST    /priority-sync/customers/apply             link / create + first sync (dry_run = preview)  customers write (+ companies write to create)
POST    /priority-sync/customers/sync              the company data sync (dry_run synchronous)     customers read / write
POST    /priority-sync/customers/parents           «חברת אם» of imported companies                  customers write + companies write
POST    /priority-sync/customers/refresh           our copy of the customers from Priority (1 call) run or customers read
GET     /priority-sync/usage                       Priority calls per day (paid API)               run or customers read
"""
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, user_can
from app.models.company import Company
from app.models.employee import Employee
from app.models.priority_sync import PrioritySyncCompany, PrioritySyncDeletion, PrioritySyncRun
from app.models.user import User
from app.services import portfolio_home as ph
from app.services.priority_sync import engine
from app.services.priority_sync.columns import COLUMNS, DIRECTIONS, NEVER
from app.services.priority_sync.port import SyncError, port_for
from app.services.priority_sync.settings import load, normalize
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/priority-sync", tags=["priority-sync"])
settings_read = check_permission("priority_sync.settings", "read")
settings_write = check_permission("priority_sync.settings", "write")
run_read = check_permission("priority_sync.run", "read")
run_write = check_permission("priority_sync.run", "write")
cancel_perm = check_permission("priority_sync.cancel", "write")
company_view = check_any_permission(["priority_sync.run", "portfolio.employees"], "read")


def _iso(v):
    return v.isoformat() if v else None


async def _company(db: AsyncSession, cid: UUID) -> Company:
    c = await db.get(Company, cid)
    if not c:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    return c


def _del_out(d: PrioritySyncDeletion, company: Optional[str] = None) -> dict:
    return {"id": str(d.id), "company_id": str(d.company_id), "company": company, "employee_id": str(d.employee_id) if d.employee_id else None,
            "name": d.name, "email": d.email, "custname": d.custname, "mode": d.mode, "status": d.status, "requested_by": d.requested_by,
            "requested_at": _iso(d.requested_at), "due_at": _iso(d.due_at), "cancelled_by": d.cancelled_by, "cancelled_at": _iso(d.cancelled_at),
            "done_at": _iso(d.done_at), "result": d.result, "linked": bool(d.priority_key)}


def _run_out(r: PrioritySyncRun, rows: bool = False) -> dict:
    out = {"id": r.id, "company_id": str(r.company_id), "custname": r.custname, "trigger": r.trigger, "dry_run": r.dry_run,
           "user_name": r.user_name, "started_at": _iso(r.started_at), "finished_at": _iso(r.finished_at), "status": r.status,
           "counts": r.counts or {}, "error": r.error}
    if rows:
        out["rows"] = r.rows or []
    return out


# ---------- settings ----------

@router.get("/settings")
async def get_settings(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    row, opts = await load(db)
    from app.services.priority_sync.customer_columns import CUSTOMER_COLUMNS
    return {"options": opts, "updated_by": row.updated_by, "updated_at": _iso(row.updated_at), "directions": DIRECTIONS, "never": NEVER,
            "customer_columns": [{"column": c, "label": m[0], "type": m[1], "max_length": m[2], "writable": m[3]}
                                 for c, m in CUSTOMER_COLUMNS.items() if c != "CUSTNAME"],
            "columns": [{"column": c, "label": m[0], "type": m[1], "max_length": m[2], "writable": m[3], "builtin": m[4]} for c, m in COLUMNS.items()]}


class SettingsIn(BaseModel):
    options: dict


@router.put("/settings")
async def save_settings(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    row, before = await load(db)
    opts = normalize(body.options)
    row.options, row.updated_by = opts, user.username
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PRIORITY_SYNC_SETTINGS", module="priority_sync",
                          ip_address=client_ip(request), details={"enabled": opts["enabled"], "was": before["enabled"],
                                                                  "interval_hours": opts["interval_hours"], "delete": opts["delete"]})
    return {"options": opts}


# ---------- companies ----------

@router.get("/companies")
async def companies(db: AsyncSession = Depends(get_db), _u: User = Depends(run_read)):
    _row, opts = await load(db)
    states = {s.company_id: s for s in (await db.execute(select(PrioritySyncCompany))).scalars().all()}
    linked = dict((await db.execute(select(Employee.company_id, func.count()).where(Employee.priority_key.isnot(None))
                                    .group_by(Employee.company_id))).all())
    total = dict((await db.execute(select(Employee.company_id, func.count()).group_by(Employee.company_id))).all())
    waiting = dict((await db.execute(select(PrioritySyncDeletion.company_id, func.count()).where(PrioritySyncDeletion.status == "pending")
                                     .group_by(PrioritySyncDeletion.company_id))).all())
    out = []
    for c in (await db.execute(select(Company).where(Company.is_active.isnot(False)).order_by(Company.name))).scalars().all():
        cust = ph.custname_of(c.portfolio_data)
        s = states.get(c.id)
        enabled = (s.enabled if s else opts["companies"] == "all") and bool(cust)
        out.append({"company_id": str(c.id), "company": c.name, "custname": cust or None, "enabled": enabled,
                    "explicit": s is not None, "last_run_at": _iso(s.last_run_at) if s else None, "last_status": s.last_status if s else None,
                    "last_error": s.last_error if s else None, "employees": total.get(c.id, 0), "linked": linked.get(c.id, 0),
                    "waiting": waiting.get(c.id, 0)})
    return {"enabled": opts["enabled"], "interval_hours": opts["interval_hours"], "mode": opts["companies"], "companies": out}


class CompanyIn(BaseModel):
    enabled: bool


@router.put("/companies/{cid}")
async def set_company(cid: UUID, body: CompanyIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(run_write)):
    company = await _company(db, cid)
    if body.enabled and not ph.custname_of(company.portfolio_data):
        raise HTTPException(status_code=409, detail="לחברה אין מספר לקוח ב-Priority — מלאו אותו בדף הבית")
    s = await db.get(PrioritySyncCompany, cid)
    if s is None:
        s = PrioritySyncCompany(company_id=cid)
        db.add(s)
    s.enabled, s.updated_by = body.enabled, user.username
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PRIORITY_SYNC_COMPANY", module="priority_sync",
                          ip_address=client_ip(request), details={"company": company.name, "enabled": body.enabled})
    return {"ok": True}


@router.get("/company/{cid}")
async def company_state(cid: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(company_view)):
    company = await _company(db, cid)
    _row, opts = await load(db)
    s = await db.get(PrioritySyncCompany, cid)
    cust = ph.custname_of(company.portfolio_data)
    enabled = bool(cust) and (s.enabled if s else opts["companies"] == "all")
    last = (await db.execute(select(PrioritySyncRun).where(PrioritySyncRun.company_id == cid, PrioritySyncRun.dry_run.is_(False))
                             .order_by(desc(PrioritySyncRun.id)).limit(1))).scalars().first()
    pending = (await db.execute(select(PrioritySyncDeletion).where(PrioritySyncDeletion.company_id == cid, PrioritySyncDeletion.status == "pending")
                                .order_by(PrioritySyncDeletion.due_at))).scalars().all()
    from datetime import timedelta
    nxt = None
    if opts["enabled"] and enabled:
        nxt = (s.last_run_at + timedelta(hours=opts["interval_hours"])) if s and s.last_run_at else None
    return {"sync_on": opts["enabled"], "enabled": enabled, "custname": cust or None, "interval_hours": opts["interval_hours"],
            "last_run": _run_out(last) if last else None, "next_run_at": _iso(nxt), "pending": [_del_out(d) for d in pending],
            "delete": {k: opts["delete"][k] for k in ("enabled", "delay_days", "mode", "require_permission")},
            "can_run": user_can(user, "priority_sync.run", "write"), "can_check": user_can(user, "priority_sync.run", "read"),
            "can_cancel": user_can(user, "priority_sync.cancel", "write"),
            "can_delete_linked": not opts["delete"]["require_permission"] or user_can(user, "priority_sync.delete", "write")}


@router.post("/company/{cid}/check")
async def check(cid: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(run_read)):
    """What a run would do now — reads Priority, writes nothing (the run is logged as «בדיקה»)."""
    company = await _company(db, cid)
    _row, opts = await load(db)
    try:
        port = await port_for(db)
    except SyncError as e:
        raise HTTPException(status_code=409, detail=str(e))
    rec = await engine.run(db, company, port, opts, "check", user.username, dry_run=True, mode="pull")
    return _run_out(rec, rows=True)


@router.post("/company/{cid}/run")
async def run_now(cid: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(run_write)):
    company = await _company(db, cid)
    if not ph.custname_of(company.portfolio_data):
        raise HTTPException(status_code=409, detail="לחברה אין מספר לקוח ב-Priority — מלאו אותו בדף הבית")
    from app.tasks.priority_sync_tasks import priority_sync_run
    priority_sync_run.delay(str(cid), user.username)
    await log_audit_event(user_id=user.id, user_name=user.username, action="PRIORITY_SYNC_RUN", module="priority_sync",
                          ip_address=client_ip(request), details={"company": company.name})
    return {"queued": True}


@router.get("/runs")
async def runs(company: Optional[UUID] = None, limit: int = Query(100, ge=1, le=500), db: AsyncSession = Depends(get_db),
               _u: User = Depends(run_read)):
    q = select(PrioritySyncRun).order_by(desc(PrioritySyncRun.id)).limit(limit)
    if company:
        q = q.where(PrioritySyncRun.company_id == company)
    names = dict((await db.execute(select(Company.id, Company.name))).all())
    return [{**_run_out(r), "company": names.get(r.company_id)} for r in (await db.execute(q)).scalars().all()]


@router.get("/runs/{rid}")
async def run_detail(rid: int, db: AsyncSession = Depends(get_db), _u: User = Depends(run_read)):
    r = await db.get(PrioritySyncRun, rid)
    if not r:
        raise HTTPException(status_code=404, detail="לא נמצא")
    return _run_out(r, rows=True)


# ---------- deletions ----------

deletions_view = check_any_permission(["priority_sync.cancel", "priority_sync.run", "portfolio.employees"], "read")


@router.get("/deletions")
async def deletions(status: Optional[str] = Query(None, pattern="^(pending|done|cancelled|failed)$"), company: Optional[UUID] = None,
                    db: AsyncSession = Depends(get_db), user: User = Depends(deletions_view)):
    if not company and not (user_can(user, "priority_sync.run", "read") or user_can(user, "priority_sync.cancel", "write")):
        raise HTTPException(status_code=403, detail="צריך לבחור חברה")
    q = select(PrioritySyncDeletion).order_by(desc(PrioritySyncDeletion.requested_at)).limit(500)
    if status:
        q = q.where(PrioritySyncDeletion.status == status)
    if company:
        q = q.where(PrioritySyncDeletion.company_id == company)
    names = dict((await db.execute(select(Company.id, Company.name))).all())
    return [_del_out(d, names.get(d.company_id)) for d in (await db.execute(q)).scalars().all()]


@router.post("/deletions/{did}/cancel")
async def cancel(did: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(cancel_perm)):
    from app.services.priority_sync import deletions as dl
    d = await db.get(PrioritySyncDeletion, did)
    if not d:
        raise HTTPException(status_code=404, detail="לא נמצא")
    if d.status != "pending":
        raise HTTPException(status_code=409, detail="המחיקה כבר בוצעה או בוטלה")
    await dl.cancel(db, d, user.username)
    await log_audit_event(user_id=user.id, user_name=user.username, action="PRIORITY_SYNC_DELETE_CANCEL", module="priority_sync",
                          ip_address=client_ip(request), details={"employee": d.name, "company_id": str(d.company_id)})
    return _del_out(d)


# ---------- companies ↔ Priority customers ----------

from app.services.priority_sync import customers as cust  # noqa: E402

relink_perm = check_permission("priority_sync.relink", "write")
cust_read = check_permission("priority_sync.customers", "read")
cust_write = check_permission("priority_sync.customers", "write")
pick_read = check_any_permission(["priority_sync.run", "priority_sync.customers"], "read")
pick_write = check_any_permission(["priority_sync.run", "priority_sync.customers"], "write")


async def _port(db: AsyncSession):
    try:
        return await port_for(db)
    except SyncError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.get("/customers")
async def customer_search(q: str = Query("", max_length=60), limit: int = Query(30, ge=1, le=200), force: bool = False,
                          db: AsyncSession = Depends(get_db), _u: User = Depends(pick_read)):
    from app.services.mail2priority.priority_client import PriorityError
    _row, opts = await load(db)
    try:
        await cust.ensure_fresh(db, await _port(db), opts, force)    # our copy — Priority is called only when it is old
    except PriorityError as e:
        raise HTTPException(status_code=502, detail=f"Priority: {e}")
    rows = await cust.customer_list(db)
    t = q.strip().lower()
    hits = [r for r in rows if not t or t in r["custname"].lower() or t in r["custdes"].lower()]
    hits.sort(key=lambda r: (r["inactive"], not r["custname"].lower().startswith(t), r["custdes"]))
    return {"total": len(rows), "items": hits[:limit]}


class CustnameIn(BaseModel):
    custname: Optional[str] = None


@router.put("/companies/{cid}/custname")
async def set_custname(cid: UUID, body: CustnameIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(pick_write)):
    from sqlalchemy.orm.attributes import flag_modified
    company = await _company(db, cid)
    value = (body.custname or "").strip().upper()
    old = (ph.custname_of(company.portfolio_data) or "").upper()
    # another customer only after cancelling the link (owner 2026-10-21); cancelling a filled link is priority_sync.relink
    if old and value and value != old:
        raise HTTPException(status_code=409, detail=f"החברה כבר משויכת ללקוח {old} ב-Priority — בטלו את השיוך קודם")
    if old and not value and not user_can(user, "priority_sync.relink", "write"):
        raise HTTPException(status_code=403, detail="ביטול שיוך ללקוח Priority דורש את ההרשאה «ביטול / החלפת שיוך ללקוח Priority»")
    if value:
        known = {r["custname"] for r in await cust.customer_list(db)}
        if value not in known:
            raise HTTPException(status_code=422, detail=f"הלקוח {value} לא קיים ב-Priority")
        other = next((c for c in (await db.execute(select(Company).where(Company.id != cid))).scalars().all()
                      if ph.custname_of(c.portfolio_data) == value), None)
        if other:
            raise HTTPException(status_code=409, detail=f"הלקוח {value} כבר משויך לחברה «{other.name}»")
    template = await cust._template(db)
    page = cust.set_custname(cust.page_of(company, template), value or None)
    company.portfolio_data = ph.normalize(page)
    flag_modified(company, "portfolio_data")
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PRIORITY_CUSTNAME", module="priority_sync",
                          ip_address=client_ip(request), details={"company": company.name, "custname": value or None})
    return {"custname": ph.custname_of(company.portfolio_data) or None}


@router.get("/customers/match")
async def customers_match(include_inactive: Optional[bool] = None, force: bool = False, db: AsyncSession = Depends(get_db),
                          _u: User = Depends(cust_read)):
    from app.services.mail2priority.priority_client import PriorityError
    _row, opts = await load(db)
    inc = opts["customers"]["include_inactive"] if include_inactive is None else include_inactive
    try:
        return await cust.match(db, await _port(db), opts, inc, force)
    except PriorityError as e:
        raise HTTPException(status_code=502, detail=f"Priority: {e}")


class ApplyRow(BaseModel):
    custname: str
    action: str                        # link | create | skip
    company_id: Optional[str] = None
    rename: bool = False               # link: the portal name ← the name in Priority


class ApplyIn(BaseModel):
    rows: list[ApplyRow]
    first: str = "fill_empty"          # fill_empty | priority | portal
    dry_run: bool = True


@router.post("/customers/apply")
async def customers_apply(body: ApplyIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(cust_write)):
    if body.first not in ("fill_empty", "priority", "portal"):
        raise HTTPException(status_code=422, detail="מצב סנכרון ראשון לא תקין")
    if len(body.rows) > 3000:
        raise HTTPException(status_code=422, detail="יותר מדי שורות")
    if any(r.action == "create" for r in body.rows) and not user_can(user, "companies", "write"):
        raise HTTPException(status_code=403, detail="יצירת חברות דורשת הרשאת עריכה ב«חברות»")
    _row, opts = await load(db)
    res = await cust.apply(db, await _port(db), opts, [r.model_dump() for r in body.rows], body.first, user.username, body.dry_run)
    if not body.dry_run:
        await log_audit_event(user_id=user.id, user_name=user.username, action="PRIORITY_CUSTOMERS_APPLY", module="priority_sync",
                              ip_address=client_ip(request), details={"linked": sum(r["action"] == "link" for r in res),
                                                                      "created": sum(r["action"] == "create" for r in res),
                                                                      "errors": sum(r["action"] == "error" for r in res)})
    return res


class CustSyncIn(BaseModel):
    company_ids: Optional[list[str]] = None
    dry_run: bool = True
    refresh: bool = True                 # the first batch of a run refreshes our copy; the next ones reuse it


@router.post("/customers/sync")
async def customers_sync(body: CustSyncIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(cust_read)):
    _row, opts = await load(db)
    if body.dry_run:
        return await cust.sync_all(db, await _port(db), opts, "check", user.username, company_ids=body.company_ids, dry_run=True,
                                   refresh_copy=body.refresh)
    if not user_can(user, "priority_sync.customers", "write"):
        raise HTTPException(status_code=403, detail="אין הרשאה")
    if body.company_ids is not None and len(body.company_ids) <= 25:
        # a batch the UI drives (progress shown there): run here and answer with the result of every company
        res = await cust.sync_all(db, await _port(db), opts, "manual", user.username, company_ids=body.company_ids, refresh_copy=body.refresh)
        await log_audit_event(user_id=user.id, user_name=user.username, action="PRIORITY_CUSTOMERS_SYNC", module="priority_sync",
                              ip_address=client_ip(request), details={"companies": len(body.company_ids),
                                                                      "updated": sum(r["action"] == "update" for r in res),
                                                                      "errors": sum(r["action"] == "error" for r in res)})
        return res
    from app.tasks.priority_sync_tasks import priority_customers_sync
    priority_customers_sync.delay(body.company_ids, user.username)
    await log_audit_event(user_id=user.id, user_name=user.username, action="PRIORITY_CUSTOMERS_SYNC", module="priority_sync",
                          ip_address=client_ip(request), details={"companies": len(body.company_ids) if body.company_ids else "all"})
    return {"queued": True}


class ParentRow(BaseModel):
    custname: str
    parent_company_id: Optional[str] = None
    parent_custname: Optional[str] = None


class ParentsIn(BaseModel):
    rows: list[ParentRow]
    dry_run: bool = False


@router.post("/customers/parents")
async def customers_parents(body: ParentsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(cust_write)):
    """«חברת אם» of the imported companies (after every batch of the import — a parent may be created in a later one)."""
    if not user_can(user, "companies", "write"):
        raise HTTPException(status_code=403, detail="שינוי חברת אם דורש הרשאת עריכה ב«חברות»")
    res = await cust.set_parents(db, [r.model_dump() for r in body.rows[:3000]], dry_run=body.dry_run)
    await log_audit_event(user_id=user.id, user_name=user.username, action="PRIORITY_CUSTOMERS_PARENTS", module="priority_sync",
                          ip_address=client_ip(request), details={"set": sum(r["action"] == "parent" for r in res), "errors": sum(r["action"] == "error" for r in res)})
    return res


@router.post("/customers/refresh")
async def customers_refresh(db: AsyncSession = Depends(get_db), _u: User = Depends(pick_read)):
    """Our copy of the customers from Priority now (one call)."""
    from app.services.mail2priority.priority_client import PriorityError
    _row, opts = await load(db)
    wait = await cust.refresh_wait(db, opts)
    if wait:
        raise HTTPException(status_code=429, detail=f"העותק עודכן לאחרונה — אפשר לרענן שוב בעוד {-(-wait // 60)} דקות "
                                                    f"(המגבלה נקבעת בהגדרות סנכרון Priority)", headers={"Retry-After": str(wait)})
    try:
        n = await cust.refresh(db, await _port(db), opts)
    except PriorityError as e:
        raise HTTPException(status_code=502, detail=f"Priority: {e}")
    at = await cust.copy_age(db)
    return {"customers": n, "fetched_at": _iso(at)}


@router.get("/usage")
async def api_usage(days: int = Query(14, ge=1, le=40), db: AsyncSession = Depends(get_db), _u: User = Depends(pick_read)):
    """Priority calls of this module per day and kind (the API is paid per call) and the age of our customers copy."""
    from app.services.priority_sync.port import usage
    return {"days": usage(days), "customers_fetched_at": _iso(await cust.copy_age(db))}


# ---------- the approval of what Microsoft 365 / Active Directory brought (services/priority_sync/approval.py) ----------

approval_read = check_any_permission(["priority_sync.run", "m365.priority", "portfolio.employee_approve"], "read")
# approving people is its own permission (owner 2026-10-17; Creator always)
approval_write = check_permission("portfolio.employee_approve", "write")


@router.get("/company/{cid}/approval")
async def approval_plan(cid: UUID, source: Optional[str] = Query(None, pattern="^(m365|ad)$"), fresh: bool = False,
                        db: AsyncSession = Depends(get_db), _u: User = Depends(approval_read)):
    """Employees from M365 / AD waiting for the approval, and what it would write to Priority (nothing is written).
    `source` — one tab's people. A company without Priority: the approval only adds them to «עובדים» (`local`)."""
    from app.services import employee_identity as ident
    from app.services.priority_sync import approval
    company = await _company(db, cid)
    if not await ident.uses_priority(db, company):
        return await approval.local_plan(db, company, source)
    _row, opts = await load(db)
    try:
        # our copy of the contacts (≤ 30 minutes) unless «רענון מ-Priority» (`fresh`) — the API is paid per call
        return await approval.plan(db, company, await _port(db), opts, source=source, fresh=fresh)
    except SyncError as e:
        raise HTTPException(status_code=409, detail=str(e))


class ApproveIn(BaseModel):
    employee_ids: list[UUID]


@router.post("/company/{cid}/approve")
async def approval_execute(cid: UUID, body: ApproveIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(approval_write)):
    from app.models.m365 import M365Tenant
    from app.services.priority_sync import approval
    company = await _company(db, cid)
    if not body.employee_ids:
        raise HTTPException(status_code=422, detail="לא נבחרו שורות")
    from app.services import employee_identity as ident
    if not await ident.uses_priority(db, company):
        res = await approval.approve_local(db, company, {str(i) for i in body.employee_ids})
        await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEES_APPROVE_LOCAL", module="priority_sync",
                              ip_address=client_ip(request), details={"company": company.name, "counts": res["counts"]})
        return {"id": None, "custname": None, **res}
    # «אישור לעובדים»: they join «עובדים» marked approved — Priority gets them only by «עדכון ב-Priority» there (2026-10-17)
    res = await approval.mark(db, company, {str(i) for i in body.employee_ids}, user.username)
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEES_APPROVE", module="priority_sync",
                          ip_address=client_ip(request), details={"company": company.name, "counts": res["counts"]})
    return {"id": None, "custname": ph.custname_of(company.portfolio_data), **res}


@router.get("/company/{cid}/approvals")
async def approval_runs(cid: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(approval_read)):
    from app.models.m365 import M365PushRun
    rows = (await db.execute(select(M365PushRun).where(M365PushRun.company_id == cid).order_by(desc(M365PushRun.id)).limit(30))).scalars().all()
    return [{"id": r.id, "custname": r.custname, "trigger": r.trigger, "user_name": r.user_name, "at": _iso(r.started_at),
             "counts": r.counts, "rows": r.rows} for r in rows]


# ---------- cancel / move a company's link to a Priority customer (owner 2026-10-17, priority_sync.relink) ----------

class RelinkIn(BaseModel):
    company_id: UUID
    custname: Optional[str] = None       # None = cancel the link; a number = link this company to it (moved from another one)


@router.post("/customers/relink")
async def relink(body: RelinkIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(relink_perm)):
    """Cancel a company's link (clears «מספר לקוח ב-Priority») or link it to another customer — a customer linked to another
    company is moved from it. The employees of a company that changes customer lose their contact links (matched again by
    the next sync — never marked «לא פעיל»). Nothing is written to Priority."""
    from sqlalchemy.orm.attributes import flag_modified
    from app.services.priority_sync import customers as cust
    company = await _company(db, body.company_id)
    old = (ph.custname_of(company.portfolio_data) or "").upper()
    new = (body.custname or "").strip().upper() or None
    if new and new == old:
        return {"ok": True, "custname": old}
    moved_from = None
    if new:
        from app.models.priority_sync import PriorityCustomer
        if await db.get(PriorityCustomer, new) is None:
            raise HTTPException(status_code=404, detail=f"הלקוח {new} לא נמצא בעותק הלקוחות מ-Priority (רענון ברשימה)")
        # never moved / replaced in one step (owner 2026-10-21): cancel the existing link first
        if old:
            raise HTTPException(status_code=409, detail=f"החברה כבר משויכת ללקוח {old} — בטלו את השיוך קודם")
        other = await cust.company_of(db, new, exclude=company.id)
        if other is not None:
            raise HTTPException(status_code=409, detail=f"הלקוח {new} כבר משויך לחברה «{other.name}» — בטלו שם את השיוך קודם")
    page = cust.page_of(company, await cust._template(db))
    cust.set_custname(page, new)
    company.portfolio_data = ph.normalize(page)
    flag_modified(company, "portfolio_data")
    if old:
        await cust.forget_employee_links(db, company.id)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PRIORITY_RELINK", module="priority_sync", target_id=str(company.id),
                          ip_address=client_ip(request), details={"company": company.name, "from": old or None, "to": new, "moved_from": moved_from})
    return {"ok": True, "custname": new, "moved_from": moved_from}
