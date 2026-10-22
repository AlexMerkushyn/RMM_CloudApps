"""
«שכחתי סיסמה» on the login page (owner 2026-10-22): the user leaves a username or an e-mail; the portal e-mails the
recipients set in «ניהול» → «דואר יוצא» (system_settings.password_help_recipients) — or, when none is set, the Creator
group — that this user forgot the password, with a link to «משתמשים». Nothing is reset by itself: a Creator resets the
password there (it ends the user's sessions and e-mails a temporary one).

The answer to the page is always the same (no way to learn which usernames exist); the e-mail goes only for an existing
active user, at most once in THROTTLE seconds per user (Redis; without Redis — still sent, the login limiter guards).
"""
import html
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system_settings import SystemSettings
from app.models.user import User

log = logging.getLogger(__name__)
THROTTLE = 15 * 60


def split(text) -> list[str]:
    return list(dict.fromkeys(e.strip().lower() for e in (text or "").replace(";", ",").split(",") if "@" in e.strip()))


async def recipients(db: AsyncSession) -> list[str]:
    stored = (await db.execute(select(SystemSettings.password_help_recipients).order_by(SystemSettings.id).limit(1))).scalar()
    if split(stored):
        return split(stored)
    from app.services.user_groups import creator_emails
    return await creator_emails(db)


def _throttled(user_id) -> bool:
    try:
        import redis
        from app.core.config import settings
        return not redis.from_url(settings.REDIS_URL, socket_timeout=2).set(f"pwhelp:{user_id}", "1", nx=True, ex=THROTTLE)
    except Exception:
        return False


async def request(db: AsyncSession, login: str, ip: str) -> str:
    """Returns what happened (for the audit log only): sent / unknown / inactive / throttled / no_recipients / failed."""
    key = (login or "").strip().lower()
    if not key:
        return "empty"
    user = (await db.execute(select(User).where(or_(func.lower(User.username) == key, func.lower(User.email) == key)))).scalars().first()
    if user is None:
        return "unknown"
    if not user.is_active:
        return "inactive"
    if _throttled(user.id):
        return "throttled"
    to = await recipients(db)
    if not to:
        return "no_recipients"
    from app.routers.internal_kms import _portal_url
    from app.services.domain_email_service import SmtpNotConfigured, resolve_any_smtp, send_html
    base = await _portal_url(db)
    when = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Jerusalem")).strftime("%d.%m.%Y %H:%M")
    e = lambda v: html.escape(str(v or ""))  # noqa: E731
    name = user.full_name or user.username
    body = (f'<div dir="rtl" style="font-family:Arial,sans-serif;font-size:14px">'
            f'<h2 style="margin:0 0 8px">בקשה לאיפוס סיסמה</h2>'
            f'<p>המשתמש <b>{e(name)}</b> לחץ «שכחתי סיסמה» במסך הכניסה לפורטל ומבקש להחליף את הסיסמה.</p>'
            f'<table style="border-collapse:collapse">'
            f'<tr><td style="padding:3px 10px;color:#555">שם משתמש</td><td dir="ltr">{e(user.username)}</td></tr>'
            f'<tr><td style="padding:3px 10px;color:#555">דוא״ל</td><td dir="ltr">{e(user.email)}</td></tr>'
            f'<tr><td style="padding:3px 10px;color:#555">מתי</td><td>{e(when)}</td></tr>'
            f'<tr><td style="padding:3px 10px;color:#555">מכתובת</td><td dir="ltr">{e(ip)}</td></tr></table>'
            + (f'<p><a href="{e(base)}/users">פתיחת «משתמשים» בפורטל</a> — שם «איפוס סיסמה» יוצר סיסמה זמנית ושולח אותה למשתמש.</p>' if base else
               '<p>בפורטל: «משתמשים» ← המשתמש ← «איפוס סיסמה».</p>')
            + '<p style="color:#888;font-size:12px">אם לא ציפיתם לבקשה הזו — ייתכן שמישהו אחר הקליד את שם המשתמש. הסיסמה לא שונתה.</p></div>')
    try:
        ok, err = await send_html(await resolve_any_smtp(db), to, f"בקשה לאיפוס סיסמה — {name}", body)
    except SmtpNotConfigured as ex:
        ok, err = False, str(ex)
    if not ok:
        log.warning("password help mail for %s: %s", user.username, err)
        return "failed"
    return "sent"
