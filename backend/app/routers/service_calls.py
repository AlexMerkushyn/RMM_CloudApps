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
GET  /service-calls/tickets/{docno}     service_calls.work:read — one ticket with its timeline
"""
from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.company import Company
from app.models.service_calls import SvcEvent, SvcTechnician, SvcTicket
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls import sync
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/service-calls", tags=["service-calls"])
settings_read = check_permission("service_calls.settings", "read")
settings_write = check_permission("service_calls.settings", "write")
work_read = check_permission("service_calls.work", "read")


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
                 **({"monitor_from": str(changes["monitor_from"])} if "monitor_from" in changes else {})})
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
        "state_since": _iso(t.state_since), "owner": owner, "vip": t.vip, "synced_at": _iso(t.synced_at),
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
    page: int = Query(0, ge=0),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    _u: User = Depends(work_read),
):
    conds = [SvcTicket.prio_active.is_(active)]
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


@router.get("/tickets/{docno}")
async def ticket(docno: str, db: AsyncSession = Depends(get_db), _u: User = Depends(work_read)):
    t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno.strip().upper()[:16]))).scalars().first()
    if not t:
        raise HTTPException(status_code=404, detail="הקריאה לא נמצאה")
    company = await db.get(Company, t.company_id) if t.company_id else None
    owner = await db.get(User, t.owner_id) if t.owner_id else None
    tech = (await db.execute(select(User.username).join(SvcTechnician, SvcTechnician.user_id == User.id)
                             .where(SvcTechnician.priority_login == t.prio_technician))).scalar() if t.prio_technician else None
    rules = cfg.normalize_rules((await sync.get_or_create(db)).rules)
    events = (await db.execute(select(SvcEvent).where(SvcEvent.ticket_id == t.id).order_by(SvcEvent.at.desc(), SvcEvent.id.desc()).limit(500))).scalars().all()
    return {
        **_row(t, company.name if company else None, owner.username if owner else None, tech, rules),
        "contact_phone": t.contact_phone, "prio_technicians": t.prio_technicians or [], "prio_opened_by": t.prio_opened_by,
        "call_type": t.call_type, "service_type": t.service_type, "contract_no": t.contract_no, "serial_no": t.serial_no,
        "vip_source": t.vip_source, "version": t.version,
        "events": [{"kind": e.kind, "text": sync.EVENT_TEXT.get(e.kind, e.kind), "source": e.source, "data": e.data or {},
                    "at": _iso(e.at)} for e in events],
    }
