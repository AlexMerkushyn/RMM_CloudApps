"""
Two-factor login through Duo (Web SDK v4 / Universal Prompt) and the Creator-only e-mail fallback.

Flow: /auth/token checks the password; for a user with mfa_enabled (and Duo switched on) it returns
{mfa_required, mfa_token, duo_auth_url} instead of a session token. The browser goes to Duo, Duo sends it
back to <portal>/login/duo-callback?state&duo_code, the page posts both to /auth/mfa/duo/callback and gets
the session token. The pending login lives in Redis for 10 minutes; without Redis MFA fails closed.
When Duo is unreachable only Creator users may get a one-time code by e-mail (/auth/mfa/email/*).
"""
import asyncio
import hashlib
import hmac
import html
import json
import logging
import secrets
import time
import warnings
from dataclasses import dataclass

import redis.asyncio as aioredis
from duo_universal import Client as DuoClient
from duo_universal import DuoException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decrypt_password
from app.models.system_settings import SystemSettings
from app.models.user import User

log = logging.getLogger(__name__)
# Duo client secrets are 40 characters by design; PyJWT warns about HS512 keys shorter than 64 bytes
warnings.filterwarnings("ignore", message="The HMAC key is .* below the minimum recommended length")

PENDING_TTL = 600
EMAIL_CODE_TTL = 600
EMAIL_MAX_ATTEMPTS = 5
EMAIL_RESEND_SECONDS = 60
DUO_TIMEOUT = 15


class MfaUnavailable(Exception):
    """Redis (pending logins) is down: MFA cannot run, so the login is refused."""


class MfaError(ValueError):
    pass


@dataclass
class DuoConfig:
    enabled: bool
    client_id: str | None
    client_secret: str | None
    api_host: str | None
    username_field: str
    portal_url: str | None
    portal_https: bool = False     # the portal itself serves HTTPS (system_settings.tls_https)

    @property
    def active(self) -> bool:
        return bool(self.enabled and self.client_id and self.client_secret and self.api_host)


async def load_duo(db: AsyncSession) -> DuoConfig:
    row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
    if not row:
        return DuoConfig(False, None, None, None, "username", None)
    secret = None
    if row.duo_client_secret_enc:
        try:
            secret = decrypt_password(bytes(row.duo_client_secret_enc))
        except Exception:
            log.error("Duo client secret cannot be decrypted (ENCRYPTION_KEY changed?)")
    return DuoConfig(bool(row.duo_enabled), row.duo_client_id, secret, row.duo_api_host,
                     row.duo_username_field or "username", row.portal_url, bool(row.tls_https))


def duo_username(cfg: DuoConfig, user: User) -> str:
    return (user.email if cfg.username_field == "email" else user.username) or user.username


def _client(cfg: DuoConfig, redirect_uri: str) -> DuoClient:
    return DuoClient(cfg.client_id, cfg.client_secret, cfg.api_host, redirect_uri)


def _duo_error(e: Exception) -> str:
    """DuoException wraps Duo's JSON answer ({'message', 'message_detail'}) or the network error."""
    arg = e.args[0] if e.args else None
    if isinstance(arg, Exception) and arg.args:
        arg = arg.args[0]
    if isinstance(arg, dict):
        text = f"{arg.get('message', '')}: {arg.get('message_detail', '')}".strip(": ")
        if arg.get("message") == "invalid_client":
            text += " — יש לבדוק Client ID ו-Client Secret"
        return text[:300]
    return (str(e) or type(e).__name__)[:300]


async def duo_health(cfg: DuoConfig) -> tuple[bool, str | None]:
    if not cfg.active:
        return False, "Duo לא מוגדר"
    try:
        client = _client(cfg, "https://localhost/duo-health")
        await asyncio.wait_for(asyncio.to_thread(client.health_check), DUO_TIMEOUT)
        return True, None
    except asyncio.TimeoutError:
        return False, "Duo לא ענה בזמן"
    except Exception as e:  # DuoException, network, or invalid config (e.g. a client id of the wrong length)
        return False, _duo_error(e)


async def duo_auth_url(cfg: DuoConfig, user: User, redirect_uri: str) -> tuple[str, str]:
    """(url of the Duo prompt, state)."""
    client = _client(cfg, redirect_uri)
    state = client.generate_state()
    url = await asyncio.to_thread(client.create_auth_url, duo_username(cfg, user), state)
    return url, state


async def duo_exchange(cfg: DuoConfig, user: User, redirect_uri: str, duo_code: str) -> dict:
    client = _client(cfg, redirect_uri)
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(client.exchange_authorization_code_for_2fa_result, duo_code, duo_username(cfg, user)),
            DUO_TIMEOUT)
    except asyncio.TimeoutError:
        raise MfaError("אימות Duo נכשל: Duo לא ענה בזמן")
    except DuoException as e:
        raise MfaError(f"אימות Duo נכשל: {_duo_error(e)}")
    if (result.get("auth_result") or {}).get("result") != "allow":
        raise MfaError("Duo דחה את הכניסה")
    return result


