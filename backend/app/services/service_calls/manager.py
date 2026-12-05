"""
«מנהל תורן» and the manager's tools (CONCEPT.md §12, stage 2b). The manager changes daily and may be any portal user (owner
2026-11-20); a standing one with a «מחליף» is set in the module settings (owner 2026-12-05, `duty_info`): on their day the server lets them do what `service_calls.assign` allows — assign a ticket to anyone, plan trips
for others — without the permission being given to their group. A day's manager is set by someone with
`service_calls.assign`, or by the person themselves («אני מנהל/ת תורן/ית היום») while `svc_settings.duty_self` is on.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import and_, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcDuty, SvcEvent, SvcLabJob, SvcMessage, SvcOutbox, SvcQuote, SvcSettings, SvcTicket, SvcTimeEntry, SvcVisit
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import ActionError, _enqueue, display_name, login_of
from app.services.service_calls.routes import today_il

OPEN_STATES = ("unassigned", "assigned", "in_progress", "waiting", "onsite", "quote", "lab")
UNASSIGNED_DAYS = 30      # «בלי מטפל» counts / lists only tickets opened in the last month (= the bell)


DUTY_SOURCES = {"day": "נקבע ליום הזה", "standing": "מנהל תורן קבוע", "backup": "מחליף — המנהל הקבוע לא במשמרת"}


async def standing(db: AsyncSession) -> dict:
    """`options.duty` (owner 2026-12-05): {"user_id", "backup_id"} — the standing manager and his «מחליף»."""
    srow = await db.get(SvcSettings, 1)
    return cfg.normalize_options(srow.options if srow else None)["duty"]


async def _active(db: AsyncSession, uid: Optional[str]) -> Optional[User]:
    from uuid import UUID
    u = await db.get(User, UUID(uid)) if uid else None
    return u if u is not None and u.is_active else None


async def duty_info(db: AsyncSession, day: Optional[date] = None) -> tuple[Optional[User], Optional[str]]:
    """The manager of `day` and where he comes from (`DUTY_SOURCES`): the one set for the day (`svc_duty`) always wins; else the
    standing «מנהל תורן קבוע» — and today, while he is not on shift (no «התחלת יום» today / after «סיום יום»), his «מחליף» when one
    is set (owner 2026-12-05: «он постоянно начальник смены и только когда его нет — кто-то другой»). Future days: the standing one."""
    day = day or today_il()
    row = await db.get(SvcDuty, day)
    if row is not None:
        u = await db.get(User, row.user_id)
        if u is not None:
            return u, "day"
    st = await standing(db)
    main = await _active(db, st["user_id"])
    if main is None:
        return None, None
    backup = await _active(db, st["backup_id"]) if day == today_il() else None
    if backup is not None:
        from app.models.service_calls import SvcPresence
        from app.services.service_calls import presence
        if not presence.on_shift(await db.get(SvcPresence, main.id)):
            return backup, "backup"
    return main, "standing"


async def duty_of(db: AsyncSession, day: Optional[date] = None) -> Optional[User]:
    return (await duty_info(db, day))[0]


async def is_manager(db: AsyncSession, user: User) -> bool:
    from app.dependencies import user_can
    if user_can(user, "service_calls.assign", "write"):
        return True
    duty = await duty_of(db)
    return bool(duty and duty.id == user.id)


async def can_fix_presence(db: AsyncSession, user: User) -> bool:
    """Someone else's presence («התחלת יום» / the availability / where / «סיום יום»): «שינוי נוכחות של אחרים»
    (`service_calls.presence`, owner 2026-12-04), or a manager (`is_manager` — today's «מנהל תורן» gets it for his day)."""
    from app.dependencies import user_can
    return user_can(user, "service_calls.presence", "write") or await is_manager(db, user)


async def set_duty(db: AsyncSession, actor: User, target: User, day: date, self_allowed: bool) -> SvcDuty:
    from app.dependencies import user_can
    holder = user_can(actor, "service_calls.assign", "write")
    if not holder:
        if target.id != actor.id or not self_allowed:
            raise ActionError(403, "קביעת מנהל תורן — בהרשאה «שיבוץ וניהול» (או «אני מנהל/ת תורן/ית היום» אם מותר בהגדרות)")
        if day != today_il():
            raise ActionError(403, "אפשר להכריז על עצמך רק להיום")
    if day < today_il():
        raise ActionError(422, "התאריך כבר עבר")
    if not target.is_active:
        raise ActionError(422, "המשתמש לא פעיל")
    row = await db.get(SvcDuty, day)
    if row is None:
        row = SvcDuty(day=day, user_id=target.id)
        db.add(row)
    row.user_id, row.set_by, row.set_at = target.id, actor.username, datetime.now(timezone.utc)
    await db.commit()
    return row


async def clear_duty(db: AsyncSession, actor: User, day: date) -> None:
    from app.dependencies import user_can
    row = await db.get(SvcDuty, day)
    if row is None:
        return
    if not user_can(actor, "service_calls.assign", "write") and row.user_id != actor.id:
        raise ActionError(403, "רק בהרשאה «שיבוץ וניהול» או המנהל התורן עצמו")
    await db.delete(row)
    await db.commit()


async def assign(db: AsyncSession, t: SvcTicket, actor: User, version: int, to: User, rules: dict, note: str = ""):
    """The manager gives the ticket to someone (also a ticket somebody else has — a forced transfer), at once."""
    if not await is_manager(db, actor):
        raise ActionError(403, "שיבוץ לאחרים — למנהל התורן או בהרשאה «שיבוץ וניהול»")
    if not to.is_active:
        raise ActionError(422, "המשתמש לא פעיל")
    if t.state in ("closed", "final", "cancelled") or not t.prio_active:
        raise ActionError(409, "הקריאה סגורה")
    before_owner = await db.get(User, t.owner_id) if t.owner_id else None
    new_state = "assigned" if t.state == "unassigned" else t.state
    t_state_before = t.state
    res = await db.execute(update(SvcTicket).where(SvcTicket.id == t.id, SvcTicket.version == version)
                           .values(owner_id=to.id, state=new_state, version=version + 1, updated_at=datetime.now(timezone.utc)))
    if res.rowcount != 1:
        await db.rollback()
        raise ActionError(409, "הקריאה עודכנה בינתיים — הכרטיס רוענן, נסו שוב")
    await db.refresh(t)
    from app.services.service_calls.transfers import cancel_open
    await cancel_open(db, t.id, "המנהל שיבץ את הקריאה")
    if before_owner is not None and before_owner.id != to.id:
        from app.services.service_calls import timer
        await timer.stop(db, before_owner, commit=False, only_ticket=t.id, note="הקריאה הועברה ע״י המנהל")
    call_type = cfg.call_type_for(rules, new_state) if new_state != t_state_before else None
    out = await _enqueue(db, t, actor, call_type, await login_of(db, to.id))
    now = datetime.now(timezone.utc)
    note = (note or "").strip()[:300]
    db.add(SvcEvent(ticket_id=t.id, kind="assigned", source="portal", user_id=actor.id, at=now,
                    data={"before": before_owner.username if before_owner else None, "after": to.username, "to_id": str(to.id),
                          **({"note": note} if note else {})}))
    if note:     # owner 2026-11-22: the note was only in the timeline's small print — it is an internal note of the ticket too
        db.add(SvcMessage(ticket_id=t.id, kind="internal", source="internal", author=display_name(actor), user_id=actor.id, at=now,
                          text=f"שיבוץ ל-{display_name(to)}: {note}"))
    await db.commit()
    return out


ASSIGNED_POPUP_HOURS = 12
# owner 2026-11-24: choosing who goes out on «יציאות לשטח» is an assignment too (routes.plan_trip)
ASSIGN_EVENTS = ("assigned", "trip_assigned")


async def assigned_to(db: AsyncSession, user: User, now: Optional[datetime] = None, hours: int = ASSIGNED_POPUP_HOURS) -> list[dict]:
    """Owner 2026-11-22: who got a ticket gets a pop-up. The manager's «שיבוץ ל…» of the last `hours` to this user by someone else
    (events before `to_id` was kept are matched by the username) that is still his — the browser shows each id once."""
    now = now or datetime.now(timezone.utc)
    rows = (await db.execute(
        select(SvcEvent, SvcTicket).join(SvcTicket, SvcTicket.id == SvcEvent.ticket_id)
        .where(SvcEvent.kind.in_(ASSIGN_EVENTS + ("helper_added",)), SvcEvent.at >= now - timedelta(hours=hours),
               or_(SvcEvent.user_id.is_(None), SvcEvent.user_id != user.id),
               or_(SvcEvent.data["to_id"].astext == str(user.id), SvcEvent.data["after"].astext == user.username),
               # «טכנאים נוספים» (owner 2026-11-29): one added as a helper gets the pop-up too, while he still is one
               or_(and_(SvcEvent.kind.in_(ASSIGN_EVENTS), SvcTicket.owner_id == user.id),
                   and_(SvcEvent.kind == "helper_added", SvcTicket.helpers.contains([str(user.id)]))))
        .order_by(SvcEvent.at.desc()).limit(10))).all()
    if not rows:
        return []
    from app.models.company import Company
    names = {u.id: display_name(u) for u in (await db.execute(select(User).where(User.id.in_({e.user_id for e, _ in rows if e.user_id})))).scalars()}
    companies = {c.id: c.name for c in (await db.execute(select(Company).where(Company.id.in_({t.company_id for _, t in rows if t.company_id})))).scalars()}
    return [{"id": e.id, "docno": t.docno, "details": t.details, "company": companies.get(t.company_id) or t.cust_des, "vip": t.vip,
             "by": names.get(e.user_id), "note": (e.data or {}).get("note"), "at": e.at.isoformat(), "helper": e.kind == "helper_added"} for e, t in rows]


async def wait_returned_for(db: AsyncSession, user: User, now: Optional[datetime] = None, hours: int = ASSIGNED_POPUP_HOURS) -> list[dict]:
    """Owner 2026-12-01: a ticket the portal returned from «ממתינה» to the pool pops up at the manager of the day («אחראי משמרת») —
    today's «מנהל תורן»; while nobody is on duty, everyone `is_manager`. Only while the ticket is still in the pool without an owner."""
    duty = await duty_of(db)
    if not (duty.id == user.id if duty else await is_manager(db, user)):
        return []
    now = now or datetime.now(timezone.utc)
    rows = (await db.execute(
        select(SvcEvent, SvcTicket).join(SvcTicket, SvcTicket.id == SvcEvent.ticket_id)
        .where(SvcEvent.kind == "wait_returned", SvcEvent.at >= now - timedelta(hours=hours), SvcTicket.state == "unassigned",
               SvcTicket.owner_id.is_(None))
        .order_by(SvcEvent.at.desc()).limit(30))).all()
    if not rows:
        return []
    from app.models.company import Company
    companies = {c.id: c.name for c in (await db.execute(select(Company).where(Company.id.in_({t.company_id for _, t in rows if t.company_id})))).scalars()}
    return [{"id": e.id, "docno": t.docno, "details": t.details, "company": companies.get(t.company_id) or t.cust_des, "vip": t.vip,
             "by": None, "note": None, "at": e.at.isoformat(), "helper": False,
             "returned": {k: (e.data or {}).get(k) for k in ("reason_label", "owner", "since", "until", "hours")}} for e, t in rows]


async def dashboard(db: AsyncSession, now: Optional[datetime] = None) -> dict:
    """Our copy only — never a Priority call."""
    now = now or datetime.now(timezone.utc)
    act = SvcTicket.prio_active.is_(True)
    async def cnt(*conds) -> int:
        return (await db.execute(select(func.count()).select_from(SvcTicket).where(act, *conds))).scalar() or 0
    recent = SvcTicket.started_at >= now - timedelta(days=365)
    fresh = SvcTicket.started_at >= now - timedelta(days=UNASSIGNED_DAYS)
    replied = (SvcTicket.last_customer_at.isnot(None)) & or_(SvcTicket.last_tech_at.is_(None), SvcTicket.last_customer_at > SvcTicket.last_tech_at)
    tiles = {
        "open": await cnt(SvcTicket.state.in_(OPEN_STATES)),
        "unassigned": await cnt(SvcTicket.owner_id.is_(None), SvcTicket.state == "unassigned", fresh),
        "vip_unassigned": await cnt(SvcTicket.vip.is_(True), SvcTicket.owner_id.is_(None), SvcTicket.state == "unassigned", fresh),
        "in_progress": await cnt(SvcTicket.state == "in_progress"),
        "replied": await cnt(replied, SvcTicket.owner_id.isnot(None)),
        "follow_up_due": await cnt(SvcTicket.state == "waiting", SvcTicket.follow_up_at <= now),
        "onsite_pool": (await db.execute(select(func.count()).select_from(SvcVisit).where(SvcVisit.status == "pool"))).scalar() or 0,
        "lab": (await db.execute(select(func.count()).select_from(SvcLabJob).where(SvcLabJob.step.not_in(cfg.LAB_DONE)))).scalar() or 0,
        "quotes_open": (await db.execute(select(func.count()).select_from(SvcQuote).where(SvcQuote.step.in_(("prepare", "sent"))))).scalar() or 0,
        "writes_failed": (await db.execute(select(func.count()).select_from(SvcOutbox).where(SvcOutbox.state.in_(("failed", "conflict"))))).scalar() or 0,
    }
    from app.services.service_calls import sla                 # stage 3a: from the status the tick keeps
    srow = await db.get(SvcSettings, 1)
    warn = cfg.normalize_sla(srow.sla if srow else None)["warn_pct"]
    tiles["sla_breached"] = await cnt(sla.queue_cond("breached"))
    tiles["sla_risk"] = await cnt(sla.queue_cond("risk", warn[-1] if warn else 80))
    # load per technician: their open tickets by state, today's minutes, a running timer
    day_start = datetime.combine(today_il(), datetime.min.time(), cfg.TZ)
    users = {u.id: u for u in (await db.execute(select(User).where(User.is_active.is_(True)))).scalars().all()}
    per: dict = {}
    for owner, state, n in (await db.execute(select(SvcTicket.owner_id, SvcTicket.state, func.count()).where(act, SvcTicket.owner_id.isnot(None))
                                             .group_by(SvcTicket.owner_id, SvcTicket.state))).all():
        per.setdefault(owner, {"states": {}, "today_min": 0, "running": None})["states"][state] = n
    for e in (await db.execute(select(SvcTimeEntry).where(or_(SvcTimeEntry.ended_at.is_(None), SvcTimeEntry.ended_at >= day_start)))).scalars().all():
        p = per.setdefault(e.user_id, {"states": {}, "today_min": 0, "running": None})
        start = max(e.started_at, day_start)
        p["today_min"] += max(0, int(((e.ended_at or now) - start).total_seconds() // 60))
        if e.ended_at is None:
            t = await db.get(SvcTicket, e.ticket_id)
            p["running"] = t.docno if t else None
    techs = [{"user_id": str(uid), "name": (users[uid].full_name or users[uid].username), "open": sum(p["states"].values()),
              "states": p["states"], "today_min": p["today_min"], "running": p["running"]} for uid, p in per.items() if uid in users]
    techs.sort(key=lambda x: (-x["open"], x["name"]))
    from app.models.company import Company
    companies = [{"company_id": str(cid) if cid else None, "name": name or cust, "open": n} for cid, name, cust, n in (await db.execute(
        select(SvcTicket.company_id, Company.name, func.min(SvcTicket.cust_des), func.count()).outerjoin(Company, Company.id == SvcTicket.company_id)
        .where(act, SvcTicket.state.in_(OPEN_STATES), recent).group_by(SvcTicket.company_id, Company.name).order_by(func.count().desc()).limit(10))).all()]
    # «דורש החלטה»: VIP without an owner, follow-ups due, failed writes, unassigned for long
    def brief(t: SvcTicket, why: str) -> dict:
        return {"docno": t.docno, "company": t.cust_des, "details": t.details, "vip": t.vip, "why": why,
                "owner": (users[t.owner_id].full_name or users[t.owner_id].username) if t.owner_id in users else None}
    decide = []
    for t in (await db.execute(select(SvcTicket).where(act, SvcTicket.owner_id.is_(None), SvcTicket.state == "unassigned", fresh)
                               .order_by(SvcTicket.vip.desc(), SvcTicket.started_at).limit(15))).scalars().all():
        decide.append(brief(t, "VIP בלי מטפל" if t.vip else "בלי מטפל"))
    for t in (await db.execute(select(SvcTicket).where(act, SvcTicket.state == "waiting", SvcTicket.follow_up_at <= now).limit(10))).scalars().all():
        decide.append(brief(t, "מועד המעקב הגיע"))
    for t in (await db.execute(select(SvcTicket).join(SvcOutbox, SvcOutbox.ticket_id == SvcTicket.id)
                               .where(SvcOutbox.state.in_(("failed", "conflict"))).distinct().limit(10))).scalars().all():
        decide.append(brief(t, "עדכון ל-Priority לא עבר"))
    duty = await duty_of(db)
    from app.services.service_calls import presence
    srow = await db.get(SvcSettings, 1)
    team = await presence.team(db, (srow.onsite_alert_min if srow else 180) or 180, now)
    from app.services.service_calls import rules
    ar = cfg.normalize_auto_rules(srow.auto_rules if srow else None)
    tiles["stale"] = (await db.execute(select(func.count()).select_from(rules.stale_query(now, ar["stale_hours"], ar["vip_factor_pct"]).subquery()))).scalar() or 0
    return {"tiles": tiles, "technicians": techs, "companies": companies, "decide": decide, "presence": team,
            "stale_hours": ar["stale_hours"], "journal": await rules.journal(db, 30),
            "duty": {"user_id": str(duty.id), "name": duty.full_name or duty.username} if duty else None, "day": today_il().isoformat()}


TV_QUEUE = 12
TV_TICKETS = 60           # the open tickets the screen pages through (owner 2026-12-05)
TV_SCAN = 400             # how many open tickets are looked at to choose them
TV_NEW_MIN = 15           # «חדשה» on the screen: opened in the last minutes
TV_WEEK = 7


def _tv_free(t: SvcTicket, now: datetime) -> bool:
    """Nobody took it — of the last `UNASSIGNED_DAYS`, like the «בלי מטפל» tile and the bell."""
    return t.owner_id is None and t.state == "unassigned" and bool(t.started_at and t.started_at >= now - timedelta(days=UNASSIGNED_DAYS))


def _tv_rank(t: SvcTicket, s: Optional[dict], now: datetime) -> int:
    """The screen's order: VIP nobody took, an open SLA breach, nobody took, the customer answered, the rest."""
    free = _tv_free(t, now)
    if free and t.vip:
        return 0
    if s and s.get("open_breach"):
        return 1
    if free:
        return 2
    if t.last_customer_at and (not t.last_tech_at or t.last_customer_at > t.last_tech_at):
        return 3
    return 4


async def tv(db: AsyncSession, now: Optional[datetime] = None) -> dict:
    """«מסך טלוויזיה» (CONCEPT.md §13, screen 01; redesign owner 2026-12-05): the numbers, every open ticket (what needs someone
    first), who is on shift, today's trips, today / the week, the open ones by state — read-only, never a contact's name / phone /
    e-mail / address, never a note; our copy only."""
    from app.models.company import Company
    from app.services.service_calls import sla
    now = now or datetime.now(timezone.utc)
    d = await dashboard(db, now)
    fresh = SvcTicket.started_at >= now - timedelta(days=UNASSIGNED_DAYS)
    queue = [{"docno": t.docno, "company": t.cust_des, "details": (t.details or "")[:80], "vip": t.vip,
              "age_min": int((now - t.started_at).total_seconds() // 60) if t.started_at else None}
             for t in (await db.execute(select(SvcTicket).where(SvcTicket.prio_active.is_(True), SvcTicket.owner_id.is_(None),
                                                                SvcTicket.state == "unassigned", fresh)
                                        .order_by(SvcTicket.vip.desc(), SvcTicket.started_at).limit(TV_QUEUE))).scalars().all()]
    names = {u.id: (u.full_name or u.username) for u in (await db.execute(select(User).where(User.is_active.is_(True)))).scalars()}
    act = and_(SvcTicket.prio_active.is_(True), SvcTicket.state.in_(OPEN_STATES))
    open_rows = (await db.execute(select(SvcTicket, Company.name).outerjoin(Company, Company.id == SvcTicket.company_id).where(act)
                                  .order_by(SvcTicket.started_at.desc().nullslast()).limit(TV_SCAN))).all()
    def order(x) -> tuple:           # the urgent ones — who waits longest first; the rest — the newest first
        r, at = _tv_rank(x[0], x[2], now), (x[0].started_at or now).timestamp()
        return r, at if r < 4 else -at
    ranked = sorted(((t, co, sla.brief(t.sla_status)) for t, co in open_rows), key=order)
    tickets = [{"docno": t.docno, "company": co or t.cust_des, "details": (t.details or "")[:90], "vip": t.vip, "state": t.state,
                "state_label": cfg.label_of(t), "owner": names.get(t.owner_id) if t.owner_id else None,
                "age_min": int((now - t.started_at).total_seconds() // 60) if t.started_at else None,
                "sla": ("breached" if s.get("open_breach") else "risk" if (s.get("pct") or 0) >= 80 else "ok") if s and not s.get("done") else None,
                "replied": bool(t.last_customer_at and (not t.last_tech_at or t.last_customer_at > t.last_tech_at)),
                "new": bool(t.started_at and t.started_at >= now - timedelta(minutes=TV_NEW_MIN)), "free": _tv_free(t, now)}
               for t, co, s in ranked[:TV_TICKETS]]
    states = {s: n for s, n in (await db.execute(select(SvcTicket.state, func.count()).where(act).group_by(SvcTicket.state))).all()}
    # today and the week: opened (STARTDATE) and closed (the closing moment) per local day
    day0 = today_il() - timedelta(days=TV_WEEK - 1)
    start = datetime.combine(day0, datetime.min.time(), cfg.TZ)
    local = lambda col: func.date(func.timezone(str(cfg.TZ), col))       # noqa: E731
    closed_at = func.coalesce(SvcTicket.closed_at, SvcTicket.state_since)
    closed_cond = or_(SvcTicket.prio_active.is_(False), SvcTicket.state.in_(("closed", "final", "cancelled")))
    opened = dict((await db.execute(select(local(SvcTicket.started_at), func.count()).where(SvcTicket.started_at >= start)
                                    .group_by(text("1")))).all())
    closed = dict((await db.execute(select(local(closed_at), func.count()).where(closed_cond, closed_at >= start)
                                    .group_by(text("1")))).all())
    week = [{"day": (day0 + timedelta(days=i)).isoformat(), "opened": opened.get(day0 + timedelta(days=i), 0),
             "closed": closed.get(day0 + timedelta(days=i), 0)} for i in range(TV_WEEK)]
    # today's trips («יציאות לשטח»): who goes to which customer and whether he arrived — never the address or the contact
    visits = [{"technician": names.get(v.technician_id) if v.technician_id else None, "company": co or t.cust_des, "docno": t.docno,
               "window": (v.window or "")[:40] or None, "order": v.order_no, "status": "done" if v.status == "done" or v.left_at else
               "arrived" if v.arrived_at else "planned"}
              for v, t, co in (await db.execute(select(SvcVisit, SvcTicket, Company.name).join(SvcTicket, SvcTicket.id == SvcVisit.ticket_id)
                                                .outerjoin(Company, Company.id == SvcTicket.company_id)
                                                .where(SvcVisit.trip_date == today_il(), SvcVisit.status.in_(("planned", "done")))
                                                .order_by(SvcVisit.technician_id, SvcVisit.order_no.nullslast(), SvcVisit.id).limit(40))).all()]
    work = {x["user_id"]: x for x in d["technicians"]}
    team = [{"name": p["name"], "status": p["status"], "status_label": p["status_label"], "place_label": p["place_label"],
             "since": p["since"], "on_shift": p["on_shift"], "onsite_long": p["onsite_long"],
             "open": work.get(p["user_id"], {}).get("open", 0), "running": work.get(p["user_id"], {}).get("running")} for p in d["presence"]]
    duty, src = await duty_info(db)
    return {"tiles": d["tiles"], "queue": queue, "tickets": tickets, "states": states, "state_labels": cfg.STATES,
            "today": {"opened": week[-1]["opened"], "closed": week[-1]["closed"]}, "week": week, "visits": visits,
            "team": team, "duty": d["duty"]["name"] if d["duty"] else None, "duty_source": src,
            "at": now.isoformat(), "day": d["day"]}
