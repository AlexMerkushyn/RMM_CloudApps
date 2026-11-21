"""
Followers and mentions (CONCEPT.md §9 Т16, stage 5a-3) — inside the portal only, never sent to the customer or to Priority.
* «מעקב»: a person follows a ticket (himself, or added by a colleague); the bell shows him the ticket's changes made by others
  since he last opened the card (`seen_at`, set when he opens it).
* A mention comes with an internal note: «לידיעה» (info — done when the person marks it seen) or «נדרשת תשובה עד» (answer — a
  due time; done when he answers — the answer is an internal note too). The bell: the mentioned person; an answer past its due
  time also goes to who asked.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcEvent, SvcFollower, SvcMention, SvcMessage, SvcTicket
from app.models.user import User
from app.services.service_calls.actions import MAX_TEXT, ActionError, display_name

MAX_MENTIONS = 10
KINDS = {"info": "לידיעה", "answer": "נדרשת תשובה"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _active_user(db: AsyncSession, user_id) -> User:
    try:
        u = await db.get(User, uuid.UUID(str(user_id)))
    except ValueError:
        u = None
    if u is None or not u.is_active:
        raise ActionError(422, "בוחרים משתמש פעיל")
    return u


async def note(db: AsyncSession, t: SvcTicket, user: User, text: str, mentions: list[dict]) -> SvcMessage:
    """An internal note with its mentions (one commit)."""
    text = (text or "").strip()
    if not text:
        raise ActionError(422, "ההערה ריקה")
    if len(text) > MAX_TEXT:
        raise ActionError(422, f"ההערה ארוכה מדי (עד {MAX_TEXT} תווים)")
    if len(mentions or []) > MAX_MENTIONS:
        raise ActionError(422, f"עד {MAX_MENTIONS} אזכורים")
    now = _now()
    checked = []
    for m in mentions or []:
        u = await _active_user(db, m.get("user_id"))
        if u.id == user.id:
            raise ActionError(422, "לא מזכירים את עצמך")
        kind = m.get("kind") if m.get("kind") in KINDS else "info"
        due = m.get("due_at")
        if kind == "answer":
            if not due:
                raise ActionError(422, "«נדרשת תשובה» — עד מתי?")
            if due <= now:
                raise ActionError(422, "מועד התשובה כבר עבר")
        checked.append((u, kind, due if kind == "answer" else None))
    msg = SvcMessage(ticket_id=t.id, kind="internal", source="internal", author=display_name(user), text=text, user_id=user.id, at=now)
    db.add(msg)
    await db.flush()
    for u, kind, due in checked:
        db.add(SvcMention(ticket_id=t.id, message_id=msg.id, from_id=user.id, to_id=u.id, kind=kind, due_at=due))
        db.add(SvcEvent(ticket_id=t.id, kind="mention", source="portal", user_id=user.id, at=now,
                        data={"to": u.username, "kind": KINDS[kind], **({"due": due.isoformat()} if due else {})}))
    t.last_tech_at = now
    db.add(SvcEvent(ticket_id=t.id, kind="note", source="portal", user_id=user.id, at=now, data={}))
    await db.commit()
    return msg


async def _mine(db: AsyncSession, mention_id: int, user: User) -> tuple[SvcMention, SvcTicket]:
    m = await db.get(SvcMention, mention_id)
    if m is None or m.to_id != user.id:
        raise ActionError(404, "האזכור לא נמצא")
    if m.state != "open":
        raise ActionError(409, "כבר טופל")
    return m, await db.get(SvcTicket, m.ticket_id)


async def answer(db: AsyncSession, mention_id: int, user: User, text: str) -> SvcTicket:
    m, t = await _mine(db, mention_id, user)
    text = (text or "").strip()
    if not text:
        raise ActionError(422, "כותבים את התשובה")
    asker = await db.get(User, m.from_id) if m.from_id else None
    now = _now()
    db.add(SvcMessage(ticket_id=t.id, kind="internal", source="internal", author=display_name(user), user_id=user.id, at=now,
                      text=f"↩ תשובה ל-{display_name(asker) if asker else '—'}: {text[:MAX_TEXT]}"))
    m.state, m.answer, m.done_at = "done", text[:MAX_TEXT], now
    t.last_tech_at = now
    db.add(SvcEvent(ticket_id=t.id, kind="mention_answered", source="portal", user_id=user.id, at=now, data={"late": bool(m.due_at and now > m.due_at)}))
    await db.commit()
    return t


async def seen(db: AsyncSession, mention_id: int, user: User) -> SvcTicket:
    m, t = await _mine(db, mention_id, user)
    if m.kind != "info":
        raise ActionError(409, "על «נדרשת תשובה» עונים")
    m.state, m.done_at = "done", _now()
    await db.commit()
    return t


async def follow(db: AsyncSession, t: SvcTicket, actor: User, on: bool, user_id=None) -> None:
    target = actor if user_id in (None, "", str(actor.id)) else await _active_user(db, user_id)
    row = await db.get(SvcFollower, (t.id, target.id))
    if on and row is None:
        db.add(SvcFollower(ticket_id=t.id, user_id=target.id, added_by=actor.username, seen_at=_now()))
    elif not on and row is not None:
        if target.id != actor.id:
            raise ActionError(403, "רק העוקב עצמו מפסיק לעקוב")
        await db.delete(row)
    await db.commit()


async def touch(db: AsyncSession, t: SvcTicket, user: User) -> None:
    """The follower opened the card — what he saw is no longer new."""
    row = await db.get(SvcFollower, (t.id, user.id))
    if row is not None:
        row.seen_at = _now()
        await db.commit()


async def card(db: AsyncSession, t: SvcTicket, me: User) -> dict:
    followers = (await db.execute(select(SvcFollower, User).join(User, User.id == SvcFollower.user_id).where(SvcFollower.ticket_id == t.id))).all()
    ms = (await db.execute(select(SvcMention).where(SvcMention.ticket_id == t.id).order_by(SvcMention.created_at.desc()).limit(50))).scalars().all()
    ids = {x for m in ms for x in (m.from_id, m.to_id) if x}
    names = {u.id: display_name(u) for u in (await db.execute(select(User).where(User.id.in_(ids)))).scalars()} if ids else {}
    now = _now()
    return {"followers": [{"id": str(u.id), "name": display_name(u)} for _f, u in followers],
            "following": any(f.user_id == me.id for f, _u in followers),
            "mentions": [{"id": m.id, "from": names.get(m.from_id), "to": names.get(m.to_id), "kind": m.kind, "kind_label": KINDS[m.kind],
                          "due_at": m.due_at.isoformat() if m.due_at else None, "state": m.state, "answer": m.answer,
                          "late": bool(m.kind == "answer" and m.due_at and ((m.done_at or now) > m.due_at)),
                          "to_me": m.to_id == me.id, "at": m.created_at.isoformat()} for m in ms]}
