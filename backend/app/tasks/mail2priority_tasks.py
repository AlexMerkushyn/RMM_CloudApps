"""
Mail2Priority passes (docs/PROJECT_STATE.md §5.15, business rules docs/mail2priority/PLAN.md).
- mail2priority_tick (beat, every 10 s): runs a pass when the poll interval has elapsed
  (replaces the original APScheduler job; state.due keeps its plan in Redis).
- mail2priority_run: a pass right now (the "הפעל כעת" button, retry / company choice in the journal).
While scanning is paused (m2p_settings.scanning_enabled = false) neither of them runs a pass.
One pass at a time: the Redis lock in services/mail2priority/state.py; without Redis nothing runs.
"""
import logging

import redis

from app.celery_app import celery_app
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)

_phonebook_seen: str | None = None


def _drop_stale_phonebook() -> None:
    """The contact import (API process) bumped the generation: forget this process's PHONEBOOK cache."""
    global _phonebook_seen
    from app.services.mail2priority import priority_client, state

    gen = state.phonebook_generation()
    if _phonebook_seen is not None and gen != _phonebook_seen:
        with priority_client._phonebook_lock:
            priority_client._phonebook_cache.clear()
        with priority_client._customers_lock:
            priority_client._customers_cache.clear()
    _phonebook_seen = gen


async def _pass(scheduled: bool) -> str:
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.core.permissions import module_enabled
    from app.services.mail2priority import state
    from app.services.mail2priority.mail_worker import run_worker_sync
    from app.services.mail2priority.settings_store import get_settings, snapshot_of

    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "mail2priority"):
            if not scheduled:
                state.clear_queued()
            return "module disabled"
        row = await get_settings(db)
        if row is None:
            if not scheduled:
                state.clear_queued()
            return "no settings"
        if not row.scanning_enabled:
            if not scheduled:
                state.clear_queued()
            return "paused"
        if not (row.imap_server and row.imap_email):   # the row may exist for the shared Priority connection only (2026-10-09)
            if not scheduled:
                state.clear_queued()
            return "no mailbox"
        if scheduled and not state.due(row.poll_interval_seconds):
            return "not due"
        token = state.acquire_lock()
        if not scheduled:
            state.clear_queued()
        if token is None:
            log.info("Mail2Priority: a pass is already running, skipped")
            return "already running"
        try:
            state.run_started()
            snapshot = snapshot_of(row)
            _drop_stale_phonebook()
            try:
                result = await db.run_sync(
                    lambda sync_db: run_worker_sync(snapshot, sync_db, lambda: state.pass_heartbeat(token)))
                state.run_finished("success" if result["errors"] == 0 else "partial",
                                   result["log"], result["processed"], result["errors"])
            except Exception as exc:
                log.error("Mail2Priority: critical worker error: %s", exc, exc_info=True)
                state.run_finished("error", f"שגיאה קריטית: {exc}", 0, 1)
            return "done"
        finally:
            state.release_lock(token)


@celery_app.task(name="mail2priority_tick", ignore_result=True)
def mail2priority_tick():
    try:
        return run_async(_pass(scheduled=True))
    except redis.RedisError as exc:
        log.error("Mail2Priority: Redis unavailable, pass skipped: %s", exc)


@celery_app.task(name="mail2priority_run", ignore_result=True)
def mail2priority_run():
    try:
        return run_async(_pass(scheduled=False))
    except redis.RedisError as exc:
        log.error("Mail2Priority: Redis unavailable, pass skipped: %s", exc)


def queue_run() -> None:
    """Called by the API: marks the pass as queued (shown as running) and hands it to Celery."""
    from app.services.mail2priority import state

    state.mark_queued()
    mail2priority_run.delay()
