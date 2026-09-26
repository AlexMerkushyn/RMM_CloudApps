"""
Redis-backed session helpers: per-token revocation (logout) and per-account login lockout.
Redis being unavailable never blocks a request: revocation and lockout degrade to off
(token_version and the per-IP rate limit still apply) and the failure is logged.
"""
import logging
import time
import redis.asyncio as aioredis
from app.core.config import settings

logger = logging.getLogger(__name__)

LOCKOUT_THRESHOLD = 10          # failed logins ...
LOCKOUT_WINDOW = 15 * 60        # ... within this many seconds
LOCKOUT_DURATION = 15 * 60      # lock the account for this long


def _client():
    return aioredis.from_url(settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2)


async def revoke_token(jti: str, exp: int) -> None:
    ttl = max(int(exp - time.time()), 1)
    try:
        r = _client()
        await r.set(f"revoked_jti:{jti}", "1", ex=ttl)
        await r.aclose()
    except Exception as e:
        logger.error(f"Token revocation failed (Redis): {e}")


async def is_token_revoked(jti: str | None) -> bool:
    if not jti:
        return False
    try:
        r = _client()
        found = await r.exists(f"revoked_jti:{jti}")
        await r.aclose()
        return bool(found)
    except Exception as e:
        logger.error(f"Token revocation check failed (Redis): {e}")
        return False


async def lockout_remaining(username: str) -> int:
    """Seconds left on an account lock, 0 if not locked."""
    try:
        r = _client()
        ttl = await r.ttl(f"login_lock:{username}")
        await r.aclose()
        return max(int(ttl), 0)
    except Exception as e:
        logger.error(f"Lockout check failed (Redis): {e}")
        return 0


async def register_failed_login(username: str) -> bool:
    """Count a failed login; returns True when this failure locked the account."""
    try:
        r = _client()
        key = f"login_fail:{username}"
        count = await r.incr(key)
        if count == 1:
            await r.expire(key, LOCKOUT_WINDOW)
        locked = count >= LOCKOUT_THRESHOLD
        if locked:
            await r.set(f"login_lock:{username}", "1", ex=LOCKOUT_DURATION)
            await r.delete(key)
        await r.aclose()
        return locked
    except Exception as e:
        logger.error(f"Failed-login counter failed (Redis): {e}")
        return False


async def clear_failed_logins(username: str) -> None:
    try:
        r = _client()
        await r.delete(f"login_fail:{username}", f"login_lock:{username}")
        await r.aclose()
    except Exception as e:
        logger.error(f"Failed-login reset failed (Redis): {e}")
