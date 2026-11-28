"""«תזכורת» — a pop-up at an exact date and time (owner 2026-11-28, 3rd round of «משימות»: «не до определённого числа а именно в
определённое число и время… всплывать окно во всех вкладках портала… только по нажатию אישור окно закрывается»).

«מועד קבוע מראש» (owner 2026-11-28, 4th round): a task whose due is a fixed moment (`svc_tasks.due_mode = at`) gets an `auto` reminder at
that moment from the portal itself (`sync_fixed`, kept equal to the due) — it pops up like any reminder; a person's own «תזכורת» is
separate (`auto` false) and never cancels it.

A reminder belongs to a task (the task's window / row / the ticket card) or to a ticket in «ממתינה» («המתנה» → «חוזרים לטיפול ב…» with
«חלון תזכורת»). One active per task / ticket — a new one cancels the old (`cancelled_at`); nothing is deleted.

Who gets the pop-up (`recipient`): whose the task is (`tasks.effective` — the assignee, the ticket's owner it follows, the manager of the
day) / the ticket's owner; nobody — everyone who works on tickets (`options.tasks.reminders.nobody = all`) or only the manager of the day
(`manager`). Each recipient presses «אישור» for himself (`svc_reminder_acks`); until then it pops up in every open tab of his for
`reminders.days` days. A task with nobody responsible may be taken in the pop-up («לקחת אליי» — the normal `tasks.edit`).

The browser asks `mine` (the due ones + the next hours' times, so the pop-up comes at the minute itself — the frontend sets a timer); the
tick (`fire`) moves a task that waits in «ממתינה» back to its column when its time comes and drops the reminder of a closed task / a
ticket that is no longer waiting.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcReminder, SvcReminderAck, SvcTask, SvcTicket
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls import tasks
from app.services.service_calls.actions import CLOSED, ActionError

AHEAD = timedelta(hours=3)          # `mine` also lists the times of the next hours — the browser's timers
NOTE_MAX = 1000
MINE_MAX = 30


def _fmt(at: datetime) -> str:
    return at.astimezone(cfg.TZ).strftime("%d/%m/%Y %H:%M")


async def _cancel(db: AsyncSession, *, task_id: Optional[int] = None, ticket_id: Optional[int] = None, auto: bool = False) -> list[SvcReminder]:
    """Cancel the active reminders of a task / ticket — a person's (`auto` False) or the «מועד קבוע מראש» pop-up (`auto` True)."""
    q = select(SvcReminder).where(SvcReminder.cancelled_at.is_(None), SvcReminder.auto.is_(auto))
    q = q.where(SvcReminder.task_id == task_id) if task_id else q.where(SvcReminder.ticket_id == ticket_id)
    old = (await db.execute(q)).scalars().all()
    for r in old:
        r.cancelled_at = tasks._now()
    return old


def _check_at(at: Optional[datetime]) -> datetime:
    if at is None:
        raise ActionError(422, "חסר מועד התזכורת")
    at = at.replace(tzinfo=at.tzinfo or cfg.TZ)
    if at < tasks._now() - timedelta(minutes=1):
        raise ActionError(422, "מועד התזכורת כבר עבר")
    if at > tasks._now() + timedelta(days=366):
        raise ActionError(422, "מועד התזכורת רחוק מדי (עד שנה)")
    return at


async def set_task(db: AsyncSession, k: SvcTask, t: Optional[SvcTicket], user: User, at: Optional[datetime], note: str = "",
                   wait: bool = True) -> SvcReminder:
    """«תזכורת» of a task — `wait`: it moves to «ממתינה» until then (and back to its column when the time comes)."""
    await _feature(db)
    if k.done_at:
        raise ActionError(409, "המשימה בארכיון — קודם «פתיחה מחדש»")
    if not await tasks.may_act(db, k, t, user):
        raise ActionError(403, "רק מי שהמשימה שלו, מי שיצר אותה, מטפל הקריאה או המנהל התורן")
    at = _check_at(at)
    old = await _cancel(db, task_id=k.id)
    before = next((r.return_status for r in old if r.return_status), None)
    r = SvcReminder(task_id=k.id, remind_at=at, note=(note or "").strip()[:NOTE_MAX] or None, created_by=user.id)
    labels = (await tasks.options(db))["statuses"]
    if wait and k.status != "waiting":
        r.return_status = k.status or "new"
        k.status = "waiting"
    elif wait:
        r.return_status = before or "new"
    db.add(r)
    k.last_activity_at = tasks._now()
    tasks.history(db, k, user, f"תזכורת ל-{_fmt(at)}" + (f" · עד אז ב«{labels['waiting']}»" if wait else "") + (f": {r.note[:200]}" if r.note else ""))
    await db.commit()
    return r