# --- pending logins (Redis) ----------------------------------------------------------------------

def _redis():
    return aioredis.from_url(settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2)


async def _call(fn):
    try:
        r = _redis()
        try:
            return await fn(r)
        finally:
            await r.aclose()
    except (aioredis.RedisError, OSError) as e:
        log.error("MFA state store (Redis) unavailable: %s", e)
        raise MfaUnavailable("שירות האימות הדו-שלבי אינו זמין כרגע (Redis)")


async def create_pending(user: User, purpose: str, redirect_uri: str | None) -> str:
    token = secrets.token_urlsafe(32)
    data = {"user_id": str(user.id), "ver": user.token_version or 0, "purpose": purpose,
            "redirect_uri": redirect_uri, "created": int(time.time())}
    await _call(lambda r: r.set(f"mfa_pending:{token}", json.dumps(data), ex=PENDING_TTL))
    return token


async def get_pending(token: str) -> dict | None:
    if not token or len(token) > 100:
        return None
    raw = await _call(lambda r: r.get(f"mfa_pending:{token}"))
    return json.loads(raw) if raw else None


async def save_pending(token: str, data: dict):
    async def run(r):
        ttl = await r.ttl(f"mfa_pending:{token}")
        await r.set(f"mfa_pending:{token}", json.dumps(data), ex=max(int(ttl), 1))
    await _call(run)


async def bind_state(token: str, state: str):
    await _call(lambda r: r.set(f"mfa_state:{state}", token, ex=PENDING_TTL))


async def token_for_state(state: str) -> str | None:
    if not state or len(state) > 1024:
        return None
    raw = await _call(lambda r: r.get(f"mfa_state:{state}"))
    return raw.decode() if isinstance(raw, bytes) else raw


async def finish_pending(token: str, state: str | None = None):
    """One-time use: the pending login and its Duo state are removed once used."""
    async def run(r):
        await r.delete(f"mfa_pending:{token}")
        if state:
            await r.delete(f"mfa_state:{state}")
    await _call(run)


# --- e-mail fallback (Creator only, Duo unreachable) ----------------------------------------------

def _hash_code(token: str, code: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), f"{token}:{code}".encode(), hashlib.sha256).hexdigest()


def new_email_code(token: str, data: dict) -> str:
    now = int(time.time())
    if data.get("email_sent_at") and now - data["email_sent_at"] < EMAIL_RESEND_SECONDS:
        raise MfaError(f"אפשר לבקש קוד חדש בעוד {EMAIL_RESEND_SECONDS - (now - data['email_sent_at'])} שניות")
    code = f"{secrets.randbelow(10**6):06d}"
    data.update(email_code=_hash_code(token, code), email_sent_at=now, email_attempts=0)
    return code


def check_email_code(token: str, data: dict, code: str) -> bool:
    if not data.get("email_code") or int(time.time()) - data.get("email_sent_at", 0) > EMAIL_CODE_TTL:
        raise MfaError("הקוד פג תוקף — יש לבקש קוד חדש")
    if data.get("email_attempts", 0) >= EMAIL_MAX_ATTEMPTS:
        raise MfaError("יותר מדי ניסיונות — יש להתחבר מחדש")
    data["email_attempts"] = data.get("email_attempts", 0) + 1
    return hmac.compare_digest(data["email_code"], _hash_code(token, (code or "").strip()))


def email_code_html(user: User, code: str) -> str:
    return f"""<html><body dir="rtl" style="font-family:Arial,sans-serif;color:#222">
<div style="max-width:520px;margin:0 auto;border:1px solid #e5e7eb;border-radius:10px;padding:20px">
  <img src="cid:panda" width="48" height="48" alt="" style="float:left">
  <h2 style="margin-top:0">קוד כניסה חד-פעמי</h2>
  <p>שלום {html.escape(user.full_name or user.username)},</p>
  <p>Duo אינו זמין כרגע, ולכן ביקשת קוד כניסה במייל לפורטל RMM CloudApps:</p>
  <div style="font-size:32px;font-weight:bold;letter-spacing:8px;text-align:center;background:#f4f6f8;border-radius:8px;padding:12px" dir="ltr">{code}</div>
  <p style="color:#555;font-size:13px">הקוד תקף ל-10 דקות ולשימוש אחד. אם לא ביקשת קוד — מישהו יודע את הסיסמה שלך: יש להחליף אותה מיד.</p>
</div></body></html>"""
