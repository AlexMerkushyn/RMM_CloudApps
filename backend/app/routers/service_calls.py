"""
«קריאות שירות» (docs/service_calls/CONCEPT.md) — stage 1, part A: the settings, the technicians' Priority logins and the
read-only queue / card of the tickets read from Priority. Nothing here calls Priority: reads run in Celery
(tasks/service_calls_tasks.py); «סנכרון עכשיו» only queues one. Module switch `service_calls` (off by default) — every key
of the catalog carries the module, so a switched-off module answers 403 everywhere.

GET  /service-calls/settings            service_calls.settings:read
PUT  /service-calls/settings            service_calls.settings:write (audited)
POST /service-calls/sync                service_calls.settings:write — queue a full read
GET  /service-calls/technicians         service_calls.settings:read — portal users ↔ Priority logins + logins seen in tickets
PUT  /service-calls/technicians/{id}    service_calls.settings:write (audited)
GET  /service-calls/tickets             service_calls.work:read — the queue (filters, counts per state)
GET  /service-calls/tickets/{docno}     service_calls.work:read — one ticket with its timeline and its writes to Priority
POST /service-calls/tickets/{docno}/take                  service_calls.work:write — «קח אליי» (version check)
POST /service-calls/tickets/{docno}/state                 service_calls.work:write — a move: in_progress / waiting / closed
POST /service-calls/tickets/{docno}/outbox/{id}/retry     service_calls.work:write — a failed / conflicting write again
POST /service-calls/tickets/{docno}/outbox/{id}/cancel    service_calls.work:write — drop a waiting / failed write
POST /service-calls/tickets/{docno}/reply                 service_calls.work:write — a reply to the customer (→ the Priority body)
POST /service-calls/tickets/{docno}/notes                 service_calls.work:write — an internal note (never sent)
POST /service-calls/tickets/{docno}/release|transfer      service_calls.work:write — «שחרור» / hand over (owner)
POST /service-calls/tickets/{docno}/timer/start           service_calls.work:write — start (or «השהה ועבור» with switch)
GET  /service-calls/timer, POST /service-calls/timer/stop service_calls.work — my running timer
POST /service-calls/tickets/{docno}/time, PUT|DELETE /service-calls/time/{id}  service_calls.work:write — manual / fix (own, reason)
GET  /service-calls/people                                service_calls.work:read — active users to hand a ticket to
"""
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.company import Company
from app.models.employee import Employee
from app.models.service_calls import SvcBodySnapshot, SvcEvent, SvcMessage, SvcOutbox, SvcTechnician, SvcTicket, SvcTimeEntry
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls import actions, sync, timer
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/service-calls", tags=["service-calls"])
settings_read = check_permission("service_calls.settings", "read")
settings_write = check_permission("service_calls.settings", "write")
work_read = check_permission("service_calls.work", "read")
work_write = check_permission("service_calls.work", "write")


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() if d else None


async def _audit(request: Request, user: User, action: str, details: dict) -> None:
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="service_calls.settings",
                          status=200, ip_address=client_ip(request), details=details)


# ---------- settings ----------

async def _connection(db: AsyncSession) -> dict:
    from app.services.mail2priority.settings_store import get_settings, snapshot_of
    row = await get_settings(db)
    s = snapshot_of(row) if row else {}
    return {"configured": bool(s.get("priority_base_url")) or bool(s.get("is_mock_mode")), "mock": bool(s.get("is_mock_mode"))}


