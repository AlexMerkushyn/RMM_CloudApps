"""
The customer-site fields of an employee (owner 2026-10-13, docs/PRIORITY_SYNC.md «אתר הלקוחות»):
«סיסמה לאתר» (Priority EPIL_SITEPASS), «משתמש ראשי באתר הלקוחות» (EPIL_SITESERVMAIN) and «גישה לאתר הלקוחות»
(EPIL_SITESERV) — the two flags are switched by a click and written to Priority at once (owner 2026-10-13 / 2026-10-18).

The password is kept on the employee Fernet-encrypted (services/site_password.py); it is shown only with
portfolio.employee_passwords:read and every reveal is audited; a new one (write) waits as «not sent» until a person
presses «סנכרון עם Priority» (or the employee is approved / created by the sync). It never goes into a response other
than the reveal, a log, a plan row or an export.
"""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.company import Company
from app.models.employee import Employee
from app.models.user import User
from app.services import site_password as sp
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/companies/{company_id}/employees", tags=["employees"])

pw_read = check_permission("portfolio.employee_passwords", "read")
pw_write = check_permission("portfolio.employee_passwords", "write")
emp_write = check_permission("portfolio.employees", "write")


async def _employee(db: AsyncSession, company_id: UUID, eid: UUID) -> tuple[Company, Employee]:
    company = await db.get(Company, company_id)
    e = (await db.execute(select(Employee).where(Employee.id == eid, Employee.company_id == company_id))).scalars().first()
    if not company or not e:
        raise HTTPException(status_code=404, detail="Employee not found")
    return company, e


async def _audit(request: Request, user: User, action: str, e: Employee, details: dict | None = None) -> None:
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="portfolio.employees",
                          target_id=str(e.id), ip_address=client_ip(request), details={"employee": e.full_name, **(details or {})})


async def _push(db: AsyncSession, company: Company, e: Employee, fields: dict) -> None:
    """One PATCH of the employee's contact in Priority (only through port.py; the module must be on)."""
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    from app.services import portfolio_home as ph
    from app.services.priority_sync.port import PriorityError, SyncError, port_for
    if not module_enabled(await get_module_settings(db), "priority_sync"):
        raise HTTPException(status_code=409, detail="מודול הסנכרון עם Priority כבוי")
    key = e.priority_key or {}
    custname = key.get("custname") or ph.custname_of(company.portfolio_data)
    if not e.priority_linked or not custname:
        raise HTTPException(status_code=409, detail="העובד עדיין לא איש קשר ב-Priority — הסנכרון יצור אותו עם הסיסמה")
    try:
        port = await port_for(db)
        await run_in_threadpool(port.update, custname, {"NAME": key["NAME"], "FIRM": key.get("FIRM") or ""}, fields)
    except SyncError as err:
        raise HTTPException(status_code=409, detail=str(err))
    except PriorityError as err:
        raise HTTPException(status_code=502, detail=f"Priority סירבה: {str(err)[:200]}")


@router.get("/{employee_id}/password")
async def reveal_password(company_id: UUID, employee_id: UUID, request: Request, db: AsyncSession = Depends(get_db),
                          user: User = Depends(pw_read)):
    _c, e = await _employee(db, company_id, employee_id)
    pw = sp.decrypt(e.site_password_enc)
    if pw:
        await _audit(request, user, "EMPLOYEE_SITE_PASSWORD_VIEW", e)
    return {"password": pw, "dirty": bool(e.site_password_dirty)}


class GenerateIn(BaseModel):
    push: bool = False             # also send it to Priority now


@router.post("/{employee_id}/password")
async def new_password(company_id: UUID, employee_id: UUID, body: GenerateIn, request: Request, db: AsyncSession = Depends(get_db),
                       user: User = Depends(pw_write)):
    from app.services.priority_sync.settings import load
    company, e = await _employee(db, company_id, employee_id)
    _row, opts = await load(db)
    pw = sp.generate(opts["site"]["password"])
    e.site_password_enc, e.site_password_at, e.site_password_dirty = sp.encrypt(pw), datetime.now(timezone.utc), True
    await db.commit()
    await _audit(request, user, "EMPLOYEE_SITE_PASSWORD_NEW", e)
    if body.push and e.priority_linked:
        return await _push_password(db, request, user, company, e)
    return {"password": pw, "dirty": True}


