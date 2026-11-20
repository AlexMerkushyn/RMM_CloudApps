"""
Is the portal alive? (incident 2026-11-20, docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md: the database refused every connection
for 19 hours and the login screen said «wrong password».)

* `check()` — `GET /api/health` (routers/health.py, no sign-in): the database answers `SELECT 1`, Redis answers, and the
  Celery heartbeat is fresh (`portal_heartbeat`, every minute from beat, run by a worker — so it proves beat, the worker and
  the queue together). Nothing else is said: no versions, no errors' text.
* `db_down()` — for the unhandled-error answer (main.py): a failure that happened because the database is unreachable is
  told as «השרת אינו זמין» (503), not as the text the page shows for an ordinary error. The answer is cached a few seconds:
  during an outage every request fails, and each must not open its own test connection.
"""
import asyncio
import time

from sqlalchemy import text

HEARTBEAT_KEY = "portal:heartbeat"
HEARTBEAT_MAX_AGE = 300          # beat sends it every 60 s: 5 minutes without one = beat or the worker is down
TIMEOUT = 3.0
DB_DOWN_CACHE_S = 10

_db_down_cache: tuple[float, bool] | None = None


async def _db_ok() -> bool:
    from app.db.session import engine

    async def go():
        async with engine.connect() as c:
            await c.execute(text("SELECT 1"))
    try:
        await asyncio.wait_for(go(), TIMEOUT)
        return True
    except Exception:            # noqa: BLE001 — any failure is «down»; the cause is in the API journal
        return False


async def _redis_heartbeat() -> tuple[bool, float | None]:
    """(Redis answers, seconds since the last heartbeat or None)."""
    import redis.asyncio as aioredis
    from app.core.config import settings
    r = aioredis.from_url(settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2)
    try:
        raw = await asyncio.wait_for(r.get(HEARTBEAT_KEY), TIMEOUT)
    except Exception:            # noqa: BLE001
        return False, None
    finally:
        try:
            await r.aclose()
        except Exception:        # noqa: BLE001
            pass
    try:
        return True, max(time.time() - float(raw), 0.0) if raw else None
    except (TypeError, ValueError):
        return True, None


async def check() -> dict:
    """{"status": "ok"} or {"status": "fail", "failed": [...]} — `db`, `redis`, `worker` (no fresh heartbeat)."""
    global _db_down_cache
    (db_ok, (redis_ok, age)) = await asyncio.gather(_db_ok(), _redis_heartbeat())
    _db_down_cache = (time.monotonic(), not db_ok)
    failed = [k for k, ok in (("db", db_ok), ("redis", redis_ok)) if not ok]
    if redis_ok and (age is None or age > HEARTBEAT_MAX_AGE):
        failed.append("worker")
    return {"status": "fail", "failed": failed} if failed else {"status": "ok"}


async def db_down() -> bool:
    global _db_down_cache
    now = time.monotonic()
    if _db_down_cache and now - _db_down_cache[0] < DB_DOWN_CACHE_S:
        return _db_down_cache[1]
    down = not await _db_ok()
    _db_down_cache = (now, down)
    return down


def beat(r=None) -> None:
    """Called by the `portal_heartbeat` task: the time of this beat (kept an hour, so a dead worker shows as «old», not «none»)."""
    import redis
    from app.core.config import settings
    client = r or redis.from_url(settings.REDIS_URL, socket_timeout=5)
    client.set(HEARTBEAT_KEY, str(time.time()), ex=3600)
