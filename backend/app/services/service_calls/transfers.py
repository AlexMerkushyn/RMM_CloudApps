"""
A hand-over with acceptance (CONCEPT.md §9 Т13, stage 2e).
* The owner offers the ticket to someone with the reason, what was checked, the next step and what the customer was promised.
  Until the receiver accepts, the ticket stays with the owner (he is still responsible); the owner's time stops at once.
* The receiver «קבלה» — the ticket is theirs and their Priority login goes through the outbox; «דחייה» needs an answer and the
  owner gets it in the bell. The owner (or a manager) may cancel. One waiting hand-over per ticket (`uq_svc_transfer_pending`).
* A hand-over nobody accepted for `svc_settings.transfer_accept_min` minutes → the manager of the day (bell).
* The manager's «שיבוץ ל…» (`manager.assign`) is the forced hand-over — at once; it, «שחרור» and «נסגרה» cancel a waiting one.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcOutbox, SvcTicket, SvcTransfer
from app.models.user import User
from app.services.service_calls.actions import CLOSED, ActionError, _bump, _enqueue, _event, login_of

TEXT_MAX = 2000


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def pending_of(db: AsyncSession, ticket_id: int) -> Optional[SvcTransfer]:
    return (await db.execute(select(SvcTransfer).where(SvcTransfer.ticket_id == ticket_id, SvcTransfer.state == "pending"))).scalars().first()


async def offer(db: AsyncSession, t: SvcTicket, user: User, version: int, to_user: User, reason: str, checked: str = "",
                next_step: str = "", customer_due: Optional[datetime] = None) -> SvcTransfer:
    if t.owner_id != user.id:
        raise ActionError(409, "רק מי שהקריאה אצלו מעביר אותה")
    if to_user.id == user.id or not to_user.is_active:
        raise ActionError(422, "בוחרים משתמש פעיל אחר")
    if t.state in CLOSED or not t.prio_active:
        raise ActionError(409, "הקריאה סגורה")
    if not (reason or "").strip():
        raise ActionError(422, "כותבים למה מעבירים")
    if await pending_of(db, t.id):
        raise ActionError(409, "כבר יש העברה שממתינה לקבלה — מבטלים אותה קודם")
    await _bump(db, t, version, last_tech_at=_now())
    await db.refresh(t)
    from app.services.service_calls import timer
    await timer.stop_on_ticket(db, t, user)            # the sender's time closes at once
    tr = SvcTransfer(ticket_id=t.id, from_id=user.id, to_id=to_user.id, reason=reason.strip()[:TEXT_MAX],
                     checked=(checked or "").strip()[:TEXT_MAX] or None, next_step=(next_step or "").strip()[:TEXT_MAX] or None,
                     customer_due=customer_due, state="pending", created_at=_now())
    db.add(tr)
    _event(db, t, user, "transfer_offered", {"to": to_user.username, "reason": tr.reason[:300]})
    await db.commit()
    return tr


async def _ticket(db: AsyncSession, tr: SvcTransfer) -> SvcTicket:
    t = await db.get(SvcTicket, tr.ticket_id)
    if t is None:
        raise ActionError(404, "הקריאה לא נמצאה")
    return t


async def accept(db: AsyncSession, tr: SvcTransfer, user: User) -> Optional[SvcOutbox]:
    if tr.to_id != user.id:
        raise ActionError(403, "רק מי שהקריאה הועברה אליו מקבל אותה")
    if tr.state != "pending":
        raise ActionError(409, "ההעברה כבר לא ממתינה")
    t = await _ticket(db, tr)
    if t.owner_id != tr.from_id or t.state in CLOSED or not t.prio_active:
        tr.state, tr.decided_at, tr.decided_by, tr.answer = "cancelled", _now(), "system", "הקריאה השתנתה בינתיים"
        await db.commit()
        raise ActionError(409, "הקריאה השתנתה בינתיים (נסגרה, שוחררה או שובצה למישהו אחר) — ההעברה בוטלה")
    sender = await db.get(User, tr.from_id) if tr.from_id else None
    await _bump(db, t, t.version, owner_id=user.id, last_tech_at=_now())
    await db.refresh(t)
    await db.refresh(tr)
    out = await _enqueue(db, t, user, None, await login_of(db, user.id))
    tr.state, tr.decided_at, tr.decided_by = "accepted", _now(), user.username
    _event(db, t, user, "transferred", {"before": sender.username if sender else None, "after": user.username, "accepted": True})
    await db.commit()
    return out


async def decline(db: AsyncSession, tr: SvcTransfer, user: User, answer: str) -> SvcTransfer:
    if tr.to_id != user.id:
        raise ActionError(403, "רק מי שהקריאה הועברה אליו דוחה אותה")
    if tr.state != "pending":
        raise ActionError(409, "ההעברה כבר לא ממתינה")
    if not (answer or "").strip():
        raise ActionError(422, "כותבים למה לא מקבלים")
    t = await _ticket(db, tr)
    tr.state, tr.decided_at, tr.decided_by, tr.answer = "declined", _now(), user.username, answer.strip()[:TEXT_MAX]
    _event(db, t, user, "transfer_declined", {"answer": tr.answer[:300]})
    await db.commit()
    return tr


async def cancel(db: AsyncSession, tr: SvcTransfer, user: User) -> SvcTransfer:
    from app.services.service_calls import manager
    if tr.state != "pending":
        raise ActionError(409, "ההעברה כבר לא ממתינה")
    if tr.from_id != user.id and not await manager.is_manager(db, user):
        raise ActionError(403, "רק מי שהעביר (או המנהל התורן) מבטל")
    t = await _ticket(db, tr)
    tr.state, tr.decided_at, tr.decided_by = "cancelled", _now(), user.username
    _event(db, t, user, "transfer_cancelled", {})
    await db.commit()
    return tr


async def cancel_open(db: AsyncSession, ticket_id: int, why: str) -> None:
    """«שחרור», the manager's «שיבוץ ל…» and «נסגרה» cancel a waiting hand-over (no commit)."""
    await db.execute(update(SvcTransfer).where(SvcTransfer.ticket_id == ticket_id, SvcTransfer.state == "pending")
                     .values(state="cancelled", decided_at=_now(), decided_by="system", answer=why))


def row(tr: SvcTransfer, names: dict, me: User, is_manager: bool) -> dict:
    return {"id": tr.id, "from": names.get(tr.from_id), "to": names.get(tr.to_id), "reason": tr.reason, "checked": tr.checked,
            "next_step": tr.next_step, "customer_due": tr.customer_due.isoformat() if tr.customer_due else None,
            "state": tr.state, "created_at": tr.created_at.isoformat() if tr.created_at else None, "answer": tr.answer,
            "can_accept": tr.state == "pending" and tr.to_id == me.id,
            "can_cancel": tr.state == "pending" and (tr.from_id == me.id or is_manager)}
