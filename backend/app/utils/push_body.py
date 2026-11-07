"""Public push endpoints (FortiGate, AD script): read the body only after the sender proved the token, and throttle per IP.

Security audit 2026-11-06 (2-L3): the routes used to read up to 20-25 MB before looking at the token, so an anonymous client
could make the API buffer that much per request without any limit. Now: a per-IP counter first (Redis, fails open), then
the token is checked from the Authorization header or from the first bytes of the body, and only then the rest is read.
"""
import logging
from typing import Awaitable, Callable, Optional

from fastapi import Request

log = logging.getLogger(__name__)

HEAD_BYTES = 4096            # the token must be inside these first bytes of the body (when it is not in a header)


class BodyTooLarge(Exception):
    pass


def ip_over_limit(ip: str, bucket: str, per_minute: int) -> bool:
    """True when `ip` made more than `per_minute` requests to `bucket` this minute. Redis down = never limited."""
    if not per_minute:
        return False
    try:
        import redis
        from datetime import datetime, timezone
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2)
        key = f"push:ip:{bucket}:{ip}:{datetime.now(timezone.utc).strftime('%H%M')}"
        n = r.incr(key)
        r.expire(key, 70)
        return n > per_minute
    except Exception as e:
        log.warning("push ip limiter unavailable: %s", type(e).__name__)
        return False


async def read_body(request: Request, max_body: int, check: Optional[Callable[[bytes], Awaitable[None]]] = None,
                    head_bytes: int = HEAD_BYTES, head_ends_at_newline: bool = False) -> bytes:
    """The request body, at most `max_body` bytes (BodyTooLarge). `check(head)` (it raises to refuse) is called once the first
    `head_bytes` bytes — or the first line when `head_ends_at_newline` — are in, before anything more is read. With no `check`
    the caller already verified the sender (a token in a header)."""
    if int(request.headers.get("content-length") or 0) > max_body:
        raise BodyTooLarge()
    buf = bytearray()
    checked = check is None
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > max_body:
            raise BodyTooLarge()
        if not checked and (len(buf) >= head_bytes or (head_ends_at_newline and b"\n" in buf)):
            await check(bytes(buf))
            checked = True
    if not checked:
        await check(bytes(buf))
    return bytes(buf)
