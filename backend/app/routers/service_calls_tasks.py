"""«משימות» — the tasks page of «קריאות שירות» (owner 2026-11-28; services/service_calls/tasks.py).

Every signed-in user may open it while the module is on: who works on tickets (`service_calls.work` read) sees every task; anyone
else only the tasks that are his or that he made (a task may be given to any user of the portal). Making a task needs
`service_calls.work` write; «טופל» / «ביטול» / «עריכה» / «פתיחה מחדש» — `tasks.may_act` (whose it is, who made it, the ticket's
owner, a manager, anyone who works on tickets while it has nobody). Nothing is ever deleted.

2nd round (owner 2026-11-28): the task's window (`GET /{id}` — sub-tasks, comments + history, files), comments, files, the board's
column (`status`), the checklist, sub-tasks (`parent_id`), «פעולה על כמה משימות» (`/bulk`), templates (choosing — who works on
tickets; editing — `service_calls.settings` write), «משימות קבועות» (`/recurring`), «דוחות» (`/report` — `service_calls.reports`
or a manager), the user's «המייל היומי שלי» (`/prefs`), the company's tasks for «תיק לקוח» (`/company/{id}` —
`portfolio.service_calls`), a sample morning e-mail to oneself (`/digest/test` — settings write).
"""
from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import PERMISSIONS
from app.db.session import get_db
from app.core.permissions import module_enabled
from app.dependencies import client_ip, get_current_user, get_module_settings, user_can
from app.models.company import Company
from app.models.service_calls import SvcTicket
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls import task_digest, task_more, task_recurring, task_reminders, task_reports, tasks
from app.services.service_calls.actions import ActionError
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/service-calls/tasks", tags=["service-calls"])


async def task_user(request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> User:
    """Signed in and the module on; changes are audited like every module route."""
    if not module_enabled(await get_module_settings(db), PERMISSIONS["service_calls.work"]["module"]):
        raise HTTPException(status_code=403, detail="Module is disabled")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        await log_audit_event(user_id=user.id, user_name=user.username, action=f"{request.method} {request.url.path}",
                              module="service_calls.tasks", status=200, ip_address=client_ip(request))
    return user


def _err(e: ActionError):
    return HTTPException(status_code=e.status, detail=e.message)


def _aware(v: Optional[datetime]) -> Optional[datetime]:
    return v.replace(tzinfo=v.tzinfo or cfg.TZ) if v else None


async def _one(db: AsyncSession, kid: int, me: User) -> dict:
    from app.services.service_calls.manager import is_manager
    k, t = await tasks.get(db, kid)
    duty = await tasks.duty_id(db)
    who, how = tasks.effective(k, t, duty)
    names = await tasks._names(db, {k.assignee_id, k.created_by, k.done_by_id, t.owner_id if t else None, duty, *(k.co_assignees or [])})
    co = await db.get(Company, k.company_id) if k.company_id else None
    cname = co.name if co else None
    out = tasks.row(k, t, cname, names, who, how, tasks._now(), subs=await tasks.sub_counts(db, [k.id]),
                    can=me.id in (who, k.created_by) or me.id in (k.co_assignees or []) or (t is not None and t.owner_id == me.id) or await is_manager(db, me))
    return (await tasks.decorate(db, [out]))[0]


@router.get("")
async def listing(scope: str = Query("mine", max_length=12), kind: str = Query("", max_length=16), assignee: Optional[UUID] = None,
                  q: str = Query("", max_length=100), docno: str = Query("", max_length=16), company: Optional[UUID] = None,
                  db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    from app.services.service_calls.manager import is_manager
    all_rights = user_can(me, "service_calls.work", "read")
    tid = None
    if docno.strip():
        t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno.strip().upper()))).scalars().first()
        tid = t.id if t else -1
    out = await tasks.listing(db, me, scope if scope in tasks.SCOPES else "mine", kind if kind in tasks.KINDS else "",
                              assignee if all_rights else None, q, all_rights=all_rights, ticket_id=tid, company_id=company if all_rights else None)
    out["can_create"] = user_can(me, "service_calls.work", "write")
    out["full"] = all_rights
    out["can_report"] = all_rights and (user_can(me, "service_calls.reports", "read") or await is_manager(db, me))
    out["can_templates"] = user_can(me, "service_calls.settings", "write")
    return out


