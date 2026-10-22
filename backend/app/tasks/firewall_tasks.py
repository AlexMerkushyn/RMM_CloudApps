"""
Firewalls (docs/FIREWALL.md) — firewall_tick (beat, every 10 minutes): the Fortinet PSIRT advisories of FortiOS twice a
day (services/firewall/psirt.py), the FortiOS releases of our models once a day or when a new model appears
(services/firewall/catalog.py), then the e-mail alerts (services/firewall/alerts.py). Nothing here talks to a FortiGate.
"""
import logging
from datetime import datetime, timedelta, timezone

from app.celery_app import celery_app
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)


async def _tick() -> dict:
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.models.firewall import FwDevice, FwFirmware, FwSettings
    from app.services.firewall import alerts, catalog, psirt
    from sqlalchemy import select
    out: dict = {}
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "firewall"):
            return {"skipped": "module off"}
        st = await db.get(FwSettings, 1)
        if st is None:
            st = FwSettings(id=1)
            db.add(st)
            await db.commit()
        has_devices = (await db.execute(select(FwDevice.id).limit(1))).first() is not None
        if has_devices and (st.psirt_at is None or st.psirt_at < datetime.now(timezone.utc) - timedelta(hours=12)):
            try:
                out["psirt"] = await psirt.refresh(db)
                st = await db.get(FwSettings, 1)
                st.psirt_at, st.psirt_error = datetime.now(timezone.utc), None
            except Exception as e:          # Fortinet / CISA unreachable: try again next tick in 12 h
                log.warning("psirt refresh: %s", e)
                st = await db.get(FwSettings, 1)
                st.psirt_at, st.psirt_error = datetime.now(timezone.utc), str(e)[:500]
            await db.commit()
        if has_devices:
            codes = {catalog.model_code(s) for s in (await db.execute(select(FwDevice.serial))).scalars()} - {None}
            have = set((await db.execute(select(FwFirmware.model))).scalars())
            st = await db.get(FwSettings, 1)
            if (codes - have) or st.catalog_at is None or st.catalog_at < datetime.now(timezone.utc) - timedelta(hours=24):
                try:
                    out["catalog"] = await catalog.refresh(db)
                except Exception as e:      # docs.fortinet.com unreachable / changed: the old lists stay
                    log.warning("fortios catalog: %s", e)
                st = await db.get(FwSettings, 1)
                st.catalog_at = datetime.now(timezone.utc)
                await db.commit()
        out["alerts"] = await alerts.run(db)
        from app.services.firewall import diagnose
        out["rejects_removed"] = await diagnose.cleanup(db)
        await db.commit()
    return out


@celery_app.task(name="firewall_tick")
def firewall_tick():
    import redis
    from app.core.config import settings
    r = redis.from_url(settings.REDIS_URL, socket_timeout=5)
    if not r.set("fw:tick", "1", nx=True, ex=540):
        return "busy"
    try:
        return run_async(_tick())
    finally:
        r.delete("fw:tick")
