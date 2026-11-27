"""
Company employees (docs/PROJECT_STATE.md §5.3): the list, its field schema (services/employee_fields.py) and
Excel / CSV import and export (services/employee_import.py).

Read: portfolio.employees read (list, settings, export, template, import preview). Changes: write.
"""
import csv
import io
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified
from starlette.concurrency import run_in_threadpool

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip
from app.models.company import Company
from app.models.employee import Employee
from app.models.user import User
from app.schemas.employee import EmployeeBulkDelete, EmployeeCreate, EmployeeRead, EmployeeUpdate
from app.services import employee_fields as ef
from app.services import employee_import as ei
from app.services import employee_history as hist
from app.services.priority_sync.columns import VIP_COLUMN, VIP_VALUE
from app.utils.audit_logger import log_audit_event
from app.utils.spreadsheet import safe_row, safe_rows

router = APIRouter(prefix="/companies/{company_id}/employees", tags=["employees"])

read_perm = check_permission("portfolio.employees", "read")
write_perm = check_permission("portfolio.employees", "write")
NO_NAME = "עובד ללא שם"


async def _company(db: AsyncSession, company_id: UUID) -> Company:
    company = await db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    return company


def _settings(company: Company) -> dict:
    return ef.normalize_settings(company.employee_settings)


def _value(e: Employee, f: dict):
    return getattr(e, f["key"]) if f["builtin"] else (e.extra_data or {}).get(f["key"])


# ─── Values of one employee ────────────────────────────────────────────────────
def _apply(settings: dict, employee: Employee, data: Dict[str, Any], extra: Optional[Dict[str, Any]], *, partial: bool) -> List[str]:
    """
    Writes typed values to `employee`. data: built-in keys (+ terminated_date); extra: custom field values.
    Returns problems (Hebrew); the caller rejects the request when there are any.
    partial=True (update): only the given keys change.
    """
    problems: List[str] = []
    fields = {f["key"]: f for f in settings["fields"]}
    for key in ef.BUILTIN_KEYS:
        if key in data:
            value, problem = ef.coerce(fields[key], data[key])
            if problem:
                problems.append(f"{fields[key]['label']}: {problem}")
            setattr(employee, key, value if value is not None else None)
    if extra is not None:
        current = dict(employee.extra_data or {}) if partial else {}
        before = dict(employee.extra_data or {})
        for key, raw in extra.items():
            f = fields.get(key)
            if not f or f["builtin"]:
                continue                       # unknown keys (deleted fields) are not stored
            if (f.get("priority") == VIP_COLUMN and f["type"] in ("text", "select") and ef.plain_text(raw)
                    and ef.plain_text(raw) != ef.plain_text(before.get(key))):
                raw = VIP_VALUE                 # «קוד תפקיד» is only the VIP mark: a typed value becomes VIP (2026-10-19)
            value, problem = ef.coerce(f, raw)
            if problem:
                problems.append(f"{f['label']}: {problem}")
            if value is None:
                current.pop(key, None)
            else:
                current[key] = value
        employee.extra_data = current
    if "terminated_date" in data:
        employee.terminated_date = data["terminated_date"]

    values = {k: getattr(employee, k) for k in ef.BUILTIN_KEYS} | dict(employee.extra_data or {})
    missing = [f["label"] for f in settings["fields"]
               if f["visible"] and f["required"] and ef.plain_text(values.get(f["key"])) == "" and f["type"] != "checkbox"]
    if missing:
        problems.append("שדות חובה ריקים: " + ", ".join(missing))
    composed = ef.display_name(settings, values)          # «שם פרטי» + «שם משפחה» when both are there (owner 2026-11-26)
    if composed:
        employee.full_name = composed
    elif not (employee.full_name or "").strip():
        employee.full_name = (employee.email or "").split("@")[0] or employee.username or NO_NAME
    return problems


@router.get("/", response_model=List[EmployeeRead])
async def get_employees(company_id: UUID, scope: str = "core", db: AsyncSession = Depends(get_db), _user: User = Depends(read_perm)):
    """scope=core (default): the company's employees — in Priority, or typed / from Excel; what M365 / AD brought waits on
    its own tab until approved (services/employee_identity.is_core). scope=all: every row that is not hidden.
    scope=hidden: «מוסתרים» — deleted people, kept so no sync brings them back (owner 2026-10-19)."""
    from app.services import employee_identity as ident
    company = await _company(db, company_id)
    rows = (await db.execute(select(Employee).where(Employee.company_id == company_id).order_by(Employee.full_name))).scalars().all()
    if scope == "hidden":
        return [e for e in rows if e.hidden_at is not None]
    rows = [e for e in rows if e.hidden_at is None]
    ctx = await ident.annotate(db, company, rows)
    if scope == "all":
        return rows
    return [e for e in rows if ident.is_core(e, ctx["uses_priority"])]


@router.get("/waiting")
async def waiting_counts(company_id: UUID, db: AsyncSession = Depends(get_db), _user: User = Depends(read_perm)):
    """What «עובדים» tells about (owner 2026-10-13, only when something changed): people M365 / AD brought or changed
    since the last approval on their tab (the ones left unchosen there are not counted again — the tab keeps showing them),
    employees with changes «שליחה ל-Priority» sends (`changes`), the ones that wait but will not go (`blocked`, with the
    reasons on the rows), open «הצעות קישור» (`suggestions`) and «מוסתרים» (`hidden`)."""
    from sqlalchemy import func
    from app.models.employee import EmployeeLinkSuggestion
    from app.models.m365 import M365PushRun
    from app.services import employee_identity as ident
    company = await _company(db, company_id)
    every = (await db.execute(select(Employee).where(Employee.company_id == company_id, Employee.delete_due_at.is_(None)))).scalars().all()
    rows = [e for e in every if e.hidden_at is None]
    last = (await db.execute(select(func.max(M365PushRun.started_at)).where(M365PushRun.company_id == company_id))).scalar()
    ctx = await ident.annotate(db, company, rows)
    up = ctx["uses_priority"]
    out = {"m365": 0, "ad": 0, "uses_priority": up, "changes": 0, "blocked": 0, "hidden": len(every) - len(rows),
           "suggestions": (await db.execute(select(func.count()).select_from(EmployeeLinkSuggestion).where(
               EmployeeLinkSuggestion.company_id == company_id, EmployeeLinkSuggestion.status == "open"))).scalar() or 0}
    for e in rows:
        if not ident.is_core(e, up):
            at = (e.m365_pending or {}).get("at")
            if e.terminated_date is None and (last is None or not at or at > last.isoformat()):
                out[e.source] = out.get(e.source, 0) + 1
        else:
            box = ident.outbox(e)
            out["changes"] += any(not x.get("blocked") for x in box)
            out["blocked"] += any(x.get("blocked") for x in box)
    return out


class ProposalsIn(BaseModel):
    ids: List[UUID]
    columns: Optional[List[str]] = None     # discard: only these (none = all of the employee)


approve_perm = check_permission("portfolio.employee_approve", "write")      # owner 2026-10-17: Creator only by default