# ---------- static paths first (before /{kid}) ----------

class BulkIn(BaseModel):
    ids: list[int] = Field(..., max_length=task_more.BULK_MAX)
    action: str = Field(..., max_length=12)
    value: Optional[str] = Field(None, max_length=64)
    note: str = Field("", max_length=tasks.TEXT_MAX)
    mode: str = Field("by", max_length=4)            # action «due»: «עד תאריך» / «מועד קבוע מראש»


@router.post("/bulk")
async def bulk(body: BulkIn, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    """«פעולה על כמה משימות» — each through its own action and checks; the result per task."""
    if not user_can(me, "service_calls.work", "write"):
        raise HTTPException(status_code=403, detail="Write permission required")
    try:
        return await task_more.bulk(db, me, body.ids, body.action, body.value, body.note, body.mode)
    except ActionError as e:
        raise _err(e)


@router.get("/templates")
async def templates(db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    """The templates to choose in «משימה חדשה» (active ones); with settings write — all of them, for editing."""
    if not user_can(me, "service_calls.work", "read"):
        raise HTTPException(status_code=403, detail="Read permission required")
    edit = user_can(me, "service_calls.settings", "write")
    on = (await tasks.options(db))["features"]["templates"]
    return {"items": await task_more.templates(db, active_only=not edit) if (on or edit) else [], "can_edit": edit, "enabled": on}


class TemplateIn(BaseModel):
    name: str = Field(..., max_length=120)
    title: str = Field(..., max_length=tasks.TITLE_MAX)
    description: Optional[str] = Field(None, max_length=tasks.TEXT_MAX)
    priority: str = Field("normal", max_length=8)
    due_hours: int = Field(0, ge=0, le=24 * 90)
    assignee_id: Optional[UUID] = None
    checklist: list = Field(default_factory=list, max_length=tasks.CHECK_MAX)
    active: bool = True


def _settings_writer(me: User) -> None:
    if not user_can(me, "service_calls.settings", "write"):
        raise HTTPException(status_code=403, detail="רק מי שמשנה את הגדרות המודול")


@router.post("/templates")
async def template_add(body: TemplateIn, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    _settings_writer(me)
    try:
        return task_more.template_row(await task_more.save_template(db, me, body.model_dump()))
    except ActionError as e:
        raise _err(e)


@router.put("/templates/{tid}")
async def template_edit(tid: int, body: TemplateIn, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    _settings_writer(me)
    try:
        return task_more.template_row(await task_more.save_template(db, me, body.model_dump(), tid))
    except ActionError as e:
        raise _err(e)


@router.get("/prefs")
async def prefs(db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    return await task_more.prefs(db, me)


class PrefsIn(BaseModel):
    digest: bool


@router.put("/prefs")
async def prefs_set(body: PrefsIn, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    return await task_more.set_prefs(db, me, body.digest)


@router.post("/digest/test")
async def digest_test(db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    """A sample of the morning e-mail to oneself (the module's settings) — even while the daily e-mail is off."""
    _settings_writer(me)
    if not me.email:
        raise HTTPException(status_code=422, detail="למשתמש שלך אין כתובת מייל")
    out = await task_digest.digest(db, only=[me.id], force=True)
    if not out.get("sent"):
        raise HTTPException(status_code=502, detail="המייל לא נשלח — בדקו את «דואר יוצא» בניהול")
    return out


@router.get("/recurring")
async def recurring(db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    if not user_can(me, "service_calls.work", "read"):
        raise HTTPException(status_code=403, detail="Read permission required")
    out = await task_recurring.listing(db, me)
    out["enabled"] = (await tasks.options(db))["features"]["recurring"]
    out["can_create"] = user_can(me, "service_calls.work", "write")
    return out


class RecurringIn(BaseModel):
    title: str = Field(..., max_length=tasks.TITLE_MAX)
    description: Optional[str] = Field(None, max_length=tasks.TEXT_MAX)
    assignee_id: Optional[UUID] = None
    company_id: Optional[UUID] = None
    priority: str = Field("normal", max_length=8)
    every: str = Field("week", max_length=8)
    weekdays: list[int] = Field(default_factory=list, max_length=7)
    month_day: Optional[int] = Field(None, ge=0, le=28)
    at_time: str = Field("08:00", max_length=5)
    due_hours: int = Field(8, ge=0, le=24 * 60)
    checklist: list = Field(default_factory=list, max_length=tasks.CHECK_MAX)
    active: bool = True


@router.post("/recurring")
async def recurring_add(body: RecurringIn, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    if not user_can(me, "service_calls.work", "write"):
        raise HTTPException(status_code=403, detail="Write permission required")
    try:
        await task_recurring.save(db, me, body.model_dump())
    except ActionError as e:
        raise _err(e)
    return await recurring(db, me)


@router.put("/recurring/{rid}")
async def recurring_edit(rid: int, body: RecurringIn, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    if not user_can(me, "service_calls.work", "write"):
        raise HTTPException(status_code=403, detail="Write permission required")
    try:
        await task_recurring.save(db, me, body.model_dump(), rid)
    except ActionError as e:
        raise _err(e)
    return await recurring(db, me)


@router.get("/report")
async def report(days: int = Query(30, ge=1, le=365), db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    from app.services.service_calls.manager import is_manager
    if not user_can(me, "service_calls.work", "read") or not (user_can(me, "service_calls.reports", "read") or await is_manager(db, me)):
        raise HTTPException(status_code=403, detail="דוחות המשימות — למי שיש לו «דוחות» או למנהל התורן")
    try:
        await task_more.feature(db, "reports")
    except ActionError as e:
        raise _err(e)
    return await task_reports.report(db, days)


@router.get("/company/{company_id}")
async def company_tasks(company_id: UUID, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    """«תיק לקוח» → «קריאות שירות» → «משימות»: the company's open tasks and the last archived ones."""
    from app.services.service_calls.manager import is_manager
    if not (user_can(me, "portfolio.service_calls", "read") or user_can(me, "service_calls.work", "read")):
        raise HTTPException(status_code=403, detail="Read permission required")
    try:
        await task_more.feature(db, "company_tab")
    except ActionError as e:
        raise _err(e)
    if await db.get(Company, company_id) is None:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    opened = await tasks.listing(db, me, "open", company_id=company_id)
    archive = await tasks.listing(db, me, "archive", company_id=company_id)
    manager = await is_manager(db, me)
    work = user_can(me, "service_calls.work", "write")
    for it in opened["items"] + archive["items"]:
        it["can"] = it["can"] and work or manager
    return {"open": opened["items"], "archive": archive["items"][:50], "kinds": opened["kinds"], "close_codes": opened["close_codes"],
            "can_create": work}


@router.get("/people")
async def people(db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    if not user_can(me, "service_calls.work", "read"):
        raise HTTPException(status_code=403, detail="Read permission required")
    return await tasks.people(db)


@router.get("/reminders/mine")
async def reminders_mine(db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    """«תזכורת» (3rd round): the pop-ups due for me now + the times of the next hours (every open tab asks; the timers ring on time)."""
    return await task_reminders.mine(db, me)


class AckIn(BaseModel):
    take: bool = False


@router.post("/reminders/{rid}/ack")
async def reminder_ack(rid: int, body: AckIn, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    """«אישור» — the pop-up closes for me in every tab; `take` — a task with nobody becomes mine («לקחת אליי»)."""
    try:
        return await task_reminders.ack(db, rid, me, body.take)
    except ActionError as e:
        raise _err(e)


SUBTASKS_MAX = 20       # sub-tasks made together with a new task (owner 2026-12-04)


class TaskCreate(BaseModel):
    title: str = Field(..., max_length=tasks.TITLE_MAX)
    description: Optional[str] = Field(None, max_length=tasks.TEXT_MAX)
    assignee_id: Optional[UUID] = None
    due_at: Optional[datetime] = None
    priority: str = Field("normal", max_length=8)
    docno: Optional[str] = Field(None, max_length=16)
    company_id: Optional[UUID] = None
    parent_id: Optional[int] = None
    checklist: list = Field(default_factory=list, max_length=tasks.CHECK_MAX)
    status: str = Field("new", max_length=8)
    due_mode: str = Field("by", max_length=4)        # «עד תאריך» / «מועד קבוע מראש» (owner 2026-11-28)
    co_assignee_ids: list[UUID] = Field(default_factory=list, max_length=tasks.CO_MAX)     # «עוד אחראים» (owner 2026-12-04)
    subtasks: list["SubtaskIn"] = Field(default_factory=list, max_length=SUBTASKS_MAX)    # made with the task (owner 2026-12-04)


class SubtaskIn(BaseModel):
    title: str = Field(..., max_length=tasks.TITLE_MAX)
    assignee_id: Optional[UUID] = None
    co_assignee_ids: list[UUID] = Field(default_factory=list, max_length=tasks.CO_MAX)
    due_at: Optional[datetime] = None
    due_mode: str = Field("by", max_length=4)


TaskCreate.model_rebuild()


@router.post("")
async def create(body: TaskCreate, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    if not user_can(me, "service_calls.work", "write"):
        raise HTTPException(status_code=403, detail="Write permission required")
    t = None
    if body.docno and body.docno.strip():
        t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == body.docno.strip().upper()))).scalars().first()
        if t is None:
            raise HTTPException(status_code=422, detail="הקריאה לא נמצאה")
    try:
        parent = None
        if body.parent_id:
            await task_more.feature(db, "subtasks")
            parent, pt = await tasks.get(db, body.parent_id)
            if not await task_more.can_see(db, parent, pt, me):
                raise ActionError(404, "המשימה לא נמצאה")
        if body.checklist:
            await task_more.feature(db, "checklists")
        subs = [x for x in body.subtasks if x.title.strip()]
        if subs:
            await task_more.feature(db, "subtasks")
            if parent is not None:
                raise ActionError(422, "לתת-משימה אין תת-משימות")
        # the task and its sub-tasks are one save — all or nothing (owner 2026-12-04: sub-tasks and their people right away)
        k = await tasks.create(db, me, body.title, body.description, body.assignee_id, _aware(body.due_at), body.priority, t, body.company_id,
                               parent=parent, checklist=body.checklist, status=body.status, due_mode=body.due_mode,
                               co_assignee_ids=body.co_assignee_ids, commit=False)
        made = [k]
        for x in subs:
            made.append(await tasks.create(db, me, x.title, None, x.assignee_id, _aware(x.due_at), body.priority, parent=k,
                                           due_mode=x.due_mode, co_assignee_ids=x.co_assignee_ids, commit=False))
        await db.commit()
    except ActionError as e:
        await db.rollback()
        raise _err(e)
    for x in made:
        await tasks.notify(db, x, [x.assignee_id, *(x.co_assignees or [])], me)
    return await _one(db, k.id, me)


@router.get("/{kid}")
async def one(kid: int, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    """The task's window: the row, sub-tasks, comments + history, files."""
    try:
        k, t = await tasks.get(db, kid)
        return await task_more.detail(db, k, t, me)
    except ActionError as e:
        raise _err(e)


class CommentIn(BaseModel):
    text: str = Field(..., max_length=task_more.NOTE_MAX)


@router.post("/{kid}/comments")
async def comment(kid: int, body: CommentIn, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    try:
        k, t = await tasks.get(db, kid)
        await task_more.comment(db, k, t, me, body.text)
        return await task_more.detail(db, k, t, me)
    except ActionError as e:
        raise _err(e)


@router.post("/{kid}/files")
async def file_add(kid: int, file: UploadFile = File(...), db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    from app.services.service_calls import files as svc_files
    data = await file.read(svc_files.MAX_BYTES + 1)
    try:
        k, t = await tasks.get(db, kid)
        await task_more.add_file(db, k, t, me, file.filename or "file", data)
        return await task_more.detail(db, k, t, me)
    except ActionError as e:
        raise _err(e)


class TaskEdit(BaseModel):
    title: Optional[str] = Field(None, max_length=tasks.TITLE_MAX)
    description: Optional[str] = Field(None, max_length=tasks.TEXT_MAX)
    assignee_id: Optional[UUID] = None
    due_at: Optional[datetime] = None
    priority: Optional[str] = Field(None, max_length=8)
    status: Optional[str] = Field(None, max_length=8)
    checklist: Optional[list] = Field(None, max_length=tasks.CHECK_MAX)
    due_mode: Optional[str] = Field(None, max_length=4)
    co_assignee_ids: Optional[list[UUID]] = Field(None, max_length=tasks.CO_MAX)     # «עוד אחראים» — the whole list


@router.put("/{kid}")
async def edit(kid: int, body: TaskEdit, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    data = body.model_dump(exclude_unset=True)
    if "due_at" in data:
        data["due_at"] = _aware(data["due_at"])
    try:
        k, t = await tasks.get(db, kid)
        if "checklist" in data:
            await task_more.feature(db, "checklists")
        if "status" in data:
            await task_more.feature(db, "kanban")
        await tasks.edit(db, k, t, me, data)
    except ActionError as e:
        raise _err(e)
    return await _one(db, kid, me)


class ResolveIn(BaseModel):
    note: str = Field("", max_length=tasks.TEXT_MAX)
    close_ticket: bool = False
    close_code: Optional[str] = Field(None, max_length=32)


@router.post("/{kid}/resolve")
async def resolve(kid: int, body: ResolveIn, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    """«טופל» — to the archive; with a ticket, optionally closing it (the normal close: only its owner, «איך נסגרה»…)."""
    from app.routers.service_calls import _queue_push
    from app.services.service_calls import sync
    try:
        k, t = await tasks.get(db, kid)
        if body.close_ticket and t is not None and not user_can(me, "service_calls.work", "write"):
            raise ActionError(403, "סגירת קריאה — רק למי שעובד על קריאות")
        out = await tasks.resolve(db, k, t, me, body.note, body.close_ticket, body.close_code)
    except ActionError as e:
        raise _err(e)
    if out is not None and (await sync.get_or_create(db)).writes_enabled:
        _queue_push()
    return await _one(db, kid, me)


class NoteIn(BaseModel):
    reason: str = Field("", max_length=tasks.TEXT_MAX)


@router.post("/{kid}/cancel")
async def cancel(kid: int, body: NoteIn, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    try:
        k, t = await tasks.get(db, kid)
        await tasks.cancel(db, k, t, me, body.reason)
    except ActionError as e:
        raise _err(e)
    return await _one(db, kid, me)


@router.post("/{kid}/reopen")
async def reopen(kid: int, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    try:
        k, t = await tasks.get(db, kid)
        await tasks.reopen(db, k, t, me)
    except ActionError as e:
        raise _err(e)
    return await _one(db, kid, me)


class ReminderIn(BaseModel):
    at: datetime
    note: str = Field("", max_length=task_reminders.NOTE_MAX)
    wait: bool = True


@router.put("/{kid}/reminder")
async def reminder_set(kid: int, body: ReminderIn, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    """«תזכורת» of a task at an exact date and time; `wait` — «ממתינה» until then (back to its column when the time comes)."""
    try:
        k, t = await tasks.get(db, kid)
        await task_reminders.set_task(db, k, t, me, _aware(body.at), body.note, body.wait)
    except ActionError as e:
        raise _err(e)
    return await _one(db, kid, me)


@router.delete("/{kid}/reminder")
async def reminder_clear(kid: int, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    try:
        k, t = await tasks.get(db, kid)
        await task_reminders.clear_task(db, k, t, me)
    except ActionError as e:
        raise _err(e)
    return await _one(db, kid, me)
