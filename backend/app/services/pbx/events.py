"""«Something changed in the calls» — a nudge from whoever writes a call (the AMI service, the demo simulator) to the open browsers (stage 7, SSE instead of
polling every 3 s). Redis pub/sub carries only the nudge, never call data: the browser answers it with its own `GET /telephony/live`, which applies the
user's permissions as before. A lost nudge costs nothing — the page also looks every 30 s, and every 3 s while the stream is down."""
import asyncio
import logging
import time

import redis.asyncio as aioredis

from app.core.config import settings

log = logging.getLogger(__name__)
CHANNEL = "pbx:calls:changed"
HEARTBEAT_S = 15                 # a comment line keeps nginx / proxies from closing an idle connection (their timeouts are 60–300 s)
MAX_STREAM_S = 600               # then the browser reconnects by itself (a session that ended or a permission taken away is noticed at most then)


async def publish() -> None:
    """Tell the open streams to look again. Never raises: the call is already saved, Redis being down must not break the listener."""
    r = None
    try:
        r = aioredis.from_url(settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2)
        await r.publish(CHANNEL, "1")
    except Exception as e:  # noqa: BLE001
        log.warning("pbx nudge not sent: %s", e.__class__.__name__)
    finally:
        if r is not None:
            try:
                await r.aclose()
            except Exception:  # noqa: BLE001
                pass


async def open_stream():
    """A subscribed pub/sub (raises when Redis is down, so the endpoint can answer 503 instead of an empty stream)."""
    r = aioredis.from_url(settings.REDIS_URL, socket_connect_timeout=3)
    ps = r.pubsub()
    try:
        await ps.subscribe(CHANNEL)
    except Exception:
        await r.aclose()
        raise
    return r, ps


async def frames(r, ps, is_disconnected):
    """Server-sent events: `event: hello` first (the browser looks once to catch up), `event: tick` per change (bursts merged), `: hb` comments between."""
    try:
        yield "retry: 3000\nevent: hello\ndata: 1\n\n"
        end = time.monotonic() + MAX_STREAM_S
        while time.monotonic() < end:
            msg = await ps.get_message(ignore_subscribe_messages=True, timeout=HEARTBEAT_S)
            if await is_disconnected():
                break
            if msg:
                await asyncio.sleep(0.15)                                  # a call writes several rows within moments: one tick
                while await ps.get_message(ignore_subscribe_messages=True, timeout=0):
                    pass
                yield "event: tick\ndata: 1\n\n"
            else:
                yield ": hb\n\n"
    finally:
        try:
            await ps.unsubscribe(CHANNEL)
            await ps.aclose()
            await r.aclose()
        except Exception:  # noqa: BLE001
            pass
