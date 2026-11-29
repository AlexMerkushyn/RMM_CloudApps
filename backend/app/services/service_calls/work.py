"""
Everyday work around a ticket (stage 2c): reply templates (Т30), tasks inside a ticket (Т15) and «היום שלי» (Т24).
A template is only text the technician sees and edits before «שליחה ללקוח» — nothing is sent by itself.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcEvent, SvcTask, SvcTicket, SvcTimeEntry, SvcVisit
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import ActionError

_VAR = re.compile(r"\{(\w+)\}")


def render(body: str, t: SvcTicket, company: Optional[str], user: User) -> str:
    values = {"customer": company or t.cust_des or "", "contact": t.contact_name or "", "docno": t.docno, "details": t.details or "",
              "technician": user.full_name or user.username}
    return _VAR.sub(lambda m: values.get(m.group(1), m.group(0)), body or "")


def check_template(title: str, body: str) -> None:
    if not (title or "").strip() or not (body or "").strip():
        raise ActionError(422, "שם ותוכן — חובה")
    bad = sorted({v for v in _VAR.findall(body) if v not in cfg.TEMPLATE_VARS})
    if bad:
        raise ActionError(422, "משתנה לא מוכר: " + ", ".join("{" + b + "}" for b in bad))


def _event(db: AsyncSession, ticket_id: int, user: User, kind: str, data: dict) -> None:
    db.add(SvcEvent(ticket_id=ticket_id, kind=kind, source="portal", user_id=user.id, data=data, at=datetime.now(timezone.utc)))


async def add_task(db: AsyncSession, t: SvcTicket, user: User, title: str, assignee: Optional[User], due_at: Optional[datetime], required: bool,
                   description: Optional[str] = None, priority: str = "normal", due_mode: str = "by") -> SvcTask:
    """A task of the ticket — on the card it may go right away to anyone of the portal (owner 2026-11-28), with a description."""
    from app.services.service_calls import tasks as task_center
    title = (title or "").strip()
    if not title:
        raise ActionError(422, "מה המשימה?")
    if assignee is not None and not assignee.is_active:
        raise ActionError(422, "המשתמש לא פעיל")
    if priority not in task_center.PRIORITIES:
        raise ActionError(422, "עדיפות לא מוכרת")
    text = (description or "").strip()[:task_center.TEXT_MAX] or None
    task = SvcTask(ticket_id=t.id, company_id=t.company_id, title=title[:300], description=text, priority=priority,
                   assignee_id=assignee.id if assignee else None, due_at=due_at, required=bool(required), created_by=user.id,
                   due_mode=task_center.check_mode(due_mode, due_at))
    db.add(task)
    await db.flush()
    await task_center.fixed_popup(db, task, user)
    _event(db, t.id, user, "task_add", {"title": title[:120], **({"to": assignee.username} if assignee else {}), **({"required": True} if required else {})})
    task_center.history(db, task, user, "נוצרה בקריאה" + (f" ונמסרה ל{assignee.full_name or assignee.username}" if assignee else ""))
    await db.commit()
    return task


async def set_done(db: AsyncSession, task: SvcTask, user: User, done: bool) -> SvcTask:
    """The ticket's task list: ✓ = «טופל» (the archive of «משימות»), un-✓ = «פתיחה מחדש»."""
    if done:
        task.done_at, task.done_by, task.done_by_id, task.outcome = datetime.now(timezone.utc), user.username, user.id, "done"
    else:
        task.done_at = task.done_by = task.done_by_id = task.outcome = task.resolution = None
    _event(db, task.ticket_id, user, "task_done" if done else "task_undone", {"title": task.title[:120]})
    await db.commit()
    return task


async def remove_task(db: AsyncSession, task: SvcTask, user: User) -> None:
    """«הסרה» in a ticket = «ביטול» — tasks are never deleted (owner 2026-11-28): the archive keeps it as cancelled."""
    from app.dependencies import user_can
    if user.id not in (task.created_by, task.assignee_id) and not user_can(user, "service_calls.assign", "write"):
        raise ActionError(403, "רק מי שיצר את המשימה או מי שהיא שלו")
    if task.done_at:
        raise ActionError(409, "המשימה כבר בארכיון")
    task.done_at, task.done_by, task.done_by_id, task.outcome = datetime.now(timezone.utc), user.username, user.id, "cancelled"
    _event(db, task.ticket_id, user, "task_cancel", {"title": task.title[:120]})
    await db.commit()


