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
    from app.services.priority_sync.port import address, is_not_found
    key = e.priority_key or {}
    custname = key.get("custname") or ph.custname_of(company.portfolio_data)
    if not e.priority_linked or not custname:
        raise HTTPException(status_code=409, detail="העובד עדיין לא איש קשר ב-Priority — הסנכרון יצור אותו עם הסיסמה")
    try:
        port = await port_for(db)
        try:
            await run_in_threadpool(port.update, custname, address(key), fields)
        except PriorityError as err:
            if not is_not_found(err):
                raise
            # the stored key is stale (the contact renamed in Priority, spaces at the ends of its name, the company moved to
            # another customer): one read of the customer's contacts, find the person again, fix the key, write once more
            hit, where = await _find_again(port, e, [custname, ph.custname_of(company.portfolio_data)])
            if hit is None:
                raise HTTPException(status_code=409, detail="איש הקשר לא נמצא ב-Priority (אולי נמחק או הועבר ללקוח אחר) — "
                                                            "הריצו «סנכרן עכשיו מ-Priority» כדי לעדכן את הקישור")
            from sqlalchemy.orm.attributes import flag_modified
            from app.services.priority_sync.port import key_of
            e.priority_key = key_of(where, hit)
            flag_modified(e, "priority_key")
            await run_in_threadpool(port.update, where, address(e.priority_key), fields)
    except SyncError as err:
        raise HTTPException(status_code=409, detail=str(err))
    except PriorityError as err:
        raise HTTPException(status_code=502, detail=f"Priority סירבה: {str(err)[:200]}")


async def _find_again(port, e: Employee, custnames: list) -> tuple:
    """The employee's contact among the customer's contacts: Priority's own contact number (PHONE, kept in the sync
    snapshot), then the e-mail, a phone, the name. One read per customer (the API is paid per call)."""
    from app.services.mail2priority.priority_client import phone_keys
    snap = (e.priority_fields or {}).get("_sync") or {}
    pid = str(snap.get("PHONE") or "").strip()
    email = (e.email or "").strip().lower()
    phones = phone_keys(e.mobile_phone) | phone_keys(e.work_phone)
    name = (e.full_name or "").strip()
    for cn in dict.fromkeys(c for c in custnames if c):
        contacts = await run_in_threadpool(port.read, cn)
        for test in (lambda c: pid and str(c.get("PHONE") or "").strip() == pid,
                     lambda c: email and (c.get("EMAIL") or "").strip().lower() == email,
                     lambda c: phones and any(phone_keys(c.get(f)) & phones for f in ("CELLPHONE", "PHONENUM", "OFFICEPHONE")),
                     lambda c: name and (c.get("NAME") or "").strip() == name):
            hits = [c for c in contacts if test(c)]
            if len(hits) == 1:
                return hits[0], cn
    return None, None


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
    from app.services import employee_history as hist
    hist.record(db, e, "password", "manual", user.username, note="נוצרה סיסמה חדשה לאתר (ממתינה לשליחה ל-Priority)")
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
    from app.services import employee_history as hist
    hist.record(db, e, "push", "manual", user.username, note="הסיסמה לאתר נשלחה ל-Priority")
    await db.commit()
    await _audit(request, user, "EMPLOYEE_SITE_PASSWORD_PUSH", e)
    return {"password": pw, "dirty": False}


class BulkPasswordsIn(BaseModel):
    ids: list[UUID]