@router.post("/proposals/push")
async def push_proposals(company_id: UUID, body: ProposalsIn, request: Request, db: AsyncSession = Depends(get_db),
                         user: User = Depends(approve_perm)):
    """«עדכון ב-Priority»: the waiting changes of the chosen Priority-linked employees go to Priority now — one run of the
    one Priority writer for them, as approved (services/priority_sync/approval.execute)."""
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    from app.services.priority_sync.port import SyncError, port_for
    if not module_enabled(await get_module_settings(db), "priority_sync"):
        raise HTTPException(status_code=409, detail="מודול הסנכרון עם Priority כבוי")
    company = await _company(db, company_id)
    want = {str(i) for i in body.ids}
    rows = (await db.execute(select(Employee).where(Employee.company_id == company_id))).scalars().all()
    from app.services import employee_identity as ident
    # the changes of Priority contacts + the people approved on the M365 / AD tab + typed / Excel ones without a contact
    # (created / linked in Priority now)
    await ident.annotate(db, company, rows)
    ids = {str(e.id) for e in rows if str(e.id) in want and ident.priority_changes(e)}
    if not ids:
        reasons = sorted({x["blocked"] for e in rows if str(e.id) in want for x in ident.outbox(e) if x.get("blocked")})
        raise HTTPException(status_code=422, detail="אין מה לשלוח ל-Priority בעובדים שנבחרו" + (": " + " · ".join(reasons) if reasons else ""))
    from app.models.m365 import M365Tenant
    tenant = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == company_id).order_by(M365Tenant.mode == "demo", M365Tenant.id))).scalars().first()
    try:
        port = await port_for(db)
    except SyncError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if tenant is not None and tenant.mode == "demo" and not port.mock:
        raise HTTPException(status_code=409, detail="נתוני הדגמה לא נשלחים ל-Priority אמיתי")
    # the writing runs in Celery (owner 2026-10-20 — never in the API process), under the company lock; the answer waits
    # up to PUSH_WAIT seconds, then the page asks GET …/proposals/push/{job}
    import asyncio
    import uuid as _uuid
    from app.tasks import priority_sync_tasks as pst
    job = _uuid.uuid4().hex
    pst._push_set(job, {"status": "running", "company_id": str(company_id), "user": user.username})
    if not pst.push_start(str(company_id), job):
        # a second click while the first sending still runs (2026-10-20: it found nothing left and said «nothing sent»)
        raise HTTPException(status_code=409, detail="שליחה קודמת ל-Priority של החברה הזו עדיין רצה — חכו לסיומה (כמה שניות)")
    pst.priority_sync_push.delay(job, str(company_id), sorted(ids), user.username)
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_PROPOSALS_PUSH", module="employees",
                          target_id=str(company_id), ip_address=client_ip(request), details={"employees": len(ids), "job": job})
    for _ in range(int(PUSH_WAIT / 0.5)):
        state = pst.push_state(job) or {}
        if state.get("status") != "running":
            break
        await asyncio.sleep(0.5)
    return _push_answer(job, pst.push_state(job) or {})


PUSH_WAIT = 20


def _push_answer(job: str, state: dict):
    from fastapi.responses import JSONResponse
    if state.get("status") == "done":
        return {**state["result"], "job": job, "status": "done"}
    if state.get("status") == "error":
        raise HTTPException(status_code=409, detail=state.get("error") or "השליחה נכשלה")
    return JSONResponse({"job": job, "status": "running"}, status_code=202)


@router.get("/proposals/push/{job}")
async def push_status(company_id: UUID, job: str, _user: User = Depends(approve_perm)):
    """The result of a «שליחה ל-Priority» that took longer than the request (the page asks every few seconds)."""
    from app.tasks import priority_sync_tasks as pst
    state = pst.push_state(job) if re.fullmatch(r"[0-9a-f]{32}", job) else None
    if not state or state.get("company_id") != str(company_id):
        raise HTTPException(status_code=404, detail="השליחה לא נמצאה (אולי עברה יותר משעה)")
    return _push_answer(job, state)


@router.post("/proposals/discard")
async def discard_proposals(company_id: UUID, body: ProposalsIn, request: Request, db: AsyncSession = Depends(get_db),
                            user: User = Depends(approve_perm)):
    """«ביטול»: the change is not sent; the same value from the same source is not offered again. An employee approved on
    the M365 / AD tab and not sent yet leaves «עובדים» (back to its tab, never to Priority)."""
    from app.services import employee_proposals as prop
    from app.services.priority_sync.approval import unmark
    want = {str(i) for i in body.ids}
    rows = (await db.execute(select(Employee).where(Employee.company_id == company_id))).scalars().all()
    n = 0
    for e in rows:
        if str(e.id) not in want:
            continue
        done = unmark(e) if not body.columns else False
        if done:
            hist.record(db, e, "decision", "manual", user.username, note="האישור בוטל — חזר ללשונית האישור, לא נשלח ל-Priority")
        if prop.active(e):
            cols = sorted(prop.active(e)) if not body.columns else body.columns
            prop.drop(e, set(body.columns) if body.columns else None, dismiss=True)
            hist.record(db, e, "decision", "manual", user.username, note="השינויים בוטלו ולא יישלחו ל-Priority: " + ", ".join(cols))
            done = True
        n += bool(done)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_PROPOSALS_DISCARD", module="employees",
                          target_id=str(company_id), ip_address=client_ip(request), details={"employees": n, "columns": body.columns})
    return {"employees": n}


class ResolveIn(BaseModel):
    column: str
    keep: str = Field(..., pattern="^(portal|priority)$")


@router.post("/{employee_id}/resolve")
async def resolve_conflict(company_id: UUID, employee_id: UUID, body: ResolveIn, request: Request, db: AsyncSession = Depends(get_db),
                           user: User = Depends(write_perm)):
    """A contradiction between the portal and Priority (owner 2026-10-19 — a person chooses): «portal» — the portal's
    value goes to Priority with the next «שליחה ל-Priority»; «priority» — Priority's value stays."""
    from app.services import employee_proposals as prop
    e = (await db.execute(select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id))).scalars().first()
    if not e:
        raise HTTPException(status_code=404, detail="Employee not found")
    if not prop.resolve(e, body.column, body.keep):
        raise HTTPException(status_code=409, detail="אין סתירה פתוחה בשדה הזה")
    hist.record(db, e, "decision", "manual", user.username,
                note=f"סתירה ב-{body.column}: " + ("נבחר ערך הפורטל — יישלח ל-Priority" if body.keep == "portal" else "נשאר הערך של Priority"))
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_CONFLICT_RESOLVE", module="employees",
                          target_id=str(e.id), ip_address=client_ip(request), details={"employee": e.full_name, **body.model_dump()})
    return {"ok": True}


# ─── «הצעות קישור» and «איחוד» (owner 2026-10-19, services/employee_links.py) ─────────────────────────────────
@router.get("/suggestions")
async def suggestions(company_id: UUID, db: AsyncSession = Depends(get_db), _user: User = Depends(read_perm)):
    from app.services import employee_links as links
    return await links.listing(db, await _company(db, company_id))