async def clear_task(db: AsyncSession, k: SvcTask, t: Optional[SvcTicket], user: User) -> None:
    if not await tasks.may_act(db, k, t, user):
        raise ActionError(403, "רק מי שהמשימה שלו, מי שיצר אותה, מטפל הקריאה או המנהל התורן")
    old = await _cancel(db, task_id=k.id)
    if not old:
        raise ActionError(404, "אין תזכורת פעילה")
    back = next((r.return_status for r in old if r.return_status and not r.fired_at), None)
    if back and k.status == "waiting" and not k.done_at:
        k.status = back
    tasks.history(db, k, user, "התזכורת בוטלה")
    await db.commit()


async def set_ticket(db: AsyncSession, t: SvcTicket, user: User, at: Optional[datetime], note: str = "") -> SvcReminder:
    """«המתנה» with «חלון תזכורת» — the pop-up at «חוזרים לטיפול ב…» (the ticket's owner; nobody — as `reminders.nobody`)."""
    await _feature(db)
    at = _check_at(at)
    await _cancel(db, ticket_id=t.id)
    r = SvcReminder(ticket_id=t.id, remind_at=at, note=(note or "").strip()[:NOTE_MAX] or None, created_by=user.id)
    db.add(r)
    await db.commit()
    return r


async def sync_fixed(db: AsyncSession, k: SvcTask, user: Optional[User]) -> None:
    """«מועד קבוע מראש» (owner 2026-11-28): an 'at' task pops up AT its due for whose it is — one `auto` reminder kept equal to the due;
    another due / mode / the task closed → the old one is cancelled. Nothing while «תזכורת» is off in the settings. No commit."""
    want = (k.due_mode == "at" and k.due_at is not None and not k.done_at and k.due_at > tasks._now() - timedelta(minutes=1)
            and (await tasks.options(db))["features"]["reminders"])
    if k.id is None:
        await db.flush()
    cur = (await db.execute(select(SvcReminder).where(SvcReminder.task_id == k.id, SvcReminder.auto.is_(True),
                                                      SvcReminder.cancelled_at.is_(None)))).scalars().all()
    if want and any(r.remind_at == k.due_at and not r.fired_at for r in cur):
        return
    for r in cur:
        r.cancelled_at = tasks._now()
    if want:
        db.add(SvcReminder(task_id=k.id, remind_at=k.due_at, auto=True, created_by=user.id if user else None))


async def clear_ticket(db: AsyncSession, t: SvcTicket) -> None:
    if await _cancel(db, ticket_id=t.id):
        await db.commit()


async def _feature(db: AsyncSession) -> None:
    if not (await tasks.options(db))["features"]["reminders"]:
        raise ActionError(403, "«תזכורת» כבויה בהגדרות המודול")


# ───────────────────────────── who sees it ─────────────────────────────

def _nobody_gets(user: User, duty, mode: str) -> bool:
    from app.dependencies import user_can
    if mode == "manager" and duty:
        return user.id == duty
    return user_can(user, "service_calls.work", "read")


def _target(r: SvcReminder, k: Optional[SvcTask], t: Optional[SvcTicket], duty):
    """(whose id or None, still relevant)."""
    if r.task_id:
        if k is None or k.done_at:
            return None, False
        who, _ = tasks.effective(k, t, duty)
        return who, True
    if t is None or t.state in CLOSED or (t.state != "waiting" and not r.fired_at):
        return None, False
    return t.owner_id, True


async def _load(db: AsyncSession, rems: list[SvcReminder]):
    task_ids = {r.task_id for r in rems if r.task_id}
    ks = {k.id: k for k in (await db.execute(select(SvcTask).where(SvcTask.id.in_(task_ids)))).scalars()} if task_ids else {}
    tids = {r.ticket_id for r in rems if r.ticket_id} | {k.ticket_id for k in ks.values() if k.ticket_id}
    ts = {t.id: t for t in (await db.execute(select(SvcTicket).where(SvcTicket.id.in_(tids)))).scalars()} if tids else {}
    return ks, ts


