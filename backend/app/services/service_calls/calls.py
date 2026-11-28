"""
Calls of the company PBX in «קריאות שירות» (CONCEPT.md §10 / §17 stage 4, Т31; stage 4a). Reads only the portal's own journal
`pbx_calls` — never the PBX, never a write to it (no click-to-call from a ticket: that is the owner's separate decision).

* Who sees a call is exactly «טלפוניה»'s rule: `telephony.calls_all`, or `telephony.calls_own` and the call is on my internal
  number (`visible_cond`). A number of the caller never opens tickets by itself (Т31) — the card of a call lists the open tickets
  only to who works on tickets, and only of the call's company / of a ticket whose contact has that number.
* «שיחות» in the card: calls a person tied to the ticket (`svc_call_links`) and suggestions — calls of the ticket's contact number
  (the ticket's phone, the employee's phones) since a day before the ticket opened. Tying one is a person's click.
* A tied answered call becomes «טלפון» time with one click — only by who talked (my number) and never on top of time already
  counted (an entry of mine over the talk = the timer ran: refused), once per call (`svc_time_entries.call_id`).
* A missed call (`pbx.calls.missed_cond`, not called back) whose number is the contact of an open ticket → a task «לחזור» on
  that ticket for its owner, once per call (`svc_tasks.call_id`); it is done by itself when somebody calls back (`callback_at`).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.employee import Employee
from app.models.pbx import PbxCall
from app.models.service_calls import SvcCallLink, SvcEvent, SvcTask, SvcTicket, SvcTimeEntry
from app.models.user import User
from app.services.pbx import calls as pbx_calls
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import CLOSED, ActionError

SUGGEST_MAX = 20
MISSED_WINDOW = timedelta(days=2)
DISPOSITION = {"answered": "נענתה", "missed": "לא נענתה", "busy": "תפוס", "failed": "נכשלה", "shidurit": "שידורית", "ai": "עוזר קולי"}


def can_see_any(user: User) -> bool:
    from app.dependencies import user_can
    return user_can(user, "telephony.calls_all", "read") or (user_can(user, "telephony.calls_own", "read") and bool(user.pbx_extension))


def visible_cond(user: User):
    """None = this user sees no call at all."""
    from app.dependencies import user_can
    if user_can(user, "telephony.calls_all", "read"):
        return PbxCall.id.isnot(None)
    if user_can(user, "telephony.calls_own", "read") and user.pbx_extension:
        ext = user.pbx_extension
        return or_(PbxCall.ext == ext, PbxCall.rang_exts.contains([ext]))
    return None


async def telephony_on(db: AsyncSession) -> bool:
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    return module_enabled(await get_module_settings(db), "telephony")


async def contact_keys(db: AsyncSession, t: SvcTicket) -> set[str]:
    keys = {pbx_calls.number_key(t.contact_phone)} if t.contact_phone else set()
    if t.employee_id:
        emp = await db.get(Employee, t.employee_id)
        if emp is not None:
            keys |= {pbx_calls.number_key(emp.work_phone), pbx_calls.number_key(emp.mobile_phone)}
    return {k for k in keys if k}


def row(c: PbxCall, linked: bool = False) -> dict:
    return {"id": str(c.id), "direction": c.direction, "started_at": c.started_at.isoformat() if c.started_at else None,
            "answered_at": c.answered_at.isoformat() if c.answered_at else None, "duration_s": c.duration_s, "number": c.external_number,
            "ext": c.ext, "disposition": c.disposition, "disposition_label": DISPOSITION.get(c.disposition or "", c.disposition),
            "callback_at": c.callback_at.isoformat() if c.callback_at else None, "linked": linked}


async def card(db: AsyncSession, t: SvcTicket, user: User) -> Optional[dict]:
    """The card's «שיחות»: None when the telephony module is off or the person sees no calls."""
    if not await telephony_on(db):
        return None
    vis = visible_cond(user)
    if vis is None:
        return None
    links = (await db.execute(select(SvcCallLink.call_id).where(SvcCallLink.ticket_id == t.id))).scalars().all()
    linked = (await db.execute(select(PbxCall).where(PbxCall.id.in_(links), vis).order_by(PbxCall.started_at.desc()))).scalars().all() if links else []
    keys = await contact_keys(db, t)
    suggested = []
    if keys and t.started_at:
        suggested = (await db.execute(select(PbxCall).where(vis, PbxCall.number_key.in_(keys), PbxCall.id.not_in(links) if links else True,
                                                            PbxCall.started_at >= t.started_at - timedelta(days=1))
                                      .order_by(PbxCall.started_at.desc()).limit(SUGGEST_MAX))).scalars().all()
    timed = set((await db.execute(select(SvcTimeEntry.call_id).where(SvcTimeEntry.ticket_id == t.id, SvcTimeEntry.call_id.isnot(None)))).scalars())
    return {"linked": [{**row(c, True), "timed": c.id in timed, "mine": bool(user.pbx_extension and c.ext == user.pbx_extension)} for c in linked],
            "suggested": [row(c) for c in suggested], "hidden": len(links) - len(linked)}


