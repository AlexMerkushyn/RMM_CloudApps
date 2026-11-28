"""«משימות» — the tasks page of «קריאות שירות» (owner 2026-11-28; services/service_calls/tasks.py).

Every signed-in user may open it while the module is on: who works on tickets (`service_calls.work` read) sees every task; anyone
else only the tasks that are his or that he made (a task may be given to any user of the portal). Making a task needs
`service_calls.work` write; «טופל» / «ביטול» / «עריכה» / «פתיחה מחדש» — `tasks.may_act` (whose it is, who made it, the ticket's
owner, a manager, anyone who works on tickets while it has nobody). Nothing is ever deleted.
"""
from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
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
from app.services.service_calls import tasks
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
    names = await tasks._names(db, {k.assignee_id, k.created_by, k.done_by_id, t.owner_id if t else None, duty})
    co = await db.get(Company, k.company_id) if k.company_id else None
    cname = co.name if co else None
    return tasks.row(k, t, cname, names, who, how, tasks._now(),
                     can=me.id in (who, k.created_by) or (t is not None and t.owner_id == me.id) or await is_manager(db, me))


@router.get("")
async def listing(scope: str = Query("mine", max_length=12), kind: str = Query("", max_length=16), assignee: Optional[UUID] = None,
                  q: str = Query("", max_length=100), docno: str = Query("", max_length=16),
                  db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    all_rights = user_can(me, "service_calls.work", "read")
    tid = None
    if docno.strip():
        t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno.strip().upper()))).scalars().first()
        tid = t.id if t else -1
    out = await tasks.listing(db, me, scope if scope in tasks.SCOPES else "mine", kind if kind in tasks.KINDS else "",
                              assignee if all_rights else None, q, all_rights=all_rights, ticket_id=tid)
    out["can_create"] = user_can(me, "service_calls.work", "write")
    out["full"] = all_rights
    return out


@router.get("/people")
async def people(db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    if not user_can(me, "service_calls.work", "read"):
        raise HTTPException(status_code=403, detail="Read permission required")
    return await tasks.people(db)


class TaskCreate(BaseModel):
    title: str = Field(..., max_length=tasks.TITLE_MAX)
    description: Optional[str] = Field(None, max_length=tasks.TEXT_MAX)
    assignee_id: Optional[UUID] = None
    due_at: Optional[datetime] = None
    priority: str = Field("normal", max_length=8)
    docno: Optional[str] = Field(None, max_length=16)
    company_id: Optional[UUID] = None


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
        k = await tasks.create(db, me, body.title, body.description, body.assignee_id, _aware(body.due_at), body.priority, t, body.company_id)
    except ActionError as e:
        raise _err(e)
    return await _one(db, k.id, me)


class TaskEdit(BaseModel):
    title: Optional[str] = Field(None, max_length=tasks.TITLE_MAX)
    description: Optional[str] = Field(None, max_length=tasks.TEXT_MAX)
    assignee_id: Optional[UUID] = None
    due_at: Optional[datetime] = None
    priority: Optional[str] = Field(None, max_length=8)


@router.put("/{kid}")
async def edit(kid: int, body: TaskEdit, db: AsyncSession = Depends(get_db), me: User = Depends(task_user)):
    data = body.model_dump(exclude_unset=True)
    if "due_at" in data:
        data["due_at"] = _aware(data["due_at"])
    try:
        k, t = await tasks.get(db, kid)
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
