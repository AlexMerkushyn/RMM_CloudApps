"""
Domain monitoring tasks.

- check_all_domains_periodic (every 5 hours, app/celery_app.py): quick check of every domain
  (certificate always, registration at most every 20 hours or when expiry is near) and expiry /
  certificate notifications.
- scan_all_domains_periodic (daily): full scan of every domain, one after another.
- scan_domain: full scan of one domain (the "בדיקה מלאה" button).
- home_domains_sync (hourly, and right after a «בית» page / the settings are saved): the domains of the companies' pages
  that are not monitored yet join (services/home_domains.py, owner 2026-10-22).
"""
import asyncio
import logging

from sqlalchemy import select

from app.models.domain import Domain
from app.services import domain_service as svc
from app.services.domain_email_service import SmtpNotConfigured, resolve_smtp
from app.celery_app import celery_app
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)
PAUSE_BETWEEN_DOMAINS = 1.0
PAUSE_BETWEEN_SCANS = 5.0


async def _module_on(db) -> bool:
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    return module_enabled(await get_module_settings(db), "domain_tracking")


async def _check_and_notify_domains():
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        if not await _module_on(db):      # «ניהול» → «מודולים»: «מעקב דומיינים» off — no scheduled checks / mails
            return
        ids = (await db.execute(select(Domain.id).order_by(Domain.url))).scalars().all()
        settings = await svc.get_settings(db)
        emails = await svc.active_recipients(db)
        smtp = None
        if settings and emails:
            try:
                smtp = await resolve_smtp(db, settings)
            except SmtpNotConfigured as e:
                log.info("domain notifications skipped: %s", e)
        for domain_id in ids:
            domain = await db.get(Domain, domain_id)
            if domain is None:
                continue
            try:
                prev_ssl = await svc.quick_check_domain(domain, force_registration=False)
                await db.commit()
            except Exception:
                log.exception("quick check of %s failed", domain.url)
                await db.rollback()
                continue
            if smtp and not settings.digest_enabled:     # the daily digest tells it instead (domain_digest.py)
                try:
                    await svc.notify_expiry(db, domain, settings, emails, smtp)
                    await svc.notify_ssl_invalid(db, domain, prev_ssl, settings, emails, smtp)
                except Exception:
                    log.exception("notifications for %s failed", domain.url)
                    await db.rollback()
            await asyncio.sleep(PAUSE_BETWEEN_DOMAINS)
        log.info("domain quick check completed: %d domains", len(ids))


async def _scan_all():
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        if not await _module_on(db):      # «ניהול» → «מודולים»: «מעקב דומיינים» off — no scheduled checks / mails
            return
        ids = (await db.execute(select(Domain.id).order_by(Domain.url))).scalars().all()
        for domain_id in ids:
            try:
                await svc.run_full_scan(db, domain_id, trigger="scheduled")
            except Exception:
                log.exception("scheduled scan of %s failed", domain_id)
                await db.rollback()
            await asyncio.sleep(PAUSE_BETWEEN_SCANS)
        try:                       # which customer each new domain belongs to (a suggestion — a person confirms)
            from app.services import domain_companies
            await domain_companies.refresh(db)
        except Exception:
            log.exception("domain company suggestions")
            await db.rollback()


async def _scan_one(domain_id: str):
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        await svc.run_full_scan(db, domain_id, trigger="manual")


async def _digest(rescore: bool = False):
    from app.db.session import AsyncSessionLocal
    from app.services import domain_digest
    async with AsyncSessionLocal() as db:
        if not await _module_on(db):
            return {"skipped": "module off"}
        if rescore:                  # the rules changed (scoring.RULES_VERSION): stored scans get them before any e-mail
            from app.services.domain_service import rescore_all
            await rescore_all(db)
        return await domain_digest.send(db)


@celery_app.task(name="domain_digest_tick")
def domain_digest_tick():
    """Every 10 minutes: sends the daily digest once its hour (Israel time) has come."""
    import redis
    from app.core.config import settings
    r = redis.from_url(settings.REDIS_URL, socket_timeout=5)
    if not r.set("domains:digest", "1", nx=True, ex=300):
        return "busy"
    try:
        from app.services.domain_intel.scoring import RULES_VERSION
        rescore = (r.get("domains:rules_version") or b"").decode() != RULES_VERSION
        out = run_async(_digest(rescore))
        if rescore and not (isinstance(out, dict) and out.get("skipped")):
            r.set("domains:rules_version", RULES_VERSION)
        return out
    finally:
        r.delete("domains:digest")


def check_all_domains_periodic():
    run_async(_check_and_notify_domains())


@celery_app.task(name="scan_all_domains_periodic")
def scan_all_domains_periodic():
    run_async(_scan_all())


@celery_app.task(name="scan_domain")
def scan_domain(domain_id: str):
    run_async(_scan_one(domain_id))


async def _home_domains() -> dict:
    from app.db.session import AsyncSessionLocal
    from app.services import home_domains
    async with AsyncSessionLocal() as db:
        if not await _module_on(db):
            return {"skipped": "module off"}
        return await home_domains.run(db)


@celery_app.task(name="home_domains_sync")
def home_domains_sync():
    res = run_async(_home_domains())
    if res.get("added"):
        log.info("domains added from the home pages: %s", res["added"])
    return res


def queue_scan(domain_id: str):
    """Called by the API (bound to our app: Redis broker, not Celery's default)."""
    scan_domain.delay(domain_id)


def queue_scan_all():
    scan_all_domains_periodic.delay()