async def _suggestion(db: AsyncSession, company_id: UUID, sid: UUID):
    from app.models.employee import EmployeeLinkSuggestion
    s = await db.get(EmployeeLinkSuggestion, sid)
    if not s or s.company_id != company_id:
        raise HTTPException(status_code=404, detail="ההצעה לא נמצאה")
    if s.status != "open":
        raise HTTPException(status_code=409, detail="ההצעה כבר טופלה")
    ids = [s.employee_id] + ([s.other_id] if s.other_id else [])
    rows = (await db.execute(select(Employee).where(Employee.id.in_(ids), Employee.company_id == company_id))).scalars().all()
    if len(rows) != len(ids):
        raise HTTPException(status_code=409, detail="אחד העובדים כבר לא קיים")
    rows.sort(key=lambda e: ids.index(e.id))
    if s.kind == "import":                               # an Excel row: a transient side, never an employee by itself
        from app.services import employee_links as links
        rows.append(links.probe(company_id, s.values, "שורה מקובץ Excel"))
    return s, rows


@router.get("/suggestions/{sid}/preview")
async def suggestion_preview(company_id: UUID, sid: UUID, db: AsyncSession = Depends(get_db), _user: User = Depends(read_perm)):
    from app.services import employee_links as links
    company = await _company(db, company_id)
    s, rows = await _suggestion(db, company_id, sid)
    return {"suggestion": str(s.id), "why": links.explain_match(s.matched_by, {"email": rows[0].email, "phone": rows[0].mobile_phone or rows[0].work_phone,
                                                                              "name": rows[0].full_name}, {}),
            **links.preview(_settings(company), rows, s.contact)}


merge_perm = check_any_permission(["portfolio.employees", "portfolio.employee_approve"], "write")


def _may_merge(user: User, rows: list, contact) -> None:
    """Linking to a Priority contact or taking in a person M365 / AD brought (not approved yet) is an approval —
    `portfolio.employee_approve`; merging rows of «עובדים» is an edit — `portfolio.employees`."""
    from app.dependencies import user_can
    from app.services import employee_identity as ident
    approving = contact is not None or any(e.m365_pending and not ident.approved(e) for e in rows)
    if not user_can(user, "portfolio.employee_approve" if approving else "portfolio.employees", "write"):
        raise HTTPException(status_code=403, detail="אין הרשאה: קישור לאיש קשר ב-Priority או לעובד שממתין לאישור דורש הרשאת «אישור עובדים»"
                            if approving else "אין הרשאה לערוך עובדים")


class MergeIn(BaseModel):
    ids: List[UUID] = Field(default_factory=list, max_length=20)
    choices: Dict[str, str] = Field(default_factory=dict)


async def _merged(db, request, user, company, keep, kind: str, names: list) -> dict:
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_MERGE", module="employees",
                          target_id=str(keep.id), ip_address=client_ip(request), details={"company": company.name, "kind": kind, "merged": names})
    return {"id": str(keep.id), "name": keep.full_name, "proposals": sorted((keep.proposed or {}).keys())}


@router.post("/suggestions/{sid}/merge")
async def suggestion_merge(company_id: UUID, sid: UUID, body: MergeIn, request: Request, db: AsyncSession = Depends(get_db),
                           user: User = Depends(merge_perm)):
    from app.services import employee_links as links
    company = await _company(db, company_id)
    s, rows = await _suggestion(db, company_id, sid)
    _may_merge(user, rows, s.contact)
    try:
        keep = await links.merge(db, company, rows, body.choices, user.username, contact=s.contact,
                                 custname=(s.contact or {}).get("_custname") or "")
    except links.MergeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    s.status, s.decided_at, s.decided_by = "merged", datetime.now(timezone.utc), user.username
    return await _merged(db, request, user, company, keep, s.kind, [e.full_name for e in rows] + ([s.contact.get("NAME")] if s.contact else []))


@router.post("/suggestions/{sid}/reject")
async def suggestion_reject(company_id: UUID, sid: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(merge_perm)):
    """«לא אותו אדם» — never suggested again; a Priority contact nobody has becomes its own employee now."""
    from app.services import employee_links as links
    company = await _company(db, company_id)
    s, rows = await _suggestion(db, company_id, sid)
    created = await links.reject(db, company, s, user.username)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_SUGGESTION_REJECT", module="employees",
                          target_id=str(sid), ip_address=client_ip(request), details={"company": company.name, "employees": [e.full_name for e in rows]})
    return {"ok": True, "created": str(created.id) if created is not None else None}


async def _rows(db: AsyncSession, company_id: UUID, ids: List[UUID]) -> list:
    rows = (await db.execute(select(Employee).where(Employee.id.in_(ids), Employee.company_id == company_id))).scalars().all()
    if len(rows) != len(set(ids)):
        raise HTTPException(status_code=404, detail="עובד לא נמצא")
    order = [str(i) for i in ids]
    return sorted(rows, key=lambda e: order.index(str(e.id)))


@router.post("/merge/preview")
async def merge_preview(company_id: UUID, body: MergeIn, db: AsyncSession = Depends(get_db), _user: User = Depends(read_perm)):
    """«איחוד» of the employees marked on «עובדים»: the comparison (nothing changes)."""
    from app.services import employee_links as links
    company = await _company(db, company_id)
    return links.preview(_settings(company), await _rows(db, company_id, body.ids))


@router.post("/merge")
async def merge_employees(company_id: UUID, body: MergeIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(merge_perm)):
    from app.services import employee_links as links
    company = await _company(db, company_id)
    rows = await _rows(db, company_id, body.ids)
    _may_merge(user, rows, None)
    try:
        keep = await links.merge(db, company, rows, body.choices, user.username)
    except links.MergeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return await _merged(db, request, user, company, keep, "manual", [e.full_name for e in rows])


# ─── history (owner 2026-10-20) ────────────────────────────────────────────────
@router.get("/{employee_id}/history")
async def employee_history(company_id: UUID, employee_id: UUID, db: AsyncSession = Depends(get_db), _user: User = Depends(read_perm)):
    """What changed in the employee, when, by whom and from where (services/employee_history.py)."""
    return await hist.listing(db, company_id, employee_id)


# ─── «מוסתרים» ─────────────────────────────────────────────────────────────────
@router.post("/{employee_id}/restore", response_model=EmployeeRead)
async def restore_employee(company_id: UUID, employee_id: UUID, request: Request, db: AsyncSession = Depends(get_db),
                           user: User = Depends(write_perm)):
    from app.services import employee_links as links
    e = (await db.execute(select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id))).scalars().first()
    if not e or e.hidden_at is None:
        raise HTTPException(status_code=404, detail="העובד לא מוסתר")
    links.restore(e)
    hist.record(db, e, "restore", "manual", user.username, note="שוחזר מ«מוסתרים»")
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_RESTORE", module="employees",
                          target_id=str(e.id), ip_address=client_ip(request), details={"employee": e.full_name})
    return e


@router.delete("/{employee_id}/permanent")
async def delete_permanently(company_id: UUID, employee_id: UUID, request: Request, db: AsyncSession = Depends(get_db),
                             user: User = Depends(write_perm)):
    """Only a hidden employee; the portal forgets it — Microsoft 365 / AD / Priority may bring the person back."""
    e = (await db.execute(select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id))).scalars().first()
    if not e or e.hidden_at is None:
        raise HTTPException(status_code=409, detail="אפשר למחוק לצמיתות רק עובד מוסתר")
    name = e.full_name
    from app.models.employee import EmployeeHistory
    await db.execute(delete(EmployeeHistory).where(EmployeeHistory.employee_id == e.id))
    await db.delete(e)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_DELETE_PERMANENT", module="employees",
                          target_id=str(employee_id), ip_address=client_ip(request), details={"employee": name})
    return {"ok": True}


