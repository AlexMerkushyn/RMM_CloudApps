"""
app/services/mail2priority/settings_store.py — the settings row and the decrypted snapshot for the worker.

The worker and the Priority/SMTP calls receive a plain dict (settings_snapshot) with decrypted
passwords, exactly as in the original service; the API never returns the passwords.
"""
import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_password
from app.services.mail2priority import ignore
from app.models.mail2priority import Mail2PrioritySettings

logger = logging.getLogger(__name__)


class SettingsNotSaved(Exception):
    """No settings row yet (the original answered 400 «ההגדרות לא נשמרו»)."""


def decrypt(value: bytes | None) -> str:
    """Empty for no value or a value encrypted with another key (logged, never raised)."""
    if not value:
        return ""
    try:
        return decrypt_password(bytes(value))
    except Exception as exc:
        logger.error("Mail2Priority: password decryption failed (%s) — ENCRYPTION_KEY changed?", type(exc).__name__)
        return ""


async def get_settings(db: AsyncSession) -> Mail2PrioritySettings | None:
    return (await db.execute(select(Mail2PrioritySettings).where(Mail2PrioritySettings.id == 1))).scalar_one_or_none()


async def get_or_create_settings(db: AsyncSession) -> Mail2PrioritySettings:
    row = await get_settings(db)
    if row is None:
        row = Mail2PrioritySettings(id=1, scan_since=date.today())
        db.add(row)
        await db.flush()
        logger.info("Mail2Priority: created the initial settings row")
    return row


def snapshot_of(s: Mail2PrioritySettings) -> dict:
    return {
        "priority_base_url": s.priority_base_url,
        "priority_api_user": s.priority_api_user,
        "priority_api_pass": decrypt(s.priority_api_pass_enc),
        "imap_server": s.imap_server,
        "imap_port": s.imap_port,
        "imap_email": s.imap_email,
        "imap_password": decrypt(s.imap_password_enc),
        "imap_folder": s.imap_folder,
        "scan_since": s.scan_since,
        "poll_interval_seconds": s.poll_interval_seconds,
        "is_mock_mode": s.is_mock_mode,
        "attachments_restrict_enabled": bool(s.attachments_restrict_enabled),
        "attachments_allowed_ext": s.attachments_allowed_ext,
        "attachments_max_mb": s.attachments_max_mb,
        "autoreply_enabled": bool(s.autoreply_enabled),
        "autoreply_from_name": s.autoreply_from_name,
        "autoreply_subject": s.autoreply_subject,
        "autoreply_body": s.autoreply_body,
        "autoreply_daily_limit": 3 if s.autoreply_daily_limit is None else s.autoreply_daily_limit,
        "autoreply_attachment_name": s.autoreply_attachment_name,
        "autoreply_attachment_data": s.autoreply_attachment_data,
        "smtp_server": s.smtp_server,
        "smtp_port": s.smtp_port,
        "smtp_security": s.smtp_security,
        "smtp_user": s.smtp_user,
        "smtp_password": decrypt(s.smtp_password_enc),
        "ignored_senders": ignore.parse(s.ignored_senders)[0],
    }


async def build_snapshot(db: AsyncSession) -> dict:
    row = await get_settings(db)
    if row is None:
        raise SettingsNotSaved()
    return snapshot_of(row)
