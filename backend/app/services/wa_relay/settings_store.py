"""wr_settings row and the decrypted snapshot (plain dict) the Celery engine and the test buttons work with."""
import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.wa_relay import WrSettings
from app.models.whatsapp import WhatsAppSettings
from app.services.mail2priority.settings_store import decrypt
from app.services.wa_relay.flow_config import normalize_flow


async def get_or_create(db: AsyncSession) -> WrSettings:
    row = await db.get(WrSettings, 1)
    if row is None:
        row = WrSettings(id=1, webhook_token=secrets.token_urlsafe(24), flow={})
        db.add(row)
        await db.commit()
        await db.refresh(row)
    elif not row.webhook_token:
        row.webhook_token = secrets.token_urlsafe(24)
        await db.commit()
    return row


def snapshot_of(row: WrSettings, ticket_bot: WhatsAppSettings | None) -> dict:
    reuse = bool(row.meta_reuse_ticket_bot and ticket_bot)
    return {
        "enabled": bool(row.enabled), "provider": row.provider, "webhook_token": row.webhook_token,
        "meta_phone_number_id": row.meta_phone_number_id, "meta_waba_id": row.meta_waba_id,
        "meta_access_token": decrypt(ticket_bot.meta_access_token_enc if reuse else row.meta_access_token_enc),
        "meta_app_secret": decrypt(ticket_bot.meta_app_secret_enc if reuse else row.meta_app_secret_enc),
        "meta_verify_token": row.meta_verify_token, "meta_api_version": row.meta_api_version or "v21.0",
        "meta_reuse_ticket_bot": bool(row.meta_reuse_ticket_bot),
        "display_phone": row.display_phone, "bot_name": row.bot_name or "", "alert_emails": row.alert_emails or "",
        "flow": normalize_flow(row.flow),
    }


async def build_snapshot(db: AsyncSession) -> dict:
    row = await get_or_create(db)
    return snapshot_of(row, await db.get(WhatsAppSettings, 1))


def build_snapshot_sync(s: Session) -> dict | None:
    row = s.get(WrSettings, 1)
    if row is None:
        return None
    return snapshot_of(row, s.execute(select(WhatsAppSettings).where(WhatsAppSettings.id == 1)).scalars().first())