async def mine(db: AsyncSession, user: User) -> dict:
    """The browser's question (every minute and when a timer rings): `due` — the pop-ups to show now; `next` — the times of the next
    hours (the browser rings at the minute itself)."""
    opt = await tasks.options(db)
    if not opt["features"]["reminders"]:
        return {"due": [], "next": [], "enabled": False}
    now = tasks._now()
    duty = await tasks.duty_id(db)
    acked = select(SvcReminderAck.reminder_id).where(SvcReminderAck.user_id == user.id)
    rems = (await db.execute(select(SvcReminder).where(SvcReminder.cancelled_at.is_(None), SvcReminder.remind_at <= now + AHEAD,
                                                      SvcReminder.remind_at >= now - timedelta(days=opt["reminders"]["days"]),
                                                      SvcReminder.id.not_in(acked))
                             .order_by(SvcReminder.remind_at).limit(500))).scalars().all()
    ks, ts = await _load(db, rems)
    mode = opt["reminders"]["nobody"]
    due, nxt, people = [], [], set()
    picked = []
    for r in rems:
        k = ks.get(r.task_id) if r.task_id else None
        tid = k.ticket_id if k is not None else r.ticket_id
        t = ts.get(tid) if tid else None
        who, alive = _target(r, k, t, duty)
        if not alive or (who is not None and who != user.id) or (who is None and not _nobody_gets(user, duty, mode)):
            continue
        if r.remind_at > now:
            nxt.append({"id": r.id, "at": r.remind_at.isoformat()})
            continue
        picked.append((r, k, t, who))
        people |= {r.created_by}
    names = await tasks._names(db, people)
    for r, k, t, who in picked[:MINE_MAX]:
        due.append({
            "id": r.id, "at": r.remind_at.isoformat(), "note": r.note, "by": names.get(r.created_by), "fixed": bool(r.auto),
            "kind": "task" if k is not None else "ticket", "nobody": who is None,
            "can_take": who is None and k is not None and await tasks.may_act(db, k, t, user),
            "task": {"id": k.id, "title": k.title, "description": (k.description or "")[:400] or None, "priority": k.priority} if k is not None else None,
            "ticket": {"docno": t.docno, "company": t.cust_des, "details": t.details, "state_label": cfg.label_of(t)} if t is not None else None,
            "open": f"/service-calls/tasks?open={k.id}" if k is not None else f"/service-calls?t={t.docno}",
        })
    return {"due": due, "next": nxt[:50], "enabled": True}


async def ack(db: AsyncSession, rid: int, user: User, take: bool = False) -> dict:
    """«אישור» — the pop-up closes for `user` in every tab; `take` (a task with nobody): the task becomes his first."""
    r = await db.get(SvcReminder, rid)
    if r is None:
        raise ActionError(404, "התזכורת לא נמצאה")
    taken = False
    if take and r.task_id:
        k, t = await tasks.get(db, r.task_id)
        who, _ = tasks.effective(k, t, await tasks.duty_id(db))
        if who is None and not k.done_at:
            await tasks.edit(db, k, t, user, {"assignee_id": user.id})
            taken = True
    await db.execute(insert(SvcReminderAck).values(reminder_id=r.id, user_id=user.id).on_conflict_do_nothing())
    await db.commit()
    return {"ok": True, "taken": taken}


# ───────────────────────────── the tick ─────────────────────────────

async def fire(db: AsyncSession, now: Optional[datetime] = None, only: Optional[set] = None) -> int:
    """Every minute: a reminder whose time came — a task waiting in «ממתינה» goes back to its column (history); the reminder of a closed
    task / of a ticket no longer waiting is dropped. `only` — reminder ids (tests)."""
    now = now or tasks._now()
    q = select(SvcReminder).where(SvcReminder.cancelled_at.is_(None), SvcReminder.fired_at.is_(None), SvcReminder.remind_at <= now)
    if only is not None:
        q = q.where(SvcReminder.id.in_(only))
    rems = (await db.execute(q.limit(500))).scalars().all()
    if not rems:
        return 0
    ks, ts = await _load(db, rems)
    labels = (await tasks.options(db))["statuses"]
    n = 0
    for r in rems:
        k = ks.get(r.task_id) if r.task_id else None
        t = ts.get(r.ticket_id) if r.ticket_id else None
        if (r.task_id and (k is None or k.done_at)) or (r.ticket_id and (t is None or t.state != "waiting")):
            r.cancelled_at = now
            continue
        r.fired_at = now
        n += 1
        if k is not None:
            back = r.return_status if k.status == "waiting" and r.return_status else None
            if back:
                k.status = back
            tasks.history(db, k, None, ("הגיע המועד הקבוע" if r.auto else "הגיע מועד התזכורת") + (f" — חזרה ל«{labels.get(back, back)}»" if back else ""))
    await db.commit()
    return n


# ───────────────────────────── shown on a row ─────────────────────────────

async def active_for(db: AsyncSession, task_ids) -> dict:
    """task id → its reminder still to come {id, at, note}."""
    ids = [i for i in task_ids if i]
    if not ids:
        return {}
    rows = (await db.execute(select(SvcReminder).where(SvcReminder.task_id.in_(ids), SvcReminder.cancelled_at.is_(None),
                                                       SvcReminder.fired_at.is_(None), SvcReminder.auto.is_(False)))).scalars().all()
    return {r.task_id: {"id": r.id, "at": r.remind_at.isoformat(), "note": r.note} for r in rows}


async def of_ticket(db: AsyncSession, ticket_id: int) -> Optional[dict]:
    r = (await db.execute(select(SvcReminder).where(SvcReminder.ticket_id == ticket_id, SvcReminder.cancelled_at.is_(None),
                                                    SvcReminder.fired_at.is_(None)).limit(1))).scalars().first()
    return {"id": r.id, "at": r.remind_at.isoformat(), "note": r.note} if r else None


async def drop_closed(db: AsyncSession, task_id: int) -> None:
    """A task to the archive — its reminder is cancelled (no pop-up for a closed task)."""
    await db.execute(update(SvcReminder).where(SvcReminder.task_id == task_id, SvcReminder.cancelled_at.is_(None))
                     .values(cancelled_at=tasks._now()))
