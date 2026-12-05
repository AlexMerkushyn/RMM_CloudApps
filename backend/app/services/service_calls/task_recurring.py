"""«משימות קבועות» (owner 2026-11-28, 2nd round): a task that comes back every day / week / month at a time of day (Israel) —
backups to check, licences to renew, a customer round. The tick (`run`) makes the task once per occurrence (`source_key`
rec:<id>:<the local date>), with the template's title / description / checklist / priority / assignee and a due `due_hours`
after it is made; a missed occurrence (the server was down) is not made twice — the next one is counted from now.
Who may: making one — `service_calls.work` write; changing / stopping — who made it or a manager. Never deleted: «הפסקה»
(`active` false) keeps it and the tasks it made. The feature switch `options.tasks.features.recurring` stops making and editing.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime, time, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.service_calls import SvcTask, SvcTaskRecurrence
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls import tasks
from app.services.service_calls.actions import ActionError

EVERY = {"day": "כל יום", "week": "כל שבוע", "month": "כל חודש"}
DAY_NAMES = ["א׳", "ב׳", "ג׳", "ד׳", "ה׳", "ו׳", "ש׳"]          # 0 = Sunday


def _weekday(d: date) -> int:
    return (d.weekday() + 1) % 7                             # Python Monday = 0 → Sunday = 0


def _fits(r: SvcTaskRecurrence, d: date) -> bool:
    if r.every == "day":
        return not r.weekdays or _weekday(d) in r.weekdays
    if r.every == "week":
        return _weekday(d) in (r.weekdays or [0])
    md = r.month_day or 0
    last = calendar.monthrange(d.year, d.month)[1]
    return d.day == (last if md == 0 else min(md, last))


def next_time(r: SvcTaskRecurrence, after: datetime) -> Optional[datetime]:
    hh, mm = (int(x) for x in r.at_time.split(":"))
    start = after.astimezone(cfg.TZ).date()
    for i in range(0, 400):
        d = start + timedelta(days=i)
        at = datetime.combine(d, time(hh, mm), cfg.TZ)
        if at > after and _fits(r, d):
            return at
    return None


def describe(r: SvcTaskRecurrence) -> str:
    if r.every == "day":
        days = "" if not r.weekdays else " (" + ", ".join(DAY_NAMES[d] for d in sorted(r.weekdays)) + ")"
        return f"כל יום{days} ב-{r.at_time}"
    if r.every == "week":
        return "כל שבוע ביום " + ", ".join(DAY_NAMES[d] for d in sorted(r.weekdays or [0])) + f" ב-{r.at_time}"
    return f"כל חודש ב-{'יום האחרון' if not r.month_day else str(r.month_day) + ' לחודש'} ב-{r.at_time}"


def row(r: SvcTaskRecurrence, names: dict, cname: Optional[str], can: bool) -> dict:
    return {"id": r.id, "title": r.title, "description": r.description, "assignee_id": str(r.assignee_id) if r.assignee_id else None,
            "assignee": names.get(r.assignee_id), "company_id": str(r.company_id) if r.company_id else None, "company": cname,
            "priority": r.priority, "every": r.every, "weekdays": r.weekdays or [], "month_day": r.month_day, "at_time": r.at_time,
            "due_hours": r.due_hours, "checklist": r.checklist or [], "active": r.active, "next_at": tasks._iso(r.next_at),
            "last_at": tasks._iso(r.last_at), "describe": describe(r), "created_by": names.get(r.created_by), "can": can}


async def listing(db: AsyncSession, user: User) -> dict:
    from app.services.service_calls.manager import is_manager
    rows = (await db.execute(select(SvcTaskRecurrence).order_by(SvcTaskRecurrence.active.desc(), SvcTaskRecurrence.title))).scalars().all()
    names = await tasks._names(db, {x for r in rows for x in (r.assignee_id, r.created_by)})
    cos = {c.id: c.name for c in (await db.execute(select(Company).where(Company.id.in_([r.company_id for r in rows if r.company_id] or [None])))).scalars()}
    manager = await is_manager(db, user)
    return {"items": [row(r, names, cos.get(r.company_id), manager or r.created_by == user.id) for r in rows], "every": EVERY, "days": DAY_NAMES}


async def save(db: AsyncSession, user: User, data: dict, rid: Optional[int] = None) -> SvcTaskRecurrence:
    from app.services.service_calls.manager import is_manager
    from app.services.service_calls.task_more import feature
    await feature(db, "recurring")
    r = await db.get(SvcTaskRecurrence, rid) if rid else SvcTaskRecurrence(created_by=user.id)
    if r is None:
        raise ActionError(404, "המשימה הקבועה לא נמצאה")
    if rid and r.created_by != user.id and not await is_manager(db, user):
        raise ActionError(403, "רק מי שיצר אותה או המנהל התורן")
    title, text = tasks._clean(data.get("title") or "", data.get("description"))
    every = data.get("every") or "week"
    if every not in EVERY:
        raise ActionError(422, "באיזו תדירות?")
    days = sorted({int(d) for d in (data.get("weekdays") or []) if str(d).isdigit() and 0 <= int(d) <= 6})
    if every == "week" and not days:
        raise ActionError(422, "באילו ימים בשבוע?")
    md = data.get("month_day")
    md = int(md) if md not in (None, "") else 1
    if every == "month" and not 0 <= md <= 28:
        raise ActionError(422, "יום בחודש: 1–28, או «היום האחרון»")
    at = str(data.get("at_time") or "08:00")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
        raise ActionError(422, "שעה לא תקינה (HH:MM)")
    hours = int(data.get("due_hours") or 0)
    if not 0 <= hours <= 24 * 60:
        raise ActionError(422, "מועד: בין 0 ל-1440 שעות")
    if data.get("priority", "normal") not in tasks.PRIORITIES:
        raise ActionError(422, "עדיפות לא מוכרת")
    who = await tasks._assignee(db, data.get("assignee_id"))
    cid = data.get("company_id") or None
    if cid and await db.get(Company, cid) is None:
        raise ActionError(422, "החברה לא נמצאה")
    r.title, r.description, r.every, r.weekdays, r.month_day, r.at_time, r.due_hours = title, text, every, days, md if every == "month" else None, at, hours
    r.priority, r.assignee_id, r.company_id = data.get("priority", "normal"), who.id if who else None, cid
    r.checklist = tasks.clean_checklist(data.get("checklist") or [])
    r.active = bool(data.get("active", True))
    r.next_at = next_time(r, tasks._now()) if r.active else None
    if not rid:
        db.add(r)
    await db.commit()
    return r


async def run(db: AsyncSession, now: Optional[datetime] = None, only: Optional[list] = None) -> int:
    """The tick: every active recurring task whose time came makes its task (once per occurrence). Tests pass `only` (their ids)."""
    now = now or tasks._now()
    if not (await tasks.options(db))["features"].get("recurring", True):
        return 0
    q = select(SvcTaskRecurrence).where(SvcTaskRecurrence.active.is_(True), SvcTaskRecurrence.next_at.isnot(None), SvcTaskRecurrence.next_at <= now)
    if only is not None:
        q = q.where(SvcTaskRecurrence.id.in_(only or [-1]))
    made = 0
    new: list = []
    for r in (await db.execute(q)).scalars().all():
        key = f"rec:{r.id}:{r.next_at.astimezone(cfg.TZ).date().isoformat()}"
        if not (await db.execute(select(SvcTask.id).where(SvcTask.source_key == key))).first():
            who = await db.get(User, r.assignee_id) if r.assignee_id else None
            k = await tasks.create(db, None, r.title, r.description, who.id if who is not None and who.is_active else None,
                                   r.next_at + timedelta(hours=r.due_hours) if r.due_hours else None, r.priority, None, r.company_id,
                                   checklist=r.checklist or [], kind="recurring", commit=False)
            k.source_key, k.recurrence_id, k.created_by = key, r.id, r.created_by
            if not k.assignee_id:
                k.follow = "manager"            # nobody chosen (or he left) — the manager of the day
            made += 1
            new.append(k)
        r.last_at = r.next_at
        r.next_at = next_time(r, now)
    await db.commit()
    for k in new:                               # «מייל למי שקיבל משימה» only with `options.tasks.mail.recurring`
        if k.assignee_id:
            await tasks.notify(db, k, [k.assignee_id], None)
    return made
