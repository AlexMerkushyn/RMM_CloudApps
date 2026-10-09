"""
WhatsApp bot tasks (docs/WHATSAPP_MODULE.md). The flow itself never runs in the API process.
- whatsapp_process(phone): handles the phone's pending messages in order under a Redis lock (re-queued if busy)
- whatsapp_tick (beat, every 5 s): polling of Green-API (receive_mode=polling), the timers of active requests (the
  «finish / cancel» buttons, «are you there?» — sent by whatsapp_process), closing idle requests, stuck submits
- whatsapp_retry(conversation_id): «נסה שוב» from the portal for a request in review
"""
import logging

from app.celery_app import celery_app
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)


async def _ready(db):
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    from app.services.whatsapp.settings_store import build_snapshot

    if not module_enabled(await get_module_settings(db), "whatsapp"):
        return None
    return await build_snapshot(db)      # disabled: real sends fail in the log, the simulator still works


async def _send_alerts(db, snap, alerts):
    if not alerts or not snap.get("alert_emails"):
        return
    from app.services.domain_email_service import SmtpNotConfigured, resolve_any_smtp, send_html
    from app.services.system_mail import split_recipients
    import html
    try:
        smtp = await resolve_any_smtp(db)
    except SmtpNotConfigured as e:
        log.warning("whatsapp alert not sent: %s", e)
        return
    for subject, text in alerts:
        await send_html(smtp, split_recipients(snap["alert_emails"]), subject,
                        f'<div dir="rtl" style="font-family:Arial">{html.escape(text)}<br><br>פרטים: פורטל ← WhatsApp ← פניות</div>')


async def _run_engine(phone=None, conv_id=None, housekeeping=False):
    from app.db.session import AsyncSessionLocal
    from app.services.whatsapp.engine import Engine
    from app.services.whatsapp.providers import ProviderError, UnconfiguredProvider, build_provider

    async with AsyncSessionLocal() as db:
        snap = await _ready(db)
        if snap is None:
            return "disabled"
        try:
            provider = build_provider(snap) if snap["enabled"] else UnconfiguredProvider("WhatsApp כבוי בהגדרות — ההודעה לא נשלחה")
        except ProviderError as e:
            from app.services.whatsapp import state
            state.mark(last_error=str(e))
            provider = UnconfiguredProvider(str(e))     # the simulator keeps working

        def work(s):
            engine = Engine(s, snap, provider)
            try:
                if phone:
                    n = engine.process_phone(phone)
                    return engine.alerts, f"{n} messages"
                if conv_id:
                    from app.models.whatsapp import WhatsAppConversation
                    conv = s.get(WhatsAppConversation, conv_id)
                    if conv is None or conv.status not in ("review", "error"):
                        return [], "nothing to retry"
                    engine.event(conv, conv.phone, "system", "retry", "ניסיון חוזר מהפורטל")
                    engine.submit(conv)
                    s.commit()
                    return engine.alerts, conv.status
                n = engine.expire_idle() + engine.stuck_submits()
                return engine.alerts, f"{n} closed"
            finally:
                engine.close()
                provider.close()

        alerts, result = await db.run_sync(work)
        await _send_alerts(db, snap, alerts)
        return result


@celery_app.task(name="whatsapp_process", bind=True, max_retries=60)
def whatsapp_process(self, phone: str):
    from app.services.whatsapp import state
    token = state.lock_phone(phone)
    if not token:
        raise self.retry(countdown=2)
    try:
        return run_async(_run_engine(phone=phone))
    finally:
        state.unlock_phone(phone, token)


@celery_app.task(name="whatsapp_retry")
def whatsapp_retry(conversation_id: str):
    import uuid
    from app.db.session import AsyncSessionLocal  # noqa: F401
    from app.services.whatsapp import state

    async def phone_of():
        from app.db.session import AsyncSessionLocal
        from app.models.whatsapp import WhatsAppConversation
        async with AsyncSessionLocal() as db:
            c = await db.get(WhatsAppConversation, uuid.UUID(conversation_id))
            return c.phone if c else None

    phone = run_async(phone_of())
    if not phone:
        return "not found"
    token = state.lock_phone(phone)
    if not token:
        whatsapp_retry.apply_async((conversation_id,), countdown=3)
        return "busy"
    try:
        return run_async(_run_engine(conv_id=uuid.UUID(conversation_id)))
    finally:
        state.unlock_phone(phone, token)


async def _poll():
    from app.db.session import AsyncSessionLocal
    from app.services.whatsapp import inbox, state
    from app.services.whatsapp.providers import GreenProvider, ProviderError, build_provider

    async with AsyncSessionLocal() as db:
        snap = await _ready(db)
        if snap is None or not snap["enabled"] or snap["provider"] != "green" or snap["receive_mode"] != "polling":
            return []
        try:
            p = build_provider(snap)
            notes = p.poll(20)
        except ProviderError as e:
            state.mark(last_poll_at=state.now_ts(), last_poll_ok="0", last_error=str(e))
            return []
        phones = []
        try:
            for receipt, body in notes:
                incoming, deliveries = GreenProvider.parse(body)
                phones += await inbox.store(db, "green", incoming, deliveries)
                p.ack(receipt)
        except ProviderError as e:
            state.mark(last_error=str(e))
        finally:
            p.close()
        state.mark(last_poll_at=state.now_ts(), last_poll_ok="1", last_poll_count=len(notes))
        return phones


async def _due_phones():
    """Phones whose active request has a timer due (the «finish / cancel» buttons, «are you there?» — 2026-10-09);
    whatsapp_process sends it under the phone's lock (engine.run_timers)."""
    from datetime import datetime, timezone
    from sqlalchemy import and_, or_, select
    from app.db.session import AsyncSessionLocal
    from app.models.whatsapp import WhatsAppConversation as C
    async with AsyncSessionLocal() as db:
        if await _ready(db) is None:
            return []
        t = datetime.now(timezone.utc)
        rows = (await db.execute(select(C.phone).where(C.status.in_(("choosing", "collecting")), or_(
            C.nudge_due_at <= t, and_(C.presence_due_at <= t, C.presence_asked_at.is_(None)))).limit(200))).scalars().all()
        return list(dict.fromkeys(rows))


@celery_app.task(name="whatsapp_tick")
def whatsapp_tick():
    from app.services.whatsapp import state
    if not state.lock_tick():
        return "busy"
    try:
        for phone in run_async(_poll()):
            whatsapp_process.delay(phone)
        for phone in run_async(_due_phones()):
            whatsapp_process.delay(phone)
        result = run_async(_run_engine(housekeeping=True))
        state.mark(last_tick_at=state.now_ts())
        return result
    finally:
        state.unlock_tick()


def queue_phones(phones):
    for p in dict.fromkeys(phones):
        whatsapp_process.delay(p)
