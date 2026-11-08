"""The Linphone QR code. The link the helper returns equals the SIP password of an extension for 24 h: it is turned into a PNG in memory and
forgotten — never logged, never stored, never in an audit row, an e-mail or a URL of the portal (CLAUDE.md «Telephony»)."""
import asyncio
import hashlib
import io
import logging

logger = logging.getLogger(__name__)

QR_PER_HOUR = 5                    # per portal user (owner 2026-11-08); the PBX helper has its own limit for all numbers together
WINDOW_S = 3600
URL_PREFIX = "https://"
MAX_URL = 300


def png(url: str) -> bytes:
    """A PNG of the link. Raises ValueError (without the link in the message) for anything that is not a short https address."""
    import qrcode
    from qrcode.constants import ERROR_CORRECT_M
    if not isinstance(url, str) or not url.startswith(URL_PREFIX) or len(url) > MAX_URL or any(c.isspace() for c in url):
        raise ValueError("bad link")
    q = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=8, border=3)
    q.add_data(url)
    q.make(fit=True)
    buf = io.BytesIO()
    q.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
    return buf.getvalue()


def _take(user_id: str) -> bool:
    import redis
    from app.core.config import settings
    key = "pbx:qr:" + hashlib.sha1(user_id.encode()).hexdigest()
    try:
        r = redis.from_url(settings.REDIS_URL, socket_timeout=5)
        n = r.incr(key)
        if n == 1:
            r.expire(key, WINDOW_S)
        return n <= QR_PER_HOUR
    except Exception as exc:
        logger.error("PBX QR limiter unavailable (%s) — no QR is made", type(exc).__name__)
        return False                # a secret is being handed out: without the counter, nothing is


async def take_slot(user_id) -> bool:
    return await asyncio.to_thread(_take, str(user_id))
