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


async def _sync(trigger: str, force_full: bool, only: int | None = None):
    """Every enabled, checked connection in turn (one sync at a time for all of them — the Redis lock)."""
    from sqlalchemy import delete, func, select
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.models.acronis import AcronisRequest, AcrSyncRun
    from app.services.acronis import sync
    from app.services.acronis.store import build_client, connections, get_or_create

    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "acronis"):
            return "module disabled"
        opts = (await get_or_create(db)).options or {}       # global options live on the first connection
        now = datetime.now(timezone.utc)
        # runs cut off by a worker restart stay «running» — under the lock nothing else runs, so they are over
        await db.execute(AcrSyncRun.__table__.update().where(AcrSyncRun.status == "running", AcrSyncRun.started_at < now - timedelta(minutes=5))
                         .values(status="error", finished_at=now, errors=[{"step": "run", "error": "הסנכרון נקטע (הפעלה מחדש של השירות)"}]))
        await db.commit()
        results = []
        for row in await connections(db):
            if not row.enabled or not row.tenant_id or (only and row.id != only):
                continue
            last_full = (await db.execute(select(func.max(AcrSyncRun.started_at)).where(
                AcrSyncRun.connection_id == row.id, AcrSyncRun.counts["tenants"].isnot(None)))).scalar()
            last_any = (await db.execute(select(func.max(AcrSyncRun.started_at)).where(AcrSyncRun.connection_id == row.id))).scalar()
            full_due = force_full or not last_full or now - last_full >= timedelta(minutes=int(opts.get("sync_minutes") or 60))
            alerts_due = not last_any or now - last_any >= timedelta(minutes=int(opts.get("alerts_minutes") or 10))
            if not full_due and not alerts_due:
                continue
            client = build_client(row, "sync" if trigger == "schedule" else "sync-manual")
            rec = await sync.run(db, client, row.tenant_id, trigger, parts=None if full_due else ("alerts",), conn_id=row.id, options=opts)
            results.append(f"{row.name}: {rec.status} {rec.counts}")
        await db.execute(delete(AcronisRequest).where(AcronisRequest.created_at < now - timedelta(days=14)))
        await db.commit()
        return "; ".join(results) or "not due"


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
def acronis_sync_now(connection_id: int | None = None):
    return _locked(lambda: run_async(_sync("manual", True, connection_id)))


def is_running() -> bool:
    try:
        return bool(_redis().exists(LOCK))
    except redis.RedisError:
        return False


FETCH_MAX_WAIT_H = 4          # Acronis makes a report in seconds (il01) or up to an hour (the EU data centre): ask again, then give up
FETCH_RECHECK_S = 300


@celery_app.task(name="acronis_fetch_reports")
def acronis_fetch_reports(job_ids: list, since: str | None = None):
    """Usage reports of past periods: create in Acronis (once), wait, download, import (services/acronis/billing.py).
    A report that is not ready is not an error: the task comes back in 5 minutes (a worker is never held for an hour) until
    `FETCH_MAX_WAIT_H` hours after the first run."""
    from datetime import datetime, timedelta, timezone
    t0 = datetime.fromisoformat(since) if since else datetime.now(timezone.utc)
    last = datetime.now(timezone.utc) >= t0 + timedelta(hours=FETCH_MAX_WAIT_H)

    async def go():
        from app.db.session import AsyncSessionLocal
        from app.services.acronis.billing import fetch_report
        pending = []
        async with AsyncSessionLocal() as db:
            for jid in job_ids:
                if await fetch_report(db, jid, attempts=6, give_up=last):
                    pending.append(jid)
        return pending
    r = _redis()
    if not r.set("acronis:fetch-reports", "1", nx=True, ex=3600):
        acronis_fetch_reports.apply_async(args=[job_ids, t0.isoformat()], countdown=60)      # one at a time: retry in a minute
        return "busy, requeued"
    try:
        pending = run_async(go())
    finally:
        r.delete("acronis:fetch-reports")
    if pending:
        acronis_fetch_reports.apply_async(args=[pending, t0.isoformat()], countdown=FETCH_RECHECK_S)
    return f"done {[j for j in job_ids if j not in pending]}, waiting {pending}"


@celery_app.task(name="acronis_auto_fetch")
def acronis_auto_fetch(force_hour: bool = False):
    """Every hour; at 05:00 Israel, for each connection with the automatic switch on, asks Acronis for the usage report of
    the previous month (`billing.auto_period`, owner 2026-11-02) and runs `acronis_fetch_reports`. Off by default per connection
    (dev and production use the same Acronis account — only one of them should create the reports)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo("Asia/Jerusalem"))
    if now.hour != 5 and not force_hour:
        return "not 05:00"

    async def go():
        from app.db.session import AsyncSessionLocal
        from app.services.acronis import billing
        from app.services.acronis.store import connections
        async with AsyncSessionLocal() as db:
            items = []
            for c in await connections(db):
                o = c.options or {}
                if c.enabled and c.tenant_id and o.get("auto_fetch"):
                    per = billing.auto_period(now.date(), bool(o.get("auto_shift_saturday")), o.get("auto_mode") or "prev_month")
                    if per:
                        items.append((c.id, per[0], per[1]))
            return await billing.queue_report_jobs(db, items, "system (auto)")
    jobs = run_async(go())
    if jobs:
        acronis_fetch_reports.delay(jobs)
    return f"queued {jobs}"