async def visible_call(db: AsyncSession, call_id, user: User) -> PbxCall:
    vis = visible_cond(user)
    c = (await db.execute(select(PbxCall).where(PbxCall.id == call_id, vis))).scalars().first() if vis is not None else None
    if c is None:
        raise ActionError(404, "השיחה לא נמצאה")
    return c


async def link(db: AsyncSession, t: SvcTicket, c: PbxCall, user: User) -> None:
    exists = (await db.execute(select(SvcCallLink.id).where(SvcCallLink.ticket_id == t.id, SvcCallLink.call_id == c.id))).scalar()
    if exists:
        raise ActionError(409, "השיחה כבר מקושרת לקריאה")
    db.add(SvcCallLink(ticket_id=t.id, call_id=c.id, user_id=user.id))
    db.add(SvcEvent(ticket_id=t.id, kind="call_linked", source="portal", user_id=user.id, at=datetime.now(timezone.utc),
                    data={"direction": c.direction, "at": c.started_at.isoformat() if c.started_at else None, "duration_s": c.duration_s}))
    await db.commit()


async def unlink(db: AsyncSession, t: SvcTicket, c: PbxCall, user: User) -> None:
    ln = (await db.execute(select(SvcCallLink).where(SvcCallLink.ticket_id == t.id, SvcCallLink.call_id == c.id))).scalars().first()
    if ln is None:
        raise ActionError(404, "השיחה לא מקושרת לקריאה")
    if (await db.execute(select(SvcTimeEntry.id).where(SvcTimeEntry.ticket_id == t.id, SvcTimeEntry.call_id == c.id))).scalar():
        raise ActionError(409, "מהשיחה כבר נרשם זמן — קודם מוחקים את רשומת הזמן")
    await db.delete(ln)
    db.add(SvcEvent(ticket_id=t.id, kind="call_unlinked", source="portal", user_id=user.id, at=datetime.now(timezone.utc), data={}))
    await db.commit()


async def to_time(db: AsyncSession, t: SvcTicket, c: PbxCall, user: User) -> SvcTimeEntry:
    """Т31: the talk of a tied call → a «טלפון» entry, never counted twice."""
    if not (await db.execute(select(SvcCallLink.id).where(SvcCallLink.ticket_id == t.id, SvcCallLink.call_id == c.id))).scalar():
        raise ActionError(409, "קודם מקשרים את השיחה לקריאה")
    if not user.pbx_extension or c.ext != user.pbx_extension:
        raise ActionError(403, "רק מי שדיבר בשיחה רושם אותה כזמן שלו")
    if not c.answered_at or not c.duration_s:
        raise ActionError(409, "בשיחה לא היה דיבור")
    if (await db.execute(select(SvcTimeEntry.id).where(SvcTimeEntry.call_id == c.id))).scalar():
        raise ActionError(409, "מהשיחה הזאת כבר נרשם זמן")
    start = c.answered_at
    end = c.ended_at or (start + timedelta(seconds=c.duration_s))
    over = (await db.execute(select(SvcTimeEntry.id).where(SvcTimeEntry.user_id == user.id, SvcTimeEntry.started_at < end,
                                                          or_(SvcTimeEntry.ended_at.is_(None), SvcTimeEntry.ended_at > start)))).scalar()
    if over:
        raise ActionError(409, "בזמן השיחה כבר נספר לך זמן (טיימר או רשומה) — השיחה לא נוספת פעמיים")
    e = SvcTimeEntry(ticket_id=t.id, user_id=user.id, started_at=start, ended_at=end, kind="phone", source="call", call_id=c.id,
                     description="שיחה" + (f" עם {c.external_number}" if c.direction != "internal" and c.external_number else ""))
    db.add(e)
    db.add(SvcEvent(ticket_id=t.id, kind="time_call", source="portal", user_id=user.id, at=datetime.now(timezone.utc),
                    data={"minutes": max(1, round(c.duration_s / 60))}))
    await db.commit()
    return e


