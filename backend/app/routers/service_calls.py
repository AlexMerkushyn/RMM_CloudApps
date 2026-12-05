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
POST /service-calls/tickets/{docno}/onsite|quote|lab      service_calls.work:write — enter a special route (owner, with its form)
GET  /service-calls/field, POST /service-calls/field/plan service_calls.work (planning for someone else: service_calls.assign)
GET  /service-calls/field/my; POST /service-calls/visits/{id}/arrive|leave|outcome   the technician of the visit
GET  /service-calls/lab, POST /service-calls/lab/{id}/step; GET /service-calls/quotes, POST /service-calls/quotes/{id}
GET  /service-calls/duty, PUT|DELETE /service-calls/duty  «מנהל תורן» (service_calls.assign, or oneself today if allowed)
POST /service-calls/tickets/{docno}/assign                the manager of the day / service_calls.assign — give to anyone
GET  /service-calls/dashboard                             service_calls.work:read — the manager's board (our copy only)
GET  /service-calls/assigned/mine                        service_calls.work:read — the manager's assignments to me (the pop-up) + to the
                                                         manager of the day the tickets returned from «ממתינה» (owner 2026-12-01)
GET  /service-calls/templates (work:read), POST|PUT|DELETE /service-calls/templates[/{id}] (settings:write) — reply templates
POST /service-calls/tickets/{docno}/tasks, POST /service-calls/tasks/{id}/done, DELETE /service-calls/tasks/{id}  service_calls.work:write
GET  /service-calls/my-day                                service_calls.work:read — «היום שלי»
POST /service-calls/presence/heartbeat (work:read), GET /service-calls/presence (work:read) — my presence / the team
PUT  /service-calls/presence/me (work:write); PUT /service-calls/presence/{user_id} — a fix with a reason («שינוי נוכחות של אחרים» / a manager)
GET  /service-calls/presence/{user_id}/history            own, or a manager — the day's changes
GET  /service-calls/tv                                    service_calls.tv or service_calls.work (read) — «מסך טלוויזיה»
POST /service-calls/transfers/{id}/accept|decline|cancel   the receiver / the sender or a manager — a hand-over with acceptance
GET|POST /service-calls/views, DELETE /service-calls/views/{id}   saved queue views (own; shared — «שיבוץ וניהול» / settings)
POST /service-calls/bulk                                  service_calls.work:write — «שיבוץ ל…» (a manager) / «שחרור» (own), preview first;
                                                          «שינוי מצב» (action state) also needs service_calls.bulk_state
