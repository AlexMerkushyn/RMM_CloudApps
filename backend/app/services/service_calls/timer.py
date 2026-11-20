"""
Time on tickets (CONCEPT.md §10, stage 1B2b). The server keeps the clock: a timer is an svc_time_entries row with
ended_at NULL, at most one per technician (partial unique index `uq_svc_time_running`). Starting on another ticket while one
runs is refused unless the person asked to switch (the running one is stopped first — «השהה ועבור»). Manual entries and
edits carry a reason; a technician changes only their own entries. Overlaps and long segments are warnings, never blocked.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcEvent, SvcTicket, SvcTimeEntry
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import ActionError

LONG_HOURS = 10           # a segment longer than this is flagged
MAX_HOURS = 24            # a manual entry is never longer than this


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def running_of(db: AsyncSession, user_id) -> Optional[SvcTimeEntry]:
    return (await db.execute(select(SvcTimeEntry).where(SvcTimeEntry.user_id == user_id, SvcTimeEntry.ended_at.is_(None)))).scalars().first()


def _event(db: AsyncSession, ticket_id: int, user: User, kind: str, data: dict) -> None:
    db.add(SvcEvent(ticket_id=ticket_id, kind=kind, source="portal", user_id=user.id, data=data, at=_now()))


async def start(db: AsyncSession, t: SvcTicket, user: User, switch: bool = False, kind: str = "remote", commit: bool = True) -> SvcTimeEntry:
    run = await running_of(db, user.id)
    if run is not None:
        if run.ticket_id == t.id:
            return run
        if not switch:
            other = await db.get(SvcTicket, run.ticket_id)
            raise ActionError(409, f"הטיימר שלך רץ על קריאה {other.docno if other else ''} — «השהה ועבור» כדי לעבור לקריאה הזו")
        await stop(db, user, description=None, commit=False, note=f"הושהה במעבר לקריאה {t.docno}")
    entry = SvcTimeEntry(ticket_id=t.id, user_id=user.id, started_at=_now(), kind=kind if kind in cfg.WORK_KINDS else "remote", source="timer")
    db.add(entry)
    t.last_tech_at = _now()
    _event(db, t.id, user, "timer_start", {})
    if commit:
        await db.commit()
    return entry


async def stop(db: AsyncSession, user: User, description: Optional[str] = None, kind: Optional[str] = None,
               commit: bool = True, note: Optional[str] = None, only_ticket: Optional[int] = None) -> Optional[SvcTimeEntry]:
    run = await running_of(db, user.id)
    if run is None or (only_ticket is not None and run.ticket_id != only_ticket):
        return None
    run.ended_at = _now()
    if kind in cfg.WORK_KINDS:
        run.kind = kind
    if description is not None:
        run.description = description.strip()[:2000] or None
    elif note and not run.description:
        run.description = note
    minutes = int((run.ended_at - run.started_at).total_seconds() // 60)
    _event(db, run.ticket_id, user, "timer_stop", {"minutes": minutes, "kind": cfg.WORK_KINDS.get(run.kind)})
    if commit:
        await db.commit()
    return run


async def stop_on_ticket(db: AsyncSession, t: SvcTicket, user: User) -> None:
    """Leaving «בטיפול» (waiting / closed / released): the owner's timer on this ticket stops (not committed)."""
    await stop(db, user, commit=False, only_ticket=t.id)


def _check(started: datetime, ended: datetime) -> None:
    if ended <= started:
        raise ActionError(422, "שעת הסיום לפני שעת ההתחלה")
    if ended > _now() + timedelta(minutes=5):
        raise ActionError(422, "אי אפשר לרשום זמן עתידי")
    if ended - started > timedelta(hours=MAX_HOURS):
        raise ActionError(422, f"רשומה אחת — עד {MAX_HOURS} שעות")


async def warnings(db: AsyncSession, user_id, started: datetime, ended: Optional[datetime], exclude: Optional[int] = None) -> list[str]:
    end = ended or _now()
    q = select(SvcTimeEntry).where(SvcTimeEntry.user_id == user_id, SvcTimeEntry.started_at < end,
                                   or_(SvcTimeEntry.ended_at.is_(None), SvcTimeEntry.ended_at > started))
    if exclude:
        q = q.where(SvcTimeEntry.id != exclude)
    out = []
    if (await db.execute(q)).scalars().first():
        out.append("חופף לרשומת זמן אחרת שלך")
    if end - started > timedelta(hours=LONG_HOURS):
        out.append(f"ארוך מ-{LONG_HOURS} שעות")
    return out


async def add_manual(db: AsyncSession, t: SvcTicket, user: User, started: datetime, ended: datetime, kind: str, description: str, reason: str) -> tuple[SvcTimeEntry, list[str]]:
    _check(started, ended)
    if not (reason or "").strip():
        raise ActionError(422, "רשומה ידנית — עם סיבה")
    warn = await warnings(db, user.id, started, ended)
    e = SvcTimeEntry(ticket_id=t.id, user_id=user.id, started_at=started, ended_at=ended, kind=kind if kind in cfg.WORK_KINDS else "other",
                     description=(description or "").strip()[:2000] or None, source="manual", edited_by=user.username, edit_reason=reason.strip()[:500])
    db.add(e)
    _event(db, t.id, user, "time_manual", {"minutes": int((ended - started).total_seconds() // 60), "reason": reason.strip()[:200]})
    await db.commit()
    return e, warn


async def edit(db: AsyncSession, e: SvcTimeEntry, user: User, started: datetime, ended: Optional[datetime], kind: str, description: str, reason: str) -> list[str]:
    if e.user_id != user.id:
        raise ActionError(403, "אפשר לתקן רק את הזמן שלך")
    if not (reason or "").strip():
        raise ActionError(422, "תיקון זמן — עם סיבה")
    if e.ended_at is None and ended is not None:
        raise ActionError(409, "הטיימר עוד רץ — עוצרים אותו קודם")
    if ended is not None:
        _check(started, ended)
    e.before = {"started_at": e.started_at.isoformat(), "ended_at": e.ended_at.isoformat() if e.ended_at else None, "kind": e.kind, "description": e.description}
    e.started_at, e.ended_at = started, ended if e.ended_at is not None else None
    e.kind = kind if kind in cfg.WORK_KINDS else e.kind
    e.description = (description or "").strip()[:2000] or None
    e.edited_by, e.edit_reason = user.username, reason.strip()[:500]
    warn = await warnings(db, user.id, started, e.ended_at, exclude=e.id)
    _event(db, e.ticket_id, user, "time_edit", {"reason": reason.strip()[:200]})
    await db.commit()
    return warn


async def remove(db: AsyncSession, e: SvcTimeEntry, user: User, reason: str) -> None:
    if e.user_id != user.id:
        raise ActionError(403, "אפשר למחוק רק את הזמן שלך")
    if not (reason or "").strip():
        raise ActionError(422, "מחיקת זמן — עם סיבה")
    _event(db, e.ticket_id, user, "time_delete", {"reason": reason.strip()[:200], "minutes": int(((e.ended_at or _now()) - e.started_at).total_seconds() // 60)})
    await db.delete(e)
    await db.commit()


def minutes(e: SvcTimeEntry) -> int:
    return int(((e.ended_at or _now()) - e.started_at).total_seconds() // 60)