async def tickets_for_call(db: AsyncSession, c: PbxCall) -> list[SvcTicket]:
    """Open tickets of the call's company, and open tickets whose contact has the call's number."""
    open_q = and_(SvcTicket.prio_active.is_(True), SvcTicket.state.not_in(CLOSED))
    out: dict = {}
    if c.company_id:
        for t in (await db.execute(select(SvcTicket).where(open_q, SvcTicket.company_id == c.company_id).order_by(SvcTicket.started_at.desc()).limit(30))).scalars():
            out[t.id] = t
    if c.number_key:
        for t in (await db.execute(select(SvcTicket).where(open_q, SvcTicket.contact_phone.isnot(None)).limit(5000))).scalars():
            if t.id not in out and pbx_calls.number_key(t.contact_phone) == c.number_key:
                out[t.id] = t
    return sorted(out.values(), key=lambda t: t.started_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)


async def missed_tasks(db: AsyncSession, now: Optional[datetime] = None, only: Optional[list[int]] = None) -> dict:
    """The tick: «לחזור» tasks for missed calls of an open ticket's contact; done when somebody called back.
    `only` (tests): these ticket ids — never the server's real tickets."""
    now = now or datetime.now(timezone.utc)
    done = 0
    for k, c in (await db.execute(select(SvcTask, PbxCall).join(PbxCall, PbxCall.id == SvcTask.call_id)
                                  .where(SvcTask.done_at.is_(None), PbxCall.callback_at.isnot(None)))).all():
        if only is not None and k.ticket_id not in only:
            continue
        k.done_at, k.done_by = c.callback_at, c.callback_by or "חזרו ללקוח (טלפוניה)"
        done += 1
    missed = (await db.execute(select(PbxCall).where(*pbx_calls.missed_cond(), PbxCall.callback_at.is_(None), PbxCall.number_key.isnot(None),
                                                     PbxCall.started_at >= now - MISSED_WINDOW,
                                                     PbxCall.id.not_in(select(SvcTask.call_id).where(SvcTask.call_id.isnot(None)))))).scalars().all()
    made = 0
    if missed:
        q = select(SvcTicket).where(SvcTicket.prio_active.is_(True), SvcTicket.state.not_in(CLOSED), SvcTicket.contact_phone.isnot(None))
        if only is not None:
            q = q.where(SvcTicket.id.in_(only))
        by_key: dict = {}
        for t in (await db.execute(q)).scalars():
            k = pbx_calls.number_key(t.contact_phone)
            if k:
                by_key.setdefault(k, []).append(t)
        for c in missed:
            tickets = by_key.get(c.number_key) or []
            if len(tickets) != 1:              # none, or several open tickets of that number: no guess (the telephony bell still shows it)
                continue
            t = tickets[0]
            when = c.started_at.astimezone(cfg.TZ).strftime("%d/%m %H:%M")
            db.add(SvcTask(ticket_id=t.id, kind="call", title=f"לחזור ל{t.contact_name or c.external_number or 'לקוח'} — שיחה שלא נענתה {when}",
                           assignee_id=t.owner_id, due_at=now, call_id=c.id))
            db.add(SvcEvent(ticket_id=t.id, kind="call_missed_task", source="system", at=now, data={"at": c.started_at.isoformat()}))
            made += 1
    await db.commit()
    return {"tasks": made, "done": done}