GET /service-calls/checklists|action-templates (work:read), POST|PUT|DELETE …/{id} (settings:write) — checklists, «פעולות מוכנות»
POST /service-calls/tickets/{docno}/checklist             service_calls.work:write — items → tasks (a checklist or a «נהלי עבודה» procedure)
POST /service-calls/tickets/{docno}/action                service_calls.work:write — run an edited «פעולה מוכנה» (owner)
GET  /service-calls/rules/journal                         service_calls.work:read — «יומן כללים» (automatic rules: record + notify only)
"""
import re
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, get_current_user, user_can
from app.models.company import Company
from app.models.employee import Employee
from app.models.service_calls import (SvcAsset, SvcBodySnapshot, SvcEvent, SvcLabJob, SvcMessage, SvcOutbox, SvcQuote, SvcTask, SvcTechnician,
                                     SvcTemplate, SvcTicket, SvcTimeEntry, SvcVisit)
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls import assets as svc_assets
from app.services.service_calls import incidents
from app.services.service_calls import labels as svc_labels
from app.services.service_calls import files as svc_files
from app.services.service_calls import prio_files
from app.services.service_calls import assist as svc_assist
from app.services.service_calls import notices as svc_notices
from app.services.service_calls import calls as svc_calls
from app.services.service_calls import company_search
from app.services.service_calls import urgency as svc_urgency
from app.services.service_calls import actions, agreements, kits, manager, presence, queue, routes, rules, sla, sync, timer, transfers, work
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/service-calls", tags=["service-calls"])
settings_read = check_permission("service_calls.settings", "read")
settings_write = check_permission("service_calls.settings", "write")
work_read = check_permission("service_calls.work", "read")
work_write = check_permission("service_calls.work", "write")
tv_read = check_any_permission(["service_calls.tv", "service_calls.work"], "read")
agreements_read = check_permission("service_calls.agreements", "read")
company_read = check_any_permission(["portfolio.service_calls", "service_calls.work"], "read")
reports_read = check_permission("service_calls.reports", "read")
agreements_write = check_permission("service_calls.agreements", "write")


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
    if "options" in changes:          # «מנהל תורן קבוע» / «מחליף» (owner 2026-12-05): active portal users only
        for k in ("user_id", "backup_id"):
            uid = changes["options"]["duty"][k]
            if uid and uid != ((cfg.normalize_options(row.options)["duty"]).get(k)):
                u = await db.get(User, UUID(uid))
                if u is None or not u.is_active:
                    raise HTTPException(status_code=422, detail="מנהל תורן קבוע: המשתמש לא נמצא או לא פעיל")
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

async def _urgency_ctx(db: AsyncSession) -> dict:
    """What `urgency.of` needs: the settings (options.urgency) and the SLA warning threshold."""
    row = await sync.get_or_create(db)
    warn = cfg.normalize_sla(row.sla)["warn_pct"]
    return {"opts": cfg.normalize_options(row.options)["urgency"], "warn": warn[-1] if warn else 80, "names": {}}


async def _urgency_names(db: AsyncSession, ctx: dict, tickets) -> None:
    ids = {t.urgency_by for t in tickets if t.urgency and t.urgency_by}
    if ids:
        ctx["names"].update({u.id: actions.display_name(u) for u in (await db.execute(select(User).where(User.id.in_(ids)))).scalars()})


def _mine(me: User):
    """«הקריאות שלי»: the ticket is his — or he is one of its «טכנאים נוספים» (owner 2026-11-29)."""
    return or_(SvcTicket.owner_id == me.id, SvcTicket.helpers.contains([str(me.id)]))


async def _helpers_of(db: AsyncSession, t: SvcTicket) -> list:
    rows = [{"helper_ids": [str(x) for x in (t.helpers or [])]}]
    await _helper_names(db, rows)
    return rows[0]["helpers"]


async def _helper_names(db: AsyncSession, rows: list) -> None:
    """Rows with `helper_ids` → + `helpers` [{id, name}] (one query for all)."""
    ids = {i for r in rows for i in r.get("helper_ids") or []}
    names = {}
    if ids:
        from uuid import UUID as _U
        names = {str(u.id): (u.full_name or u.username) for u in (await db.execute(select(User).where(User.id.in_([_U(i) for i in ids])))).scalars()}
    for r in rows:
        r["helpers"] = [{"id": i, "name": names.get(i, "—")} for i in r.get("helper_ids") or []]


async def _closer_names(db: AsyncSession, rows: list) -> None:
    """Closed rows → + `closed_by` (the person's name) — one query for the page."""
    ids = {r["closed_by_id"] for r in rows if r.get("closed_by_id")}
    names = {str(u.id): (u.full_name or u.username) for u in (await db.execute(select(User).where(User.id.in_([UUID(i) for i in ids])))).scalars()} if ids else {}
    for r in rows:
        if "closed_at" in r:
            r["closed_by"] = names.get(r["closed_by_id"] or "")


def _wait_mark(t: SvcTicket) -> Optional[dict]:
    """«הייתה בהמתנה» (owner 2026-12-01): the portal returned the ticket from «ממתינה» to the pool — shown while it is still in the pool
    since that moment (any later move of the state ends it; the event stays in the timeline)."""
    wr = t.wait_returned
    if not wr or t.state != "unassigned" or not t.state_since:
        return None
    try:
        at = datetime.fromisoformat(wr["at"])
    except (KeyError, TypeError, ValueError):
        return None
    return wr if t.state_since <= at + timedelta(seconds=1) else None


def _row(t: SvcTicket, company: Optional[str], owner: Optional[str], tech_user: Optional[str], rules: Optional[dict] = None,
         urg: Optional[dict] = None) -> dict:
    rules = rules or cfg.normalize_rules(None)
    return {
        **({"urgency": svc_urgency.of(t, urg["opts"], urg["warn"], urg["names"].get(t.urgency_by))} if urg else {}),
        "docno": t.docno, "company_id": str(t.company_id) if t.company_id else None, "company": company,
        "custname": t.custname, "cust_des": t.cust_des, "contact_name": t.contact_name, "details": t.details,
        "started_at": _iso(t.started_at), "prio_status": t.prio_status, "prio_status_at": _iso(t.prio_status_at),
        "prio_active": t.prio_active, "prio_technician": t.prio_technician, "technician_user": tech_user,
        "technician_assigned": cfg.technician_of(t.prio_technician, rules) is not None,
        "prio_priority": t.prio_priority, "state": t.state, "state_label": cfg.label_of(t),
        "state_since": _iso(t.state_since), "owner": owner, "owner_id": str(t.owner_id) if t.owner_id else None, "vip": t.vip,
        "helper_ids": [str(x) for x in (t.helpers or [])],
        "synced_at": _iso(t.synced_at), "version": t.version,
        "replied": bool(t.last_customer_at and (not t.last_tech_at or t.last_customer_at > t.last_tech_at)),
        "sla": sla.brief(t.sla_status),
        "tags": t.tags or [], "due_at": _iso(t.due_at),
        "prio_open": bool(t.prio_active and t.state in actions.CLOSED),   # closed here, still open in Priority (2026-11-25)
        "wait_returned": _wait_mark(t),
        # «סגורות» (owner 2026-12-05): when and who — `closed_by` is filled by `_closer_names`; none = closed in Priority
        **({"closed_at": _iso(t.closed_at or t.state_since), "closed_by_id": str(t.closed_by_id) if t.closed_by_id else None}
           if (not t.prio_active or t.state in actions.CLOSED) else {}),
    }


def _open_cond(active: bool):
    """The queue's «פתוחות» / «סגורות» (owner 2026-11-25): closed = closed in the portal OR in Priority — a ticket closed in the
    portal whose close has not reached Priority yet is under «סגורות» (with `prio_open` on its row), never under «פתוחות»."""
    if active:
        return and_(SvcTicket.prio_active.is_(True), SvcTicket.state.not_in(actions.CLOSED))
    return or_(SvcTicket.prio_active.is_(False), SvcTicket.state.in_(actions.CLOSED))


QUEUE_STATE_ORDER = ("unassigned", "assigned", "in_progress", "waiting", "onsite", "quote", "lab", "closed", "final", "cancelled")


def _replied_cond():
    """«הלקוח השיב»: a customer message after the last thing a technician did in the portal (the row's `replied`, the filter)."""
    return and_(SvcTicket.last_customer_at.isnot(None), or_(SvcTicket.last_tech_at.is_(None), SvcTicket.last_customer_at > SvcTicket.last_tech_at))


def _new_message_first():
    """Owner 2026-12-04: an open ticket with a new customer message is always on top of the queue (whatever the sort) and lit —
    until a technician does something in it (`last_tech_at`: a reply, a note, a move, the timer…)."""
    from sqlalchemy import case
    return case((and_(_replied_cond(), SvcTicket.state.notin_(("closed", "final", "cancelled"))), 0), else_=1)


def _queue_order(sort: Optional[str], direction: str, owner_name, urg: Optional[dict] = None) -> list:
    """Owner 2026-11-22: every column of the queue sorts (on the server — the list is paged). No / an unknown key = the old order
    (VIP first, the newest first); a key sorts by it, empty values last, then the newest first. Always first: the open tickets with a
    new customer message (`_new_message_first`, owner 2026-12-04)."""
    return [_new_message_first(), *_column_order(sort, direction, owner_name, urg)]


def _column_order(sort: Optional[str], direction: str, owner_name, urg: Optional[dict] = None) -> list:
    from sqlalchemy import case
    if sort not in QUEUE_SORTS:
        return [SvcTicket.vip.desc(), SvcTicket.started_at.desc().nullslast(), SvcTicket.docno.desc()]
    if sort == "state":
        col = case({s: i for i, s in enumerate(QUEUE_STATE_ORDER)}, value=SvcTicket.state, else_=len(QUEUE_STATE_ORDER))
    elif sort == "owner":
        col = func.lower(owner_name)
    elif sort == "urgency":          # the same rules as the column (urgency.sql_level); the most urgent first on «desc»
        col = svc_urgency.sql_level(urg["opts"], urg["warn"]) if urg else SvcTicket.urgency
    else:
        col = QUEUE_SORTS[sort]
    first = col.asc().nullslast() if direction == "asc" else col.desc().nullslast()
    return [first, SvcTicket.started_at.desc().nullslast(), SvcTicket.docno.desc()]


QUEUE_SORTS = {
    "flags": SvcTicket.vip, "docno": SvcTicket.docno,
    "details": func.lower(func.coalesce(Company.name, SvcTicket.cust_des, SvcTicket.custname)),     # the column's first line is the customer
    "contact_name": func.lower(SvcTicket.contact_name), "state": None, "owner": None, "urgency": None,
    "sla": SvcTicket.sla_due_at, "started_at": SvcTicket.started_at,
    "closed_at": func.coalesce(SvcTicket.closed_at, SvcTicket.state_since),         # «נסגרה» on «סגורות» (owner 2026-12-05)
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
    sla_filter: Optional[str] = Query(None, alias="sla", max_length=12),
    tag: Optional[str] = Query(None, max_length=60),
    owners: Optional[str] = Query(None, max_length=1000),        # «מטפל»: user ids / «none», comma-separated (owner 2026-12-04)
    sort: Optional[str] = Query(None, max_length=16),
    direction: str = Query("desc", alias="dir", pattern="^(asc|desc)$"),
    page: int = Query(0, ge=0),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    me: User = Depends(work_read),
):
    conds = [_open_cond(active)]
    if mine:
        conds.append(_mine(me))
    if replied:   # a new customer message after the last thing a technician did in the portal
        conds.append(_replied_cond())
    if state:
        conds.append(SvcTicket.state == state)
    if tag and tag.strip():
        conds.append(SvcTicket.tags.contains([tag.strip()[:30]]))
    if sla_filter in queue.SLA_FILTERS:
        warn = cfg.normalize_sla((await sync.get_or_create(db)).sla)["warn_pct"]
        conds.append(sla.queue_cond(sla_filter, warn[-1] if warn else 80))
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
    who = queue.owner_list(owners)
    if who:
        ids = [UUID(x) for x in who if x != queue.NO_OWNER]
        conds.append(or_(*([SvcTicket.owner_id.in_(ids)] if ids else []), *([SvcTicket.owner_id.is_(None)] if queue.NO_OWNER in who else [])))
    if q and q.strip():
        like = f"%{q.strip()}%"
        # the customer as «תיק לקוח» finds it — the «דף הבית» data (tags, fields, contacts) and its domains (owner 2026-12-04)
        companies = await company_search.matching(db, q)
        conds.append(or_(SvcTicket.docno.ilike(like), SvcTicket.details.ilike(like), SvcTicket.cust_des.ilike(like),
                         SvcTicket.custname.ilike(like), SvcTicket.contact_name.ilike(like), SvcTicket.contact_phone.ilike(like),
                         Company.name.ilike(like), *([SvcTicket.company_id.in_(companies)] if companies else [])))
    owner = User.__table__.alias("owner")
    owner_name = func.coalesce(func.nullif(owner.c.full_name, ""), owner.c.username)       # the full name (owner 2026-11-23)
    tech = select(SvcTechnician.priority_login, func.coalesce(func.nullif(User.full_name, ""), User.username).label("name")) \
        .join(User, User.id == SvcTechnician.user_id).subquery()
    base = (select(SvcTicket, Company.name, owner_name, tech.c.name)
            .outerjoin(Company, Company.id == SvcTicket.company_id)
            .outerjoin(owner, owner.c.id == SvcTicket.owner_id)
            .outerjoin(tech, tech.c.priority_login == SvcTicket.prio_technician)
            .where(and_(*conds)))
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar() or 0
    urg = await _urgency_ctx(db)
    if not active and sort is None:          # «סגורות»: the last closed first unless another column is chosen (owner 2026-12-05)
        sort, direction = "closed_at", "desc"
    rows = (await db.execute(base.order_by(*_queue_order(sort, direction, owner_name, urg))
                             .offset(page * page_size).limit(page_size))).all()
    await _urgency_names(db, urg, [r[0] for r in rows])
    # the tabs count what «הקריאות שלי» shows when it is on (owner 2026-11-22: the counts of everyone's tickets misled)
    by_state = dict((await db.execute(select(SvcTicket.state, func.count())
                                      .where(_open_cond(active), *([_mine(me)] if mine else []))
                                      .group_by(SvcTicket.state))).all())
    out_rows = [_row(*r, rules, urg) for r in rows]
    await _helper_names(db, out_rows)
    await _closer_names(db, out_rows)
    return {"total": total, "page": page, "page_size": page_size, "rows": out_rows,
            "by_state": by_state, "states": cfg.STATES, "close_codes": cfg.CLOSE_CODES, "wait_reasons": cfg.WAIT_REASONS,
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
    tech_user = (await db.execute(select(User).join(SvcTechnician, SvcTechnician.user_id == User.id)
                                  .where(SvcTechnician.priority_login == t.prio_technician))).scalars().first() if t.prio_technician else None
    tech = actions.display_name(tech_user) if tech_user else None
    srow = await sync.get_or_create(db)
    rules = cfg.normalize_rules(srow.rules)
    outbox = (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == t.id).order_by(SvcOutbox.id.desc()).limit(50))).scalars().all()
    msgs = (await db.execute(select(SvcMessage).where(SvcMessage.ticket_id == t.id).order_by(SvcMessage.at.desc(), SvcMessage.id.desc()).limit(500))).scalars().all()
    out_state = {o.id: o for o in outbox}
    msg_files = await _message_files(db, t.id, [m.id for m in msgs])
    msg_mail = await svc_notices.mail_marks(db, t.id, msgs)
    snap = await db.get(SvcBodySnapshot, t.id)
    entries = (await db.execute(select(SvcTimeEntry, func.coalesce(func.nullif(User.full_name, ""), User.username)).join(User, User.id == SvcTimeEntry.user_id)
                                .where(SvcTimeEntry.ticket_id == t.id).order_by(SvcTimeEntry.started_at.desc()))).all()
    events = (await db.execute(select(SvcEvent).where(SvcEvent.ticket_id == t.id).order_by(SvcEvent.at.desc(), SvcEvent.id.desc()).limit(500))).scalars().all()
    urg = await _urgency_ctx(db)
    await _urgency_names(db, urg, [t])
    return {
        **_row(t, company.name if company else None, actions.display_name(owner) if owner else None, tech, rules, urg),
        "can_urgency": user_can(me, "service_calls.urgency", "write"),
        "contact_phone": t.contact_phone, "contact_mobile": (await _mobiles(db, [t.employee_id])).get(t.employee_id),
        "contact_phones": await _contact_phones(db, t), "prio_technicians": t.prio_technicians or [], "prio_opened_by": t.prio_opened_by,
        "call_type": t.call_type, "service_type": t.service_type, "contract_no": t.contract_no, "serial_no": t.serial_no,
        "vip_source": t.vip_source,
        "wait_reason": t.wait_reason, "wait_reason_label": cfg.WAIT_REASONS.get(t.wait_reason or ""), "follow_up_at": _iso(t.follow_up_at),
        "wait_note": t.wait_note if t.state == "waiting" else None,
        "close_code": t.close_code, "close_label": cfg.CLOSE_CODES.get(t.close_code or ""), "closed_at": _iso(t.closed_at),
        "mine": t.owner_id == me.id, "can_work": user_can(me, "service_calls.work", "write"),
        "can_assign": await manager.is_manager(db, me),
        "transfer": (transfers.row(tr, await _names(db), me, await manager.is_manager(db, me)) if (tr := await transfers.pending_of(db, t.id)) else None),
        "tasks": await _tasks_of(db, t.id, me),
        "task_features": cfg.normalize_options((await sync.get_or_create(db)).options)["tasks"]["features"],
        "helper": str(me.id) in [str(x) for x in (t.helpers or [])], "helpers": await _helpers_of(db, t),
        "can_helpers": t.state not in actions.CLOSED and t.prio_active and (t.owner_id == me.id or await manager.is_manager(db, me)),
        "helpers_max": actions.HELPERS_MAX,
        "reminder": await _ticket_reminder(db, t.id),
        "checklists": [{"id": c.id, "title": c.title, "items": kits.normalize_items(c.items)}
                       for c in (await db.execute(select(kits.SvcChecklist).where(kits.SvcChecklist.active.is_(True)).order_by(kits.SvcChecklist.title))).scalars().all()],
        "procedures": await _procedures(db, t, me),
        # owner 2026-11-28, 2nd round («I don't see it»): the page shows «נהלי החברה» always — with why it is empty
        "procedures_access": "no_right" if not user_can(me, "portfolio.work_procedures", "read") else "no_company" if not t.company_id else "ok",
        "actions": await kits.prepared(db, t, company.name if company else None, me),
        "templates": [{"id": tp.id, "title": tp.title, "text": work.render(tp.body, t, company.name if company else None, me)}
                      for tp in (await db.execute(select(SvcTemplate).where(SvcTemplate.active.is_(True)).order_by(SvcTemplate.title))).scalars().all()],
        "moves": sorted(cfg.PERSON_MOVES.get(t.state, set())) if t.owner_id == me.id else [],
        "writes_enabled": bool(srow.writes_enabled),
        "wait_reasons": cfg.WAIT_REASONS, "close_codes": cfg.CLOSE_CODES,
        "body_read_at": _iso(t.body_read_at), "last_customer_at": _iso(t.last_customer_at), "last_tech_at": _iso(t.last_tech_at),
        "full_text": snap.text if snap else None,
        "work_kinds": cfg.WORK_KINDS,
        "visit": await _visit_of(db, t, me), "quote": await _quote_of(db, t.id, me), "lab": await _lab_of(db, t.id, me),
        "can_route": await routes.can_route(db, t, me), "route_path": (await routes.path_of(db, [t.id])).get(t.id, []),
        "route_history": await _route_history(db, t.id),
        "visit_outcomes": cfg.VISIT_OUTCOMES, "quote_steps": cfg.QUOTE_STEPS, "lab_steps": cfg.LAB_STEPS,
        "default_address": await routes.default_address(db, t.company_id) if t.state in cfg.ROUTE_FROM else None,
        "employee": ({"id": str(emp.id), "name": emp.full_name} if (emp := (await db.get(Employee, t.employee_id)) if t.employee_id else None) else None),
        "time": [_time_row(e, name, me) for e, name in entries],
        "time_total_min": sum(timer.minutes(e) for e, _ in entries),
        "messages": [{"id": m.id, "kind": m.kind, "source": m.source, "author": m.author, "text": m.text, "at": _iso(m.at), "history": m.history,
                      "mine": bool(m.user_id and m.user_id == me.id), "files": msg_files.get(m.id, []), "mail": msg_mail.get(m.id),
                      "send_state": (OUTBOX_STATE.get(out_state[m.outbox_id].state) if m.outbox_id in out_state else None),
                      "send_error": (out_state[m.outbox_id].error if m.outbox_id in out_state else None)} for m in msgs],
        "outbox": [{"id": o.id, "payload": o.payload or {}, "state": o.state, "state_label": OUTBOX_STATE.get(o.state, o.state),
                    "error": o.error, "attempts": o.attempts, "created_at": _iso(o.created_at), "sent_at": _iso(o.sent_at)} for o in outbox],
        "sla_card": await sla.card(db, t),
        "calls": await svc_calls.card(db, t, me),
        "files": await _files_of(db, me, ticket_id=t.id, kinds=("internal",)),
        "prio_files": await prio_files.of(db, t.id),
        "ai_on": (await svc_assist.options(db))["enabled"],
        "notify": await svc_notices.card(db, t, me),
        "wait_mail": await svc_notices.wait_mail_info(db, t),
        "devices": await svc_assets.card(db, t, me),
        "kms_on": await _kms_on(db),
        "incident": await incidents.card(db, t),
        "team": await _team_card(db, t, me),
        "can_due": await svc_labels.can_due(db, t, me),
        "close_resend": await _close_resend_card(db, t, me, rules),
        "can_explain": t.owner_id == me.id or await manager.is_manager(db, me) or user_can(me, "service_calls.agreements", "write"),
        "events": [{"kind": e.kind, "text": sync.EVENT_TEXT.get(e.kind) or actions.EVENT_TEXT.get(e.kind) or routes.EVENT_TEXT.get(e.kind, e.kind), "source": e.source,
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
    duplicate_of: Optional[str] = Field(None, max_length=20)   # «קריאה כפולה» — the original's number (optional, owner 2026-12-04)
    override_reason: str = Field("", max_length=500)       # the manager of the day: close with an open required task
    wait_note: Optional[str] = Field(None, max_length=4000)   # «המתנה»: the description / reason (owner 2026-11-28) → the task
    remind: bool = False          # «המתנה» → «חלון תזכורת» at `follow_up_at` exactly (owner 2026-11-28, 3rd round; task_reminders)
    due_mode: str = Field("by", max_length=4)      # «עד תאריך» / «מועד קבוע מראש» — the wait task's due; «at» pops up at that moment
    # «שליחת מייל ללקוח» (owner 2026-12-01, «אין מענה מהלקוח»): `wait_note` is the text — a reply in the conversation + the e-mail;
    # `mail_to` replaces / types the address for this one send (notices.reply_mail_info)
    mail: bool = False
    mail_to: Optional[str] = Field(None, max_length=254)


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
    text = (body.wait_note or "").strip()
    if body.mail:                 # checked before anything is saved — nothing half-done when the e-mail cannot go
        wm = await svc_notices.wait_mail_info(db, t)
        if body.state != "waiting" or not wm["enabled"] or body.wait_reason not in wm["reasons"]:
            raise HTTPException(status_code=422, detail="מייל ללקוח נשלח מ«המתנה» רק בסיבות שבהגדרות המודול")
        if not text:
            raise HTTPException(status_code=422, detail="כותבים ב«תיאור» את הטקסט שיישלח ללקוח")
        if len(text) > actions.MAX_TEXT:
            raise HTTPException(status_code=422, detail=f"הטקסט ארוך מדי (עד {actions.MAX_TEXT} תווים)")
        if not t.prio_active:
            raise HTTPException(status_code=409, detail="הקריאה לא פעילה ב-Priority")
        try:
            await svc_notices.reply_mail_check(db, t, me, body.mail_to)
        except actions.ActionError as e:
            raise HTTPException(status_code=e.status, detail=e.message)
    await _act(db, actions.move, db, t, me, body.version, body.state, rules, body.wait_reason, until, body.close_code, body.override_reason,
               duplicate_of=body.duplicate_of)
    if body.state == "waiting":                  # «משימות» (owner 2026-11-28): the wait and its description become a task at once
        from app.services.service_calls import tasks as task_center
        await db.refresh(t)
        try:
            await task_center.on_wait(db, t, me, body.wait_note, body.due_mode)
        except actions.ActionError as e:
            raise HTTPException(status_code=e.status, detail=e.message)
        from app.services.service_calls import task_reminders
        if (body.remind or body.due_mode == "at") and until:
            try:
                await task_reminders.set_ticket(db, t, me, until, body.wait_note or "")
            except actions.ActionError as e:          # the wait itself is kept; the reminder's problem is said
                raise HTTPException(status_code=e.status, detail=f"הקריאה עברה ל«ממתינה», אבל התזכורת לא נקבעה: {e.message}")
        else:
            await task_reminders.clear_ticket(db, t)
        if body.mail:             # the text as a reply to the customer (the conversation + the Priority body), then by e-mail
            await db.refresh(t)
            msg = await _act(db, actions.append_reply, db, t, me, text)
            try:
                n = await svc_notices.reply_mail(db, t, me, text, to=body.mail_to, message_id=msg.id)
                mail = {"state": n.state, "to": n.to_email, "error": n.error}
            except actions.ActionError as e:
                mail = {"state": "failed", "error": e.message}
            return {**await ticket(docno, db, me), "mail": mail}
    return await ticket(docno, db, me)


async def _outbox_row(db: AsyncSession, docno: str, oid: int) -> SvcOutbox:
    t = await _get(db, docno)
    o = await db.get(SvcOutbox, oid)
    if not o or o.ticket_id != t.id:
        raise HTTPException(status_code=404, detail="העדכון לא נמצא")
    return o


REFRESH_EVERY_S = 60          # «רענון מ-Priority» of one ticket: at most once a minute (2 paid calls each)


@router.post("/tickets/{docno}/refresh")
async def refresh_from_priority(docno: str, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    """«רענון מ-Priority» (owner 2026-11-23): only queues `service_calls_refresh_ticket` (the API never calls Priority) — the card
    polls and shows the result. At most once a minute per ticket (Redis; without Redis — refused), never past the daily limit."""
    t = await _get(db, docno)
    row = await sync.get_or_create(db)
    if not row.monitor_from:
        raise HTTPException(status_code=409, detail="הקריאות לא במעקב — לא נקבע «מעקב מתאריך»")
    if row.daily_call_limit and sync.calls_today() >= row.daily_call_limit:
        raise HTTPException(status_code=429, detail="הגעתם למגבלת הקריאות ל-Priority להיום")
    try:
        import redis as _redis
        from app.core.config import settings as app_settings
        r = _redis.from_url(app_settings.REDIS_URL, socket_timeout=2)
        if not r.set(f"svc:refresh:{t.docno}", "1", nx=True, ex=REFRESH_EVERY_S):
            raise HTTPException(status_code=429, detail="הקריאה רועננה מ-Priority לפני פחות מדקה")
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 — no Redis: no throttle, so no paid call
        raise HTTPException(status_code=503, detail="אי אפשר לרענן עכשיו — נסו שוב בעוד רגע")
    try:
        from app.tasks.service_calls_tasks import service_calls_refresh_ticket
        service_calls_refresh_ticket.delay(t.docno)
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="אי אפשר לרענן עכשיו — נסו שוב בעוד רגע")
    return {"queued": True, "at": datetime.now(timezone.utc).isoformat()}


async def _message_files(db: AsyncSession, tid: int, msg_ids: list) -> dict:
    """The files of the replies (owner 2026-11-25, kind «reply»): message id → [{id, name, size, send_state, error}] — the state of
    its own outbox row (action «file»)."""
    from app.models.service_calls import SvcFile
    if not msg_ids:
        return {}
    rows = (await db.execute(select(SvcFile).where(SvcFile.message_id.in_(msg_ids), SvcFile.kind == "reply").order_by(SvcFile.id))).scalars().all()
    if not rows:
        return {}
    sends = {}
    for o in (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == tid, SvcOutbox.action == "file"))).scalars().all():
        sends[(o.payload or {}).get("file_id")] = o
    out: dict = {}
    for f in rows:
        o = sends.get(f.id)
        out.setdefault(f.message_id, []).append({"id": f.id, "name": f.filename, "size": f.size,
                                                 "send_state": OUTBOX_STATE.get(o.state) if o else None, "send_error": o.error if o else None})
    return out


async def _close_resend_card(db: AsyncSession, t: SvcTicket, me: User, rules: dict) -> Optional[dict]:
    """A ticket closed in the portal and still open in Priority (owner 2026-11-25): why, and whether this person may queue the close
    again — the ticket's owner, the manager or «שינוי מצב לכמה קריאות»."""
    if not (t.state == "closed" and t.prio_active):
        return None
    may = t.owner_id == me.id or await manager.is_manager(db, me) or user_can(me, "service_calls.bulk_state", "write")
    return {"why": await actions.close_resend_refusal(db, t, rules), "can": bool(may and user_can(me, "service_calls.work", "write"))}


@router.post("/tickets/{docno}/resend-close")
async def resend_close(docno: str, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """«שליחת הסגירה שוב ל-Priority» — `actions.resend_close` (the same rule as the mass «נסגרה» on such a ticket)."""
    t = await _get(db, docno)
    rules = cfg.normalize_rules((await sync.get_or_create(db)).rules)
    card = await _close_resend_card(db, t, me, rules)
    if card is None:
        raise HTTPException(status_code=409, detail="הקריאה לא סגורה בפורטל או כבר סגורה ב-Priority")
    if not card["can"]:
        raise HTTPException(status_code=403, detail="רק מי שהקריאה אצלו, המנהל התורן או מי שיש לו «שינוי מצב לכמה קריאות»")
    await _act(db, actions.resend_close, db, t, me, rules)
    return await ticket(docno, db, me)


class UrgencyIn(BaseModel):
    level: Optional[int] = Field(None, ge=1, le=3)       # None = back to automatic


@router.post("/tickets/{docno}/urgency")
async def set_urgency(docno: str, body: UrgencyIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """«דחיפות» by hand (owner 2026-11-25) — only with «קביעת דחיפות» (`service_calls.urgency`); the portal's own, never to Priority."""
    if not user_can(me, "service_calls.urgency", "write"):
        raise HTTPException(status_code=403, detail="קביעת דחיפות — רק בהרשאה «קביעת דחיפות»")
    t = await _get(db, docno)
    if t.state in actions.CLOSED or not t.prio_active:
        raise HTTPException(status_code=409, detail="הקריאה סגורה")
    if body.level == t.urgency:
        return await ticket(docno, db, me)
    before = svc_urgency.LEVELS.get(t.urgency) if t.urgency else "אוטומטית"
    t.urgency, t.urgency_by, t.urgency_at = body.level, (me.id if body.level else None), (datetime.now(timezone.utc) if body.level else None)
    t.version = (t.version or 0) + 1
    db.add(SvcEvent(ticket_id=t.id, kind="urgency", source="portal", user_id=me.id,
                    data={"before": before, "after": svc_urgency.LEVELS.get(body.level) if body.level else "אוטומטית"}))
    await db.commit()
    return await ticket(docno, db, me)


@router.post("/tickets/{docno}/outbox/{oid}/retry")
async def outbox_retry(docno: str, oid: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    o = await _outbox_row(db, docno, oid)
    if o.state not in ("failed", "conflict"):
        raise HTTPException(status_code=409, detail="אפשר לנסות שוב רק עדכון שנכשל")
    t = await db.get(SvcTicket, o.ticket_id)
    # a conflict is retried against what Priority has now (the person looked again)
    o.state, o.attempts, o.error, o.next_at = "pending", 0, None, datetime.now(timezone.utc)
    if o.expect_call_type is not None:
        o.expect_call_type = t.call_type or ""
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
    o.state, o.error = "cancelled", f"בוטל ע״י {actions.display_name(me)}"
    await db.commit()
    return await ticket(docno, db, me)



class TextIn(BaseModel):
    text: str = Field(..., max_length=8000)


class ReplyIn(TextIn):
    email: bool = False            # «שליחה כמייל ללקוח» (owner 2026-11-28) — notices.reply_mail


async def _mail_ok(db: AsyncSession, t, me: User) -> None:
    try:
        await svc_notices.reply_mail_check(db, t, me)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)


async def _reply_mail(db: AsyncSession, docno: str, me: User, text: str, files: Optional[list] = None, message_id: Optional[int] = None) -> dict:
    """After the reply is saved: the same text by e-mail; the result goes back with the card (`mail`)."""
    t = await _get(db, docno)
    try:
        n = await svc_notices.reply_mail(db, t, me, text, files, message_id=message_id)
    except actions.ActionError as e:
        return {"state": "failed", "error": e.message}
    return {"state": n.state, "to": n.to_email, "error": n.error}


@router.post("/tickets/{docno}/reply")
async def reply(docno: str, body: ReplyIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    if body.email:                 # checked before the reply is saved — nothing half-done when the mail cannot go
        await _mail_ok(db, t, me)
    msg = await _act(db, actions.reply, db, t, me, body.text)
    mail = await _reply_mail(db, docno, me, body.text, message_id=msg.id) if body.email else None
    return {**await ticket(docno, db, me), **({"mail": mail} if mail else {})}


@router.post("/tickets/{docno}/reply-files")
async def reply_files(docno: str, request: Request, text: str = Form("", max_length=8000), files: list[UploadFile] = File(...),
                      email: bool = Form(False), db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """A reply to the customer with files (owner 2026-11-25) — the text as «תשובה ללקוח», every file to the ticket's attachments in
    Priority (the outbox, while «כתיבה ל-Priority» is on). Only the ticket's owner (`actions.reply_with_files`)."""
    t = await _get(db, docno)
    if len(files) > svc_files.REPLY_MAX_FILES:
        raise HTTPException(status_code=422, detail=f"עד {svc_files.REPLY_MAX_FILES} קבצים בתשובה אחת")
    uploads = []
    for f in files:
        try:
            data = await f.read(svc_files.PRIORITY_MAX_BYTES + 1)
        finally:
            await f.close()
        uploads.append((f.filename or "", data))
    if email:
        await _mail_ok(db, t, me)
    msg = await _act(db, actions.reply_with_files, db, t, me, text, uploads)
    from app.models.service_calls import SvcFile
    for f in (await db.execute(select(SvcFile).where(SvcFile.message_id == msg.id))).scalars().all():
        await _file_audit(request, me, "SERVICE_CALLS_REPLY_FILE", f)
    mail = await _reply_mail(db, docno, me, text, [u for u in uploads if len(u[1]) <= svc_files.PRIORITY_MAX_BYTES], message_id=msg.id) if email else None
    return {**await ticket(docno, db, me), **({"mail": mail} if mail else {})}


class MentionIn(BaseModel):
    user_id: str = Field(..., max_length=64)
    kind: str = Field("info", pattern="^(info|answer)$")
    due_at: Optional[datetime] = None


class NoteIn(BaseModel):
    text: str = Field(..., max_length=8000)
    mentions: list[MentionIn] = Field(default_factory=list, max_length=10)


@router.post("/tickets/{docno}/notes")
async def add_note(docno: str, body: NoteIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """An internal note; its mentions («לידיעה» / «נדרשת תשובה עד», stage 5a-3) go to the colleagues' bell."""
    from app.services.service_calls import mentions
    t = await _get(db, docno)
    try:
        ms = [{"user_id": m.user_id, "kind": m.kind, "due_at": (m.due_at.replace(tzinfo=m.due_at.tzinfo or cfg.TZ) if m.due_at else None)} for m in body.mentions]
        await mentions.note(db, t, me, body.text, ms)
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
    reason: Optional[str] = Field(None, max_length=2000)       # why (required; `note` is the old name)
    note: Optional[str] = Field(None, max_length=2000)
    checked: Optional[str] = Field(None, max_length=2000)
    next_step: Optional[str] = Field(None, max_length=2000)
    customer_due: Optional[datetime] = None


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
    try:
        await transfers.offer(db, t, me, body.version, to, body.reason or body.note or "", body.checked or "", body.next_step or "", _aware(body.customer_due))
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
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



# ---------- the special routes (stage 2a) ----------

def _d(v) -> Optional[str]:
    return v.isoformat() if v else None


def _visit_row(v: SvcVisit, names: dict, can_edit: bool = False, files: Optional[list] = None, can_upload: bool = False) -> dict:
    return {"id": v.id, "status": v.status, "can_edit": can_edit and v.status in cfg.VISIT_OPEN, "files": files or [], "can_upload": can_upload,
            "address": v.address, "what": v.what, "bring": v.bring, "duration_min": v.duration_min,
            "window": v.window, "due_date": _d(v.due_date), "trip_date": _d(v.trip_date), "technician": names.get(v.technician_id),
            "technician_id": str(v.technician_id) if v.technician_id else None, "order_no": v.order_no, "arrived_at": _iso(v.arrived_at),
            "left_at": _iso(v.left_at), "outcome": v.outcome, "outcome_label": cfg.VISIT_OUTCOMES.get(v.outcome or ""), "outcome_note": v.outcome_note,
            "delivery": bool(v.lab_job_id), "notes": v.notes}


async def _names(db: AsyncSession) -> dict:
    return {u.id: (u.full_name or u.username) for u in (await db.execute(select(User))).scalars().all()}


ROUTE_PERM = {"onsite": ("service_calls.field", "יציאות לשטח"), "lab": ("service_calls.lab", "מעבדה"),
              "quote": ("service_calls.quotes", "הצעות מחיר")}


async def route_can(db: AsyncSession, me: User, kind: str, level: str) -> bool:
    """The boards «יציאות לשטח» / «מעבדה» / «הצעות מחיר» (owner 2026-11-23/24): each its own permission
    (`service_calls.field` / `.lab` / `.quotes`); the manager of the day has them for the day."""
    return user_can(me, ROUTE_PERM[kind][0], level) or await manager.is_manager(db, me)


async def _need_route(db: AsyncSession, me: User, kind: str, level: str) -> None:
    if not await route_can(db, me, kind, level):
        label = ROUTE_PERM[kind][1]
        raise HTTPException(status_code=403, detail=f"«{label}» — " + ("צפייה" if level == "read" else "שינוי") + f" רק בהרשאה «{label}»")


async def field_can(db: AsyncSession, me: User, level: str) -> bool:
    return await route_can(db, me, "onsite", level)


async def _need_field(db: AsyncSession, me: User, level: str) -> None:
    await _need_route(db, me, "onsite", level)


async def _ticket_route_can(db: AsyncSession, me: User, kind: str, ticket_id: int) -> bool:
    """Acting on a quote / lab job: who has its permission in writing, or the person the ticket is with (working on calls) —
    as a visit's technician edits his visit."""
    if await route_can(db, me, kind, "write"):
        return True
    if not user_can(me, "service_calls.work", "write"):
        return False
    t = await db.get(SvcTicket, ticket_id)
    return t is not None and t.owner_id == me.id


async def _need_on(db: AsyncSession, me: User, kind: str, ticket_id: int, also: Optional[str] = None) -> None:
    if await _ticket_route_can(db, me, kind, ticket_id) or (also and await _ticket_route_can(db, me, also, ticket_id)):
        return
    label = ROUTE_PERM[kind][1]
    raise HTTPException(status_code=403, detail=f"«{label}» — רק בהרשאה «{label}» בעריכה, או מי שהקריאה אצלו")


async def _ticket_of(db: AsyncSession, model, rid: int) -> int:
    row = await db.get(model, rid)
    if row is None:
        raise HTTPException(status_code=404, detail="הרשומה לא נמצאה")
    return row.ticket_id


async def _visit_can_edit(db: AsyncSession, v: SvcVisit, t: SvcTicket, me: User) -> bool:
    if await field_can(db, me, "write"):
        return True
    return user_can(me, "service_calls.work", "write") and me.id in (v.technician_id, t.owner_id)


def _upload_ok(v: SvcVisit, owner_id, me: User, field_write: bool) -> bool:
    """«תעודת משלוח חתומה» (owner 2026-11-24): once a technician was chosen for the visit — he (the ticket is his), the ticket's owner,
    or «יציאות לשטח» in writing."""
    if v.technician_id is None or v.status not in ("planned", "done") or not user_can(me, "service_calls.work", "write"):
        return False
    return field_write or me.id in (v.technician_id, owner_id)


async def _visit_rows(db: AsyncSession, me: User, visits: list, tickets: dict, can_edit) -> list[dict]:
    """Visits of a board with their files (one query) and whether this user uploads the delivery note."""
    names = await _names(db)
    files = await svc_files.of_visits(db, names, [v.id for v in visits])
    fw = await field_can(db, me, "write")
    mgr = await manager.is_manager(db, me) if files else False
    out = []
    for v in visits:
        tk = tickets.get(v.ticket_id) or {}
        owner = UUID(tk["owner_id"]) if tk.get("owner_id") else None
        vf = [{**r, "can_remove": mgr or r["by_id"] == str(me.id)} for r in files.get(v.id, [])]
        out.append({**_visit_row(v, names, can_edit(v), vf, _upload_ok(v, owner, me, fw)), "ticket": tickets.get(v.ticket_id)})
    return out


async def _visit_full(db: AsyncSession, v: SvcVisit, me: User, can_edit: bool) -> dict:
    t = await db.get(SvcTicket, v.ticket_id)
    return _visit_row(v, await _names(db), can_edit, await _files_of(db, me, visit_id=v.id), _upload_ok(v, t.owner_id if t else None, me, await field_can(db, me, "write")))


async def _visit_of(db: AsyncSession, t: SvcTicket, me: User) -> Optional[dict]:
    v = (await db.execute(select(SvcVisit).where(SvcVisit.ticket_id == t.id, SvcVisit.status != "cancelled").order_by(SvcVisit.id.desc()).limit(1))).scalars().first()
    return await _visit_full(db, v, me, await _visit_can_edit(db, v, t, me)) if v else None


QUOTE_PDF = {"pending": "קורא את ה-PDF מ-Priority…", "ready": "ה-PDF נקרא מ-Priority", "none": "ב-Priority אין PDF מצורף להצעה הזאת",
             "unavailable": "אי אפשר לקרוא את ה-PDF דרך ה-API של Priority", "failed": "הקריאה מ-Priority נכשלה"}


def _quote_row(q: SvcQuote, names: dict, can_edit: bool = False, blocked: bool = False) -> dict:
    return {"id": q.id, "step": q.step, "step_label": cfg.QUOTE_STEPS.get(q.step), "description": q.description,
            "amount": float(q.amount) if q.amount is not None else None, "preparer": names.get(q.preparer_id), "due_date": _d(q.due_date),
            "prio_number": q.prio_number, "valid_until": _d(q.valid_until), "sent_at": _iso(q.sent_at), "answered_at": _iso(q.answered_at),
            "answer_by": q.answer_by, "answer_how": q.answer_how, "decline_reason": q.decline_reason, "next": sorted(routes.QUOTE_NEXT.get(q.step, set())),
            "open": q.step in cfg.QUOTE_OPEN, "pdf_state": q.pdf_state, "pdf_label": QUOTE_PDF.get(q.pdf_state or "", ""), "pdf_error": prio_files.quote_pdf_error(q.pdf_error),
            "can_edit": can_edit, "pdf_blocked": blocked, "notes": q.notes}


async def _quote_of(db: AsyncSession, tid: int, me: Optional[User] = None) -> Optional[dict]:
    q = (await db.execute(select(SvcQuote).where(SvcQuote.ticket_id == tid).order_by(SvcQuote.id.desc()).limit(1))).scalars().first()
    if not q:
        return None
    can = bool(me) and await _ticket_route_can(db, me, "quote", tid)
    return {**_quote_row(q, await _names(db), can, await prio_files.cprof_blocked(db)), "files": await _files_of(db, me, quote_id=q.id) if me else []}


async def _files_of(db: AsyncSession, me: User, **where) -> list[dict]:
    """The visible files of a ticket / quote, each with `can_remove` (the uploader or the manager — stage 5b-1)."""
    rows = await svc_files.of(db, await _names(db), **where)
    mgr = await manager.is_manager(db, me) if rows else False
    return [{**r, "can_remove": mgr or r["by_id"] == str(me.id)} for r in rows]


def _lab_row(j: SvcLabJob, a: Optional[SvcAsset], names: dict, quote: Optional[dict] = None, can_edit: bool = False) -> dict:
    return {"id": j.id, "step": j.step, "open": j.step not in cfg.LAB_DONE, "quote": quote, "can_edit": can_edit, "step_label": cfg.LAB_STEPS.get(j.step), "step_since": _iso(j.step_since),
            "device": {"kind": a.kind, "model": a.model, "serial": a.serial, "name": a.name} if a else None,
            "received_items": j.received_items, "condition": j.condition, "complaint": j.complaint, "how_arrived": j.how_arrived,
            "received_by": names.get(j.received_by), "received_at": _iso(j.received_at), "part": j.part, "part_eta": _d(j.part_eta),
            "return_how": j.return_how, "returned_to": j.returned_to, "returned_at": _iso(j.returned_at), "notes": j.notes}


async def _lab_quote(db: AsyncSession, j: SvcLabJob, me: User, names: dict) -> Optional[dict]:
    """The quote the lab prepares by (owner 2026-11-23): its number, what it offers and its files (the PDF to download)."""
    if not j.quote_id:
        return None
    q = await db.get(SvcQuote, j.quote_id)
    if not q:
        return None
    return {"id": q.id, "prio_number": q.prio_number, "description": q.description, "step_label": cfg.QUOTE_STEPS.get(q.step),
            "pdf_state": q.pdf_state, "pdf_label": QUOTE_PDF.get(q.pdf_state or "", ""), "pdf_error": prio_files.quote_pdf_error(q.pdf_error),
            "pdf_blocked": await prio_files.cprof_blocked(db), "files": await _files_of(db, me, quote_id=q.id)}


VISIT_STATUS = {"pool": "ממתינה ליציאה", "planned": "מתוכננת", "done": "בוצעה", "cancelled": "בוטלה"}


async def _route_history(db: AsyncSession, tid: int) -> list[dict]:
    """The earlier route records of a ticket (owner 2026-11-25: «פרטים» shows the ticket's history) — every visit, quote and lab job
    but the latest of each kind (those are `visit` / `quote` / `lab`), newest first; one line each."""
    names = await _names(db)
    out: list[dict] = []
    visits = (await db.execute(select(SvcVisit).where(SvcVisit.ticket_id == tid).order_by(SvcVisit.id.desc()))).scalars().all()
    cur = next((v.id for v in visits if v.status != "cancelled"), None)
    for v in visits:
        if v.id != cur:
            out.append({"kind": "onsite", "id": v.id, "at": _iso(v.created_at), "step": cfg.VISIT_OUTCOMES.get(v.outcome or "") or VISIT_STATUS.get(v.status, v.status),
                        "text": " · ".join(x for x in (v.what, names.get(v.technician_id), v.trip_date and v.trip_date.strftime("%d.%m.%Y"), v.outcome_note) if x)})
    for i, q in enumerate((await db.execute(select(SvcQuote).where(SvcQuote.ticket_id == tid).order_by(SvcQuote.id.desc()))).scalars().all()):
        if i:
            out.append({"kind": "quote", "id": q.id, "at": _iso(q.created_at), "step": cfg.QUOTE_STEPS.get(q.step, q.step),
                        "text": " · ".join(x for x in (q.description, q.prio_number, f"₪{float(q.amount):,.0f}" if q.amount is not None else None,
                                                       f"סיבת דחייה: {q.decline_reason}" if q.decline_reason else None) if x)})
    for i, j in enumerate((await db.execute(select(SvcLabJob).where(SvcLabJob.ticket_id == tid).order_by(SvcLabJob.id.desc()))).scalars().all()):
        if i:
            out.append({"kind": "lab", "id": j.id, "at": _iso(j.received_at), "step": cfg.LAB_STEPS.get(j.step, j.step),
                        "text": " · ".join(x for x in (j.complaint, j.returned_to and f"הוחזר ל{j.returned_to}") if x)})
    return sorted(out, key=lambda r: r["at"] or "", reverse=True)


async def _lab_of(db: AsyncSession, tid: int, me: User) -> Optional[dict]:
    j = (await db.execute(select(SvcLabJob).where(SvcLabJob.ticket_id == tid).order_by(SvcLabJob.id.desc()).limit(1))).scalars().first()
    if not j:
        return None
    names = await _names(db)
    return _lab_row(j, await db.get(SvcAsset, j.asset_id) if j.asset_id else None, names, await _lab_quote(db, j, me, names),
                    await _ticket_route_can(db, me, "lab", tid))


class OnsiteIn(BaseModel):
    version: int
    address: Optional[str] = Field(None, max_length=300)
    what: Optional[str] = Field(None, max_length=2000)          # required — checked by routes.to_onsite with its Hebrew label
    bring: Optional[str] = Field(None, max_length=2000)
    duration_min: Optional[int | str] = Field(None)             # checked by routes._minutes (a Hebrew message)
    window: Optional[str] = Field(None, max_length=200)
    due_date: Optional[date] = None
    notes: Optional[str] = Field(None, max_length=4000)         # «הערות» (owner 2026-11-25) — optional, also later


class QuoteIn(BaseModel):
    version: int
    description: Optional[str] = Field(None, max_length=4000)   # required — checked by routes.to_quote with its Hebrew label
    amount: Optional[str] = Field(None, max_length=20)
    preparer_id: Optional[UUID] = None
    due_date: Optional[date] = None
    notes: Optional[str] = Field(None, max_length=4000)         # «הערות» (owner 2026-11-25) — optional, also later


class LabIn(BaseModel):
    version: int
    kind: Optional[str] = Field(None, max_length=40)
    model: Optional[str] = Field(None, max_length=120)
    serial: Optional[str] = Field(None, max_length=80)
    name: Optional[str] = Field(None, max_length=120)
    received_items: Optional[str] = Field(None, max_length=2000)
    condition: Optional[str] = Field(None, max_length=2000)
    complaint: Optional[str] = Field(None, max_length=2000)
    how_arrived: Optional[str] = Field(None, max_length=40)
    notes: Optional[str] = Field(None, max_length=4000)         # «הערות» (owner 2026-11-25) — optional, also later


async def _route(db: AsyncSession, docno: str, me: User, fn, body: BaseModel):
    t = await _get(db, docno)
    rules = cfg.normalize_rules((await sync.get_or_create(db)).rules)
    data = body.model_dump()
    try:
        await fn(db, t, me, data.pop("version"), rules, data)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


@router.post("/tickets/{docno}/onsite")
async def to_onsite(docno: str, body: OnsiteIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    return await _route(db, docno, me, routes.to_onsite, body)


@router.post("/tickets/{docno}/quote")
async def to_quote(docno: str, body: QuoteIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    return await _route(db, docno, me, routes.to_quote, body)


@router.post("/tickets/{docno}/lab")
async def to_lab(docno: str, body: LabIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    return await _route(db, docno, me, routes.to_lab, body)


async def _mobiles(db: AsyncSession, employee_ids) -> dict:
    """The contact's mobile (owner 2026-11-25: the ticket showed Priority's PHONENUM — mostly the office number): the mobile of the
    employee the ticket is linked to on «עובדים» (`sync.match_contacts`), by employee id."""
    ids = {i for i in employee_ids if i}
    if not ids:
        return {}
    return {i: m for i, m in (await db.execute(select(Employee.id, Employee.mobile_phone).where(Employee.id.in_(ids)))).all() if m and m.strip()}


def _ticket_brief(t: SvcTicket, company: Optional[str], mobile: Optional[str] = None) -> dict:
    return {"docno": t.docno, "company": company or t.cust_des, "details": t.details, "contact_name": t.contact_name,
            "contact_phone": t.contact_phone, "contact_mobile": mobile, "vip": t.vip, "state": t.state, "state_label": cfg.label_of(t),
            "active": bool(t.prio_active), "started_at": _iso(t.started_at), "version": t.version}


async def _with_tickets(db: AsyncSession, rows: list, tid_of) -> dict:
    ids = {tid_of(r) for r in rows}
    if not ids:
        return {}
    res = (await db.execute(select(SvcTicket, Company.name).outerjoin(Company, Company.id == SvcTicket.company_id).where(SvcTicket.id.in_(ids)))).all()
    paths = await routes.path_of(db, ids)
    mobiles = await _mobiles(db, [t.employee_id for t, _ in res])
    return {t.id: {**_ticket_brief(t, name, mobiles.get(t.employee_id)), "path": paths.get(t.id, []), "owner_id": str(t.owner_id) if t.owner_id else None} for t, name in res}


def _on_route(rows: list, tickets: dict, state: str, tid_of) -> list:
    """One route at a time (owner 2026-11-23): a board shows a record only while its ticket is in that state (and active)."""
    return [r for r in rows if (tickets.get(tid_of(r)) or {}).get("state") == state and (tickets.get(tid_of(r)) or {}).get("active", True)]


@router.get("/field")
async def field(day: Optional[date] = None, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    """The pool of visits (VIP first, then the due date, then age) and the planned trips of `day` (default today). Owner 2026-11-23:
    only with «יציאות לשטח»; a visit is listed only while its ticket is «הגעה ללקוח»."""
    await _need_field(db, me, "read")
    day = day or routes.today_il()
    names = await _names(db)
    pool = (await db.execute(select(SvcVisit).where(SvcVisit.status == "pool"))).scalars().all()
    planned = (await db.execute(select(SvcVisit).where(SvcVisit.status.in_(("planned", "done")), SvcVisit.trip_date == day)
                                .order_by(SvcVisit.technician_id, SvcVisit.order_no))).scalars().all()
    tickets = await _with_tickets(db, list(pool) + list(planned), lambda v: v.ticket_id)
    pool = _on_route(pool, tickets, "onsite", lambda v: v.ticket_id)
    planned = [v for v in planned if v.status == "done" or (tickets.get(v.ticket_id) or {}).get("state") == "onsite"]
    can_write = await field_can(db, me, "write")
    def pool_key(v):
        tk = tickets.get(v.ticket_id) or {}
        return (not tk.get("vip"), v.due_date or date.max, v.created_at)
    return {"day": day.isoformat(), "can_plan_others": can_write, "can_write": can_write,
            "pool": await _visit_rows(db, me, sorted(pool, key=pool_key), tickets, lambda v: can_write),
            "planned": await _visit_rows(db, me, planned, tickets, lambda v: can_write)}


class PlanIn(BaseModel):
    day: date
    user_id: UUID
    visit_ids: list[int] = Field(..., max_length=50)


@router.post("/field/plan")
async def plan(body: PlanIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    await _need_field(db, me, "write")
    if body.day < routes.today_il():
        raise HTTPException(status_code=422, detail="התאריך כבר עבר")
    tech = await db.get(User, body.user_id)
    if not tech or not tech.is_active:
        raise HTTPException(status_code=404, detail="המשתמש לא נמצא")
    try:
        n = await routes.plan_trip(db, me, body.day, tech, body.visit_ids)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    if (await sync.get_or_create(db)).writes_enabled:
        _queue_push()
    return {"planned": n}


@router.get("/field/my")
async def my_field(day: Optional[date] = None, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    """«היציאה שלי» of `day` (owner 2026-11-25: a calendar like «יציאות לשטח» — every visit I had on that day, also long ago;
    visits are never deleted). A visit cancelled after it was planned (its ticket went elsewhere) is listed too, as «בוטלה»."""
    day = day or routes.today_il()
    rows = (await db.execute(select(SvcVisit).where(SvcVisit.technician_id == me.id, SvcVisit.trip_date == day,
                                                    SvcVisit.status.in_(("planned", "done", "cancelled")))
                             .order_by(SvcVisit.order_no.asc().nullslast(), SvcVisit.id))).scalars().all()
    tickets = await _with_tickets(db, rows, lambda v: v.ticket_id)
    w = user_can(me, "service_calls.work", "write")
    return {"day": day.isoformat(), "today": routes.today_il().isoformat(),
            "visits": await _visit_rows(db, me, list(rows), tickets, lambda v: w and v.status != "cancelled"), "outcomes": cfg.VISIT_OUTCOMES}


class VisitEditIn(BaseModel):
    address: Optional[str] = Field(None, max_length=300)
    what: Optional[str] = Field(None, max_length=2000)
    bring: Optional[str] = Field(None, max_length=2000)
    duration_min: Optional[int | str] = Field(None)
    window: Optional[str] = Field(None, max_length=200)
    due_date: Optional[date] = None
    notes: Optional[str] = Field(None, max_length=4000)         # «הערות» (owner 2026-11-25) — optional, also later


@router.put("/visits/{vid}")
async def visit_edit(vid: int, body: VisitEditIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """Owner 2026-11-23: what was typed (also the address) — «יציאות לשטח» in writing, or the visit's technician / the ticket's owner."""
    v = await db.get(SvcVisit, vid)
    if not v:
        raise HTTPException(status_code=404, detail="הביקור לא נמצא")
    if not await _visit_can_edit(db, v, await db.get(SvcTicket, v.ticket_id), me):
        raise HTTPException(status_code=403, detail="עריכת היציאה — בהרשאה «יציאות לשטח», או הטכנאי של היציאה / המטפל בקריאה")
    try:
        v = await routes.edit_visit(db, vid, me, body.model_dump(exclude_unset=True))
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await _visit_full(db, v, me, True)


class BackIn(BaseModel):
    kind: str = Field(..., pattern="^(onsite|quote|lab)$")
    ids: list[int] = Field(..., min_length=1, max_length=100)


@router.post("/routes/back")
async def routes_back(body: BackIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """«החזרה לתור» (owner 2026-11-23): the chosen visits / quotes / lab jobs leave their board — the ticket back in the queue
    («משויכת» to its owner, else «ממתינה להקצאה»). The visits need «יציאות לשטח» in writing; quotes and the lab — «הצעות מחיר» /
    «מעבדה» in writing, or the ticket is with the person (from its card)."""
    if body.kind == "onsite":
        await _need_field(db, me, "write")
    allowed = await route_can(db, me, body.kind, "write")
    model = {"onsite": SvcVisit, "quote": SvcQuote, "lab": SvcLabJob}[body.kind]
    rows = (await db.execute(select(model).where(model.id.in_(body.ids)))).scalars().all()
    rules = cfg.normalize_rules((await sync.get_or_create(db)).rules)
    done, skipped = [], []
    for tid in dict.fromkeys(r.ticket_id for r in rows):
        t = await db.get(SvcTicket, tid)
        if t is None:
            continue
        if t.state != body.kind:
            skipped.append({"docno": t.docno, "why": f"הקריאה כבר «{cfg.STATES.get(t.state, t.state)}»"})
            continue
        if not allowed and t.owner_id != me.id:
            skipped.append({"docno": t.docno, "why": f"רק בהרשאה «{ROUTE_PERM[body.kind][1]}» בעריכה, או מי שהקריאה אצלו"})
            continue
        try:
            await routes.back_to_queue(db, t, me, rules)
            await db.commit()
            done.append(t.docno)
        except actions.ActionError as e:
            await db.rollback()
            skipped.append({"docno": t.docno, "why": e.message})
    if done and (await sync.get_or_create(db)).writes_enabled:
        _queue_push()
    return {"done": done, "skipped": skipped}


class OutcomeIn(BaseModel):
    outcome: str = Field(..., max_length=16)
    note: Optional[str] = Field(None, max_length=2000)


async def _visit_act(db: AsyncSession, fn, *args):
    try:
        v = await fn(db, *args)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    if (await sync.get_or_create(db)).writes_enabled:
        _queue_push()
    me = next(a for a in args if isinstance(a, User))           # (vid, me, …) — the acting user
    return await _visit_full(db, v, me, False)


@router.post("/visits/{vid}/unplan")
async def visit_unplan(vid: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """A planned visit back to the waiting ones (owner 2026-11-24) — «יציאות לשטח» in writing."""
    await _need_field(db, me, "write")
    try:
        v = await routes.unplan(db, vid, me)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await _visit_full(db, v, me, True)


@router.post("/visits/{vid}/arrive")
async def visit_arrive(vid: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    return await _visit_act(db, routes.arrive, vid, me)


@router.post("/visits/{vid}/leave")
async def visit_leave(vid: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    return await _visit_act(db, routes.leave, vid, me)


@router.post("/visits/{vid}/outcome")
async def visit_outcome(vid: int, body: OutcomeIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    rules = cfg.normalize_rules((await sync.get_or_create(db)).rules)
    return await _visit_act(db, routes.outcome, vid, me, body.outcome, body.note or "", rules)


@router.get("/lab")
async def lab_board(db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    """The devices in the lab — a job only while its ticket is «מעבדה» (owner 2026-11-23), with the quote it is prepared by.
    Only with the permission «מעבדה» (owner 2026-11-24): read — the board; write — steps, editing, «החזרה לתור»."""
    await _need_route(db, me, "lab", "read")
    can_write = await route_can(db, me, "lab", "write")
    jobs = (await db.execute(select(SvcLabJob).where(SvcLabJob.step.not_in(cfg.LAB_DONE)).order_by(SvcLabJob.received_at))).scalars().all()
    tickets = await _with_tickets(db, jobs, lambda j: j.ticket_id)
    jobs = _on_route(jobs, tickets, "lab", lambda j: j.ticket_id)
    assets = {a.id: a for a in (await db.execute(select(SvcAsset).where(SvcAsset.id.in_({j.asset_id for j in jobs if j.asset_id} or {0})))).scalars().all()}
    names = await _names(db)
    return {"steps": {k: v for k, v in cfg.LAB_STEPS.items() if k != "out"}, "can_write": can_write,
            "jobs": [{**_lab_row(j, assets.get(j.asset_id), names, await _lab_quote(db, j, me, names), can_write), "ticket": tickets.get(j.ticket_id)}
                     for j in jobs]}


class LabStepIn(BaseModel):
    step: str = Field(..., max_length=16)
    part: Optional[str] = Field(None, max_length=2000)
    part_eta: Optional[date] = None
    return_how: Optional[str] = Field(None, max_length=40)
    returned_to: Optional[str] = Field(None, max_length=120)


@router.post("/lab/{jid}/step")
async def lab_step(jid: int, body: LabStepIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    await _need_on(db, me, "lab", await _ticket_of(db, SvcLabJob, jid))
    srow = await sync.get_or_create(db)
    try:
        j = await routes.lab_step(db, jid, me, body.step, body.model_dump(), cfg.normalize_rules(srow.rules))
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    if srow.writes_enabled:
        _queue_push()
    return _lab_row(j, await db.get(SvcAsset, j.asset_id) if j.asset_id else None, await _names(db), can_edit=True)


class LabEditIn(BaseModel):
    kind: Optional[str] = Field(None, max_length=40)
    model: Optional[str] = Field(None, max_length=120)
    serial: Optional[str] = Field(None, max_length=80)
    name: Optional[str] = Field(None, max_length=120)
    received_items: Optional[str] = Field(None, max_length=2000)
    condition: Optional[str] = Field(None, max_length=2000)
    complaint: Optional[str] = Field(None, max_length=2000)
    how_arrived: Optional[str] = Field(None, max_length=40)
    notes: Optional[str] = Field(None, max_length=4000)         # «הערות» (owner 2026-11-25) — optional, also later


@router.put("/lab/{jid}")
async def lab_edit(jid: int, body: LabEditIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    await _need_on(db, me, "lab", await _ticket_of(db, SvcLabJob, jid))
    try:
        j = await routes.edit_lab(db, jid, me, body.model_dump(exclude_unset=True))
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return _lab_row(j, await db.get(SvcAsset, j.asset_id) if j.asset_id else None, await _names(db), can_edit=True)


@router.get("/quotes")
async def quotes_board(db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    """The open quotes — only while the ticket is «הצעת מחיר» (owner 2026-11-23). Only with the permission «הצעות מחיר»
    (owner 2026-11-24): read — the board; write — steps, editing, the PDF, «החזרה לתור»."""
    await _need_route(db, me, "quote", "read")
    can_write = await route_can(db, me, "quote", "write")
    blocked = await prio_files.cprof_blocked(db)
    rows = (await db.execute(select(SvcQuote).where(SvcQuote.step.in_(cfg.QUOTE_OPEN)).order_by(SvcQuote.created_at))).scalars().all()
    tickets = await _with_tickets(db, rows, lambda q: q.ticket_id)
    rows = _on_route(rows, tickets, "quote", lambda q: q.ticket_id)
    names = await _names(db)
    return {"steps": cfg.QUOTE_STEPS, "can_write": can_write,
            "quotes": [{**_quote_row(q, names, can_write, blocked), "ticket": tickets.get(q.ticket_id), "files": await _files_of(db, me, quote_id=q.id)} for q in rows]}


class QuoteStepIn(BaseModel):
    step: str = Field(..., max_length=12)
    prio_number: Optional[str] = Field(None, max_length=32)
    valid_until: Optional[date] = None
    amount: Optional[float | str] = None                        # «נשלחה»: the amount before VAT (owner 2026-11-25 — not asked at the move)
    answer_by: Optional[str] = Field(None, max_length=120)
    answer_how: Optional[str] = Field(None, max_length=60)
    decline_reason: Optional[str] = Field(None, max_length=2000)


@router.post("/quotes/{qid}")
async def quote_step(qid: int, body: QuoteStepIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    await _need_on(db, me, "quote", await _ticket_of(db, SvcQuote, qid))
    srow = await sync.get_or_create(db)
    try:
        q = await routes.quote_step(db, qid, me, body.step, body.model_dump(), cfg.normalize_rules(srow.rules))
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    if srow.writes_enabled:
        _queue_push()
    if q.pdf_state == "pending":
        _queue_files()
    return _quote_row(q, await _names(db), True, await prio_files.cprof_blocked(db))


class QuoteEditIn(BaseModel):
    description: Optional[str] = Field(None, max_length=4000)
    amount: Optional[str] = Field(None, max_length=20)
    due_date: Optional[date] = None
    prio_number: Optional[str] = Field(None, max_length=32)
    valid_until: Optional[date] = None
    notes: Optional[str] = Field(None, max_length=4000)         # «הערות» (owner 2026-11-25) — optional, also later


@router.put("/quotes/{qid}")
async def quote_edit(qid: int, body: QuoteEditIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    await _need_on(db, me, "quote", await _ticket_of(db, SvcQuote, qid))
    try:
        q = await routes.edit_quote(db, qid, me, body.model_dump(exclude_unset=True))
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return _quote_row(q, await _names(db), True, await prio_files.cprof_blocked(db))


@router.post("/quotes/{qid}/prio-pdf")
async def quote_prio_pdf(qid: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """Owner 2026-11-23: the quote's PDF from Priority by its number — the worker reads the quote's attachments (one counted GET)."""
    q = await db.get(SvcQuote, qid)
    if not q:
        raise HTTPException(status_code=404, detail="ההצעה לא נמצאה")
    await _need_on(db, me, "quote", q.ticket_id, also="lab")
    if await prio_files.cprof_blocked(db):
        raise HTTPException(status_code=409, detail=prio_files.CPROF_BLOCKED)
    if q.pdf_state == "pending" and q.pdf_at and datetime.now(timezone.utc) - q.pdf_at < timedelta(minutes=1):
        raise HTTPException(status_code=429, detail="ה-PDF כבר בדרך מ-Priority — עוד רגע")
    try:
        routes.ask_pdf(q, me)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await db.commit()
    _queue_files()
    return _quote_row(q, await _names(db), True, await prio_files.cprof_blocked(db))



# ---------- the manager of the day (stage 2b) ----------

class DutyIn(BaseModel):
    user_id: UUID
    day: Optional[date] = None


@router.get("/duty")
async def get_duty(db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    from app.dependencies import user_can
    srow = await sync.get_or_create(db)
    today = routes.today_il()
    rows = (await db.execute(select(manager.SvcDuty).where(manager.SvcDuty.day >= today).order_by(manager.SvcDuty.day).limit(14))).scalars().all()
    names = await _names(db)
    now_u, src = await manager.duty_info(db, today)          # the day's, the standing one or his «מחליף» (owner 2026-12-05)
    st = await manager.standing(db)
    return {"today": today.isoformat(), "duty_self": bool(srow.duty_self), "can_set": user_can(me, "service_calls.assign", "write"),
            "is_manager": await manager.is_manager(db, me),
            "now": {"user_id": str(now_u.id), "name": now_u.full_name or now_u.username, "source": src, "source_label": manager.DUTY_SOURCES[src]} if now_u else None,
            "standing": {key: ({"user_id": st[k], "name": names.get(UUID(st[k]))} if st[k] else None) for key, k in (("main", "user_id"), ("backup", "backup_id"))},
            "days": [{"day": r.day.isoformat(), "user_id": str(r.user_id), "name": names.get(r.user_id), "set_by": r.set_by} for r in rows]}


@router.put("/duty")
async def set_duty(body: DutyIn, request: Request, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    target = await db.get(User, body.user_id)
    if not target:
        raise HTTPException(status_code=404, detail="המשתמש לא נמצא")
    day = body.day or routes.today_il()
    try:
        await manager.set_duty(db, me, target, day, bool((await sync.get_or_create(db)).duty_self))
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await log_audit_event(user_id=me.id, user_name=me.username, action="SERVICE_CALLS_DUTY", module="service_calls.work", status=200,
                          ip_address=client_ip(request), details={"day": day.isoformat(), "user": target.username})
    return await get_duty(db, me)


@router.delete("/duty")
async def clear_duty(request: Request, day: Optional[date] = None, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    day = day or routes.today_il()
    try:
        await manager.clear_duty(db, me, day)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await log_audit_event(user_id=me.id, user_name=me.username, action="SERVICE_CALLS_DUTY_CLEAR", module="service_calls.work", status=200,
                          ip_address=client_ip(request), details={"day": day.isoformat()})
    return await get_duty(db, me)


class AssignIn(BaseModel):
    version: int
    user_id: UUID
    note: Optional[str] = Field(None, max_length=300)
    helper_ids: Optional[list[UUID]] = Field(None, max_length=5)     # «טכנאים נוספים» with the assignment (owner 2026-11-29)


class HelpersIn(BaseModel):
    user_ids: list[UUID] = Field(default_factory=list, max_length=5)      # the service allows HELPERS_MAX after dropping the owner


@router.post("/tickets/{docno}/helpers")
async def helpers(docno: str, body: HelpersIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """«טכנאים נוספים» (owner 2026-11-29): up to two more technicians — the owner or a manager; TECHNICIANLOGIN2 / 3 in Priority."""
    t = await _get(db, docno)
    await _act(db, actions.set_helpers, db, t, me, [str(x) for x in body.user_ids])
    return await ticket(docno, db, me)


@router.post("/tickets/{docno}/assign")
async def assign(docno: str, body: AssignIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    to = await db.get(User, body.user_id)
    if not to:
        raise HTTPException(status_code=404, detail="המשתמש לא נמצא")
    rules = cfg.normalize_rules((await sync.get_or_create(db)).rules)
    await _act(db, manager.assign, db, t, me, body.version, to, rules, body.note or "")
    if body.helper_ids is not None:
        await db.refresh(t)
        await _act(db, actions.set_helpers, db, t, me, [str(x) for x in body.helper_ids])
    return await ticket(docno, db, me)


@router.get("/assigned/mine")
async def assigned_mine(db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    """The pop-up «שובצה אליך קריאה» (owner 2026-11-22): the manager's assignments to me of the last hours (our DB only); for the
    manager of the day also the tickets returned from «ממתינה» to the pool (owner 2026-12-01, `returned` on the item)."""
    items = await manager.assigned_to(db, me) + await manager.wait_returned_for(db, me)
    return {"items": sorted(items, key=lambda x: x["at"], reverse=True)}


@router.get("/dashboard")
async def dashboard(db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    return {**(await manager.dashboard(db)), "is_manager": await manager.is_manager(db, me),
            "can_fix_presence": await manager.can_fix_presence(db, me)}



# ---------- templates, tasks, «היום שלי» (stage 2c) ----------

async def _ticket_reminder(db: AsyncSession, tid: int) -> Optional[dict]:
    from app.services.service_calls import task_reminders
    return await task_reminders.of_ticket(db, tid)


async def _tasks_of(db: AsyncSession, tid: int, me: User) -> list[dict]:
    names = await _names(db)
    now = datetime.now(timezone.utc)
    rows = (await db.execute(select(SvcTask).where(SvcTask.ticket_id == tid).order_by(SvcTask.done_at.isnot(None), SvcTask.due_at.nullslast(), SvcTask.id))).scalars().all()
    from app.services.service_calls import tasks as task_center
    t = await db.get(SvcTicket, tid)
    duty = await task_center.duty_id(db)
    out = []
    for k in rows:
        who, how = task_center.effective(k, t, duty)
        out.append({"id": k.id, "title": k.title, "assignee": names.get(who), "assignee_how": how, "mine": who == me.id, "due_at": _iso(k.due_at),
                    "required": k.required, "done_at": _iso(k.done_at), "done_by": k.done_by, "late": bool(k.due_at and not k.done_at and k.due_at < now),
                    "kind": k.kind, "kind_label": task_center.KINDS.get(k.kind, k.kind), "description": k.description,
                    "outcome": k.outcome, "outcome_label": task_center.OUTCOMES.get(k.outcome or ""), "resolution": k.resolution,
                    # owner 2026-11-28, 2nd round: assign on the card, the column, the checklist
                    "assignee_id": str(who) if who else None, "assigned_id": str(k.assignee_id) if k.assignee_id else None,
                    "priority": k.priority, "status": k.status or "new", "parent_id": k.parent_id, "due_mode": k.due_mode or "by",
                    "checklist_total": len(k.checklist or []), "checklist_done": sum(1 for i in (k.checklist or []) if i.get("done"))})
    # 3rd round (owner 2026-11-28): the reminder still to come, the main task of a sub-task, can this user act on it
    from app.services.service_calls import task_reminders
    rems = await task_reminders.active_for(db, [k.id for k in rows])
    for k, x in zip(rows, out):
        x["reminder"] = rems.get(k.id)
        x["can"] = await task_center.may_act(db, k, t, me)
    return out


class TemplateIn(BaseModel):
    title: str = Field(..., max_length=120)
    body: str = Field(..., max_length=8000)
    active: bool = True


@router.get("/templates")
async def templates(db: AsyncSession = Depends(get_db), _u: User = Depends(work_read)):
    rows = (await db.execute(select(SvcTemplate).order_by(SvcTemplate.title))).scalars().all()
    return {"vars": cfg.TEMPLATE_VARS, "templates": [{"id": t.id, "title": t.title, "body": t.body, "active": t.active, "updated_by": t.updated_by} for t in rows]}


@router.post("/templates")
async def template_add(body: TemplateIn, db: AsyncSession = Depends(get_db), me: User = Depends(settings_write)):
    try:
        work.check_template(body.title, body.body)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    db.add(SvcTemplate(title=body.title.strip(), body=body.body.strip(), active=body.active, updated_by=me.username))
    await db.commit()
    return await templates(db, me)


@router.put("/templates/{tid}")
async def template_edit(tid: int, body: TemplateIn, db: AsyncSession = Depends(get_db), me: User = Depends(settings_write)):
    tp = await db.get(SvcTemplate, tid)
    if not tp:
        raise HTTPException(status_code=404, detail="התבנית לא נמצאה")
    try:
        work.check_template(body.title, body.body)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    tp.title, tp.body, tp.active, tp.updated_by = body.title.strip(), body.body.strip(), body.active, me.username
    await db.commit()
    return await templates(db, me)


@router.delete("/templates/{tid}")
async def template_delete(tid: int, db: AsyncSession = Depends(get_db), me: User = Depends(settings_write)):
    tp = await db.get(SvcTemplate, tid)
    if tp:
        await db.delete(tp)
        await db.commit()
    return await templates(db, me)


class TaskIn(BaseModel):
    title: str = Field(..., max_length=300)
    assignee_id: Optional[UUID] = None
    due_at: Optional[datetime] = None
    required: bool = False
    description: Optional[str] = Field(None, max_length=4000)      # owner 2026-11-28: a task given to someone right on the card
    priority: str = Field("normal", max_length=8)
    due_mode: str = Field("by", max_length=4)        # «עד תאריך» / «מועד קבוע מראש» (owner 2026-11-28)


@router.post("/tickets/{docno}/tasks")
async def task_add(docno: str, body: TaskIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    who = await db.get(User, body.assignee_id) if body.assignee_id else None
    if body.assignee_id and not who:
        raise HTTPException(status_code=404, detail="המשתמש לא נמצא")
    try:
        await work.add_task(db, t, me, body.title, who, _aware(body.due_at), body.required, body.description, body.priority, body.due_mode)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


class DoneIn(BaseModel):
    done: bool = True


async def _task(db: AsyncSession, kid: int) -> tuple[SvcTask, SvcTicket]:
    k = await db.get(SvcTask, kid)
    if not k:
        raise HTTPException(status_code=404, detail="המשימה לא נמצאה")
    return k, await db.get(SvcTicket, k.ticket_id)


@router.post("/tasks/{kid}/done")
async def task_done(kid: int, body: DoneIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    k, t = await _task(db, kid)
    await work.set_done(db, k, me, body.done)
    return await ticket(t.docno, db, me)


@router.delete("/tasks/{kid}")
async def task_delete(kid: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    k, t = await _task(db, kid)
    try:
        await work.remove_task(db, k, me)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(t.docno, db, me)


@router.get("/my-day")
async def my_day(db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    out = await work.my_day(db, me)
    names = await _names(db)
    out["transfers"] = [{"id": tr.id, "docno": t.docno, "details": t.details, "company": t.cust_des, "from": names.get(tr.from_id), "reason": tr.reason}
                        for tr, t in (await db.execute(select(transfers.SvcTransfer, SvcTicket).join(SvcTicket, SvcTicket.id == transfers.SvcTransfer.ticket_id)
                                                       .where(transfers.SvcTransfer.to_id == me.id, transfers.SvcTransfer.state == "pending")
                                                       .order_by(transfers.SvcTransfer.created_at))).all()]
    return out



# ---------- presence and the TV screen (stage 2d) ----------

async def _alert_min(db: AsyncSession) -> int:
    return (await sync.get_or_create(db)).onsite_alert_min or 180


@router.post("/presence/heartbeat")
async def presence_heartbeat(db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    p = await presence.heartbeat(db, me)
    return presence.view(p, me, onsite_alert_min=await _alert_min(db))


@router.get("/presence")
async def presence_team(db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    mins = await _alert_min(db)
    return {"me": presence.view(await db.get(presence.SvcPresence, me.id), me, onsite_alert_min=mins),
            "team": await presence.team(db, mins), "statuses": presence.STATUSES, "places": presence.PLACES,
            "is_manager": await manager.is_manager(db, me), "can_fix_presence": await manager.can_fix_presence(db, me)}


class PresenceIn(BaseModel):
    shift: Optional[str] = Field(None, max_length=8)        # start / end
    status: Optional[str] = Field(None, max_length=16)
    place: Optional[str] = Field(None, max_length=12)       # "" = clear
    note: Optional[str] = Field(None, max_length=200)
    reason: Optional[str] = Field(None, max_length=500)     # required for a manager's fix


async def _presence_change(db: AsyncSession, target: User, me: User, body: PresenceIn) -> dict:
    try:
        p = await presence.change(db, target, me, shift=body.shift, status=body.status, place=body.place, note=body.note, reason=body.reason or "")
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return presence.view(p, target, onsite_alert_min=await _alert_min(db))


@router.put("/presence/me")
async def presence_mine(body: PresenceIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    return await _presence_change(db, me, me, body)


@router.put("/presence/{user_id}")
async def presence_fix(user_id: UUID, body: PresenceIn, request: Request, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    target = await db.get(User, user_id)
    if not target or not target.is_active:
        raise HTTPException(status_code=404, detail="המשתמש לא נמצא")
    out = await _presence_change(db, target, me, body)
    if target.id != me.id:
        await log_audit_event(user_id=me.id, user_name=me.username, action="SERVICE_CALLS_PRESENCE_FIX", module="service_calls.work", status=200,
                              ip_address=client_ip(request), details={"user": target.username, **{k: v for k, v in body.model_dump().items() if v not in (None, "") and k != "note"}})
    return out


@router.get("/presence/{user_id}/history")
async def presence_history(user_id: UUID, day: Optional[date] = None, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    if user_id != me.id and not await manager.can_fix_presence(db, me):
        raise HTTPException(status_code=403, detail="היסטוריית הנוכחות של מישהו אחר — למנהל התורן או בהרשאה «שינוי נוכחות של אחרים»")
    return {"events": await presence.history(db, user_id, day or routes.today_il())}


@router.get("/tv")
async def tv(db: AsyncSession = Depends(get_db), _u: User = Depends(tv_read)):
    return await manager.tv(db)



# ---------- hand-over with acceptance, saved views, mass actions (stage 2e) ----------

class AnswerIn(BaseModel):
    answer: Optional[str] = Field(None, max_length=2000)


async def _transfer(db: AsyncSession, tid: int) -> transfers.SvcTransfer:
    tr = await db.get(transfers.SvcTransfer, tid)
    if not tr:
        raise HTTPException(status_code=404, detail="ההעברה לא נמצאה")
    return tr


@router.post("/transfers/{tid}/accept")
async def transfer_accept(tid: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    tr = await _transfer(db, tid)
    t = await db.get(SvcTicket, tr.ticket_id)
    await _act(db, transfers.accept, db, tr, me)
    return await ticket(t.docno, db, me)


@router.post("/transfers/{tid}/decline")
async def transfer_decline(tid: int, body: AnswerIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    tr = await _transfer(db, tid)
    t = await db.get(SvcTicket, tr.ticket_id)
    await _act(db, transfers.decline, db, tr, me, body.answer or "")
    return await ticket(t.docno, db, me)


@router.post("/transfers/{tid}/cancel")
async def transfer_cancel(tid: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    tr = await _transfer(db, tid)
    t = await db.get(SvcTicket, tr.ticket_id)
    await _act(db, transfers.cancel, db, tr, me)
    return await ticket(t.docno, db, me)


async def _views(db: AsyncSession, me: User) -> dict:
    from app.models.service_calls import SvcView
    rows = (await db.execute(select(SvcView).where(or_(SvcView.user_id == me.id, SvcView.shared.is_(True))).order_by(SvcView.shared, func.lower(SvcView.name)))).scalars().all()
    names = await _names(db)
    share = queue.can_share(me)
    return {"can_share": share, "views": [{"id": v.id, "name": v.name, "query": queue.normalize_view(v.query), "shared": v.shared,
                                           "mine": v.user_id == me.id, "by": names.get(v.user_id),
                                           "can_delete": v.user_id == me.id or (v.shared and share)} for v in rows]}


class ViewIn(BaseModel):
    name: str = Field(..., max_length=80)
    query: dict = Field(default_factory=dict)
    shared: bool = False


@router.get("/views")
async def views(db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    return await _views(db, me)


@router.post("/views")
async def view_save(body: ViewIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    from app.models.service_calls import SvcView
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="נותנים שם לתצוגה")
    if body.shared and not queue.can_share(me):
        raise HTTPException(status_code=403, detail="תצוגה משותפת — בהרשאה «שיבוץ וניהול» או «הגדרות קריאות שירות»")
    same = (await db.execute(select(SvcView).where(SvcView.user_id == me.id, func.lower(SvcView.name) == name.lower()))).scalars().first()
    if same is None:
        if ((await db.execute(select(func.count()).select_from(SvcView).where(SvcView.user_id == me.id))).scalar() or 0) >= queue.VIEWS_PER_USER:
            raise HTTPException(status_code=422, detail=f"עד {queue.VIEWS_PER_USER} תצוגות למשתמש")
        same = SvcView(user_id=me.id, name=name)
        db.add(same)
    same.query, same.shared = queue.normalize_view(body.query), body.shared
    await db.commit()
    return await _views(db, me)


@router.delete("/views/{vid}")
async def view_delete(vid: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    from app.models.service_calls import SvcView
    v = await db.get(SvcView, vid)
    if v is not None:
        if v.user_id != me.id and not (v.shared and queue.can_share(me)):
            raise HTTPException(status_code=403, detail="רק מי שיצר את התצוגה (או מי שמנהל תצוגות משותפות) מוחק אותה")
        await db.delete(v)
        await db.commit()
    return await _views(db, me)


class BulkIn(BaseModel):
    action: str = Field(..., max_length=16)
    docnos: list[str] = Field(..., max_length=queue.BULK_MAX)
    user_id: Optional[UUID] = None
    note: Optional[str] = Field(None, max_length=300)
    tag: Optional[str] = Field(None, max_length=60)
    due_at: Optional[datetime] = None
    state: Optional[str] = Field(None, max_length=16)          # action «state»: «closed» / «waiting»
    close_code: Optional[str] = Field(None, max_length=32)
    wait_reason: Optional[str] = Field(None, max_length=32)
    follow_up_at: Optional[datetime] = None
    dry_run: bool = True


@router.post("/bulk")
async def bulk(body: BulkIn, request: Request, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    to = await db.get(User, body.user_id) if body.user_id else None
    rules = cfg.normalize_rules((await sync.get_or_create(db)).rules)
    try:
        due = body.due_at.replace(tzinfo=body.due_at.tzinfo or cfg.TZ) if body.due_at else None
        until = body.follow_up_at.replace(tzinfo=body.follow_up_at.tzinfo or cfg.TZ) if body.follow_up_at else None
        out = await queue.bulk(db, me, body.action, body.docnos, to, rules, body.dry_run, body.note or "", body.tag or "", due,
                               state=body.state or "", close_code=body.close_code, wait_reason=body.wait_reason, follow_up_at=until)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    if not body.dry_run:
        if out["queued"] and (await sync.get_or_create(db)).writes_enabled:
            _queue_push()
        await log_audit_event(user_id=me.id, user_name=me.username, action="SERVICE_CALLS_BULK", module="service_calls.work", status=200,
                              ip_address=client_ip(request), details={"action": body.action, "to": to.username if to else None,
                                                                       **({"state": body.state, "close_code": body.close_code,
                                                                           "wait_reason": body.wait_reason} if body.action == "state" else {}),
                                                                       "done": [r["docno"] for r in out["rows"] if r["ok"]][:100], "skipped": out["skipped"]})
    return out



# ---------- checklists, «נהלי עבודה» items, «פעולות מוכנות» (stage 2f) ----------

async def _procedures(db: AsyncSession, t: SvcTicket, me: User) -> list[dict]:
    """The ticket's company's «נהלי עבודה» and its main company's (owner 2026-11-26, `company_tree`) — only for who may read them
    (portfolio.work_procedures)."""
    from app.dependencies import user_can
    from app.models.work_procedure import WorkProcedure
    from app.services import company_tree
    if not t.company_id or not user_can(me, "portfolio.work_procedures", "read"):
        return []
    ids = await company_tree.with_ancestors(db, t.company_id)
    rank = {cid: i for i, cid in enumerate(ids)}
    rows = (await db.execute(select(WorkProcedure).where(WorkProcedure.company_id.in_(ids)).order_by(WorkProcedure.order, WorkProcedure.title))).scalars().all()
    names = {c.id: c.name for c in (await db.execute(select(Company).where(Company.id.in_(ids)))).scalars()} if ids else {}
    # level / the main company it comes from (owner 2026-11-28: «נהלי החברה» on the ticket — the text is read only on hover,
    # through GET /companies/{the ticket's company}/work-procedures/{id})
    return [{"id": str(p.id), "title": p.title, "items": kits.procedure_items(p.content), "level": p.level,
             "inherited": names.get(p.company_id) if p.company_id != t.company_id else None}
            for p in sorted(rows, key=lambda p: rank[p.company_id])]


class ChecklistIn(BaseModel):
    title: str = Field(..., max_length=120)
    items: list = Field(default_factory=list, max_length=kits.MAX_ITEMS)
    active: bool = True


async def _checklists(db: AsyncSession) -> dict:
    rows = (await db.execute(select(kits.SvcChecklist).order_by(kits.SvcChecklist.title))).scalars().all()
    return {"checklists": [{"id": c.id, "title": c.title, "items": kits.normalize_items(c.items), "active": c.active, "updated_by": c.updated_by} for c in rows]}


@router.get("/checklists")
async def checklists(db: AsyncSession = Depends(get_db), _u: User = Depends(work_read)):
    return await _checklists(db)


@router.post("/checklists")
async def checklist_add(body: ChecklistIn, db: AsyncSession = Depends(get_db), me: User = Depends(settings_write)):
    try:
        items = kits.check_checklist(body.title, body.items)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    db.add(kits.SvcChecklist(title=body.title.strip(), items=items, active=body.active, updated_by=me.username))
    await db.commit()
    return await _checklists(db)


@router.put("/checklists/{cid}")
async def checklist_edit(cid: int, body: ChecklistIn, db: AsyncSession = Depends(get_db), me: User = Depends(settings_write)):
    c = await db.get(kits.SvcChecklist, cid)
    if not c:
        raise HTTPException(status_code=404, detail="הצ'ק-ליסט לא נמצא")
    try:
        items = kits.check_checklist(body.title, body.items)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    c.title, c.items, c.active, c.updated_by = body.title.strip(), items, body.active, me.username
    await db.commit()
    return await _checklists(db)


@router.delete("/checklists/{cid}")
async def checklist_delete(cid: int, db: AsyncSession = Depends(get_db), me: User = Depends(settings_write)):
    c = await db.get(kits.SvcChecklist, cid)
    if c:
        await db.delete(c)
        await db.commit()
    return await _checklists(db)


class ActionTplIn(BaseModel):
    title: str = Field(..., max_length=120)
    reply: Optional[str] = Field(None, max_length=8000)
    wait_reason: Optional[str] = Field(None, max_length=32)
    wait_hours: Optional[int] = None
    task_title: Optional[str] = Field(None, max_length=300)
    task_hours: Optional[int] = None
    checklist_id: Optional[int] = None
    active: bool = True


async def _action_tpls(db: AsyncSession) -> dict:
    rows = (await db.execute(select(kits.SvcActionTemplate).order_by(kits.SvcActionTemplate.title))).scalars().all()
    return {"wait_reasons": cfg.WAIT_REASONS, "vars": cfg.TEMPLATE_VARS,
            "actions": [{"id": a.id, "title": a.title, "reply": a.reply, "wait_reason": a.wait_reason, "wait_hours": a.wait_hours, "task_title": a.task_title,
                         "task_hours": a.task_hours, "checklist_id": a.checklist_id, "active": a.active, "updated_by": a.updated_by} for a in rows]}


async def _action_body(db: AsyncSession, body: ActionTplIn) -> dict:
    try:
        out = kits.check_action(body.model_dump())
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    if out["checklist_id"] and not await db.get(kits.SvcChecklist, out["checklist_id"]):
        raise HTTPException(status_code=422, detail="הצ'ק-ליסט לא נמצא")
    return out


@router.get("/action-templates")
async def action_templates(db: AsyncSession = Depends(get_db), _u: User = Depends(work_read)):
    return await _action_tpls(db)


@router.post("/action-templates")
async def action_template_add(body: ActionTplIn, db: AsyncSession = Depends(get_db), me: User = Depends(settings_write)):
    db.add(kits.SvcActionTemplate(**await _action_body(db, body), updated_by=me.username))
    await db.commit()
    return await _action_tpls(db)


@router.put("/action-templates/{aid}")
async def action_template_edit(aid: int, body: ActionTplIn, db: AsyncSession = Depends(get_db), me: User = Depends(settings_write)):
    a = await db.get(kits.SvcActionTemplate, aid)
    if not a:
        raise HTTPException(status_code=404, detail="הפעולה לא נמצאה")
    for k, v in (await _action_body(db, body)).items():
        setattr(a, k, v)
    a.updated_by = me.username
    await db.commit()
    return await _action_tpls(db)


@router.delete("/action-templates/{aid}")
async def action_template_delete(aid: int, db: AsyncSession = Depends(get_db), me: User = Depends(settings_write)):
    a = await db.get(kits.SvcActionTemplate, aid)
    if a:
        await db.delete(a)
        await db.commit()
    return await _action_tpls(db)


class TicketChecklistIn(BaseModel):
    checklist_id: Optional[int] = None
    procedure_id: Optional[UUID] = None
    items: Optional[list] = Field(None, max_length=kits.MAX_ITEMS)     # the person's choice (texts / {text, required}); None = all
    assignee_id: Optional[UUID] = None


@router.post("/tickets/{docno}/checklist")
async def ticket_checklist(docno: str, body: TicketChecklistIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    from app.dependencies import user_can
    from app.models.work_procedure import WorkProcedure
    t = await _get(db, docno)
    if body.checklist_id:
        c = await db.get(kits.SvcChecklist, body.checklist_id)
        if not c or not c.active:
            raise HTTPException(status_code=404, detail="הצ'ק-ליסט לא נמצא")
        title, items = c.title, kits.normalize_items(c.items)
    elif body.procedure_id:
        from app.services import company_tree
        p = await db.get(WorkProcedure, body.procedure_id)
        if (not p or not t.company_id or p.company_id not in await company_tree.with_ancestors(db, t.company_id)
                or not user_can(me, "portfolio.work_procedures", "read")):
            raise HTTPException(status_code=404, detail="הנוהל לא נמצא")
        title = f"נוהל: {p.title}"
        items = [{"text": x, "required": False} for x in kits.procedure_items(p.content)] or [{"text": f"לעבור על הנוהל «{p.title[:200]}»", "required": False}]
    else:
        raise HTTPException(status_code=422, detail="בוחרים צ'ק-ליסט או נוהל")
    if body.items is not None:          # the person's selection — only items of the source (a required mark may be added)
        allowed = {i["text"] for i in items}
        items = [i for i in kits.normalize_items(body.items) if i["text"] in allowed]
    who = await db.get(User, body.assignee_id) if body.assignee_id else None
    try:
        await kits.add_checklist(db, t, me, title, items, who)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


class RunActionIn(BaseModel):
    version: int
    template_id: Optional[int] = None
    reply: Optional[str] = Field(None, max_length=8000)
    wait_reason: Optional[str] = Field(None, max_length=32)
    follow_up_at: Optional[datetime] = None
    task_title: Optional[str] = Field(None, max_length=300)
    task_due_at: Optional[datetime] = None
    checklist_id: Optional[int] = None
    checklist_items: Optional[list] = Field(None, max_length=kits.MAX_ITEMS)


@router.post("/tickets/{docno}/action")
async def ticket_action(docno: str, body: RunActionIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    rules = cfg.normalize_rules((await sync.get_or_create(db)).rules)
    tpl = await db.get(kits.SvcActionTemplate, body.template_id) if body.template_id else None
    c_title, c_items = "", None
    if body.checklist_id:
        c = await db.get(kits.SvcChecklist, body.checklist_id)
        if not c:
            raise HTTPException(status_code=404, detail="הצ'ק-ליסט לא נמצא")
        allowed = {i["text"] for i in kits.normalize_items(c.items)}
        c_title = c.title
        c_items = [i for i in kits.normalize_items(body.checklist_items if body.checklist_items is not None else c.items) if i["text"] in allowed]
    outs = await _act(db, kits.apply, db, t, me, body.version, rules, reply=body.reply or "", wait_reason=body.wait_reason or None,
                      follow_up_at=_aware(body.follow_up_at), task_title=body.task_title or "", task_due_at=_aware(body.task_due_at),
                      checklist_title=c_title, checklist_items=c_items, title=tpl.title if tpl else "")
    return await ticket(docno, db, me)



# ---------- automatic rules (stage 2g) ----------

@router.get("/rules/journal")
async def rules_journal(rule: Optional[str] = Query(None, max_length=24), limit: int = Query(100, ge=1, le=500),
                        db: AsyncSession = Depends(get_db), _u: User = Depends(work_read)):
    return {"labels": cfg.RULES_AUTO, "hits": await rules.journal(db, limit, rule or None)}


# ---------- SLA and agreements (stage 3a) ----------

class ExplainIn(BaseModel):
    text: str = Field(..., max_length=2000)


@router.post("/tickets/{docno}/sla/{mark_id}/explain")
async def sla_explain(docno: str, mark_id: int, body: ExplainIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    from app.dependencies import user_can
    from app.models.service_calls import SvcSlaMark
    t = await _get(db, docno)
    mark = await db.get(SvcSlaMark, mark_id)
    if mark is None or mark.ticket_id != t.id:
        raise HTTPException(status_code=404, detail="החריגה לא נמצאה")
    if not (t.owner_id == me.id or await manager.is_manager(db, me) or user_can(me, "service_calls.agreements", "write")):
        raise HTTPException(status_code=403, detail="מסביר חריגה: מי שהקריאה אצלו, המנהל התורן או מי שמנהל הסכמים")
    try:
        await sla.explain(db, mark, t, me, body.text)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


class HolidaysIn(BaseModel):
    year: int = Field(..., ge=2020, le=2100)


@router.post("/settings/holidays")
async def add_holidays(request: Request, body: HolidaysIn, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """«הוספת חגים לשנה»: Israel's holidays of the year from the Hebrew calendar in code (no outside call) — existing dates stay."""
    from app.services.service_calls import holidays
    row = await sync.get_or_create(db)
    cal = cfg.normalize_calendar(row.calendar)
    have = {h["date"] for h in cal["holidays"]}
    new = [h for h in holidays.for_year(body.year) if h["date"] not in have]
    cal["holidays"] = sorted(cal["holidays"] + new, key=lambda h: h["date"])
    cal["saved"] = True
    row.calendar, row.updated_by = cfg.normalize_calendar(cal), user.username
    await db.commit()
    await db.refresh(row)
    await _audit(request, user, "SERVICE_CALLS_SETTINGS", {"changed": ["calendar"], "holidays_year": body.year, "added": len(new)})
    return {"added": len(new), "settings": await get_settings(db, user)}


@router.post("/settings/sla/reapply")
async def sla_reapply(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    n = await sla.reapply_empty(db)
    await _audit(request, user, "SERVICE_CALLS_SLA_REAPPLY", {"tickets": n})
    return {"tickets": n}


def _today() -> date:
    return routes.today_il()


@router.get("/agreements")
async def agreements_list(company_id: Optional[UUID] = None, db: AsyncSession = Depends(get_db), me: User = Depends(agreements_read)):
    from app.dependencies import user_can
    from app.models.service_calls import SvcPlan
    plans = (await db.execute(select(SvcPlan).order_by(SvcPlan.name))).scalars().all()
    companies = [{"id": str(i), "name": n} for i, n in (await db.execute(select(Company.id, Company.name).order_by(Company.name))).all()]
    rows = await agreements.listing(db, _today(), company_id)
    if rows:
        from app.models.service_calls import SvcFile
        names = await _names(db)
        by_ag: dict = {}
        for f in (await db.execute(select(SvcFile).where(SvcFile.agreement_id.in_([r["id"] for r in rows]), SvcFile.removed_at.is_(None))
                                   .order_by(SvcFile.id))).scalars().all():
            by_ag.setdefault(f.agreement_id, []).append(svc_files.row(f, names))
        for r in rows:
            r["files"] = by_ag.get(r["id"], [])
    return {"agreements": rows, "plans": [agreements.plan_row(p) for p in plans],
            "companies": companies, "can_write": user_can(me, "service_calls.agreements", "write"),
            "labels": {"levels": cfg.SLA_LEVELS, "stops": cfg.SLA_STOPS, "hours": cfg.SLA_HOURS, "bank_periods": cfg.BANK_PERIODS,
                       "status": agreements.STATUS_LABELS}}


async def _agreement(db: AsyncSession, agreement_id: int):
    from app.models.service_calls import SvcAgreement
    ag = await db.get(SvcAgreement, agreement_id)
    if ag is None:
        raise HTTPException(status_code=404, detail="ההסכם לא נמצא")
    return ag


async def _agreement_audit(request: Request, user: User, action: str, ag) -> None:
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="service_calls.agreements", status=200,
                          ip_address=client_ip(request), details={"agreement_id": ag.id, "company_id": str(ag.company_id), "version": ag.version})


@router.post("/agreements")
async def agreement_create(request: Request, body: dict = Body(...), db: AsyncSession = Depends(get_db), user: User = Depends(agreements_write)):
    try:
        ag = await agreements.create(db, user, body or {})
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await _agreement_audit(request, user, "SERVICE_CALLS_AGREEMENT", ag)
    return await agreements_list(None, db, user)


@router.put("/agreements/{agreement_id}")
async def agreement_update(agreement_id: int, request: Request, body: dict = Body(...), db: AsyncSession = Depends(get_db),
                           user: User = Depends(agreements_write)):
    ag = await _agreement(db, agreement_id)
    try:
        await agreements.update(db, ag, user, body or {})
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await _agreement_audit(request, user, "SERVICE_CALLS_AGREEMENT", ag)
    return await agreements_list(None, db, user)


@router.get("/agreements/{agreement_id}/versions")
async def agreement_versions(agreement_id: int, db: AsyncSession = Depends(get_db), _u: User = Depends(agreements_read)):
    return {"versions": await agreements.versions(db, await _agreement(db, agreement_id))}


@router.get("/agreements/contacts/{company_id}")
async def agreement_contacts(company_id: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(agreements_read)):
    """Who may be an escalation contact: the company's employees on «עובדים» (names only, hidden ones left out)."""
    rows = (await db.execute(select(Employee.id, Employee.full_name).where(Employee.company_id == company_id, Employee.hidden_at.is_(None))
                             .order_by(Employee.full_name))).all()
    return [{"id": str(i), "name": n} for i, n in rows]


@router.post("/plans")
async def plan_create(request: Request, body: dict = Body(...), db: AsyncSession = Depends(get_db), user: User = Depends(agreements_write)):
    try:
        p = await agreements.save_plan(db, user, body or {})
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await log_audit_event(user_id=user.id, user_name=user.username, action="SERVICE_CALLS_PLAN", module="service_calls.agreements", status=200,
                          ip_address=client_ip(request), details={"plan_id": p.id, "name": p.name})
    return await agreements_list(None, db, user)


@router.put("/plans/{plan_id}")
async def plan_update(plan_id: int, request: Request, body: dict = Body(...), db: AsyncSession = Depends(get_db), user: User = Depends(agreements_write)):
    from app.models.service_calls import SvcPlan
    p = await db.get(SvcPlan, plan_id)
    if p is None:
        raise HTTPException(status_code=404, detail="התוכנית לא נמצאה")
    try:
        await agreements.save_plan(db, user, body or {}, p)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await log_audit_event(user_id=user.id, user_name=user.username, action="SERVICE_CALLS_PLAN", module="service_calls.agreements", status=200,
                          ip_address=client_ip(request), details={"plan_id": p.id, "name": p.name})
    return await agreements_list(None, db, user)


# ---------- «תיק לקוח»: «קריאות שירות» / «הסכם שירות» (stage 3b) ----------

@router.get("/company/{company_id}")
async def company_view(company_id: UUID, active: Optional[bool] = None, page: int = Query(0, ge=0), page_size: int = Query(50, ge=1, le=200),
                       db: AsyncSession = Depends(get_db), me: User = Depends(company_read)):
    """One company only — its tickets, SLA over 90 days, worked time against the bank of hours, its agreements. Our copy only.
    A contact's name only for who may see contacts (service_calls.work / portfolio.employees, CONCEPT.md §15)."""
    from app.dependencies import user_can
    company = await db.get(Company, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    now = datetime.now(timezone.utc)
    today = _today()
    contacts = user_can(me, "service_calls.work", "read") or user_can(me, "portfolio.employees", "read")
    mine = SvcTicket.company_id == company_id
    open_q = and_(mine, SvcTicket.prio_active.is_(True), SvcTicket.state.not_in(actions.CLOSED))

    async def cnt(*conds) -> int:
        return (await db.execute(select(func.count()).select_from(SvcTicket).where(*conds))).scalar() or 0
    tiles = {"open": await cnt(open_q), "vip_open": await cnt(open_q, SvcTicket.vip.is_(True)),
             "breached_open": await cnt(open_q, sla.queue_cond("breached")),
             "closed_30d": await cnt(mine, SvcTicket.state.in_(actions.CLOSED), SvcTicket.state_since >= now - timedelta(days=30))}
    # SLA over 90 days: per target, tickets that reached an outcome (met / late / not met at close)
    compliance: dict = {k: {"label": v, "met": 0, "late": 0} for k, v in cfg.SLA_TARGETS.items()}
    for (st,) in (await db.execute(select(SvcTicket.sla_status).where(mine, SvcTicket.started_at >= now - timedelta(days=90), SvcTicket.sla_status.isnot(None)))).all():
        for k, v in (st or {}).items():
            if isinstance(v, dict) and k in compliance and (v.get("met_at") or v.get("final")):
                compliance[k]["late" if v.get("breached") else "met"] += 1
    # worked time in the current bank period (the active agreement's period, else the month)
    rows_ag = await agreements.listing(db, today, company_id)
    current = next((a for a in rows_ag if a["status"] == "active"), None)
    period = current["terms"]["bank_period"] if current else "month"
    since = cfg.day_start(agreements.period_start(period, today))
    entries = (await db.execute(select(SvcTimeEntry).join(SvcTicket, SvcTicket.id == SvcTimeEntry.ticket_id)
                                .where(mine, SvcTimeEntry.started_at >= since))).scalars().all()
    worked = sum(timer.minutes(e) for e in entries)
    # the tickets
    conds = [mine]
    if active is not None:
        conds.append(open_q if active else or_(SvcTicket.prio_active.is_(False), SvcTicket.state.in_(actions.CLOSED)))
    owner = User.__table__.alias("owner")
    total = await cnt(*conds)
    rows = (await db.execute(select(SvcTicket, func.coalesce(func.nullif(owner.c.full_name, ""), owner.c.username)).outerjoin(owner, owner.c.id == SvcTicket.owner_id).where(*conds)
                             .order_by(SvcTicket.started_at.desc().nullslast()).offset(page * page_size).limit(page_size))).all()
    return {
        "company": {"id": str(company.id), "name": company.name},
        "tiles": tiles, "sla_90d": compliance,
        "time": {"period": period, "period_label": cfg.BANK_PERIODS[period], "since": since.date().isoformat(), "worked_min": worked,
                 "bank_hours": current["terms"]["bank_hours"] if current else None},
        "agreement": current, "agreements": rows_ag,
        "can_open": user_can(me, "service_calls.work", "read"), "can_agreements": user_can(me, "service_calls.agreements", "read"),
        "total": total, "page": page, "page_size": page_size,
        "rows": [{"docno": t.docno, "details": t.details, "state": t.state, "state_label": cfg.label_of(t), "vip": t.vip,
                  "started_at": _iso(t.started_at), "state_since": _iso(t.state_since), "owner": o, "prio_status": t.prio_status,
                  "contact_name": t.contact_name if contacts else None, "sla": sla.brief(t.sla_status)} for t, o in rows],
    }


# ---------- reports (stage 3c) ----------

def _report_filters(date_from: Optional[date], date_to: Optional[date], company_id: Optional[UUID], owner_id: Optional[UUID], vip: bool):
    from app.services.service_calls import reports
    try:
        return reports.make_filters(date_from, date_to, company_id, owner_id, vip, today=_today())
    except reports.ReportError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.get("/reports/summary")
async def report_summary(date_from: Optional[date] = None, date_to: Optional[date] = None, company_id: Optional[UUID] = None,
                         owner_id: Optional[UUID] = None, vip: bool = False, db: AsyncSession = Depends(get_db), _u: User = Depends(reports_read)):
    from app.services.service_calls import reports
    f = _report_filters(date_from, date_to, company_id, owner_id, vip)
    data = await reports.summary(db, f)
    data["choices"] = {
        "companies": [{"id": str(i), "name": n} for i, n in (await db.execute(select(Company.id, Company.name).where(
            Company.id.in_(select(SvcTicket.company_id).where(SvcTicket.company_id.isnot(None)).distinct())).order_by(Company.name))).all()],
        "technicians": [{"id": str(u.id), "name": u.full_name or u.username} for u in (await db.execute(
            select(User).where(User.is_active.is_(True)).order_by(User.username))).scalars()]}
    return data


def _report_row(t: SvcTicket, company: Optional[str], owner: Optional[str], contacts: bool) -> dict:
    snap = t.sla or {}
    return {"docno": t.docno, "company": company or t.cust_des, "details": t.details, "state": t.state, "state_label": cfg.label_of(t),
            "vip": t.vip, "owner": owner, "started_at": _iso(t.started_at), "closed_at": _iso(t.closed_at or (t.state_since if t.state in ("closed", "final") else None)),
            "first_response_at": _iso(t.first_response_at), "level": cfg.SLA_LEVELS.get(snap.get("level")) if snap else None,
            "contact_name": t.contact_name if contacts else None, "sla": sla.brief(t.sla_status)}


async def _drill(db: AsyncSession, me: User, f, metric: str, key: Optional[str]) -> list[dict]:
    from app.dependencies import user_can
    from app.services.service_calls import reports
    try:
        rows = await reports.tickets(db, f, metric, key)
    except reports.ReportError as e:
        raise HTTPException(status_code=422, detail=str(e))
    contacts = user_can(me, "service_calls.work", "read") or user_can(me, "portfolio.employees", "read")
    names = {c.id: c.name for c in (await db.execute(select(Company).where(Company.id.in_({t.company_id for t in rows if t.company_id})))).scalars()} if rows else {}
    users = {u.id: (u.full_name or u.username) for u in (await db.execute(select(User).where(User.id.in_({t.owner_id for t in rows if t.owner_id})))).scalars()} if rows else {}
    return [_report_row(t, names.get(t.company_id), users.get(t.owner_id), contacts) for t in rows]


@router.get("/reports/tickets")
async def report_tickets(metric: str = Query(..., max_length=20), key: Optional[str] = Query(None, max_length=64), date_from: Optional[date] = None,
                         date_to: Optional[date] = None, company_id: Optional[UUID] = None, owner_id: Optional[UUID] = None, vip: bool = False,
                         db: AsyncSession = Depends(get_db), me: User = Depends(reports_read)):
    from app.dependencies import user_can
    from app.services.service_calls import reports
    f = _report_filters(date_from, date_to, company_id, owner_id, vip)
    rows = await _drill(db, me, f, metric, key)
    return {"metric": metric, "label": reports.METRICS.get(metric), "rows": rows, "limit": reports.DRILL_LIMIT,
            "can_open": user_can(me, "service_calls.work", "read")}


@router.get("/reports/export")
async def report_export(request: Request, kind: str = Query("tickets", pattern="^(tickets|time)$"), metric: str = Query("received", max_length=20),
                        fmt: str = Query("csv", alias="format", pattern="^(csv|xlsx)$"),
                        key: Optional[str] = Query(None, max_length=64), date_from: Optional[date] = None, date_to: Optional[date] = None,
                        company_id: Optional[UUID] = None, owner_id: Optional[UUID] = None, vip: bool = False,
                        db: AsyncSession = Depends(get_db), me: User = Depends(reports_read)):
    """CSV (every cell through utils/spreadsheet.safe_row); a contact's name only for who may see contacts; audited."""
    import csv
    import io

    from fastapi.responses import Response

    from app.services.service_calls import reports
    from app.utils.spreadsheet import safe_row, safe_rows
    f = _report_filters(date_from, date_to, company_id, owner_id, vip)
    il = lambda d: d.astimezone(cfg.TZ).strftime("%d/%m/%Y %H:%M") if d else ""      # noqa: E731
    if kind == "time":
        headers = ["תאריך", "טכנאי", "קריאה", "לקוח", "נושא", "סוג", "דקות", "תיאור", "מקור"]
        rows = [[il(e.started_at), who, t.docno, comp or t.cust_des or "", t.details or "", cfg.WORK_KINDS.get(e.kind, e.kind), timer.minutes(e),
                 e.description or "", "ידני" if e.source == "manual" else "טיימר"] for e, t, comp, who in await reports.time_rows(db, f)]
    else:
        data = await _drill(db, me, f, metric, key)
        headers = ["מספר", "לקוח", "נושא", "מצב", "VIP", "אצל", "דחיפות", "נפתחה", "תגובה ראשונה", "נסגרה", "SLA", "איש קשר"]
        ts = lambda v: il(datetime.fromisoformat(v)) if v else ""       # noqa: E731
        rows = [[r["docno"], r["company"] or "", r["details"] or "", r["state_label"], "כן" if r["vip"] else "", r["owner"] or "", r["level"] or "",
                 ts(r["started_at"]), ts(r["first_response_at"]), ts(r["closed_at"]),
                 ("חריגה" if (r["sla"] or {}).get("breached") else f"{r['sla']['pct']}%" if r["sla"] and r["sla"].get("pct") is not None else ""),
                 r["contact_name"] or ""] for r in data]
    await log_audit_event(user_id=me.id, user_name=me.username, action="SERVICE_CALLS_EXPORT", module="service_calls.reports", status=200,
                          ip_address=client_ip(request), details={"kind": kind, "metric": metric if kind == "tickets" else None, "rows": len(rows),
                                                                  "format": fmt, "from": f.date_from.isoformat(), "to": f.date_to.isoformat()})
    name = f"service-calls-{kind}-{f.date_from.isoformat()}-{f.date_to.isoformat()}"
    if fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font
        wb = Workbook()
        ws = wb.active
        ws.title = "Tickets" if kind == "tickets" else "Time"
        ws.sheet_view.rightToLeft = True
        ws.append(safe_row(headers))
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append(safe_row(r))
        ws.freeze_panes = "A2"
        buf = io.BytesIO()
        wb.save(buf)
        return Response(content=buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f"attachment; filename={name}.xlsx"})
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(safe_row(headers))
    w.writerows(safe_rows(rows))
    return Response(content="\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f"attachment; filename={name}.csv"})


# ---------- «בריאות הסנכרון» and the history import (stage 3d) ----------

@router.get("/health")
async def sync_health(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    from app.services.service_calls import health
    from app.tasks.service_calls_tasks import is_running
    return await health.report(db, await _connection(db), is_running())


class HistoryIn(BaseModel):
    months: int = Field(12, ge=1, le=36)


@router.post("/history/start")
async def history_start(request: Request, body: HistoryIn, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """Only queues the import — the tick reads Priority (GET, counted, a few pages a minute, within the daily limit)."""
    from app.services.service_calls import history
    row = await sync.get_or_create(db)
    try:
        h = history.start(row, body.months, user.username)
    except history.HistoryError as e:
        raise HTTPException(status_code=409, detail=str(e))
    await db.commit()
    await _audit(request, user, "SERVICE_CALLS_HISTORY", {"action": "start", "months": body.months, "from": h["from"], "to": h["to"]})
    return await sync_health(db, user)


@router.post("/history/cancel")
async def history_cancel(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    from app.services.service_calls import history
    row = await sync.get_or_create(db)
    try:
        history.cancel(row)
    except history.HistoryError as e:
        raise HTTPException(status_code=409, detail=str(e))
    await db.commit()
    await _audit(request, user, "SERVICE_CALLS_HISTORY", {"action": "cancel"})
    return await sync_health(db, user)


# ---------- calls of the PBX (stage 4a) — the portal's journal only, never the PBX ----------

async def _call(db: AsyncSession, call_id: UUID, me: User):
    try:
        return await svc_calls.visible_call(db, call_id, me)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)


@router.post("/tickets/{docno}/calls/{call_id}")
async def call_link(docno: str, call_id: UUID, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    c = await _call(db, call_id, me)
    try:
        await svc_calls.link(db, t, c, me)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


@router.delete("/tickets/{docno}/calls/{call_id}")
async def call_unlink(docno: str, call_id: UUID, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    c = await _call(db, call_id, me)
    try:
        await svc_calls.unlink(db, t, c, me)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


@router.post("/tickets/{docno}/calls/{call_id}/time")
async def call_time(docno: str, call_id: UUID, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    c = await _call(db, call_id, me)
    try:
        await svc_calls.to_time(db, t, c, me)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


@router.get("/calls/{call_id}/tickets")
async def call_tickets(call_id: UUID, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    """The card of a call in «טלפוניה»: the open tickets of its company / of its number — only for a call I may see there."""
    c = await _call(db, call_id, me)
    rows = await svc_calls.tickets_for_call(db, c)
    linked = set((await db.execute(select(svc_calls.SvcCallLink.ticket_id).where(svc_calls.SvcCallLink.call_id == c.id))).scalars())
    return {"tickets": [{"docno": t.docno, "details": t.details, "state_label": cfg.label_of(t), "vip": t.vip,
                         "started_at": _iso(t.started_at), "contact_name": t.contact_name, "linked": t.id in linked} for t in rows]}


# ---------- «ציוד לקוח» in a ticket (stage 4b) — local copies only ----------

@router.get("/tickets/{docno}/devices/search")
async def device_search(docno: str, q: str = Query("", max_length=80), db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    t = await _get(db, docno)
    if t.company_id is None:
        return {"devices": [], "no_company": True}
    rows = await svc_assets.company_devices(db, t.company_id, await svc_assets.allowed_sources(db, me), q)
    tied = {(r.source, r.key) for r in (await db.execute(select(svc_assets.SvcTicketAsset).where(svc_assets.SvcTicketAsset.ticket_id == t.id))).scalars()}
    return {"devices": [{**d, "linked": (d["source"], d["key"]) in tied} for d in rows[:200]], "no_company": False}


class DeviceIn(BaseModel):
    source: str = Field(..., max_length=12)
    key: str = Field(..., max_length=80)


@router.post("/tickets/{docno}/devices")
async def device_link(docno: str, body: DeviceIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    try:
        await svc_assets.link(db, t, me, body.source, body.key)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


@router.delete("/tickets/{docno}/devices/{link_id}")
async def device_unlink(docno: str, link_id: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    try:
        await svc_assets.unlink(db, t, me, link_id)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


@router.get("/tickets/{docno}/devices/{link_id}/tickets")
async def device_history(docno: str, link_id: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    t = await _get(db, docno)
    row = await db.get(svc_assets.SvcTicketAsset, link_id)
    if row is None or row.ticket_id != t.id:
        raise HTTPException(status_code=404, detail="המכשיר לא מקושר לקריאה")
    rows = await svc_assets.device_tickets(db, link_id)
    return {"tickets": [{"docno": x.docno, "details": x.details, "state_label": cfg.label_of(x), "started_at": _iso(x.started_at),
                         "current": x.id == t.id} for x in rows]}


# ---------- an article of «מאגר מידע פנימי» from a ticket (stage 4c) ----------

async def _kms_on(db: AsyncSession) -> bool:
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    return module_enabled(await get_module_settings(db), "internal_kms")


@router.post("/tickets/{docno}/kms/draft")
async def kms_draft(docno: str, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """The scrubbed draft (nothing is saved)."""
    from app.services.service_calls import knowledge
    if not await _kms_on(db):
        raise HTTPException(status_code=409, detail="המודול «מאגר מידע פנימי» כבוי")
    return await knowledge.draft(db, await _get(db, docno))


class KmsIn(BaseModel):
    title: str = Field(..., max_length=300)
    text: str = Field(..., max_length=30000)
    checked: bool = False


@router.post("/tickets/{docno}/kms")
async def kms_save(docno: str, body: KmsIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """A personal article of mine — scrubbed once more on the server; to the general zone only through the KMS approval request."""
    from app.services.service_calls import knowledge
    if not await _kms_on(db):
        raise HTTPException(status_code=409, detail="המודול «מאגר מידע פנימי» כבוי")
    t = await _get(db, docno)
    try:
        aid, removed = await knowledge.save(db, t, me, body.title, body.text, body.checked)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {"article_id": str(aid), "link": f"/internal-kms?open={aid}", "removed": removed}


# ---------- «תקלה כללית» (stage 4d) ----------

class IncidentIn(BaseModel):
    title: str = Field(..., max_length=200)
    notes: str = Field("", max_length=4000)
    docnos: list[str] = Field(default_factory=list, max_length=500)


class IncidentTicketsIn(BaseModel):
    docnos: list[str] = Field(..., max_length=500)


class IncidentUpdateIn(BaseModel):
    text: str = Field(..., max_length=8000)
    dry_run: bool = True


async def _incident(db: AsyncSession, incident_id: int):
    from app.models.service_calls import SvcIncident
    inc = await db.get(SvcIncident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="התקלה לא נמצאה")
    return inc


async def _manage(db: AsyncSession, me: User) -> None:
    try:
        await incidents.must_manage(db, me)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)


@router.get("/incidents")
async def incident_list(state: Optional[str] = Query(None, pattern="^(open|closed)$"), db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    return {"incidents": await incidents.listing(db, state), "can_manage": await manager.is_manager(db, me)}


@router.post("/incidents")
async def incident_create(request: Request, body: IncidentIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    try:
        inc, res = await incidents.create(db, me, body.title, body.notes, body.docnos)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await log_audit_event(user_id=me.id, user_name=me.username, action="SERVICE_CALLS_INCIDENT", module="service_calls.work", status=200,
                          ip_address=client_ip(request), details={"action": "create", "incident_id": inc.id, "tickets": len(res["added"])})
    return {**await incidents.detail(db, inc), "result": res}


@router.get("/incidents/{incident_id}")
async def incident_get(incident_id: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    return {**await incidents.detail(db, await _incident(db, incident_id)), "can_manage": await manager.is_manager(db, me)}


@router.post("/incidents/{incident_id}/tickets")
async def incident_add(incident_id: int, body: IncidentTicketsIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    inc = await _incident(db, incident_id)
    await _manage(db, me)
    try:
        res = await incidents.add_tickets(db, inc, me, body.docnos)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {**await incidents.detail(db, inc), "result": res}


@router.delete("/incidents/{incident_id}/tickets/{docno}")
async def incident_remove(incident_id: int, docno: str, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    inc = await _incident(db, incident_id)
    await _manage(db, me)
    try:
        await incidents.remove_ticket(db, inc, me, await _get(db, docno))
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await incidents.detail(db, inc)


@router.post("/incidents/{incident_id}/update")
async def incident_update(incident_id: int, request: Request, body: IncidentUpdateIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """dry_run first (what goes to each ticket); then one reply per open ticket through the outbox."""
    inc = await _incident(db, incident_id)
    await _manage(db, me)
    try:
        res = await incidents.post_update(db, inc, me, body.text, body.dry_run)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    if not body.dry_run:
        _queue_push()
        await log_audit_event(user_id=me.id, user_name=me.username, action="SERVICE_CALLS_INCIDENT", module="service_calls.work", status=200,
                              ip_address=client_ip(request), details={"action": "update", "incident_id": inc.id, "sent": res["send"]})
    return res


@router.post("/incidents/{incident_id}/close")
async def incident_close(incident_id: int, request: Request, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    inc = await _incident(db, incident_id)
    await _manage(db, me)
    try:
        await incidents.close(db, inc, me)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await log_audit_event(user_id=me.id, user_name=me.username, action="SERVICE_CALLS_INCIDENT", module="service_calls.work", status=200,
                          ip_address=client_ip(request), details={"action": "close", "incident_id": inc.id})
    return await incidents.detail(db, inc)


# ---------- «התקשרות» from a ticket through the PBX (owner 2026-11-21) ----------

class TicketDialIn(BaseModel):
    which: str = Field("contact", pattern="^(contact|employee_work|employee_mobile)$")
    device: Optional[str] = Field(None, max_length=64)


_PHONE_LABEL = re.compile(r"טלפון|נייד|פלאפון|סלולרי|phone|mobile|cell", re.I)
_PHONE_VALUE = re.compile(r"\+?[\d\-\s().]{7,20}")


def _phone_digits(n: str) -> str:
    d = re.sub(r"\D", "", n or "")
    return "0" + d[3:] if d.startswith("972") else d


async def _contact_phones(db: AsyncSession, t) -> list[dict]:
    """Every phone of the ticket's contact (owner 2026-11-28 — the ticket page shows them all): the employee's mobile first
    (owner 2026-11-25), the ticket's PHONENUM, the work phone, then the company's own visible «טלפון» fields of «עובדים»;
    the same number once. Only the ticket's own records — these are also the only numbers «התקשרות» may dial."""
    from app.services.employee_fields import normalize_settings, phone_text
    out, seen = [], set()

    def add(which: str, label: str, number) -> None:
        n = phone_text(number).strip() if number not in (None, "") else ""
        d = _phone_digits(n)
        if n and len(d) >= 3 and d not in seen:
            seen.add(d)
            out.append({"which": which, "label": label, "number": n})

    emp = await db.get(Employee, t.employee_id) if t.employee_id else None
    fields = []
    if emp is not None:
        co = await db.get(Company, emp.company_id)
        # a «טלפון» field, or (old v1 fields are «text») one named like a phone whose value looks like a number
        fields = [f for f in normalize_settings(co.employee_settings if co else None)["fields"]
                  if not f["builtin"] and f.get("visible", True) and (f["type"] == "phone" or _PHONE_LABEL.search(f["label"] or ""))]
        add("employee_mobile", "נייד (עובדים)", emp.mobile_phone)
    add("contact", "איש הקשר בקריאה", t.contact_phone)
    if emp is not None:
        add("employee_work", "טלפון בעבודה (עובדים)", emp.work_phone)
        extra = emp.extra_data or {}
        for f in fields:
            v = extra.get(f["key"])
            if f["type"] == "phone" or (isinstance(v, (str, int)) and _PHONE_VALUE.fullmatch(str(v).strip())):
                add(f"field:{f['key']}", f"{f['label']} (עובדים)", v)
    return out


async def _ticket_numbers(db: AsyncSession, t) -> dict:
    """The numbers the portal may dial for a ticket — only its own records, never one typed by hand."""
    from app.routers.telephony_dial import dial_number
    return {p["which"]: p["number"] for p in await _contact_phones(db, t) if dial_number(p["number"])}


@router.get("/tickets/{docno}/dial")
async def ticket_dial_options(docno: str, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    """What «התקשרות דרך המרכזייה» may call: the ticket's numbers (labels), and whether I can (module, rights, my number)."""
    from app.dependencies import user_can
    t = await _get(db, docno)
    ok = await svc_calls.telephony_on(db) and bool(me.pbx_extension) and (user_can(me, "telephony.calls_own", "read") or user_can(me, "telephony.calls_all", "read"))
    labels = {p["which"]: p["label"] for p in await _contact_phones(db, t)} if ok else {}
    nums = await _ticket_numbers(db, t) if ok else {}
    return {"can": ok and bool(nums), "numbers": [{"which": k, "label": labels.get(k, k), "number": v} for k, v in nums.items()]}


@router.post("/tickets/{docno}/dial")
async def ticket_dial(docno: str, body: TicketDialIn, request: Request, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    """The PBX rings my phone, then dials the ticket's contact (helper ≥ 9) — the same rules and audit as «התקשרות» in the journal."""
    from app.dependencies import user_can
    from app.routers.telephony_dial import originate
    if not await svc_calls.telephony_on(db):
        raise HTTPException(status_code=409, detail="המודול «טלפוניה» כבוי")
    if not (user_can(me, "telephony.calls_own", "read") or user_can(me, "telephony.calls_all", "read")):
        raise HTTPException(status_code=403, detail="התקשרות דרך המרכזייה — למי שיש לו «יומן השיחות שלי» או «יומן כל השיחות»")
    t = await _get(db, docno)
    number = (await _ticket_numbers(db, t)).get(body.which)
    if not number:
        raise HTTPException(status_code=422, detail="אין לקריאה מספר כזה שאפשר להתקשר אליו")
    res = await originate(db, me, number, body.device, client_ip(request), target_id=t.docno, extra={"source": "service_calls", "which": body.which})
    db.add(SvcEvent(ticket_id=t.id, kind="call_dialed", source="portal", user_id=me.id, at=datetime.now(timezone.utc), data={"which": body.which}))
    await db.commit()
    return res


# ---------- the lab's intake receipt (stage 5a-2, CONCEPT.md §6.3) ----------

def _qr_data_url(url: str) -> str:
    """A PNG data URL of a portal link (http or https) — for the printed receipt only."""
    import base64
    import io

    import qrcode
    from qrcode.constants import ERROR_CORRECT_M
    q = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=6, border=2)
    q.add_data(url)
    q.make(fit=True)
    buf = io.BytesIO()
    q.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


@router.get("/lab/{job_id}/receipt")
async def lab_receipt(job_id: int, request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(work_read)):
    """«קבלה למעבדה» to print: the ticket number, the customer, the device, what came with it, the date, a QR link to the ticket.
    Never a contact's name / phone and never an internal note (§6.3)."""
    from app.services.portal_address import browser_base
    j = await db.get(SvcLabJob, job_id)
    if j is None:
        raise HTTPException(status_code=404, detail="העבודה לא נמצאה")
    t = await db.get(SvcTicket, j.ticket_id)
    a = await db.get(SvcAsset, j.asset_id) if j.asset_id else None
    co = await db.get(Company, t.company_id) if t.company_id else None
    company = co.name if co else t.cust_des
    base = (await browser_base(db, request)).rstrip("/")
    link = f"{base}/service-calls?t={t.docno}"
    names = await _names(db)
    return {"docno": t.docno, "company": company, "details": t.details, "received_at": _iso(j.received_at), "received_by": names.get(j.received_by),
            "device": {"kind": a.kind, "model": a.model, "serial": a.serial, "name": a.name} if a else None,
            "received_items": j.received_items, "condition": j.condition, "complaint": j.complaint, "how_arrived": j.how_arrived,
            "link": link, "qr": _qr_data_url(link)}


# ---------- followers and mentions (stage 5a-3) ----------

async def _team_card(db: AsyncSession, t, me: User) -> dict:
    from app.services.service_calls import mentions
    await mentions.touch(db, t, me)            # a follower opened the card: what he saw is not new any more
    return await mentions.card(db, t, me)


class FollowIn(BaseModel):
    on: bool = True
    user_id: Optional[str] = Field(None, max_length=64)


@router.post("/tickets/{docno}/follow")
async def ticket_follow(docno: str, body: FollowIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    from app.services.service_calls import mentions
    t = await _get(db, docno)
    try:
        await mentions.follow(db, t, me, body.on, body.user_id)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


class AnswerIn(BaseModel):
    text: str = Field(..., max_length=8000)


@router.post("/mentions/{mention_id}/answer")
async def mention_answer(mention_id: int, body: AnswerIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    from app.services.service_calls import mentions
    try:
        t = await mentions.answer(db, mention_id, me, body.text)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(t.docno, db, me)


@router.post("/mentions/{mention_id}/seen")
async def mention_seen(mention_id: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    from app.services.service_calls import mentions
    try:
        t = await mentions.seen(db, mention_id, me)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(t.docno, db, me)


# ---------- «תוויות» and «מועד יעד» (stage 5a-5) ----------

class TagsIn(BaseModel):
    add: list[str] = Field(default_factory=list, max_length=10)
    remove: list[str] = Field(default_factory=list, max_length=10)


@router.put("/tickets/{docno}/tags")
async def ticket_tags(docno: str, body: TagsIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    try:
        await svc_labels.set_tags(db, t, me, body.add, body.remove)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


class DueIn(BaseModel):
    due_at: Optional[datetime] = None


@router.put("/tickets/{docno}/due")
async def ticket_due(docno: str, body: DueIn, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    due = body.due_at.replace(tzinfo=body.due_at.tzinfo or cfg.TZ) if body.due_at else None
    try:
        await svc_labels.set_due(db, t, me, due)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return await ticket(docno, db, me)


@router.get("/tags")
async def tags_in_use(db: AsyncSession = Depends(get_db), _u: User = Depends(work_read)):
    return {"tags": await svc_labels.popular(db)}


# ---------- files (stage 5b-1): internal ticket files, the quote's PDF / approval, signed agreements — never to Priority ----------

async def _upload_bytes(file: UploadFile) -> tuple[str, bytes]:
    try:
        data = await file.read(svc_files.MAX_BYTES + 1)
    finally:
        await file.close()
    return file.filename or "", data


async def _file_audit(request: Request, user: User, action: str, f) -> None:
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="service_calls", status=200,
                          ip_address=client_ip(request),
                          details={"file_id": f.id, "kind": f.kind, "name": f.filename, "size": f.size, "ticket_id": f.ticket_id,
                                   "quote_id": f.quote_id, "agreement_id": f.agreement_id, "visit_id": f.visit_id})


@router.post("/tickets/{docno}/files")
async def ticket_file_upload(docno: str, request: Request, file: UploadFile = File(...), db: AsyncSession = Depends(get_db),
                             me: User = Depends(work_write)):
    """An internal file of the ticket («עבודה פנימית») — stays in the portal, like an internal note."""
    t = await _get(db, docno)
    name, data = await _upload_bytes(file)
    try:
        f = await svc_files.save(db, me, "internal", name, data, ticket_id=t.id)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await _file_audit(request, me, "SERVICE_CALLS_FILE", f)
    return await ticket(docno, db, me)


@router.post("/quotes/{quote_id}/files")
async def quote_file_upload(quote_id: int, request: Request, kind: str = Form(...), file: UploadFile = File(...),
                            db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    """The quote's PDF made in Priority («quote», step «נשלחה») or the customer's approval («quote_ok», step «אושרה»)."""
    q = await db.get(SvcQuote, quote_id)
    if q is None:
        raise HTTPException(status_code=404, detail="ההצעה לא נמצאה")
    await _need_on(db, me, "quote", q.ticket_id, also="lab")
    if kind not in ("quote", "quote_ok"):
        raise HTTPException(status_code=422, detail="סוג קובץ לא מוכר")
    name, data = await _upload_bytes(file)
    try:
        f = await svc_files.save(db, me, kind, name, data, ticket_id=q.ticket_id, quote_id=q.id)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await _file_audit(request, me, "SERVICE_CALLS_FILE", f)
    t = await db.get(SvcTicket, q.ticket_id)
    return await ticket(t.docno, db, me)


@router.post("/visits/{vid}/files")
async def visit_file_upload(vid: int, request: Request, file: UploadFile = File(...), db: AsyncSession = Depends(get_db),
                            me: User = Depends(work_write)):
    """«תעודת משלוח חתומה» (owner 2026-11-24): the signed delivery note of a visit — its technician (the ticket is his once he was chosen
    to go out), the ticket's owner, or «יציאות לשטח» in writing. Stays in the portal (never to Priority or the customer)."""
    v = await db.get(SvcVisit, vid)
    if v is None:
        raise HTTPException(status_code=404, detail="הביקור לא נמצא")
    t = await db.get(SvcTicket, v.ticket_id)
    if v.technician_id is None or v.status not in ("planned", "done"):
        raise HTTPException(status_code=409, detail="תעודת משלוח — אחרי שנבחר הטכנאי שיוצא")
    if not _upload_ok(v, t.owner_id, me, await field_can(db, me, "write")):
        raise HTTPException(status_code=403, detail="תעודת משלוח — הטכנאי של היציאה, המטפל בקריאה או בהרשאה «יציאות לשטח»")
    name, data = await _upload_bytes(file)
    try:
        f = await svc_files.save(db, me, "delivery", name, data, ticket_id=t.id, visit_id=v.id)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await _file_audit(request, me, "SERVICE_CALLS_FILE", f)
    return await _visit_full(db, v, me, await _visit_can_edit(db, v, t, me))


@router.post("/agreements/{agreement_id}/files")
async def agreement_file_upload(agreement_id: int, request: Request, file: UploadFile = File(...), db: AsyncSession = Depends(get_db),
                                user: User = Depends(agreements_write)):
    ag = await _agreement(db, agreement_id)
    name, data = await _upload_bytes(file)
    try:
        f = await svc_files.save(db, user, "agreement", name, data, agreement_id=ag.id)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await _file_audit(request, user, "SERVICE_CALLS_FILE", f)
    return await agreements_list(None, db, user)


async def _file_for(db: AsyncSession, file_id: int, user: User, write: bool):
    """The file and whether this user may act on it: a ticket's file under «service_calls.work», an agreement under
    «service_calls.agreements»; removing a ticket's file — its uploader or the manager. 404 for a hidden file or no right."""
    from app.dependencies import user_can
    from app.models.service_calls import SvcFile
    f = await db.get(SvcFile, file_id)
    if f is None or f.removed_at is not None:
        raise HTTPException(status_code=404, detail="הקובץ לא נמצא")
    level = "write" if write else "read"
    if f.kind == "task":                     # a task's file (owner 2026-11-28): whoever may open the task; removing — its uploader / a manager
        from app.services.service_calls import task_more, tasks as task_center
        try:
            k, kt = await task_center.get(db, f.task_id)
        except actions.ActionError:
            raise HTTPException(status_code=404, detail="הקובץ לא נמצא")
        if not await task_more.can_see(db, k, kt, user):
            raise HTTPException(status_code=404, detail="הקובץ לא נמצא")
        if write and f.uploaded_by != user.id and not await manager.is_manager(db, user):
            raise HTTPException(status_code=403, detail="רק מי שהעלה את הקובץ או המנהל התורן")
        return f
    if f.kind == "agreement":
        if not user_can(user, "service_calls.agreements", level):
            raise HTTPException(status_code=404, detail="הקובץ לא נמצא")
    else:
        if not user_can(user, "service_calls.work", level):
            raise HTTPException(status_code=404, detail="הקובץ לא נמצא")
        if write and f.kind == "reply":
            raise HTTPException(status_code=409, detail="קובץ שצורף לתשובה ללקוח נשאר בשיחה — לפני השליחה ל-Priority: «ביטול» בעדכונים ל-Priority")
        if write and f.uploaded_by != user.id and not await manager.is_manager(db, user):
            raise HTTPException(status_code=403, detail="רק מי שהעלה את הקובץ או המנהל התורן")
    return f


# ---------- the attachments of a ticket in Priority (owner 2026-11-22): the list comes with the body; a file is read when opened ----------

def _queue_files() -> None:
    try:
        from app.tasks.service_calls_tasks import service_calls_fetch_files
        service_calls_fetch_files.delay()
    except Exception:   # noqa: BLE001 — no broker: the next tick fetches it
        pass


async def _prio_file(db: AsyncSession, file_id: int, docno: Optional[str] = None):
    from app.models.service_calls import SvcPrioFile
    f = await db.get(SvcPrioFile, file_id)
    t = await db.get(SvcTicket, f.ticket_id) if f is not None else None
    if f is None or t is None or f.gone_at is not None or (docno is not None and t.docno != docno):
        raise HTTPException(status_code=404, detail="הקובץ לא נמצא")
    return f, t


@router.post("/tickets/{docno}/prio-files/{file_id}/fetch")
async def prio_file_fetch(docno: str, file_id: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    """Open a Priority attachment: ready → download it; otherwise the worker reads it from Priority (one counted call) — ask again."""
    f, _ = await _prio_file(db, file_id, docno)
    if await prio_files.request(db, f):
        _queue_files()
    return {**prio_files.row(f), "ready": prio_files.ready(f)}


@router.get("/prio-files/{file_id}")
async def prio_file_download(file_id: int, db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    from urllib.parse import quote as _q
    from fastapi.responses import FileResponse
    f, _ = await _prio_file(db, file_id)
    if not prio_files.ready(f):
        raise HTTPException(status_code=409, detail="הקובץ עוד לא הורד מ-Priority")
    name = svc_files.clean_name(f.name)
    return FileResponse(svc_files.STORE / f.stored, media_type=f.mime or "application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename=file.{svc_files.ext_of(name) or 'bin'}; filename*=UTF-8''{_q(name)}",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.get("/files/{file_id}")
async def file_download(file_id: int, db: AsyncSession = Depends(get_db), me: User = Depends(get_current_user)):
    from urllib.parse import quote as _q
    from fastapi.responses import FileResponse
    f = await _file_for(db, file_id, me, write=False)
    path = svc_files.path_of(f)
    if not path.exists():
        raise HTTPException(status_code=404, detail="הקובץ לא נמצא בשרת")
    return FileResponse(path, media_type=f.mime, headers={
        "Content-Disposition": f"attachment; filename=file.{svc_files.ext_of(f.filename)}; filename*=UTF-8''{_q(f.filename)}",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.delete("/files/{file_id}")
async def file_remove(file_id: int, request: Request, db: AsyncSession = Depends(get_db), me: User = Depends(get_current_user)):
    f = await _file_for(db, file_id, me, write=True)
    await svc_files.remove(db, me, f)
    await _file_audit(request, me, "SERVICE_CALLS_FILE_REMOVE", f)
    return {"ok": True}


# ---------- Claude for a ticket (stage 5c-2, an option — off by default): suggestions only, nothing stored or sent ----------

class AssistIn(BaseModel):
    instruction: str = Field("", max_length=500)


@router.post("/tickets/{docno}/assist/{kind}")
async def ticket_assist(docno: str, kind: str, request: Request, body: AssistIn = Body(default_factory=AssistIn),
                        db: AsyncSession = Depends(get_db), me: User = Depends(work_read)):
    """«סיכום» / «טיוטת תשובה» (only who may write) / «פתרונות דומים». The text leaves scrubbed; the result is only shown."""
    from app.dependencies import user_can
    if kind == "draft" and not user_can(me, "service_calls.work", "write"):
        raise HTTPException(status_code=403, detail="טיוטת תשובה — רק למי שעובד על קריאות")
    t = await _get(db, docno)
    try:
        out = await svc_assist.run(db, t, kind, body.instruction)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await log_audit_event(user_id=me.id, user_name=me.username, action="SERVICE_CALLS_AI", module="service_calls", status=200,
                          ip_address=client_ip(request), details={"docno": t.docno, "kind": kind, "model": out.get("model"), "usage": out.get("usage")})
    return out


# ---------- «עדכון ללקוח» and the survey link (stage 5c-3, options — off by default): by hand, e-mail, owner / manager ----------

class NoticeIn(BaseModel):
    subject: str = Field(..., max_length=svc_notices.SUBJECT_MAX)
    body: str = Field(..., max_length=svc_notices.BODY_MAX)
    survey: bool = False


@router.get("/tickets/{docno}/notice")
async def ticket_notice_preview(docno: str, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    return await svc_notices.preview(db, await _get(db, docno), me)


@router.post("/tickets/{docno}/notice")
async def ticket_notice_send(docno: str, body: NoticeIn, request: Request, db: AsyncSession = Depends(get_db), me: User = Depends(work_write)):
    t = await _get(db, docno)
    try:
        n = await svc_notices.send(db, t, me, body.subject, body.body, body.survey)
    except actions.ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await log_audit_event(user_id=me.id, user_name=me.username, action="SERVICE_CALLS_NOTICE", module="service_calls",
                          status=200 if n.state == "sent" else 502, ip_address=client_ip(request),
                          details={"docno": t.docno, "to": n.to_email, "survey": bool(n.survey_id), "state": n.state})
    return await ticket(docno, db, me)
