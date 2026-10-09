"""
«בוט טכנאים» tasks (docs/WA_RELAY.md). The flow itself never runs in the API process.
- wa_relay_process: every pending message (customers and technicians) in arrival order, then the timers — under one
  Redis lock for the whole bot (re-queued if busy)
- wa_relay_tick (beat, every 5 s): the same when there is something due (pending messages or a timer)
"""
import logging

from app.celery_app import celery_app
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)


async def _ready(db):
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    from app.services.wa_relay.settings_store import build_snapshot

    if not module_enabled(await get_module_settings(db), "wa_relay"):
        return None
    return await build_snapshot(db)     # disabled: real sends fail in the log, the simulator still works


async def _send_alerts(db, snap, alerts):
    if not alerts or not snap.get("alert_emails"):
        return
    import html
    from app.services.domain_email_service import SmtpNotConfigured, resolve_any_smtp, send_html
    from app.services.system_mail import split_recipients
    try:
        smtp = await resolve_any_smtp(db)
    except SmtpNotConfigured as e:
        log.warning("wa_relay alert not sent: %s", e)
        return
    for subject, text in alerts:
        await send_html(smtp, split_recipients(snap["alert_emails"]), subject,
                        f'<div dir="rtl" style="font-family:Arial">{html.escape(text)}<br><br>פרטים: פורטל ← בוט טכנאים ← ערוצים</div>')


async def _run():
    from app.db.session import AsyncSessionLocal
    from app.services.wa_relay import state
    from app.services.wa_relay.engine import RelayEngine
    from app.services.whatsapp.providers import ProviderError, UnconfiguredProvider, build_provider

    async with AsyncSessionLocal() as db:
        snap = await _ready(db)
        if snap is None:
            return "disabled"
        try:
            provider = build_provider(snap) if snap["enabled"] else UnconfiguredProvider("בוט הטכנאים כבוי בהגדרות — ההודעה לא נשלחה")
        except ProviderError as e:
            state.mark(last_error=str(e))
            provider = UnconfiguredProvider(str(e))      # the simulator keeps working

        def work(s):
            engine = RelayEngine(s, snap, provider)
            try:
                return engine.alerts, engine.process_all()
            finally:
                provider.close()

        alerts, n = await db.run_sync(work)
        await _send_alerts(db, snap, alerts)
        return n


async def _due() -> bool:
    """Is there anything to do: a pending message or an active channel (its timers)?"""
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.models.wa_relay import WrInbound, WrSession
    from app.services.wa_relay.engine import ACTIVE
    async with AsyncSessionLocal() as db:
        if await _ready(db) is None:
            return False
        if (await db.execute(select(WrInbound.id).where(WrInbound.processed_at.is_(None)).limit(1))).first():
            return True
        return (await db.execute(select(WrSession.id).where(WrSession.status.in_(ACTIVE)).limit(1))).first() is not None


@celery_app.task(name="wa_relay_process", bind=True, max_retries=60)
def wa_relay_process(self):
    from app.services.wa_relay import state
    token = state.lock()
    if not token:
        raise self.retry(countdown=2)
    try:
        return run_async(_run())
    finally:
        state.unlock(token)


@celery_app.task(name="wa_relay_tick")
def wa_relay_tick():
    from app.services.wa_relay import state
    if not run_async(_due()):
        state.mark(last_tick_at=state.now_ts())
        return "idle"
    token = state.lock()
    if not token:
        return "busy"
    try:
        result = run_async(_run())
        state.mark(last_tick_at=state.now_ts())
        return result
    finally:
        state.unlock(token)


@celery_app.task(name="wa_relay_close", bind=True, max_retries=60)
def wa_relay_close(self, session_id: str, by: str):
    """«סגירת ערוץ» from the portal: the same closing messages as when the technician closes."""
    import uuid
    from app.services.wa_relay import state
    token = state.lock()
    if not token:
        raise self.retry(countdown=2)

    async def run():
        from app.db.session import AsyncSessionLocal
        from app.models.wa_relay import WrSession
        from app.services.wa_relay.engine import ACTIVE, RelayEngine
        from app.services.whatsapp.providers import ProviderError, UnconfiguredProvider, build_provider
        async with AsyncSessionLocal() as db:
            snap = await _ready(db)
            if snap is None:
                return "disabled"
            try:
                provider = build_provider(snap) if snap["enabled"] else UnconfiguredProvider("בוט הטכנאים כבוי בהגדרות")
            except ProviderError as e:
                provider = UnconfiguredProvider(str(e))

            def work(s):
                sess = s.get(WrSession, uuid.UUID(session_id))
                if sess is None or sess.status not in ACTIVE:
                    return "nothing"
                engine = RelayEngine(s, snap, provider)
                try:
                    engine.event(sess, None, None, "system", "portal_close", f"נסגר מהפורטל ע״י {by}")
                    if sess.status in ("collecting", "open"):
                        engine.close(sess, "portal")
                    else:
                        engine.finish(sess, "cancelled", "portal")
                    s.commit()
                    return "closed"
                finally:
                    provider.close()
            return await db.run_sync(work)
    try:
        return run_async(run())
    finally:
        state.unlock(token)


def queue() -> None:
    wa_relay_process.delay()
