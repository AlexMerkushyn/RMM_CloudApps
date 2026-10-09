"""Storing incoming messages / delivery reports of the «בוט טכנאים» number (webhook and the simulator share it)."""
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.wa_relay import WrEvent, WrInbound
from app.services.whatsapp.inbox import DELIVERY_ORDER
from app.services.whatsapp.providers import Delivery, Incoming


async def store(db: AsyncSession, provider: str, incoming: list[Incoming], deliveries: list[Delivery]) -> int:
    """Inserts new messages (a repeated delivery of the same message id is ignored); returns how many are new."""
    new = 0
    for inc in incoming:
        res = await db.execute(insert(WrInbound).values(
            provider=provider, message_id=inc.message_id[:255], phone=inc.phone, profile_name=(inc.profile_name or "")[:255] or None,
            kind=inc.kind, text=inc.text, media=inc.media, raw=inc.raw).on_conflict_do_nothing(index_elements=["message_id"])
            .returning(WrInbound.id))
        if res.first() is not None:
            new += 1
    for d in deliveries:
        if not d.message_id:
            continue
        ev = (await db.execute(select(WrEvent).where(WrEvent.provider_message_id == d.message_id).limit(1))).scalars().first()
        if ev is None:
            continue
        if DELIVERY_ORDER.get(d.status, 0) >= DELIVERY_ORDER.get(ev.delivery or "", 0):
            await db.execute(update(WrEvent).where(WrEvent.id == ev.id).values(delivery=d.status))
        if d.status == "failed":
            db.add(WrEvent(session_id=ev.session_id, phone=ev.phone, party=ev.party, direction="error", kind="delivery",
                           text=f"ההודעה לא נמסרה: {d.error or ''}".strip(), ok=False, details={"message_id": d.message_id}))
    await db.commit()
    return new