@router.get("/settings")
async def get_settings(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    from app.tasks.service_calls_tasks import is_running
    row = await sync.get_or_create(db)
    return {**cfg.public(row), "running": is_running(), "calls_today": sync.calls_today(), "connection": await _connection(db)}


@router.put("/settings")
async def put_settings(request: Request, body: dict = Body(...), db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    try:
        changes = cfg.validate_update(body or {})
    except cfg.SettingsError as e:
        raise HTTPException(status_code=422, detail=str(e))
    row = await sync.get_or_create(db)
    before = {k: getattr(row, k) for k in changes}
    for k, v in changes.items():
        setattr(row, k, v)
    if "monitor_from" in changes and changes["monitor_from"] != before.get("monitor_from"):
        row.last_full_at = None          # a new border: the next read is a full one
    row.updated_by = user.username
    await db.commit()
    await db.refresh(row)
    await _audit(request, user, "SERVICE_CALLS_SETTINGS", {"changed": sorted(changes),
                 **({"monitor_from": str(changes["monitor_from"])} if "monitor_from" in changes else {}),
                 **({"writes_enabled": changes["writes_enabled"]} if "writes_enabled" in changes else {})})
    return await get_settings(db, user)


@router.post("/sync")
async def sync_now(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    from app.tasks.service_calls_tasks import is_running, service_calls_sync_now
    row = await sync.get_or_create(db)
    if not row.monitor_from:
        raise HTTPException(status_code=409, detail="קודם קובעים «מעקב מתאריך»")
    if is_running():
        raise HTTPException(status_code=409, detail="סנכרון כבר רץ — נסו שוב בעוד דקה")
    service_calls_sync_now.delay(user.username)
    await _audit(request, user, "SERVICE_CALLS_SYNC_NOW", {})
    return {"queued": True}


# ---------- technicians ----------

@router.get("/technicians")
async def technicians(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    users = (await db.execute(select(User).where(User.is_active.is_(True)).order_by(func.lower(User.username)))).scalars().all()
    links = {t.user_id: t.priority_login for t in (await db.execute(select(SvcTechnician))).scalars().all()}
    seen = (await db.execute(select(SvcTicket.prio_technician, func.count()).where(SvcTicket.prio_technician.isnot(None))
                             .group_by(SvcTicket.prio_technician).order_by(func.count().desc()))).all()
    linked = {v for v in links.values() if v}
    nobody = set(cfg.normalize_rules((await sync.get_or_create(db)).rules)["unassigned_logins"])
    return {
        "users": [{"id": str(u.id), "username": u.username, "full_name": u.full_name, "priority_login": links.get(u.id)} for u in users],
        "logins_seen": [{"login": login, "tickets": n, "linked": login in linked, "means_unassigned": login in nobody} for login, n in seen],
    }


class TechIn(BaseModel):
    priority_login: Optional[str] = Field(None, max_length=32)


@router.put("/technicians/{user_id}")
async def set_technician(user_id: UUID, body: TechIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    target = await db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="המשתמש לא נמצא")
    login = (body.priority_login or "").strip() or None
    if login:
        taken = (await db.execute(select(SvcTechnician).where(SvcTechnician.priority_login == login, SvcTechnician.user_id != user_id))).scalars().first()
        if taken:
            other = await db.get(User, taken.user_id)
            raise HTTPException(status_code=409, detail=f"השם «{login}» כבר משויך ל-{other.username if other else 'משתמש אחר'}")
    row = await db.get(SvcTechnician, user_id)
    if row is None:
        row = SvcTechnician(user_id=user_id)
        db.add(row)
    before = row.priority_login
    row.priority_login, row.updated_by = login, user.username
    await db.commit()
    await _audit(request, user, "SERVICE_CALLS_TECHNICIAN", {"user": target.username, "before": before, "after": login})
    return {"id": str(user_id), "priority_login": login}


# ---------- the queue ----------

def _row(t: SvcTicket, company: Optional[str], owner: Optional[str], tech_user: Optional[str], rules: Optional[dict] = None) -> dict:
    rules = rules or cfg.normalize_rules(None)
    return {
        "docno": t.docno, "company_id": str(t.company_id) if t.company_id else None, "company": company,
        "custname": t.custname, "cust_des": t.cust_des, "contact_name": t.contact_name, "details": t.details,
        "started_at": _iso(t.started_at), "prio_status": t.prio_status, "prio_status_at": _iso(t.prio_status_at),
        "prio_active": t.prio_active, "prio_technician": t.prio_technician, "technician_user": tech_user,
        "technician_assigned": cfg.technician_of(t.prio_technician, rules) is not None,
        "prio_priority": t.prio_priority, "state": t.state, "state_label": cfg.STATES.get(t.state, t.state),
        "state_since": _iso(t.state_since), "owner": owner, "owner_id": str(t.owner_id) if t.owner_id else None, "vip": t.vip,
        "synced_at": _iso(t.synced_at), "version": t.version,
        "replied": bool(t.last_customer_at and (not t.last_tech_at or t.last_customer_at > t.last_tech_at)),
    }


@router.get("/tickets")
async def tickets(
    q: Optional[str] = Query(None, max_length=100),
    state: Optional[str] = Query(None, max_length=24),
    active: bool = True,
    vip: Optional[bool] = None,
    company_id: Optional[UUID] = None,
    technician: Optional[str] = Query(None, max_length=32),
    no_technician: bool = False,
    mine: bool = False,
    replied: bool = False,
    page: int = Query(0, ge=0),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    me: User = Depends(work_read),
):
    conds = [SvcTicket.prio_active.is_(active)]
    if mine:
        conds.append(SvcTicket.owner_id == me.id)
    if replied:   # a new customer message after the last thing a technician did in the portal
        conds.append(SvcTicket.last_customer_at.isnot(None))
        conds.append(or_(SvcTicket.last_tech_at.is_(None), SvcTicket.last_customer_at > SvcTicket.last_tech_at))
    if state:
        conds.append(SvcTicket.state == state)
    if vip is not None:
        conds.append(SvcTicket.vip.is_(vip))
    if company_id:
        conds.append(SvcTicket.company_id == company_id)
    row = await sync.get_or_create(db)
    rules = cfg.normalize_rules(row.rules)
    if technician:
        conds.append(SvcTicket.prio_technician == technician)
    if no_technician:
        conds.append(or_(SvcTicket.prio_technician.is_(None), SvcTicket.prio_technician.in_(rules["unassigned_logins"] or [""])))
    if q and q.strip():
        like = f"%{q.strip()}%"
        conds.append(or_(SvcTicket.docno.ilike(like), SvcTicket.details.ilike(like), SvcTicket.cust_des.ilike(like),
                         SvcTicket.custname.ilike(like), SvcTicket.contact_name.ilike(like), SvcTicket.contact_phone.ilike(like),
                         Company.name.ilike(like)))
    owner = User.__table__.alias("owner")
    tech = select(SvcTechnician.priority_login, User.username).join(User, User.id == SvcTechnician.user_id).subquery()
    base = (select(SvcTicket, Company.name, owner.c.username, tech.c.username)
            .outerjoin(Company, Company.id == SvcTicket.company_id)
            .outerjoin(owner, owner.c.id == SvcTicket.owner_id)
            .outerjoin(tech, tech.c.priority_login == SvcTicket.prio_technician)
            .where(and_(*conds)))
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar() or 0
    rows = (await db.execute(base.order_by(SvcTicket.vip.desc(), SvcTicket.started_at.desc().nullslast())
                             .offset(page * page_size).limit(page_size))).all()
    by_state = dict((await db.execute(select(SvcTicket.state, func.count()).where(SvcTicket.prio_active.is_(active))
                                      .group_by(SvcTicket.state))).all())
    return {"total": total, "page": page, "page_size": page_size, "rows": [_row(*r, rules) for r in rows],
            "by_state": by_state, "states": cfg.STATES,
            "synced_at": (row.last_sync or {}).get("at"), "sync_ok": (row.last_sync or {}).get("ok"),
            "monitor_from": row.monitor_from.isoformat() if row.monitor_from else None}


async def _get(db: AsyncSession, docno: str) -> SvcTicket:
    t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno.strip().upper()[:16]))).scalars().first()
    if not t:
        raise HTTPException(status_code=404, detail="הקריאה לא נמצאה")
    return t


OUTBOX_STATE = {"pending": "ממתין", "sent": "נשלח", "failed": "נכשל", "conflict": "התנגשות", "cancelled": "בוטל"}


@router.get("/tickets/{docno}")
async def ticket(docno: str, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    from app.dependencies import user_can
    t = await _get(db, docno)
    sync.mark_hot(t.docno)            # its body is read on the next run (the API never calls Priority)
    company = await db.get(Company, t.company_id) if t.company_id else None
    owner = await db.get(User, t.owner_id) if t.owner_id else None
    tech = (await db.execute(select(User.username).join(SvcTechnician, SvcTechnician.user_id == User.id)
                             .where(SvcTechnician.priority_login == t.prio_technician))).scalar() if t.prio_technician else None
    srow = await sync.get_or_create(db)
    rules = cfg.normalize_rules(srow.rules)
    outbox = (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == t.id).order_by(SvcOutbox.id.desc()).limit(50))).scalars().all()
    msgs = (await db.execute(select(SvcMessage).where(SvcMessage.ticket_id == t.id).order_by(SvcMessage.at.desc(), SvcMessage.id.desc()).limit(500))).scalars().all()
    out_state = {o.id: o for o in outbox}
    snap = await db.get(SvcBodySnapshot, t.id)
    entries = (await db.execute(select(SvcTimeEntry, User.username).join(User, User.id == SvcTimeEntry.user_id)
                                .where(SvcTimeEntry.ticket_id == t.id).order_by(SvcTimeEntry.started_at.desc()))).all()
    events = (await db.execute(select(SvcEvent).where(SvcEvent.ticket_id == t.id).order_by(SvcEvent.at.desc(), SvcEvent.id.desc()).limit(500))).scalars().all()
    return {
        **_row(t, company.name if company else None, owner.username if owner else None, tech, rules),
        "contact_phone": t.contact_phone, "prio_technicians": t.prio_technicians or [], "prio_opened_by": t.prio_opened_by,
        "call_type": t.call_type, "service_type": t.service_type, "contract_no": t.contract_no, "serial_no": t.serial_no,
        "vip_source": t.vip_source,
        "wait_reason": t.wait_reason, "wait_reason_label": cfg.WAIT_REASONS.get(t.wait_reason or ""), "follow_up_at": _iso(t.follow_up_at),
        "close_code": t.close_code, "close_label": cfg.CLOSE_CODES.get(t.close_code or ""), "closed_at": _iso(t.closed_at),
        "mine": t.owner_id == me.id, "can_work": user_can(me, "service_calls.work", "write"),
        "moves": sorted(cfg.PERSON_MOVES.get(t.state, set())) if t.owner_id == me.id else [],
        "writes_enabled": bool(srow.writes_enabled),
        "wait_reasons": cfg.WAIT_REASONS, "close_codes": cfg.CLOSE_CODES,
        "body_read_at": _iso(t.body_read_at), "last_customer_at": _iso(t.last_customer_at), "last_tech_at": _iso(t.last_tech_at),
        "full_text": snap.text if snap else None,
        "work_kinds": cfg.WORK_KINDS,
        "employee": ({"id": str(emp.id), "name": emp.full_name} if (emp := (await db.get(Employee, t.employee_id)) if t.employee_id else None) else None),
        "time": [_time_row(e, name, me) for e, name in entries],
        "time_total_min": sum(timer.minutes(e) for e, _ in entries),
        "messages": [{"id": m.id, "kind": m.kind, "source": m.source, "author": m.author, "text": m.text, "at": _iso(m.at), "history": m.history,
                      "send_state": (OUTBOX_STATE.get(out_state[m.outbox_id].state) if m.outbox_id in out_state else None),
                      "send_error": (out_state[m.outbox_id].error if m.outbox_id in out_state else None)} for m in msgs],
        "outbox": [{"id": o.id, "payload": o.payload or {}, "state": o.state, "state_label": OUTBOX_STATE.get(o.state, o.state),
                    "error": o.error, "attempts": o.attempts, "created_at": _iso(o.created_at), "sent_at": _iso(o.sent_at)} for o in outbox],
        "events": [{"kind": e.kind, "text": sync.EVENT_TEXT.get(e.kind) or actions.EVENT_TEXT.get(e.kind, e.kind), "source": e.source,
                    "data": e.data or {}, "at": _iso(e.at)} for e in events],
    }


