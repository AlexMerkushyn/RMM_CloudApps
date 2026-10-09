"""
State of the portal's security settings for «ניהול» → «אבטחה וגישה» (docs/MODULES_HUB.md § אבטחה וגישה, 2026-10-09):
the portal SSL, the login (two-factor with Duo) and the remote access through Cloudflare — the same shape as
services/module_status.py so the page reuses the hub's cards, pages and wizards. Our DB only, no external call.
"""
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.module_status import _out

KEYS = ("ssl", "login", "remote")


async def _ssl(db: AsyncSession, s) -> dict:
    from app.models.tls import TlsCertificate
    cert = await db.get(TlsCertificate, s.tls_active_cert_id) if s.tls_active_cert_id else None
    certs = (await db.execute(select(func.count()).select_from(TlsCertificate))).scalar() or 0
    days = None
    if cert and cert.not_after:
        na = cert.not_after if cert.not_after.tzinfo else cert.not_after.replace(tzinfo=timezone.utc)
        days = (na - datetime.now(timezone.utc)).days
    metrics = [{"label": "ימים לתפוגה", "value": days if days is not None else "—"}, {"label": "תעודות", "value": certs}]
    if not s.tls_https or not cert:
        return _out("setup", "הפורטל עובד בלי HTTPS — סיסמאות עוברות בלי הצפנה", metrics, configured=False,
                    next_step="האשף מסביר: Let's Encrypt (חינם, מתחדש לבד) או תעודה קיימת")
    domains = ", ".join((cert.domains or [])[:3])
    if days is not None and days < 0:
        return _out("error", f"התעודה פגה ({domains})", metrics)
    if days is not None and days <= 14:
        return _out("warn", f"התעודה פגה בעוד {days} ימים" + (" — Let's Encrypt מחדש אוטומטית" if cert.source == "letsencrypt" else ""), metrics)
    port = s.tls_https_port or 443
    return _out("ok", f"HTTPS · {domains}" + (f" · פורט {port}" if port != 443 else ""), metrics)


async def _login(db: AsyncSession, s) -> dict:
    from app.models.user import User
    from app.models.user_group import UserGroup
    active = (await db.execute(select(func.count()).select_from(User).where(User.is_active.isnot(False)))).scalar() or 0
    with_mfa = (await db.execute(select(func.count()).select_from(User).where(User.is_active.isnot(False), User.mfa_enabled.is_(True)))).scalar() or 0
    creators_without = (await db.execute(select(func.count()).select_from(User).join(UserGroup, UserGroup.id == User.group_id)
                                         .where(User.is_active.isnot(False), UserGroup.is_superuser.is_(True), User.mfa_enabled.isnot(True)))).scalar() or 0
    metrics = [{"label": "משתמשים עם 2FA", "value": with_mfa}, {"label": "משתמשים פעילים", "value": active}]
    if not (s.duo_client_id and s.duo_client_secret_enc and s.duo_api_host):
        return _out("setup", "אימות דו-שלבי לא הוגדר — כניסה בסיסמה בלבד", metrics, configured=False, next_step="האשף מסביר איך לחבר Duo")
    if not s.duo_enabled:
        return _out("idle", "Duo מוגדר אבל כבוי", metrics, next_step="להפעיל את Duo בהגדרות")
    if creators_without:
        return _out("warn", f"{creators_without} משתמשי Creator בלי 2FA", metrics, next_step="«משתמשים» ← להפעיל 2FA למשתמשים")
    return _out("ok", f"Duo פעיל · {with_mfa} מתוך {active} משתמשים עם 2FA", metrics)


async def _remote(db: AsyncSession, s) -> dict:
    from app.services import remote_access
    r = remote_access.normalize(s.remote_access)
    metrics = [{"label": "כניסה בלי טופס (SSO)", "value": "כן" if r["sso_enabled"] else "לא"}]
    if not r["enabled"]:
        if r["tunnel_url"] or r["team_domain"]:
            return _out("idle", "מוגדר וכבוי — הגישה רק מהכתובת הישירה", metrics)
        return _out("idle", "כבוי — אופציונלי: גישה מבחוץ דרך Cloudflare בלי לפתוח פורטים", metrics, configured=False,
                    next_step="האשף מסביר איך להקים Cloudflare Tunnel + Access")
    if not (r["team_domain"] and r["audiences"] and r["tunnel_url"]):
        return _out("warn", "פעיל אבל חסרים פרטי Cloudflare (team domain / AUD / כתובת)", metrics)
    return _out("ok", f"פעיל · {r['tunnel_url']}", metrics)


async def status(db: AsyncSession) -> dict:
    from app.routers.backup import get_or_create_settings
    s = await get_or_create_settings(db)
    out = {}
    for key, fn in (("ssl", _ssl), ("login", _login), ("remote", _remote)):
        try:
            res = await fn(db, s)
        except Exception as e:                       # one part never breaks the page
            await db.rollback()
            res = _out("warn", f"לא ניתן לבדוק את המצב ({type(e).__name__})")
        res["enabled"] = True
        out[key] = res
    return out
