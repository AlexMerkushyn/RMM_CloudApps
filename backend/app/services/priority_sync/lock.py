"""
One writer per company at a time (2026-10-19): every run of the engine that may write — the schedule, «קבלת נתונים
מ-Priority», «שליחה ל-Priority» on «עובדים», the nightly «לא פעיל» — holds the company's Redis lock, so two of them never
work on the same employees together (two clicks used to be able to create the same contact twice). Without Redis the run
goes on (logged): the portal does not work without Redis anyway.
"""
import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

log = logging.getLogger(__name__)
TTL = 900


class Busy(Exception):
    """Another run of this company is working now (Hebrew text for the user)."""


@asynccontextmanager
async def company_lock(company_id, wait: float = 60.0):
    import redis.asyncio as aioredis
    from app.core.config import settings
    key, token = f"priority_sync:company:{company_id}", uuid.uuid4().hex
    r = None
    try:
        r = aioredis.from_url(settings.REDIS_URL, socket_timeout=3, socket_connect_timeout=3)
        deadline = asyncio.get_running_loop().time() + wait
        while not await r.set(key, token, nx=True, ex=TTL):
            if asyncio.get_running_loop().time() >= deadline:
                raise Busy("סנכרון אחר עם Priority רץ כרגע לחברה הזו — נסו שוב בעוד דקה")
            await asyncio.sleep(1)
    except Busy:
        if r is not None:
            await r.aclose()
        raise
    except Exception as e:                       # Redis down: go on without the lock
        log.warning("priority sync lock of %s: %s", company_id, e)
        if r is not None:
            await r.aclose()
        r = None
    try:
        yield
    finally:
        if r is not None:
            try:
                if (await r.get(key)) == token.encode():
                    await r.delete(key)
            finally:
                await r.aclose()
