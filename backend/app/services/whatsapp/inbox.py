"""Storing incoming messages / delivery reports (webhook, polling and the simulator share it). Async (API + tasks)."""
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.whatsapp import WhatsAppEvent, WhatsAppInbound
from app.services.whatsapp.providers import Delivery, Incoming

DELIVERY_ORDER = {"sent": 1, "delivered": 2, "read": 3, "failed": 9}


async def store(db: AsyncSession, provider: str, incoming: list[Incoming], deliveries: list[Delivery]) -> list[str]:
    """Inserts new messages (a repeated delivery of the same message id is ignored); returns the phones to process."""
    phones = []
    for inc in incoming:
        res = await db.execute(insert(WhatsAppInbound).values(
            provider=provider, message_id=inc.message_id[:255], phone=inc.phone, profile_name=(inc.profile_name or "")[:255] or None,
            kind=inc.kind, text=inc.text, media=inc.media, raw=inc.raw).on_conflict_do_nothing(index_elements=["message_id"])
            .returning(WhatsAppInbound.id))
        if res.first() is not None and inc.phone not in phones:
            phones.append(inc.phone)
    for d in deliveries:
        if not d.message_id:
            continue
        ev = (await db.execute(select(WhatsAppEvent).where(WhatsAppEvent.provider_message_id == d.message_id).limit(1))).scalars().first()
        if ev is None:
            continue
        if DELIVERY_ORDER.get(d.status, 0) >= DELIVERY_ORDER.get(ev.delivery or "", 0):
            await db.execute(update(WhatsAppEvent).where(WhatsAppEvent.id == ev.id).values(delivery=d.status))
        if d.status == "failed":
            db.add(WhatsAppEvent(conversation_id=ev.conversation_id, phone=ev.phone, direction="error", kind="delivery",
                                 text=f"ההודעה לא נמסרה: {d.error or ''}".strip(), ok=False, details={"message_id": d.message_id}))
    await db.commit()
    return phones