# ---------- working on a ticket (stage 1B) ----------

def _queue_push() -> None:
    try:
        from app.tasks.service_calls_tasks import service_calls_push
        service_calls_push.delay()
    except Exception:   # noqa: BLE001 — no broker: the next tick sends it
        pass


class TakeIn(BaseModel):
    version: int


class MoveIn(BaseModel):
    version: int
    state: str = Field(..., max_length=24)
    wait_reason: Optional[str] = Field(None, max_length=32)
    follow_up_at: Optional[datetime] = None
    close_code: Optional[str] = Field(None, max_length=32)


async def _act(db: AsyncSession, fn, *args, **kw):
    try:
        out = await fn(*args, **kw)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    row = await sync.get_or_create(db)
    if out is not None and row.writes_enabled:
        _queue_push()
    return out


@router.post("/tickets/{docno}/take")
async def take(docno: str, body: TakeIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    rules = cfg.normalize_rules((await sync.get_or_create(db)).rules)
    await _act(db, actions.take, db, t, me, body.version, rules)
    return await ticket(docno, db, me)


@router.post("/tickets/{docno}/state")
async def move(docno: str, body: MoveIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    rules = cfg.normalize_rules((await sync.get_or_create(db)).rules)
    until = body.follow_up_at.replace(tzinfo=body.follow_up_at.tzinfo or cfg.TZ) if body.follow_up_at else None
    await _act(db, actions.move, db, t, me, body.version, body.state, rules, body.wait_reason, until, body.close_code)
    return await ticket(docno, db, me)


async def _outbox_row(db: AsyncSession, docno: str, oid: int) -> SvcOutbox:
    t = await _get(db, docno)
    o = await db.get(SvcOutbox, oid)
    if not o or o.ticket_id != t.id:
        raise HTTPException(status_code=404, detail="העדכון לא נמצא")
    return o


@router.post("/tickets/{docno}/outbox/{oid}/retry")
async def outbox_retry(docno: str, oid: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    o = await _outbox_row(db, docno, oid)
    if o.state not in ("failed", "conflict"):
        raise HTTPException(status_code=409, detail="אפשר לנסות שוב רק עדכון שנכשל")
    t = await db.get(SvcTicket, o.ticket_id)
    # a conflict is retried against what Priority has now (the person looked again)
    o.state, o.attempts, o.error, o.next_at = "pending", 0, None, datetime.now(timezone.utc)
    if o.expect_status is not None:
        o.expect_status = t.prio_status
    db.add(SvcEvent(ticket_id=t.id, kind="state", source="portal", user_id=me.id, data={"note": "ניסיון חוזר לעדכון ב-Priority"}))
    await db.commit()
    if (await sync.get_or_create(db)).writes_enabled:
        _queue_push()
    return await ticket(docno, db, me)


@router.post("/tickets/{docno}/outbox/{oid}/cancel")
async def outbox_cancel(docno: str, oid: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    o = await _outbox_row(db, docno, oid)
    if o.state not in ("pending", "failed", "conflict"):
        raise HTTPException(status_code=409, detail="העדכון כבר נשלח")
    o.state, o.error = "cancelled", f"בוטל ע״י {me.username}"
    await db.commit()
    return await ticket(docno, db, me)



class TextIn(BaseModel):
    text: str = Field(..., max_length=8000)


@router.post("/tickets/{docno}/reply")
async def reply(docno: str, body: TextIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    await _act(db, actions.reply, db, t, me, body.text)
    return await ticket(docno, db, me)


@router.post("/tickets/{docno}/notes")
async def add_note(docno: str, body: TextIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    try:
        await actions.note(db, t, me, body.text)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)



def _time_row(e: SvcTimeEntry, name: str, me: User) -> dict:
    return {"id": e.id, "user": name, "mine": e.user_id == me.id, "started_at": _iso(e.started_at), "ended_at": _iso(e.ended_at),
            "minutes": timer.minutes(e), "kind": e.kind, "kind_label": cfg.WORK_KINDS.get(e.kind, e.kind), "description": e.description,
            "source": e.source, "edit_reason": e.edit_reason, "running": e.ended_at is None}


class ReleaseIn(BaseModel):
    version: int
    reason: Optional[str] = Field(None, max_length=300)


class TransferIn(BaseModel):
    version: int
    user_id: UUID
    note: Optional[str] = Field(None, max_length=500)


@router.post("/tickets/{docno}/release")
async def release(docno: str, body: ReleaseIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    rules = cfg.normalize_rules((await sync.get_or_create(db)).rules)
    await _act(db, actions.release, db, t, me, body.version, rules, body.reason or "")
    return await ticket(docno, db, me)


@router.post("/tickets/{docno}/transfer")
async def transfer(docno: str, body: TransferIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    to = await db.get(User, body.user_id)
    if not to:
        raise HTTPException(status_code=404, detail="המשתמש לא נמצא")
    await _act(db, actions.transfer, db, t, me, body.version, to, body.note or "")
    return await ticket(docno, db, me)


@router.get("/people")
async def people(db: AsyncSession = Depends(get_db), _u: User = Depends(work_read)):
    users = (await db.execute(select(User).where(User.is_active.is_(True)).order_by(func.lower(User.username)))).scalars().all()
    return [{"id": str(u.id), "name": u.full_name or u.username, "username": u.username} for u in users]


# ---------- time ----------

class StartIn(BaseModel):
    switch: bool = False


@router.post("/tickets/{docno}/timer/start")
async def timer_start(docno: str, body: StartIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    try:
        await timer.start(db, t, me, switch=body.switch)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


async def _my_timer(db: AsyncSession, me: User) -> dict:
    run = await timer.running_of(db, me.id)
    if run is None:
        return {"running": False}
    t = await db.get(SvcTicket, run.ticket_id)
    return {"running": True, "docno": t.docno if t else None, "details": t.details if t else None, "started_at": _iso(run.started_at), "id": run.id}


@router.get("/timer")
async def my_timer(db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    return await _my_timer(db, me)


class StopIn(BaseModel):
    description: Optional[str] = Field(None, max_length=2000)
    kind: Optional[str] = Field(None, max_length=16)


@router.post("/timer/stop")
async def timer_stop(body: StopIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    await timer.stop(db, me, description=body.description, kind=body.kind)
    return await _my_timer(db, me)


class TimeIn(BaseModel):
    started_at: datetime
    ended_at: Optional[datetime] = None
    kind: str = Field("remote", max_length=16)
    description: Optional[str] = Field(None, max_length=2000)
    reason: str = Field("", max_length=500)


def _aware(d: Optional[datetime]) -> Optional[datetime]:
    return d.replace(tzinfo=cfg.TZ) if d is not None and d.tzinfo is None else d


@router.post("/tickets/{docno}/time")
async def time_add(docno: str, body: TimeIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    if body.ended_at is None:
        raise HTTPException(status_code=422, detail="חסרה שעת סיום")
    try:
        _, warn = await timer.add_manual(db, t, me, _aware(body.started_at), _aware(body.ended_at), body.kind, body.description or "", body.reason)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {**(await ticket(docno, db, me)), "warnings": warn}


async def _entry(db: AsyncSession, eid: int) -> tuple[SvcTimeEntry, SvcTicket]:
    e = await db.get(SvcTimeEntry, eid)
    if not e:
        raise HTTPException(status_code=404, detail="הרשומה לא נמצאה")
    return e, await db.get(SvcTicket, e.ticket_id)


@router.put("/time/{eid}")
async def time_edit(eid: int, body: TimeIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    e, t = await _entry(db, eid)
    try:
        warn = await timer.edit(db, e, me, _aware(body.started_at), _aware(body.ended_at), body.kind, body.description or "", body.reason)
    except actions.ActionError as err:
        raise HTTPException(status_code=err.status, detail=err.message)
    return {**(await ticket(t.docno, db, me)), "warnings": warn}


@router.delete("/time/{eid}")
async def time_delete(eid: int, reason: str = Query("", max_length=500), db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    e, t = await _entry(db, eid)
    try:
        await timer.remove(db, e, me, reason)
    except actions.ActionError as err:
        raise HTTPException(status_code=err.status, detail=err.message)
    return await ticket(t.docno, db, me)
