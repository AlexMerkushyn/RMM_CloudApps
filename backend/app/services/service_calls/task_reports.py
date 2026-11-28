"""«משימות» → «דוחות» (owner 2026-11-28, 2nd round): how the tasks are handled — from our DB only.

For a period (`days` back from today): per person (who has the task now — `tasks.effective`) and per kind — made in the period,
done («טופל») / cancelled / closed automatically in the period, done on time (done before its due, or no due), the average time
from made to done, and what is open now / open and late now. One definition per number, used by both tables.
Who may: `service_calls.reports` read or a manager (the router checks); the feature switch `options.tasks.features.reports`.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcTask, SvcTicket
from app.services.service_calls import tasks

DAYS = (7, 30, 90, 365)


def _blank() -> dict:
    return {"made": 0, "done": 0, "cancelled": 0, "auto": 0, "on_time": 0, "open": 0, "late": 0, "_hours": 0.0}


def _finish(b: dict) -> dict:
    done = b["done"]
    out = {k: v for k, v in b.items() if not k.startswith("_")}
    out["on_time_pct"] = round(100 * b["on_time"] / done) if done else None
    out["avg_hours"] = round(b["_hours"] / done, 1) if done else None
    return out


async def report(db: AsyncSession, days: int = 30) -> dict:
    now = tasks._now()
    days = days if days in DAYS else 30
    start = now - timedelta(days=days)
    duty = await tasks.duty_id(db)
    rows = (await db.execute(select(SvcTask, SvcTicket).outerjoin(SvcTicket, SvcTicket.id == SvcTask.ticket_id)
                             .where(or_(SvcTask.done_at.is_(None), SvcTask.done_at >= start, SvcTask.created_at >= start)))).all()
    people: dict = {}
    kinds: dict = {}
    total = _blank()
    for k, t in rows:
        who, _ = tasks.effective(k, t, duty)
        if who is None and k.done_by_id and k.outcome == "done":
            who = k.done_by_id
        for b in (people.setdefault(who, _blank()), kinds.setdefault(k.kind, _blank()), total):
            if k.created_at and k.created_at >= start:
                b["made"] += 1
            if k.done_at is None:
                b["open"] += 1
                if k.due_at and k.due_at < now:
                    b["late"] += 1
            elif k.done_at >= start:
                if k.outcome == "done":
                    b["done"] += 1
                    if not k.due_at or k.done_at <= k.due_at:
                        b["on_time"] += 1
                    if k.created_at:
                        b["_hours"] += (k.done_at - k.created_at).total_seconds() / 3600
                elif k.outcome == "cancelled":
                    b["cancelled"] += 1
                elif k.outcome == "auto":
                    b["auto"] += 1
    names = await tasks._names(db, {p for p in people if p})
    by_person = sorted(({"id": str(p) if p else None, "name": names.get(p) or ("בלי אחראי" if p is None else "—"), **_finish(b)}
                        for p, b in people.items()), key=lambda r: (-r["open"], -r["done"]))
    by_kind = sorted(({"kind": kd, "label": tasks.KINDS.get(kd, kd), **_finish(b)} for kd, b in kinds.items()), key=lambda r: -r["made"])
    return {"days": days, "options": list(DAYS), "total": _finish(total), "people": by_person, "kinds": by_kind}
