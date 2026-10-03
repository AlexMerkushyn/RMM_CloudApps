"""
Acronis read-only sync (services/acronis/sync.py, docs/acronis/README.md).
- acronis_tick (beat, every minute): a full sync when options.sync_minutes passed (default 60), alerts every
  options.alerts_minutes (default 10); prunes the request log after 14 days
- acronis_sync_now: «סנכרון עכשיו» from the portal
One sync at a time (Redis lock); nothing runs while the integration is off.
"""
import logging
from datetime import datetime, timedelta, timezone

import redis

from app.celery_app import celery_app
from app.core.config import settings
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)
LOCK = "acronis:sync"


def _redis():
    return redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=5)


async def _sync(trigger: str, force_full: bool):
    from sqlalchemy import delete, func, select
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.models.acronis import AcronisRequest, AcrSyncRun
    from app.services.acronis import sync
    from app.services.acronis.store import build_client, get_or_create

    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "acronis"):
            return "module disabled"
        row = await get_or_create(db)
        if not row.enabled or not row.tenant_id:
            return "disabled / not checked"
        opts = row.options or {}
        now = datetime.now(timezone.utc)
        last_full = (await db.execute(select(func.max(AcrSyncRun.started_at)).where(AcrSyncRun.counts["tenants"].isnot(None)))).scalar()
        last_any = (await db.execute(select(func.max(AcrSyncRun.started_at)))).scalar()
        full_due = force_full or not last_full or now - last_full >= timedelta(minutes=int(opts.get("sync_minutes") or 60))
        alerts_due = not last_any or now - last_any >= timedelta(minutes=int(opts.get("alerts_minutes") or 10))
        if not full_due and not alerts_due:
            return "not due"
        client = build_client(row, "sync" if trigger == "schedule" else "sync-manual")
        rec = await sync.run(db, client, row.tenant_id, trigger, parts=None if full_due else ("alerts",))
        await db.execute(delete(AcronisRequest).where(AcronisRequest.created_at < now - timedelta(days=14)))
        await db.commit()
        return f"{rec.status} {rec.counts}"


def _locked(fn):
    r = _redis()
    if not r.set(LOCK, "1", nx=True, ex=1800):
        return "already running"
    try:
        return fn()
    finally:
        r.delete(LOCK)


async def _mail():
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.acronis.mailing import run_due
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "acronis"):
            return 0
        return await run_due(db)


@celery_app.task(name="acronis_tick")
def acronis_tick():
    result = _locked(lambda: run_async(_sync("schedule", False)))
    r = _redis()
    if not r.set("acronis:mail", "1", nx=True, ex=600):     # one sender at a time — never the same report twice
        return f"{result}; reports: busy"
    try:
        sent = run_async(_mail())      # scheduled e-mail reports (independent of the sync lock)
    except Exception:
        log.exception("acronis scheduled reports")
        sent = "error"
    finally:
        r.delete("acronis:mail")
    return f"{result}; reports sent: {sent}"


@celery_app.task(name="acronis_sync_now")
def acronis_sync_now():
    return _locked(lambda: run_async(_sync("manual", True)))


def is_running() -> bool:
    try:
        return bool(_redis().exists(LOCK))
    except redis.RedisError:
        return False