@router.post("/passwords")
async def new_passwords(company_id: UUID, body: BulkPasswordsIn, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(pw_write)):
    """«סיסמה חדשה למסומנים» (owner 2026-10-20): a new site password for each chosen employee (the settings' rules). They wait as
    «not sent» like a single new password — «שליחה ל-Priority» sends them (and a new contact gets it on creation). The
    passwords are not returned; each one is seen only through the audited reveal."""
    from app.services import employee_history as hist
    from app.services.priority_sync.settings import load
    if not body.ids:
        raise HTTPException(status_code=422, detail="לא נבחרו עובדים")
    _row, opts = await load(db)
    rows = (await db.execute(select(Employee).where(Employee.id.in_(body.ids), Employee.company_id == company_id,
                                                    Employee.hidden_at.is_(None), Employee.delete_due_at.is_(None)))).scalars().all()
    now = datetime.now(timezone.utc)
    for e in rows:
        e.site_password_enc, e.site_password_at, e.site_password_dirty = sp.encrypt(sp.generate(opts["site"]["password"])), now, True
        hist.record(db, e, "password", "manual", user.username, note="נוצרה סיסמה חדשה לאתר (ממתינה לשליחה ל-Priority)")
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_SITE_PASSWORD_BULK", module="portfolio.employees",
                          target_id=str(company_id), ip_address=client_ip(request), details={"employees": len(rows)})
    return {"count": len(rows), "ids": [str(e.id) for e in rows]}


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
    pf.pop("_error", None)
    e.priority_fields = pf
    flag_modified(e, "priority_fields")
    from app.services import employee_history as hist
    hist.record(db, e, "push", "manual", user.username, [{"field": col, "label": f["label"] if f else col, "old": "",
                                                          "new": (on_value if on_value != "Y" else "כן") if value else "(ריק)"}],
                "נכתב ב-Priority מיד בלחיצה")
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


class BulkFlagIn(BaseModel):
    ids: list[UUID]
    value: bool


@router.post("/site-access")
async def set_site_access_bulk(company_id: UUID, body: BulkFlagIn, request: Request, db: AsyncSession = Depends(get_db),
                               user: User = Depends(emp_write)):
    """«גישה לאתר הלקוחות» for the marked employees (owner 2026-10-22) — the same write as the click, one employee after the
    other. Priority is paid per call: an employee whose flag is already so, or who is not a Priority contact yet, costs
    nothing (counted in `same` / `skipped`); one failure does not stop the others."""
    from app.services.priority_sync import engine
    from app.services.priority_sync.columns import SITE_CONTACT
    if not body.ids:
        raise HTTPException(status_code=422, detail="לא נבחרו עובדים")
    if len(body.ids) > 200:
        raise HTTPException(status_code=422, detail="עד 200 עובדים בפעם אחת")
    rows = (await db.execute(select(Employee).where(Employee.id.in_(body.ids), Employee.company_id == company_id,
                                                    Employee.hidden_at.is_(None), Employee.delete_due_at.is_(None)))).scalars().all()
    want = "Y" if body.value else ""
    # read everything first: a rollback after a failure expires the loaded rows (no lazy loads in async)
    plan = [(e.id, e.full_name or "", bool(e.priority_linked), ((e.priority_fields or {}).get(engine.SNAP) or {}).get(SITE_CONTACT, "")) for e in rows]
    done, same, skipped, failed = [], [], [], []
    for eid, name, linked, current in plan:
        if not linked:
            skipped.append(name)
            continue
        if current == want:
            same.append(name)
            continue
        try:
            await _set_flag(db, request, user, company_id, eid, SITE_CONTACT, body.value, "EMPLOYEE_SITE_ACCESS")
            done.append(name)
        except HTTPException as err:
            await db.rollback()
            failed.append({"name": name, "error": str(err.detail)[:200]})
            if err.status_code == 409 and "כבוי" in str(err.detail):        # the sync module is off — nothing else will go
                break
    return {"done": len(done), "same": len(same), "skipped": skipped, "failed": failed}


@router.post("/{employee_id}/vip")
async def set_vip(company_id: UUID, employee_id: UUID, body: FlagIn, request: Request, db: AsyncSession = Depends(get_db),
                  user: User = Depends(emp_write)):
    """«קוד תפקיד» = VIP (Priority POSITIONCODE), owner 2026-10-18: on → «VIP», off → empty, written at once."""
    from app.services.priority_sync.columns import VIP_COLUMN, VIP_VALUE
    return await _set_flag(db, request, user, company_id, employee_id, VIP_COLUMN, body.value, "EMPLOYEE_VIP", on_value=VIP_VALUE)
