"""
Presence of the technicians (CONCEPT.md §12, stage 2d). Three separate marks plus a technical one:
* the shift — «התחלת יום» … «סיום יום» (a shift started on an earlier day and never ended is not today's shift);
* where today — «משרד» / «שטח» / «מעבדה» / «מהבית» (helps to plan trips and the lab);
* the availability — «זמין למענה» / «בטיפול» / «אצל לקוח» / «בהפסקה» / «לא זמין» / «סיים יום»;
* the connection — the portal's heartbeat (online / idle / offline), never a decision of anybody.
Being on a shift is not working on a ticket (that is the timer). «הגעתי» on a visit sets «אצל לקוח»; going back to «זמין למענה» is
only explicit. Someone else's presence is changed only with «שינוי נוכחות של אחרים» or by a manager (`manager.can_fix_presence` —
today's «מנהל תורן» has it for his day, owner 2026-12-04) and only with a reason.
One row per technician (`svc_presence`) — a reload, a second browser or a phone never make a second shift; every change is a row of
`svc_presence_events` (never deleted).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcPresence, SvcPresenceEvent
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import ActionError

STATUSES = {"available": "זמין למענה", "busy": "בטיפול", "onsite": "אצל לקוח", "break": "בהפסקה",
            "unavailable": "לא זמין", "done": "סיים יום"}
PLACES = {"office": "משרד", "field": "שטח", "lab": "מעבדה", "home": "מהבית"}
ONLINE_S = 120          # a heartbeat every minute from an open portal
IDLE_S = 30 * 60


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _today(now: datetime):
    return now.astimezone(cfg.TZ).date()


def on_shift(p: Optional[SvcPresence], now: Optional[datetime] = None) -> bool:
    now = now or _now()
    return bool(p and p.shift_started_at and not p.shift_ended_at and _today(p.shift_started_at) == _today(now))


def connection(p: Optional[SvcPresence], now: Optional[datetime] = None) -> str:
    now = now or _now()
    if not p or not p.seen_at:
        return "offline"
    age = (now - p.seen_at).total_seconds()
    return "online" if age <= ONLINE_S else "idle" if age <= IDLE_S else "offline"


def view(p: Optional[SvcPresence], user: User, now: Optional[datetime] = None, onsite_alert_min: int = 180) -> dict:
    now = now or _now()
    shift = on_shift(p, now)
    status = (p.status if p and shift else None) or ("done" if p and p.shift_ended_at and _today(p.shift_ended_at) == _today(now) else None)
    place = p.place if p and shift else None
    since = p.status_since if p and shift else None
    return {
        "user_id": str(user.id), "name": user.full_name or user.username,
        "on_shift": shift, "shift_started_at": p.shift_started_at.isoformat() if shift else None,
        "status": status, "status_label": STATUSES.get(status) if status else "לא התחיל/ה יום",
        "place": place, "place_label": PLACES.get(place) if place else None,
        "since": since.isoformat() if since else None, "note": (p.note if p and shift else None),
        "connection": connection(p, now),
        "stale_shift": bool(p and p.shift_started_at and not p.shift_ended_at and not shift),   # yesterday's shift never ended
        "onsite_long": bool(shift and status == "onsite" and since and since < now - timedelta(minutes=onsite_alert_min)),
    }


async def row_of(db: AsyncSession, user_id) -> SvcPresence:
    p = await db.get(SvcPresence, user_id)
    if p is None:
        p = SvcPresence(user_id=user_id)
        db.add(p)
    return p


def _event(db: AsyncSession, user_id, kind: str, before, after, source: str, by: Optional[User], reason: str = "") -> None:
    db.add(SvcPresenceEvent(user_id=user_id, kind=kind, before=before, after=after, source=source, by_user_id=by.id if by else None,
                            reason=(reason or "").strip()[:500] or None, at=_now()))


async def heartbeat(db: AsyncSession, user: User) -> SvcPresence:
    p = await row_of(db, user.id)
    p.seen_at = _now()
    await db.commit()
    return p


async def change(db: AsyncSession, target: User, actor: User, *, shift: Optional[str] = None, place: Optional[str] = None,
                 status: Optional[str] = None, note: Optional[str] = None, reason: str = "", source: Optional[str] = None,
                 commit: bool = True) -> SvcPresence:
    """One person's change (their own, or a manager's fix with a reason). shift: start / end."""
    from app.services.service_calls import manager
    if shift not in (None, "start", "end"):
        raise ActionError(422, "פעולה לא מוכרת")
    if place not in (None, "") and place not in PLACES:
        raise ActionError(422, "מקום לא מוכר")
    if status is not None and status not in STATUSES:
        raise ActionError(422, "מצב לא מוכר")
    other = target.id != actor.id
    if other and source != "visit":
        if not await manager.can_fix_presence(db, actor):
            raise ActionError(403, "שינוי הנוכחות של מישהו אחר — למנהל התורן או בהרשאה «שינוי נוכחות של אחרים»")
        if not (reason or "").strip():
            raise ActionError(422, "כותבים סיבה לתיקון")
    src = source or ("manager" if other else "person")
    now = _now()
    p = await row_of(db, target.id)
    if status == "done":
        shift, status = "end", None
    if shift == "end":
        if not on_shift(p, now):
            raise ActionError(409, "היום עוד לא התחיל")
        _event(db, target.id, "shift_end", p.status, "done", src, actor, reason)
        p.shift_ended_at, p.status, p.status_since = now, "done", now
    elif shift == "start" or (status is not None and not on_shift(p, now)):
        if on_shift(p, now) and shift == "start":
            raise ActionError(409, "היום כבר התחיל")
        if p.shift_started_at and not p.shift_ended_at:        # a shift of an earlier day that nobody ended
            _event(db, target.id, "shift_end", p.status, "done", "auto", None, "יום קודם שלא נסגר")
        _event(db, target.id, "shift_start", None, status or "available", src, actor, reason)
        p.shift_started_at, p.shift_ended_at, p.place, p.note = now, None, None, None
        p.status, p.status_since = status or "available", now
        status = None
    if status is not None and status != p.status:
        _event(db, target.id, "status", p.status, status, src, actor, reason)
        p.status, p.status_since = status, now
    if place is not None and (place or None) != p.place:
        if not on_shift(p, now):
            raise ActionError(409, "קודם «התחלת יום»")
        _event(db, target.id, "place", p.place, place or None, src, actor, reason)
        p.place = place or None
    if note is not None and on_shift(p, now):
        p.note = note.strip()[:200] or None
    p.updated_by = actor.username
    if commit:
        await db.commit()
    return p


async def at_customer(db: AsyncSession, user: User) -> None:
    """«הגעתי» on a visit → «אצל לקוח» (and the day starts if it did not); never commits."""
    p = await db.get(SvcPresence, user.id)
    if p is not None and on_shift(p) and p.status == "onsite":
        return
    await change(db, user, user, status="onsite", source="visit", commit=False)
    p = await db.get(SvcPresence, user.id)
    if p is not None and on_shift(p) and not p.place:
        p.place = "field"


async def team(db: AsyncSession, onsite_alert_min: int = 180, now: Optional[datetime] = None) -> list[dict]:
    """Every active user who has a presence row — those on today's shift first."""
    now = now or _now()
    rows = (await db.execute(select(SvcPresence, User).join(User, User.id == SvcPresence.user_id).where(User.is_active.is_(True)))).all()
    out = [view(p, u, now, onsite_alert_min) for p, u in rows]
    out = [x for x in out if x["on_shift"] or x["status"] == "done" or x["connection"] != "offline"]
    out.sort(key=lambda x: (not x["on_shift"], x["name"]))
    return out


async def history(db: AsyncSession, user_id, day) -> list[dict]:
    start = cfg.day_start(day)
    rows = (await db.execute(select(SvcPresenceEvent).where(SvcPresenceEvent.user_id == user_id, SvcPresenceEvent.at >= start,
                                                            SvcPresenceEvent.at < start + timedelta(days=1)).order_by(SvcPresenceEvent.at))).scalars().all()
    names = {u.id: (u.full_name or u.username) for u in (await db.execute(select(User).where(User.id.in_({r.by_user_id for r in rows if r.by_user_id})))).scalars()} if rows else {}
    lab = {**STATUSES, **PLACES}
    return [{"at": r.at.isoformat(), "kind": r.kind, "before": lab.get(r.before or "", r.before), "after": lab.get(r.after or "", r.after),
             "source": r.source, "by": names.get(r.by_user_id), "reason": r.reason} for r in rows]
