"""
«תוויות» and «מועד יעד» of a ticket (CONCEPT.md §9 / §18, stage 5a-5) — the portal's own, never written to Priority.
* Labels: free short words (≤ MAX_TAGS per ticket, ≤ TAG_MAX characters each); anyone who works on tickets adds / removes them.
* «מועד יעד»: an internal target date. Set by the ticket's owner or the manager (`manager.is_manager`); once it passed while the
  ticket is open, the owner's bell says so.
Mass actions (`queue.bulk`) use the same two functions per ticket.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Iterable, Optional

from sqlalchemy import func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcEvent, SvcTicket
from app.models.user import User
from app.services.service_calls.actions import ActionError

MAX_TAGS = 10
TAG_MAX = 30


def clean_tag(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:TAG_MAX]


def normalize(tags: Iterable) -> list[str]:
    out: list[str] = []
    for v in tags or []:
        t = clean_tag(v)
        if t and t not in out:
            out.append(t)
    return out[:MAX_TAGS]


async def set_tags(db: AsyncSession, t: SvcTicket, user: User, add: Iterable = (), remove: Iterable = (), commit: bool = True) -> list[str]:
    add, remove = normalize(add), set(normalize(remove))
    cur = normalize(t.tags or [])
    new = normalize([x for x in cur if x not in remove] + [x for x in add if x not in cur])
    if len([x for x in cur if x not in remove]) + len([x for x in add if x not in cur]) > MAX_TAGS:
        raise ActionError(422, f"עד {MAX_TAGS} תוויות לקריאה")
    if new == cur:
        return cur
    t.tags = new
    db.add(SvcEvent(ticket_id=t.id, kind="tags", source="portal", user_id=user.id, at=datetime.now(timezone.utc),
                    data={"added": [x for x in new if x not in cur], "removed": [x for x in cur if x not in new]}))
    if commit:
        await db.commit()
    return new


async def can_due(db: AsyncSession, t: SvcTicket, user: User) -> bool:
    from app.services.service_calls import manager
    return t.owner_id == user.id or await manager.is_manager(db, user)


async def set_due(db: AsyncSession, t: SvcTicket, user: User, due: Optional[datetime], commit: bool = True) -> None:
    if not await can_due(db, t, user):
        raise ActionError(403, "«מועד יעד» — מי שהקריאה אצלו או המנהל התורן")
    if due is not None and due.tzinfo is None:
        raise ActionError(422, "מועד לא תקין")
    t.due_at = due
    db.add(SvcEvent(ticket_id=t.id, kind="due", source="portal", user_id=user.id, at=datetime.now(timezone.utc),
                    data={"due": due.isoformat() if due else None}))
    if commit:
        await db.commit()


async def popular(db: AsyncSession, limit: int = 30) -> list[str]:
    """The labels in use on open tickets, the most used first (suggestions)."""
    tag = func.jsonb_array_elements_text(SvcTicket.tags).table_valued("value")
    rows = (await db.execute(select(tag.c.value, func.count()).select_from(SvcTicket).join(tag, true())
                             .where(SvcTicket.prio_active.is_(True)).group_by(tag.c.value).order_by(func.count().desc()).limit(limit))).all()
    return [v for v, _n in rows]
