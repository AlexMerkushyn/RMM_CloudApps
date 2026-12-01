"""
«ממתינה» more than a day → back to the pool (owner 2026-12-01: «тикеты который в статусе ממתינה больше одного дня она должна
всплывать у אחראי משמרת и вернутся в статус ממתינה לשיבוץ но с какой-то пометкой что она была в ממתינה»).

Run every minute in the tick (`tasks/service_calls_tasks._sla`), only while `options.wait.return` is on:
* a ticket returns when it has waited `options.wait.hours` (24 by default) since it entered «ממתינה» — or since its own date
  («עד תאריך» / «מועד קבוע מראש») when that is later: a wait for a part until next week stays until then and a day after;
* it goes through `actions.return_from_wait` — the same way as «שחרור» (no owner, «ממתינה להקצאה», «לשיבוץ» + «מעבדה» in Priority
  through the outbox while «כתיבה ל-Priority» is on), with the mark `svc_tickets.wait_returned` and the event `wait_returned`;
* the manager of the day sees a pop-up (`manager.wait_returned_for`, through «/assigned/mine»).
At most MAX_PER_RUN tickets a run — the first run after the switch is turned on spreads over a few minutes. Tests pass `only`.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcSettings, SvcTicket
from app.services.service_calls import settings as cfg

MAX_PER_RUN = 20


def waited_since():
    """The moment the waiting is counted from: entering «ממתינה», or the wait's own date when it is later."""
    since = func.coalesce(SvcTicket.state_since, SvcTicket.updated_at)
    return func.greatest(since, func.coalesce(SvcTicket.follow_up_at, since))


async def run(db: AsyncSession, now: Optional[datetime] = None, only: Optional[list] = None) -> dict:
    from app.services.service_calls import actions
    row = await db.get(SvcSettings, 1)
    opts = cfg.normalize_options(row.options if row else None)["wait"]
    if not opts["return"]:
        return {"returned": 0}
    now = now or datetime.now(timezone.utc)
    q = (select(SvcTicket).where(SvcTicket.state == "waiting", SvcTicket.prio_active.is_(True),
                                 waited_since() <= now - timedelta(hours=opts["hours"]))
         .order_by(waited_since()).limit(MAX_PER_RUN))
    if only is not None:
        q = q.where(SvcTicket.id.in_(only))
    rules = cfg.normalize_rules(row.rules if row else None)
    done, failed = 0, 0
    for t in (await db.execute(q)).scalars().all():
        try:
            await actions.return_from_wait(db, t, rules, opts["hours"])
            done += 1
        except actions.ActionError:            # changed meanwhile (409) — the next run looks again
            await db.rollback()
            failed += 1
    return {"returned": done, **({"skipped": failed} if failed else {})}