async def _push_password(db, request, user, company, e) -> dict:
    pw = sp.decrypt(e.site_password_enc)
    if not pw:
        raise HTTPException(status_code=409, detail="אין סיסמה לשליחה")
    await _push(db, company, e, {"EPIL_SITEPASS": pw})
    e.site_password_dirty = False
    await db.commit()
    await _audit(request, user, "EMPLOYEE_SITE_PASSWORD_PUSH", e)
    return {"password": pw, "dirty": False}


@router.post("/{employee_id}/password/push")
async def push_password(company_id: UUID, employee_id: UUID, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(pw_write)):
    company, e = await _employee(db, company_id, employee_id)
    out = await _push_password(db, request, user, company, e)
    return {"dirty": out["dirty"]}


class FlagIn(BaseModel):
    value: bool


async def _set_flag(db, request, user, company_id: UUID, employee_id: UUID, col: str, value: bool, action: str, on_value: str = "Y") -> dict:
    """A customer-site flag: written to Priority at once, then to the employee field linked to the column (and its sync
    snapshot, so the next sync sees no change)."""
    from sqlalchemy.orm.attributes import flag_modified
    from app.services import employee_fields as ef
    from app.services.priority_sync import engine
    company, e = await _employee(db, company_id, employee_id)
    await _push(db, company, e, {col: on_value if value else ""})
    f = engine.field_map(ef.normalize_settings(company.employee_settings)).get(col)
    if f:
        engine.set_portal(e, f, value if on_value == "Y" else (on_value if value else None))
        from app.services import employee_proposals as prop
        if col in (e.proposed or {}):
            prop.drop(e, {col})                 # the click decides — a waiting change of the same column goes
    pf = dict(e.priority_fields or {})
    pf[engine.SNAP] = {**(pf.get(engine.SNAP) or {}), col: on_value if value else ""}
    e.priority_fields = pf
    flag_modified(e, "priority_fields")
    await db.commit()
    await _audit(request, user, action, e, {"value": value})
    return {"value": value, "field": f["key"] if f else None}


@router.post("/{employee_id}/service-main")
async def set_service_main(company_id: UUID, employee_id: UUID, body: FlagIn, request: Request, db: AsyncSession = Depends(get_db),
                           user: User = Depends(emp_write)):
    """«משתמש ראשי באתר הלקוחות» (EPIL_SITESERVMAIN)."""
    from app.services.priority_sync.columns import SERVICE_MAIN
    return await _set_flag(db, request, user, company_id, employee_id, SERVICE_MAIN, body.value, "EMPLOYEE_SERVICE_MAIN")


@router.post("/{employee_id}/site-access")
async def set_site_access(company_id: UUID, employee_id: UUID, body: FlagIn, request: Request, db: AsyncSession = Depends(get_db),
                          user: User = Depends(emp_write)):
    """«גישה לאתר הלקוחות» (EPIL_SITESERV), owner 2026-10-18 — like «משתמש ראשי באתר הלקוחות»."""
    from app.services.priority_sync.columns import SITE_CONTACT
    return await _set_flag(db, request, user, company_id, employee_id, SITE_CONTACT, body.value, "EMPLOYEE_SITE_ACCESS")


@router.post("/{employee_id}/vip")
async def set_vip(company_id: UUID, employee_id: UUID, body: FlagIn, request: Request, db: AsyncSession = Depends(get_db),
                  user: User = Depends(emp_write)):
    """«קוד תפקיד» = VIP (Priority POSITIONCODE), owner 2026-10-18: on → «VIP», off → empty, written at once."""
    from app.services.priority_sync.columns import VIP_COLUMN, VIP_VALUE
    return await _set_flag(db, request, user, company_id, employee_id, VIP_COLUMN, body.value, "EMPLOYEE_VIP", on_value=VIP_VALUE)
