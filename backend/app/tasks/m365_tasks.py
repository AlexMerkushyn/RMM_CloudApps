"""
Microsoft 365 sync (services/m365/sync.py, docs/m365/README.md).
- m365_tick (beat, every minute): every tenant with auto_sync once a day at options.sync_hour (Israel time), then the
  automatic deactivation of employees who left in Priority (option auto_deactivate); prunes the request log after 14 days
- m365_sync_now(tenant_id): «סנכרון עכשיו» / right after a customer connected
- after every sync: the e-mail alerts of that tenant (services/m365/alerts.py); once a day the global ones (app secret)
One sync per tenant at a time (Redis lock); nothing runs while the module or the integration is off.
"""
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import redis

from app.celery_app import celery_app
from app.core.config import settings
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)
IL = ZoneInfo("Asia/Jerusalem")


def _redis():
    return redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=5)


async def _one(tenant_id: int, trigger: str) -> str:
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.models.m365 import M365Tenant
    from app.services.m365 import sync
    from app.services.m365.store import build_client, get_or_create, options

    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "m365"):
            return "module disabled"
        row = await get_or_create(db)
        tenant = await db.get(M365Tenant, tenant_id)
        if tenant is None:
            return "no tenant"
        if not row.enabled and tenant.mode == "multi":
            return "integration off"
        opts = {**options(row), **{k: v for k, v in (tenant.options or {}).items() if v is not None}}
        try:
            graph = build_client(row, tenant)
        except Exception as e:
            tenant.status, tenant.last_error = "error", str(e)
            await db.commit()
            return f"error {e}"
        rec = await sync.run(db, tenant, graph, trigger, opts)
        result = f"{rec.status} {rec.counts}"
        try:                                # e-mail alerts of this tenant (services/m365/alerts.py), the local copy only
            from app.services.m365 import alerts
            sent = await alerts.run_for_tenant(db, tenant_id)
            if sent:
                result += f" · alerts {[(x['rule'], x['status']) for x in sent]}"
        except Exception as e:
            log.warning("m365 alerts of tenant %s: %s", tenant_id, e)
        # without the licences every member would look "left" — never deactivate in Priority after such a sync
        if rec.status != "error" and opts.get("auto_deactivate") and tenant.mode != "demo" and (tenant.capabilities or {}).get("licenses"):
            try:                            # through the one Priority writer (services/priority_sync/approval.py)
                from app.models.company import Company
                from app.services.priority_sync import approval
                from app.services.priority_sync.port import port_for
                from app.services.priority_sync.settings import load as load_priority
                company = await db.get(Company, tenant.company_id)
                _r, popts = await load_priority(db)
                run = await approval.auto_deactivate(db, company, await port_for(db), popts) if company else None
                if run:
                    result += f" · Priority deactivated {run.counts}"
            except Exception as e:          # Priority down / no customer number: the next run tries again
                log.warning("m365 auto-deactivate of tenant %s: %s", tenant_id, e)
        return result


def _with_lock(tenant_id: int, fn):
    r = _redis()
    key = f"m365:sync:{tenant_id}"
    if not r.set(key, "1", nx=True, ex=3600):
        return "already running"
    try:
        return fn()
    finally:
        r.delete(key)


@celery_app.task(name="m365_sync_now")
def m365_sync_now(tenant_id: int):
    return _with_lock(tenant_id, lambda: run_async(_one(tenant_id, "manual")))


async def _due() -> list[int]:
    from sqlalchemy import delete, select
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.models.m365 import M365Request, M365Tenant
    from app.services.m365.store import get_or_create, options

    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "m365"):
            return []
        row = await get_or_create(db)
        h = options(row).get("sync_hour")
        hour = int(h) if h is not None else 2
        now = datetime.now(timezone.utc)
        local = now.astimezone(IL)
        await db.execute(delete(M365Request).where(M365Request.created_at < now - timedelta(days=14)))
        await db.commit()
        if local.hour < hour:
            return []
        due = []
        for t in (await db.execute(select(M365Tenant).where(M365Tenant.auto_sync.is_(True), M365Tenant.mode != "demo"))).scalars().all():
            if t.status == "revoked":
                continue
            last = t.last_sync_at.astimezone(IL).date() if t.last_sync_at else None
            if last != local.date() and (row.enabled or t.mode == "own"):    # the customer's own app works without the portal app
                due.append(t.id)
        return due


async def _global_alerts():
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.m365 import alerts
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "m365"):
            return []
        return await alerts.run_global(db)


@celery_app.task(name="m365_tick")
def m365_tick():
    r = _redis()
    if not r.set("m365:tick", "1", nx=True, ex=3000):
        return "tick running"
    try:
        done = []
        for tid in run_async(_due()):
            done.append(f"{tid}: {_with_lock(tid, lambda: run_async(_one(tid, 'schedule')))}")
        if r.set(f"m365:global-alerts:{datetime.now(IL).date()}", "1", nx=True, ex=26 * 3600):
            done.append(f"global alerts: {run_async(_global_alerts())}")
        return done
    finally:
        r.delete("m365:tick")