async def open_required(db: AsyncSession, ticket_id: int) -> Optional[SvcTask]:
    return (await db.execute(select(SvcTask).where(SvcTask.ticket_id == ticket_id, SvcTask.required.is_(True), SvcTask.done_at.is_(None)))).scalars().first()


async def my_day(db: AsyncSession, user: User) -> dict:
    from app.services.service_calls.routes import today_il
    from app.services.service_calls.timer import minutes
    now = datetime.now(timezone.utc)
    start = datetime.combine(today_il(), datetime.min.time(), cfg.TZ)
    entries = (await db.execute(select(SvcTimeEntry, SvcTicket).join(SvcTicket, SvcTicket.id == SvcTimeEntry.ticket_id)
                                .where(SvcTimeEntry.user_id == user.id, (SvcTimeEntry.ended_at.is_(None)) | (SvcTimeEntry.ended_at >= start))
                                .order_by(SvcTimeEntry.started_at))).all()
    time_rows, total, prev_end, gaps = [], 0, None, []
    for e, t in entries:
        m = max(0, int(((e.ended_at or now) - max(e.started_at, start)).total_seconds() // 60))
        total += m
        if prev_end and e.started_at > prev_end and (e.started_at - prev_end).total_seconds() >= 30 * 60:
            gaps.append({"from": prev_end.isoformat(), "to": e.started_at.isoformat(), "minutes": int((e.started_at - prev_end).total_seconds() // 60)})
        prev_end = max(prev_end or e.ended_at or now, e.ended_at or now)
        time_rows.append({"id": e.id, "docno": t.docno, "details": t.details, "started_at": e.started_at.isoformat(),
                          "ended_at": e.ended_at.isoformat() if e.ended_at else None, "minutes": minutes(e), "kind_label": cfg.WORK_KINDS.get(e.kind, e.kind),
                          "description": e.description, "running": e.ended_at is None})
    tickets = (await db.execute(select(SvcTicket).where(or_(SvcTicket.owner_id == user.id, SvcTicket.helpers.contains([str(user.id)])),   # + «טכנאים נוספים»
                                                        SvcTicket.prio_active.is_(True),
                                                        SvcTicket.state.notin_(("closed", "final", "cancelled"))).order_by(SvcTicket.vip.desc(), SvcTicket.started_at))).scalars().all()
    from app.services.service_calls import tasks as task_center
    my_tasks = await task_center.my_open(db, user)       # «המשימות שלי» (owner 2026-11-28): assigned, of my tickets, the manager's
    visits = (await db.execute(select(SvcVisit, SvcTicket).join(SvcTicket, SvcTicket.id == SvcVisit.ticket_id)
                               .where(SvcVisit.technician_id == user.id, SvcVisit.trip_date == today_il()).order_by(SvcVisit.order_no))).all()
    return {
        "day": today_il().isoformat(), "total_min": total, "time": time_rows, "gaps": gaps, "close_codes": cfg.CLOSE_CODES,
        "tickets": [{"docno": t.docno, "details": t.details, "company": t.cust_des, "state": t.state, "state_label": cfg.label_of(t),
                     "vip": t.vip, "replied": bool(t.last_customer_at and (not t.last_tech_at or t.last_customer_at > t.last_tech_at)),
                     "follow_up_at": t.follow_up_at.isoformat() if t.follow_up_at else None} for t in tickets],
        "tasks": [{**k, "docno": k["ticket"]["docno"] if k["ticket"] else None} for k in my_tasks],
        "visits": [{"id": v.id, "docno": t.docno, "address": v.address, "order_no": v.order_no, "status": v.status,
                    "outcome_label": cfg.VISIT_OUTCOMES.get(v.outcome or "")} for v, t in visits],
    }
