"""wa_settings row and the decrypted snapshot (plain dict) the Celery engine and the test buttons work with."""
import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.mail2priority import Mail2PrioritySettings
from app.models.whatsapp import WhatsAppSettings
from app.services.mail2priority.settings_store import decrypt
from app.services.whatsapp.flow_config import normalize_flow


async def get_or_create(db: AsyncSession) -> WhatsAppSettings:
    row = await db.get(WhatsAppSettings, 1)
    if row is None:
        row = WhatsAppSettings(id=1, webhook_token=secrets.token_urlsafe(24), flow={})
        db.add(row)
        await db.commit()
        await db.refresh(row)
    elif not row.webhook_token:
        row.webhook_token = secrets.token_urlsafe(24)
        await db.commit()
    return row


def _priority(row: WhatsAppSettings, m2p: Mail2PrioritySettings | None) -> dict:
    if row.priority_source == "m2p":
        if not m2p:
            return {"priority_base_url": "", "priority_api_user": "", "priority_api_pass": "", "priority_from": "m2p"}
        return {"priority_base_url": m2p.priority_base_url or "", "priority_api_user": m2p.priority_api_user or "",
                "priority_api_pass": decrypt(m2p.priority_api_pass_enc), "priority_from": "m2p"}
    return {"priority_base_url": row.priority_base_url or "", "priority_api_user": row.priority_api_user or "",
            "priority_api_pass": decrypt(row.priority_api_pass_enc), "priority_from": "own"}


def snapshot_of(row: WhatsAppSettings, m2p: Mail2PrioritySettings | None) -> dict:
    return {
        "enabled": bool(row.enabled), "provider": row.provider, "receive_mode": row.receive_mode,
        "webhook_token": row.webhook_token,
        "meta_phone_number_id": row.meta_phone_number_id, "meta_waba_id": row.meta_waba_id,
        "meta_access_token": decrypt(row.meta_access_token_enc),
        "meta_app_secret": decrypt(row.meta_app_secret_enc), "meta_verify_token": row.meta_verify_token,
        "meta_api_version": row.meta_api_version or "v21.0",
        "green_api_url": row.green_api_url, "green_id_instance": row.green_id_instance,
        "green_api_token": decrypt(row.green_api_token_enc),
        "display_phone": row.display_phone, "bot_name": row.bot_name or "",
        "signature": row.signature or "", "signature_enabled": bool(row.signature_enabled),
        "logo": (row.logo_name, row.logo_mime, bytes(row.logo_data)) if row.logo_data else None,
        "is_mock": bool(row.is_mock_mode), "alert_emails": row.alert_emails or "",
        "flow": normalize_flow(row.flow), **_priority(row, m2p),
    }


async def build_snapshot(db: AsyncSession) -> dict:
    row = await get_or_create(db)
    m2p = await db.get(Mail2PrioritySettings, 1)
    return snapshot_of(row, m2p)


def build_snapshot_sync(s: Session) -> dict | None:
    row = s.get(WhatsAppSettings, 1)
    if row is None:
        return None
    m2p = s.execute(select(Mail2PrioritySettings).where(Mail2PrioritySettings.id == 1)).scalars().first()
    return snapshot_of(row, m2p)