@router.post("/", response_model=EmployeeRead, status_code=status.HTTP_201_CREATED)
async def create_employee(company_id: UUID, employee: EmployeeCreate, db: AsyncSession = Depends(get_db),
                          user: User = Depends(write_perm)):
    company = await _company(db, company_id)
    new = Employee(company_id=company_id, extra_data={})
    data = employee.model_dump(exclude={"extra_data"})
    settings = _settings(company)
    problems = _apply(settings, new, data, employee.extra_data or {}, partial=False)
    if problems:
        raise HTTPException(status_code=422, detail="; ".join(problems))
    db.add(new)
    await db.flush()
    hist.changed(db, new, {}, "manual", user.username, "create", settings)
    await db.commit()
    await db.refresh(new)
    return new


async def _delete(db: AsyncSession, request: Request, company_id: UUID, ids: List[UUID], user: User) -> dict:
    """Employees with a contact in Priority (or every employee of a synced company — a setting) wait N days before they
    are deleted in Priority and hidden here; the Creator group gets an e-mail and can cancel (services/priority_sync/deletions.py).
    The rest are hidden at once («מוסתרים» — restore there; owner 2026-10-19)."""
    from app.dependencies import user_can
    from app.services.priority_sync import deletions as dl
    from app.services.priority_sync.settings import load
    from app.services.user_mail import portal_url
    company = await _company(db, company_id)
    rows = (await db.execute(select(Employee).where(Employee.id.in_(ids), Employee.company_id == company_id))).scalars().all()
    _row, opts = await load(db)
    wait, now_ = [], []
    for e in rows:
        if e.delete_due_at is not None or e.hidden_at is not None:
            continue                               # already waiting / hidden
        (wait if await dl.must_wait(db, company, e, opts) else now_).append(e)
    if wait and opts["delete"]["require_permission"] and not user_can(user, "priority_sync.delete", "write"):
        names = ", ".join(e.full_name for e in wait[:5])
        raise HTTPException(status_code=403, detail=f"אין הרשאה למחוק עובדים שמסונכרנים עם Priority ({names}) — "
                                                    "נדרשת הרשאת «סנכרון עובדים ↔ Priority ← מחיקת עובד שמסונכרן»")
    from app.services import employee_links as links
    for e in now_:
        await links.hide(db, e, user.username)          # hidden for good — no sync brings the person back (owner 2026-10-19)
        hist.record(db, e, "hide", "manual", user.username, note="נמחק — הוסתר")
    await db.commit()
    pending = await dl.request(db, company, wait, user.username, opts) if wait else []
    mail_error = None
    if pending:
        mail_error = await dl.notify_requested(db, company, pending, user.username, opts, await portal_url(db, request))
        await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_DELETE_REQUEST", module="employees",
                              ip_address=client_ip(request), details={"company": company.name, "employees": [p.name for p in pending],
                                                                      "due": pending[0].due_at.isoformat()})
    return {"deleted": len(now_), "pending": len(pending), "due_at": pending[0].due_at.isoformat() if pending else None,
            "delay_days": opts["delete"]["delay_days"], "mail_error": mail_error}


@router.post("/bulk-delete/")
async def bulk_delete_employees(company_id: UUID, bulk_data: EmployeeBulkDelete, request: Request, db: AsyncSession = Depends(get_db),
                                user: User = Depends(write_perm)):
    return await _delete(db, request, company_id, bulk_data.ids, user)


class BulkStatusIn(BaseModel):
    ids: List[UUID] = Field(..., max_length=5000)
    terminated_date: Optional[datetime] = None   # None = active again


