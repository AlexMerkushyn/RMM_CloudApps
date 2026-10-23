"""C-Data (docs/cdata/README.md) — reading only:
- cdata_tick (beat, every minute): the parts that are due (customers / invoices / catalog, intervals in the settings) while
  «סנכרון אוטומטי» is on; one at a time (Redis lock cdata:sync)
- cdata_sync_now(part): «סנכרון עכשיו» — one part or all, also while the automatic sync is off
- cdata_alerts_daily (05:00 UTC = 08:00 Israel in summer): the e-mail of what is new (services/cdata/alerts.py); cleans
  «יומן פעולות» (cdata_activity) older than activity_days
- every part's result is written to «יומן פעולות» as «מערכת» (services/cdata/activity.py)
- after every read: the e-mail of changes in the account no portal operation explains (alerts.send_new(kinds={"outside"}))
Changes never run here — only a person's operation (services/cdata/ops.py) changes anything in C-Data."""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.celery_app import celery_app
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)
LOCK = "cdata:sync"
PARTS = ("customers", "invoices", "catalog")
INTERVAL = {"customers": ("customers_minutes", 60), "invoices": ("invoices_hours", 3600), "catalog": ("catalog_hours", 3600)}
LABEL = {"customers": "לקוחות ומנויים", "invoices": "חשבוניות ואשראי", "catalog": "מחירון, דוחות ותפקידים"}


def _redis():
    import redis
    from app.core.config import settings
    return redis.from_url(settings.REDIS_URL, socket_timeout=5)


def is_running() -> bool:
    try:
        return bool(_redis().exists(LOCK))
    except Exception:
        return False


def due(opts: dict, last: dict, now: datetime) -> list[str]:
    out = []
    for part in PARTS:
        key, unit = INTERVAL[part]
        every = int(opts.get(key) or 0)
        if every <= 0:
            continue                    # 0 = only by «סנכרון עכשיו»
        at = (last.get(part) or {}).get("at")
        try:
            t = datetime.fromisoformat(at) if at else None
        except ValueError:
            t = None
        if t is None or now - t >= timedelta(seconds=every * unit):
            out.append(part)
    return out


async def _run(parts: Optional[list], trigger: str, user_name: Optional[str] = None) -> dict:
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.models.cdata import CdRequest
    from app.services.cdata import activity, store, sync
    from app.services.cdata.client import CdError
    from sqlalchemy import delete
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "cdata"):
            return {"skipped": "module off"}
        row = await store.get_or_create(db)
        if not store.configured(row):
            return {"skipped": "not configured"}
        opts = store.normalize(row.options)
        now = datetime.now(timezone.utc)
        if parts is None:
            if not row.sync_enabled:
                return {"skipped": "automatic sync off"}
            parts = due(opts, row.last_sync or {}, now)
        if not parts:
            return {"skipped": "nothing due"}
        client = store.build_client(row, "sync" if trigger == "schedule" else "sync-manual", user_name)
        out = {}
        try:
            for part in parts:
                started = datetime.now(timezone.utc)
                try:
                    if part == "customers":
                        counts = await sync.sync_customers(db, client, row)
                    elif part == "invoices":
                        counts = await sync.sync_invoices(db, client, row, opts["history_months"])
                    else:
                        counts = await sync.sync_catalog(db, client, row)
                    entry = {"at": started.isoformat(), "ok": True, "counts": counts, "trigger": trigger, "error": None}
                    await db.commit()
                except CdError as e:
                    await db.rollback()
                    entry = {"at": started.isoformat(), "ok": False, "counts": {}, "trigger": trigger, "error": str(e)[:500]}
                except Exception as e:               # a parse / DB problem — shown on the settings page, the next tick retries
                    log.exception("cdata %s sync", part)
                    await db.rollback()
                    entry = {"at": started.isoformat(), "ok": False, "counts": {}, "trigger": trigger, "error": f"{type(e).__name__}: {str(e)[:300]}"}
                row = await store.get_or_create(db)
                row.last_sync = {**(row.last_sync or {}), part: entry}
                await db.commit()
                out[part] = entry
                await activity.record_system(
                    "system", f"סנכרון: {LABEL[part]}", " · ".join(f"{k}: {v}" for k, v in (entry["counts"] or {}).items()) if entry["ok"] else entry["error"],
                    user_name=activity.SYSTEM if trigger == "schedule" else f"{activity.SYSTEM} (הופעל ע״י {user_name or '—'})",
                    status=200 if entry["ok"] else 502)
        finally:
            await client.close()
        if any(e["ok"] for e in out.values()):
            # a change in the account that no portal operation explains — e-mailed now, not at the daily mail
            try:
                from app.services.cdata import alerts
                await alerts.send_new(db, kinds={"outside"})
            except Exception:
                log.exception("cdata outside-change mail")
        await db.execute(delete(CdRequest).where(CdRequest.created_at < datetime.now(timezone.utc) - timedelta(days=30)))
        await db.commit()
        return out


def _locked(fn):
    r = _redis()
    if not r.set(LOCK, "1", nx=True, ex=3600):
        return {"skipped": "already running"}
    try:
        return fn()
    finally:
        r.delete(LOCK)


@celery_app.task(name="cdata_tick")
def cdata_tick():
    return _locked(lambda: run_async(_run(None, "schedule")))


@celery_app.task(name="cdata_sync_now")
def cdata_sync_now(part: Optional[str] = None, user_name: Optional[str] = None):
    return _locked(lambda: run_async(_run([part] if part in PARTS else list(PARTS), "manual", user_name)))


async def _alerts() -> dict:
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.cdata import activity, alerts, store
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "cdata"):
            return {"skipped": "module off"}
        row = await store.get_or_create(db)
        await activity.cleanup(db, store.normalize(row.options)["activity_days"])
        return await alerts.send_new(db)


@celery_app.task(name="cdata_alerts_daily")
def cdata_alerts_daily():
    return run_async(_alerts())
