"""
ScreenConnect read-only sync (services/screenconnect/sync.py, docs/screenconnect/README.md).
- screenconnect_tick (beat, every minute): a full list every sc_settings.full_minutes (default 60), in between the
  sessions changed since the last read every delta_minutes (default 5) — only while «סנכרון אוטומטי» is on;
  prunes the request log after 14 days
- screenconnect_sync_now: «סנכרון עכשיו» (a full list) — also while the automatic sync is off
One read at a time (Redis lock); nothing runs while the module is off or not configured.
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import redis

from app.celery_app import celery_app
from app.core.config import settings
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)
LOCK = "sc:sync"


def _redis():
    return redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=5)


def is_running() -> bool:
    try:
        return bool(_redis().exists(LOCK))
    except Exception:
        return False


async def _run(trigger: str, force_full: bool, user_name: Optional[str] = None) -> str:
    from sqlalchemy import delete
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.models.screenconnect import ScRequest
    from app.services.screenconnect import store, sync
    from app.services.screenconnect.client import ScError

    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "screenconnect"):
            return "module off"
        row = await store.get_or_create(db)
        if not store.configured(row):
            return "not configured"
        if force_full:
            kind, since = "full", None
        else:
            if not row.enabled:
                return "automatic sync off"
            plan = sync.due(row)
            if not plan:
                return "not due"
            kind, since = plan
        started = datetime.now(timezone.utc)
        prev = row.last_sync or {}
        prev_guard = (prev.get("counts") or {}).get("total") if prev.get("kind") == "full" and (prev.get("counts") or {}).get("guard") else None
        try:
            client = store.build_client(row, kind if trigger == "schedule" else f"{kind}-manual", user_name)
            counts = await (sync.run_full(db, client, prev_guard) if kind == "full" else sync.run_delta(db, client, since))
            await sync.record(db, kind, started, counts, trigger=trigger)
            result = f"{kind}: {counts}"
        except ScError as e:
            await db.rollback()
            await sync.record(db, kind, started, error=str(e), trigger=trigger)
            result = f"{kind} failed: {e}"
        except Exception as e:          # a parse / DB problem — shown on the settings page, the next tick tries again
            log.exception("screenconnect %s sync", kind)
            await db.rollback()
            await sync.record(db, kind, started, error=f"{type(e).__name__}: {str(e)[:300]}", trigger=trigger)
            result = f"{kind} failed: {type(e).__name__}"
        await db.execute(delete(ScRequest).where(ScRequest.created_at < datetime.now(timezone.utc) - timedelta(days=14)))
        await db.commit()
        return result


def _locked(fn):
    r = _redis()
    if not r.set(LOCK, "1", nx=True, ex=900):
        return "already running"
    try:
        return fn()
    finally:
        r.delete(LOCK)


@celery_app.task(name="screenconnect_tick")
def screenconnect_tick():
    return _locked(lambda: run_async(_run("schedule", False)))


@celery_app.task(name="screenconnect_sync_now")
def screenconnect_sync_now(user_name: Optional[str] = None):
    return _locked(lambda: run_async(_run("manual", True, user_name)))
