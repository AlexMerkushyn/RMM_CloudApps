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
    return {"options": opts, "updated_by": row.updated_by, "updated_at": _iso(row.updated_at), "directions": DIRECTIONS, "never": NEVER,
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
    rec = await engine.run(db, company, port, opts, "check", user.username, dry_run=True)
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