@router.post("/bulk-status")
async def bulk_status(company_id: UUID, body: BulkStatusIn, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
    """Marks the selected employees as left (with a date) or active again."""
    rows = (await db.execute(select(Employee).where(Employee.id.in_(body.ids), Employee.company_id == company_id))).scalars().all()
    for e in rows:
        before = hist.snapshot(e)
        e.terminated_date = body.terminated_date
        hist.changed(db, e, before, "manual", user.username, "status")
    await db.commit()
    return {"updated": len(rows)}


# ─── Field schema ──────────────────────────────────────────────────────────────
@router.get("/settings")
async def get_settings(company_id: UUID, db: AsyncSession = Depends(get_db), _user: User = Depends(read_perm)):
    """The field schema, + `priority_order` — the Priority contact columns in Priority's order (the built-in view
    «כמו ב-Priority»; not stored)."""
    from app.services.priority_sync.columns import COLUMNS
    from app.services.priority_sync.settings import load, pushes
    _row, opts = await load(db)
    # what Priority accepts per column (the form / the import warn about a value longer than Priority keeps, 2026-10-19)
    meta = {c: {"max": m[2], "writable": bool(m[3]) and pushes(opts, c)} for c, m in COLUMNS.items()}
    return {**_settings(await _company(db, company_id)), "priority_order": list(COLUMNS), "priority_columns": meta}


@router.put("/views")
async def save_views(company_id: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
    """The saved column views of «עובדים» and the main one (employee_fields.validate_views); the fields are not touched."""
    company = await _company(db, company_id)
    settings = _settings(company)
    try:
        body = await request.json()
        views, default_view = ef.validate_views(body, settings)
    except ef.FieldSchemaError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ValueError:
        raise HTTPException(status_code=422, detail="מבנה לא תקין")
    company.employee_settings = {**settings, "views": views, "default_view": default_view}
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_VIEWS", module="employees",
                          target_id=str(company_id), details={"views": [v["name"] for v in views], "default": default_view})
    return company.employee_settings


@router.put("/settings")
async def save_settings(company_id: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
    """
    Saves the ordered field list. A custom field missing from the new list is deleted together with its values
    in all employees of the company (the dialog asks first and shows how many employees have a value).
    """
    company = await _company(db, company_id)
    previous = _settings(company)
    try:
        body = await request.json()
        settings = ef.validate_settings(body, previous)
    except ef.FieldSchemaError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ValueError:
        raise HTTPException(status_code=422, detail="מבנה הגדרות לא תקין")
    removed = set(ef.custom_keys(previous)) - set(ef.custom_keys(settings))
    purged = 0
    if removed:
        employees = (await db.execute(select(Employee).where(Employee.company_id == company_id))).scalars().all()
        for e in employees:
            if e.extra_data and removed & set(e.extra_data):
                e.extra_data = {k: v for k, v in e.extra_data.items() if k not in removed}
                flag_modified(e, "extra_data")
                purged += 1
    names_changed = settings["display_name_fields"] != previous["display_name_fields"]
    company.employee_settings = settings
    flag_modified(company, "employee_settings")
    if names_changed:
        # the name parts are other fields now: rebuild the name of everybody who has both
        employees = (await db.execute(select(Employee).where(Employee.company_id == company_id))).scalars().all()
        for e in employees:
            values = {k: getattr(e, k) for k in ef.BUILTIN_KEYS} | dict(e.extra_data or {})
            e.full_name = ef.display_name(settings, values) or e.full_name or NO_NAME
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_FIELDS_UPDATE",
                          module="portfolio.employees", target_id=str(company_id), status=200, ip_address=client_ip(request),
                          details={"fields": [f["label"] for f in settings["fields"]], "removed": sorted(removed), "purged_employees": purged})
    return {"settings": settings, "purged_employees": purged}


# ─── Import ────────────────────────────────────────────────────────────────────
def _read(filename: str, data: bytes, sheet: Optional[str], header_row: Optional[int]):
    sheets = ei.read_sheets(filename, data)
    names = list(sheets)
    name = sheet if sheet in sheets else next((n for n in names if sheets[n]), names[0])
    rows = sheets[name]
    hdr = (header_row - 1) if header_row else ei.detect_header_row(rows)
    headers, body = ei.table(rows, hdr)
    return names, name, hdr, headers, body


@router.post("/import/preview")
async def import_preview(company_id: UUID, file: UploadFile = File(...), sheet: Optional[str] = Form(None),
                         header_row: Optional[int] = Form(None), db: AsyncSession = Depends(get_db),
                         _user: User = Depends(read_perm)):
    """Columns of the file with sample values and the suggested portal field for each (nothing is saved). Also: can this
    person compare with Microsoft 365 (`m365`, with the fields M365 fills and the company's remembered template) and tie
    ScreenConnect / Acronis computers (`devices`) — owner 2026-11-26."""
    company = await _company(db, company_id)
    data = await file.read(ei.MAX_BYTES + 1)
    try:
        names, name, hdr, headers, body = await run_in_threadpool(_read, file.filename or "", data, sheet, header_row)
    except ei.SpreadsheetError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not body:
        raise HTTPException(status_code=400, detail="אין שורות נתונים מתחת לשורת הכותרות")
    settings = _settings(company)
    samples = [[row[i] for row in body[:30]] for i in range(len(headers))]
    suggestions = ef.suggest_mapping(settings, headers, samples)
    columns = []
    for i, header in enumerate(headers):
        shown = [ef.plain_text(v) for v in samples[i] if ef.plain_text(v)][:4]
        filled = sum(1 for row in body if ef.plain_text(row[i]))
        columns.append({"index": i, "header": header, "samples": shown, "filled": filled,
                        "new_type": ef.guess_type(samples[i]), **suggestions[i]})
    from app.services import employee_devices as devs
    from app.services import employee_import_m365 as im
    m365 = await im.availability(db, company_id, _user)
    m365["fields"] = list(im.field_sources(settings)) if m365["available"] else []
    m365["template"] = settings.get("import_m365") or {}
    return {"filename": file.filename, "sheets": names, "sheet": name, "header_row": hdr + 1, "rows": len(body),
            "columns": columns, "settings": settings, "m365": m365, "devices": await devs.rights(db, _user)}


class MappingItem(BaseModel):
    index: int
    target: str
    label: Optional[str] = None      # __new__: the new field's name (default: the header)
    type: Optional[str] = None       # __new__: its type (default text)


class ImportOptions(BaseModel):
    sheet: Optional[str] = None
    header_row: Optional[int] = None
    mapping: List[MappingItem]
    # an existing employee (owner 2026-10-20): suggest (a «הצעת קישור» with the comparison — «update» is the old name of it) /
    # skip / add anyway; `decisions` = what a person chose for a row in the check step: {row: {action: merge | separate | skip,
    # choices: {field key: side id}}}
    mode: str = Field("suggest", pattern="^(add|suggest|update|skip)$")
    decisions: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    match_by: str = Field("auto", pattern="^(auto|email|phone|username|full_name)$")   # auto: e-mail → phone → name (2026-10-19)
    dry_run: bool = False
    remember: bool = True
    # Microsoft 365 (owner 2026-11-26, only when ticked): new rows are compared with the company's M365 users; `m365_template` =
    # {field key: file | m365 | none | file_m365 | m365_file} for every row, `m365_rows` = {row: {field key: file | m365 | none,
    # "__link__": "no"}} what a person changed in one row (services/employee_import_m365.py)
    m365: bool = False
    m365_template: Dict[str, str] = Field(default_factory=dict)
    m365_rows: Dict[str, Dict[str, str]] = Field(default_factory=dict)
    # computers for the new rows (owner 2026-11-26): {row: [{session_id, mode: share | move}]}, and ScreenConnect → Acronis
    devices: Dict[str, List[Dict[str, Optional[str]]]] = Field(default_factory=dict)
    pairs: Dict[str, Optional[str]] = Field(default_factory=dict)


def _norm_key(v: Any) -> str:
    return re.sub(r"\s+", " ", ef.plain_text(v).lower()).strip()


@router.post("/import")
async def import_employees(company_id: UUID, request: Request, file: UploadFile = File(...), options: str = Form(...),
                           db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
    """
    Imports with the reviewed column mapping. dry_run=true returns the same report without writing.
    New fields (__new__) are added to the schema; select options seen in the file are added; with remember=true the
    header → field choices are kept for the next import of this company.
    """
    company = await _company(db, company_id)
    try:
        opts = ImportOptions.model_validate(json.loads(options))
    except Exception:
        raise HTTPException(status_code=422, detail="אפשרויות ייבוא לא תקינות")
    data = await file.read(ei.MAX_BYTES + 1)
    try:
        _, _, _, headers, body = await run_in_threadpool(_read, file.filename or "", data, opts.sheet, opts.header_row)
    except ei.SpreadsheetError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    settings = json.loads(json.dumps(_settings(company)))     # deep copy, changed only when not a dry run
    fields = {f["key"]: f for f in settings["fields"]}
    by_label = {ef._norm(f["label"]): f for f in settings["fields"] if f["visible"]}
    mapping: Dict[int, str] = {}
    new_fields: List[dict] = []
    for m in opts.mapping:
        if m.index < 0 or m.index >= len(headers) or m.target == "__ignore__":
            continue
        if m.target == "__new__":
            label = (m.label or headers[m.index] or f"עמודה {m.index + 1}").strip()[: ef.MAX_LABEL]
            existing = by_label.get(ef._norm(label))
            if existing:
                mapping[m.index] = existing["key"]
                continue
            f = {"key": ef.new_field_key(), "label": label, "type": m.type if m.type in ef.FIELD_TYPES else "text",
                 "builtin": False, "visible": True, "in_table": True, "required": False, "options": []}
            settings["fields"].append(f)
            fields[f["key"]] = f
            by_label[ef._norm(label)] = f
            new_fields.append(f)
            mapping[m.index] = f["key"]
        elif m.target in fields or m.target == ef.TERMINATED:
            if m.target in mapping.values():
                raise HTTPException(status_code=422, detail=f"השדה «{fields.get(m.target, {}).get('label', m.target)}» נבחר ליותר מעמודה אחת")
            mapping[m.index] = m.target
        else:
            raise HTTPException(status_code=422, detail=f"שדה יעד לא מוכר: {m.target}")
    if not mapping:
        raise HTTPException(status_code=422, detail="לא נבחרה אף עמודה לייבוא")
    if len(settings["fields"]) > ef.MAX_FIELDS:
        raise HTTPException(status_code=422, detail=f"עד {ef.MAX_FIELDS} שדות לעובד")

    added_options: Dict[str, List[str]] = {}

    def add_option(field: dict, text: str) -> None:
        if text not in field["options"] and len(field["options"]) < ef.MAX_OPTIONS:
            field["options"].append(text)
            added_options.setdefault(field["label"], []).append(text)

    rows_all = (await db.execute(select(Employee).where(Employee.company_id == company_id))).scalars().all()
    from app.services import employee_devices as devs
    from app.services import employee_identity as ident
    from app.services import employee_import_m365 as im
    # only the people on «עובדים» are «existing» (owner 2026-11-27): M365 / AD users still waiting on «אישור לעובדים» are not
    # there — a match with them read as a comparison with Microsoft 365. With «לבדוק התאמה מול Microsoft 365» such a user is
    # free to match a new row, and the import approves that waiting row instead of adding a second one (approve right only).
    uses = await ident.uses_priority(db, company)
    existing = [e for e in rows_all if ident.is_core(e, uses)]
    waiting = [e for e in rows_all if not ident.is_core(e, uses) and e.hidden_at is None]
    from app.dependencies import user_can
    can_approve = user_can(user, "portfolio.employee_approve", "write")
    adoptable = {e.m365_id: e for e in waiting if e.m365_id} if can_approve else {}
    matcher = None
    template = {k: v for k, v in opts.m365_template.items() if v in ef.SOURCE_MODES}
    if opts.m365:
        avail = await im.availability(db, company_id, user)
        if not avail["available"]:
            raise HTTPException(status_code=403, detail=avail["reason"])
        matcher = await im.Matcher.load(db, company_id, [e for e in rows_all if e.m365_id not in adoptable], settings)
    if opts.devices or opts.pairs:
        can = await devs.rights(db, user)
        if not can["sc"] or (opts.pairs and not can["acronis"]):
            raise HTTPException(status_code=403, detail="אין הרשאה לשייך מחשבים (ScreenConnect / Acronis)")
    from app.services import employee_proposals as prop
    pctx = await prop.load_context(db, settings)
    # e-mail / user name may live in the company's own fields ("מייל" with the system e-mail hidden)
    match_field = {k: (ef.meaning_field(settings, k) or k) for k in ("email", "username")}

    def key_of(e_values: Dict[str, Any], k: str, name: str) -> str:
        return _norm_key(name if k == "full_name" else e_values.get(match_field[k]))

    def values_of(e: Employee) -> Dict[str, Any]:
        return {k: getattr(e, k) for k in ef.BUILTIN_KEYS} | dict(e.extra_data or {})

    index: Dict[str, Dict[str, Employee]] = {"email": {}, "username": {}, "full_name": {}}
    for e in existing:
        for k in index:
            kv = key_of(values_of(e), k, e.full_name)
            if kv:
                index[k].setdefault(kv, e)
    # one rule with every source (owner 2026-10-19): the e-mail, else a phone, else the name — services/employee_match.py
    from app.services import employee_match as em
    pool = [(e, em.of_employee(e, settings)) for e in existing]
    match_keys = ["email", "phone", "full_name"] if opts.match_by == "auto" else [opts.match_by]

    def find_target(values: Dict[str, Any], name: str):
        probe_e = Employee(full_name=name, extra_data={k: v for k, v in values.items() if k not in ef.BUILTIN_KEYS},
                           **{k: values.get(k) for k in ef.BUILTIN_KEYS if k != "full_name"})
        mine = em.of_employee(probe_e, settings)
        for k in match_keys:
            if k in ("email", "phone"):
                hits = [e for e, kk in pool if mine[k] & kk[k]]
            else:
                kv = key_of(values, k, name)
                hits = [index[k][kv]] if kv and kv in index[k] else []
            if hits:
                return hits[0], k
        return None, ""

    def changes_of(target: Employee, probe: Employee) -> List[dict]:
        """The detailed comparison of an existing employee and the file's row (owner 2026-10-19: what changes)."""
        out = []
        for f in settings["fields"]:
            if not f["visible"]:
                continue
            old, new = _value(target, f), _value(probe, f)
            if ef.plain_text(old) != ef.plain_text(new):
                out.append({"label": f["label"], "old": ef.plain_text(old), "new": ef.plain_text(new),
                            "priority": bool(target.priority_linked and f.get("priority") in pctx_cols)})
        if (target.terminated_date is None) != (probe.terminated_date is None):
            out.append({"label": "סטטוס", "old": "לא פעיל" if target.terminated_date else "פעיל",
                        "new": "לא פעיל" if probe.terminated_date else "פעיל", "priority": target.priority_linked})
        return out
    pctx_cols = {col for col, _f in pctx.values()}
    waiting_pool = [(e, em.of_employee(e, settings)) for e in waiting]

    def waiting_hint(values: Dict[str, Any], name: str) -> Optional[str]:
        """A new row that looks like a user waiting on «אישור לעובדים» (not on «עובדים», so not compared)."""
        probe_e = Employee(full_name=name, extra_data={k: v for k, v in values.items() if k not in ef.BUILTIN_KEYS},
                           **{k: values.get(k) for k in ef.BUILTIN_KEYS if k != "full_name"})
        hits, _how = em.find(em.of_employee(probe_e, settings), waiting_pool)
        if not hits:
            return None
        src = "Active Directory" if (hits[0].source or "") == "ad" else "Microsoft 365"
        tip = " — סמנו «לבדוק התאמה מול Microsoft 365» כדי לקשר אותו" if src == "Microsoft 365" and matcher is None else ""
        return f"«{hits[0].full_name}» ממתין ב«אישור לעובדים» ({src}) ולא מופיע ב«עובדים»{tip}"

    report: List[dict] = []
    counts = {"create": 0, "update": 0, "skip": 0, "error": 0, "suggest": 0, "merge": 0, "same": 0}
    from app.services import employee_links as links
    known_pairs = await links.pairs(db, company_id)
    if not opts.dry_run:
        company.employee_settings = settings         # a merge in this import reads the fields added by it
        flag_modified(company, "employee_settings")
    seen_in_file: Dict[str, int] = {}
    for n, row in enumerate(body, start=1):
        problems: List[str] = []
        builtin: Dict[str, Any] = {}
        extra: Dict[str, Any] = {}
        terminated = None
        for i, key in mapping.items():
            raw = row[i] if i < len(row) else None
            if key == ef.TERMINATED:
                if ef.plain_text(raw):
                    d = ef.parse_date(raw)
                    if d:
                        terminated = datetime.fromisoformat(d).replace(tzinfo=timezone.utc)
                    else:
                        problems.append(f"«{ef.plain_text(raw)}» אינו תאריך פיטורין")
                continue
            f = fields[key]
            if f.get("priority") == VIP_COLUMN and f["type"] in ("text", "select") and ef.plain_text(raw):
                raw = VIP_VALUE         # «קוד תפקיד» is only the VIP mark (owner 2026-10-19): any text in the file → VIP
            value, problem = ef.coerce(f, raw, add_option=add_option)
            if problem:
                problems.append(f"{f['label']}: {problem}")
            if value is None:
                continue
            (builtin if f["builtin"] else extra)[key] = value
        if not builtin and not extra and terminated is None:
            continue
        values = dict(builtin) | dict(extra)
        name = ef.display_name(settings, values) or ef.plain_text(builtin.get("full_name"))
        target, matched_by = find_target(values, name)
        dup_key = next((f"{k}:{key_of(values, k, name)}" for k in match_keys if k != "phone" and key_of(values, k, name)), None)
        entry = {"row": n, "name": name or ef.plain_text(builtin.get("email")) or ef.plain_text(builtin.get("username")) or NO_NAME,
                 "problems": problems}
        if dup_key and dup_key in seen_in_file and opts.mode != "add":
            entry.update(action="skip", reason=f"כפול בקובץ (שורה {seen_in_file[dup_key]})")
            counts["skip"] += 1
            report.append(entry)
            continue
        if dup_key:
            seen_in_file[dup_key] = n

        if target is not None:
            entry["match"] = {"id": str(target.id), "name": target.full_name, "by": em.HOW.get("name" if matched_by == "full_name" else matched_by, matched_by)}
        if target is not None and target.hidden_at is not None and opts.mode != "add":
            entry.update(action="skip", reason=f"זהה לעובד מוסתר «{target.full_name}» — שחזרו אותו ב«מוסתרים» אם צריך")
            counts["skip"] += 1
        elif target is not None and opts.mode == "skip":
            entry.update(action="skip", reason="העובד כבר קיים")
            counts["skip"] += 1
        elif target is not None and opts.mode in ("suggest", "update"):
            # the same person? only a suggestion with the comparison (owner 2026-10-20) — or what a person chose for this row
            # in the check step: merge (with the choices), a separate employee, skip
            row_probe = links.probe(company_id, {}, f"שורה {n} בקובץ")
            data = dict(builtin)
            if terminated is not None:
                data["terminated_date"] = terminated
            _apply(settings, row_probe, data, extra, partial=True)
            overlay = Employee(**{k: getattr(target, k) for k in ef.BUILTIN_KEYS}, extra_data=dict(target.extra_data or {}),
                               terminated_date=target.terminated_date)
            _apply(settings, overlay, data, extra, partial=True)
            changes = changes_of(target, overlay)
            dec = opts.decisions.get(str(n)) or {}
            how = {"full_name": "name", "username": "email"}.get(matched_by, matched_by)
            entry["changes"] = changes
            if opts.dry_run and changes:
                entry["compare"] = links.preview(settings, [target, row_probe])
            if not changes:
                entry.update(action="same", reason="אין שינוי מול העובד הקיים")
                counts["same"] += 1
            elif dec.get("action") == "skip":
                entry.update(action="skip", reason="דילגתם על השורה")
                counts["skip"] += 1
            elif dec.get("action") == "separate":
                entry.update(action="create", reason="נוסף כעובד נפרד (סימנתם «לא אותו אדם»)")
                counts["create"] += 1
                if not opts.dry_run:
                    row_probe._label = None
                    db.add(row_probe)
                    await db.flush()
                    hist.changed(db, row_probe, {}, "excel", user.username, "create", settings, note=f"ייבוא Excel: {file.filename}, שורה {n}")
            elif dec.get("action") == "merge" and links.check([target, row_probe], None) is None and (
                    not (target.m365_pending and not ident.approved(target)) or user_can(user, "portfolio.employee_approve", "write")):
                entry.update(action="merge", reason="יאוחד לפי הבחירה שלכם" if opts.dry_run else "אוחד לפי הבחירה שלכם")
                counts["merge"] += 1
                if not opts.dry_run:
                    try:
                        await links.merge(db, company, [target, row_probe], dict(dec.get("choices") or {}), user.username,
                                          note=f"עודכן מקובץ Excel ({file.filename}), שורה {n}", source="excel")
                    except links.MergeError as exc:          # the choice no longer fits: it waits as a suggestion
                        entry.update(action="suggest", reason=f"{exc} — יחכה כ«הצעת קישור»")
                        counts["merge"] -= 1
                        counts["suggest"] += 1
                        await links.suggest(db, company_id, target, how, values=links.values_of(row_probe), known=known_pairs)
            else:
                entry.update(action="suggest", reason="יחכה כ«הצעת קישור» — השוו ובחרו כאן או אחר כך בדף «עובדים»")
                counts["suggest"] += 1
                if not opts.dry_run:
                    await links.suggest(db, company_id, target, how, values=links.values_of(row_probe), known=known_pairs)
        else:
            new = Employee(company_id=company_id, extra_data={}, source="excel")
            m365_user = m365_values = adopt = None
            if matcher is not None:
                m365_user, how, note = matcher.find(values, name, n)
                if note:
                    problems.append(note)
                row_choice = opts.m365_rows.get(str(n)) or {}
                if m365_user is not None:
                    m365_values = matcher.values(m365_user)
                    rejected = row_choice.get(im.LINK) == "no"
                    chosen, fields_report = im.choose(settings, values, {} if rejected else m365_values, template, row_choice)
                    entry["m365"] = {"id": m365_user.object_id, "name": m365_user.display_name, "upn": m365_user.upn,
                                     "by": em.HOW.get(how, how), "rejected": rejected, "fields": fields_report}
                    if rejected:
                        m365_user = None
                    else:
                        adopt = adoptable.get(m365_user.object_id)
                        if adopt is not None:
                            entry["m365"]["waiting"] = True
                        builtin = {k: v for k, v in chosen.items() if k in ef.BUILTIN_KEYS}
                        extra = {k: v for k, v in chosen.items() if k not in ef.BUILTIN_KEYS}
            if adopt is None and waiting_pool:
                hint = waiting_hint(values, name)
                if hint and not (m365_user is not None and m365_user.object_id in adoptable):
                    problems.append(hint)
            entry["who"] = {"email": ef.plain_text(builtin.get("email") or extra.get(match_field["email"]) or ""),
                            "username": ef.plain_text(builtin.get("username") or extra.get(match_field["username"]) or "")}
            data = {k: builtin.get(k) for k in ef.BUILTIN_KEYS}
            data["terminated_date"] = terminated
            missing = _apply(settings, new, data, extra, partial=False)
            if missing and any(p.startswith("שדות חובה") for p in missing):
                entry.update(action="error", reason="; ".join(p for p in missing if p.startswith("שדות חובה")))
                counts["error"] += 1
            else:
                entry.update(action="create", name=new.full_name)
                counts["create"] += 1
                if not opts.dry_run:
                    if adopt is not None:              # the waiting row of this M365 user takes the chosen values and is approved
                        before = hist.snapshot(adopt)
                        _apply(settings, adopt, data, extra, partial=False)
                        im.link_new(adopt, m365_user, m365_values, dict(builtin) | dict(extra), settings, user.username)
                        flag_modified(adopt, "extra_data")
                        adoptable.pop(m365_user.object_id, None)
                        new = adopt
                        hist.changed(db, new, before, "excel", user.username, "update", settings,
                                     note=f"ייבוא Excel: {file.filename}, שורה {n}; אושר לעובדים וקושר למשתמש Microsoft 365 «{m365_user.upn}»")
                    else:
                        if m365_user is not None:
                            im.link_new(new, m365_user, m365_values, dict(builtin) | dict(extra), settings, user.username)
                        db.add(new)
                        await db.flush()
                        hist.changed(db, new, {}, "excel", user.username, "create", settings, note=f"ייבוא Excel: {file.filename}, שורה {n}"
                                     + (f"; קושר למשתמש Microsoft 365 «{m365_user.upn}»" if m365_user is not None else ""))
                    for d in opts.devices.get(str(n)) or []:
                        try:
                            await devs.link(db, company_id, new, str(d.get("session_id") or ""), d.get("mode") or "share", user.username)
                        except devs.DeviceError as exc:
                            entry["problems"].append(f"מחשב: {exc.detail if isinstance(exc.detail, str) else 'לא שויך'}")
                    for k in index:
                        kv = key_of(values_of(new), k, new.full_name)
                        if kv:
                            index[k].setdefault(kv, new)
        report.append(entry)

    if not opts.dry_run:
        for sid, rid in opts.pairs.items():
            try:
                await devs.pair(db, company_id, sid, rid, user.username)
            except devs.DeviceError as exc:
                report.append({"row": 0, "name": "Acronis", "action": "error", "reason": str(exc.detail), "problems": []})
        if opts.remember:
            memory = settings.setdefault("import_mappings", {})
            for i, key in mapping.items():
                if headers[i]:
                    memory[ef._norm(headers[i])] = key
            if opts.m365:
                settings["import_m365"] = template
        company.employee_settings = settings
        flag_modified(company, "employee_settings")
        await db.commit()
        await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_IMPORT", module="portfolio.employees",
                              target_id=str(company_id), status=200, ip_address=client_ip(request),
                              details={"file": file.filename, **counts, "new_fields": [f["label"] for f in new_fields]})
    if matcher is not None:
        counts["m365"] = sum(1 for r in report if r.get("m365") and not r["m365"]["rejected"])
    return {"dry_run": opts.dry_run, "counts": counts, "rows": report[:500], "total_rows": len(report),
            "new_fields": [f["label"] for f in new_fields], "added_options": added_options,
            "warnings": sum(1 for r in report if r["problems"])}


# ─── Template and export ───────────────────────────────────────────────────────
def _columns(settings: dict) -> List[dict]:
    return [f for f in settings["fields"] if f["visible"]]


def _cell(field: dict, employee: Employee) -> Any:
    value = getattr(employee, field["key"]) if field["builtin"] else (employee.extra_data or {}).get(field["key"])
    if value is None:
        return ""
    if field["type"] == "checkbox":
        return "כן" if value else "לא"
    if field["type"] == "date":
        d = ef.parse_date(value)
        return datetime.fromisoformat(d).strftime("%d/%m/%Y") if d else ef.plain_text(value)
    return value


def _xlsx(headers: List[str], rows: List[List[Any]], terminated_rows: Optional[set] = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "Employees"
    ws.sheet_view.rightToLeft = True
    ws.append(safe_row(headers))
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill(start_color="DCE8FB", end_color="DCE8FB", fill_type="solid")
        c.alignment = Alignment(horizontal="center")
    for i, r in enumerate(rows, start=2):
        ws.append(safe_row(r))
        if terminated_rows and i in terminated_rows:
            for c in ws[i]:
                c.fill = PatternFill(start_color="FDE6E6", end_color="FDE6E6", fill_type="solid")
    for col in range(1, len(headers) + 1):
        letter = get_column_letter(col)
        width = max([len(str(headers[col - 1]))] + [len(str(r[col - 1])) for r in rows[:300] if col - 1 < len(r)]) + 3
        ws.column_dimensions[letter].width = min(max(width, 10), 45)
        # text cells: typed IDs / phones keep their leading zeros
        for cell in ws[letter][1:max(len(rows) + 1, 200)]:
            cell.number_format = "@"
    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


@router.get("/import/template")
async def import_template(company_id: UUID, db: AsyncSession = Depends(get_db), _user: User = Depends(read_perm)):
    """An empty sheet with the company's columns in the portal order (they are recognized automatically on import)."""
    company = await _company(db, company_id)
    settings = _settings(company)
    headers = [f["label"] for f in _columns(settings)] + ["תאריך פיטורין"]
    content = _xlsx(headers, [])
    return Response(content=content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=employees_template_{company.slug}.xlsx"})


@router.get("/export")
async def export_employees(company_id: UUID, format: str = "excel", columns: Optional[str] = None, db: AsyncSession = Depends(get_db),
                           _user: User = Depends(read_perm)):
    """The employees of «עובדים» (the same rows as the tab) plus the status and the termination date. Columns: `columns`
    = the field keys of the view on the screen, in its order (owner 2026-10-13: the export follows the chosen view —
    hidden fields too, e.g. «כמו ב-Priority»); without it the visible fields in the portal order."""
    from app.services import employee_identity as ident
    company = await _company(db, company_id)
    settings = _settings(company)
    employees = (await db.execute(select(Employee).where(Employee.company_id == company_id).order_by(Employee.full_name))).scalars().all()
    up = await ident.uses_priority(db, company)
    employees = [e for e in employees if ident.is_core(e, up)]
    cols = _columns(settings)
    if columns:
        by_key = {f["key"]: f for f in settings["fields"]}
        cols = [by_key[k] for k in dict.fromkeys(columns.split(",")) if k in by_key] or cols
    headers = [f["label"] for f in cols] + ["סטטוס", "תאריך פיטורין"]
    rows, terminated = [], set()
    for i, e in enumerate(employees, start=2):
        rows.append([_cell(f, e) for f in cols] + [("לא פעיל" if e.terminated_date else "פעיל"),
                                                    (e.terminated_date.strftime("%d/%m/%Y") if e.terminated_date else "")])
        if e.terminated_date:
            terminated.add(i)
    if format.lower() == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(safe_row(headers))
        writer.writerows(safe_rows(rows))
        return Response(content="﻿" + out.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f"attachment; filename=employees_{company.slug}.csv"})
    return Response(content=_xlsx(headers, rows, terminated),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=employees_{company.slug}.xlsx"})


# ─── One employee (after the fixed paths: PUT /settings must not match /{employee_id}) ───
@router.put("/{employee_id}", response_model=EmployeeRead)
async def update_employee(company_id: UUID, employee_id: UUID, employee_update: EmployeeUpdate,
                          db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
    company = await _company(db, company_id)
    employee = (await db.execute(select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id))).scalars().first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    before = hist.snapshot(employee)
    data = employee_update.model_dump(exclude_unset=True)
    extra = data.pop("extra_data", None)
    from app.services import employee_proposals as prop
    settings = _settings(company)
    pctx = await prop.load_context(db, settings)
    shown = prop.before(employee, pctx)
    problems = _apply(settings, employee, data, extra, partial=True)
    if problems:
        raise HTTPException(status_code=422, detail="; ".join(problems))
    flag_modified(employee, "extra_data")
    # a Priority-linked employee keeps Priority's values; the edit waits for «עדכון ב-Priority» (owner 2026-10-13)
    proposed = prop.divert(employee, pctx, shown, "manual")
    hist.changed(db, employee, before, "manual", user.username, "update", settings)
    if proposed:
        by_col = {col: (key, f) for key, (col, f) in pctx.items()}
        hist.record(db, employee, "proposal", "manual", user.username,
                    [{"field": c, "label": by_col[c][1]["label"], "old": hist._text(shown.get(by_col[c][0])),
                      "new": hist._text((employee.proposed or {}).get(c, {}).get("new"))} for c in proposed if c in by_col],
                    "שינוי בעובד שמקושר ל-Priority — ממתין ל«שליחה ל-Priority»")
    await db.commit()
    await db.refresh(employee)
    return employee


@router.delete("/{employee_id}")
async def delete_employee(company_id: UUID, employee_id: UUID, request: Request, db: AsyncSession = Depends(get_db),
                          user: User = Depends(write_perm)):
    employee = (await db.execute(select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id))).scalars().first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    return await _delete(db, request, company_id, [employee_id], user)
