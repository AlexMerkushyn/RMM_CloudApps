"""
«קריאות שירות» — reading the Priority tickets (services/service_calls/sync.py, docs/service_calls/PRIORITY_FIELDS.md §3).
- service_calls_tick (beat, every minute): what `sync.due` says — a full list every `full_minutes`, in between the changed
  tickets every `interval_work_s` inside working hours / `interval_off_s` outside — only while «סנכרון אוטומטי» is on
- service_calls_tick also runs a batch of the history import once a person queued it (`_history`, services/service_calls/history.py)
- service_calls_tick also runs `_sla` every minute (services/service_calls/sla.evaluate: terms, pauses, statuses, warnings — records only)
  and the return from «ממתינה» (services/service_calls/wait_return.run, owner 2026-12-01 — the one automatic change of a ticket's state)
- service_calls_sync_now: «סנכרון עכשיו» (a full list) — also while the automatic sync is off
- service_calls_push: send the waiting writes (svc_outbox → Priority) — queued right after a person's action; the tick also
  sends what is due (retries). Only while «כתיבה ל-Priority» is on (services/service_calls/outbox.py)
- service_calls_refresh_ticket: «רענון מ-Priority» of one ticket (2 counted GETs, sync.refresh_one) — queued by the card's button,
  at most once a minute per ticket (the API checks); waits for a running read (retries)
- service_calls_fetch_files: the Priority attachments a person opened (services/service_calls/prio_files.py) — one counted GET per
  file (op `svc_file`), queued by the API; its own lock `svc:files` (it does not wait for a long sync). Also the PDF of a quote
  (`prio_files.fetch_quote_pdfs`, one counted GET of CPROF per quote, op `svc_quote_pdf`, owner 2026-11-23)
One read at a time (Redis lock `svc:sync`); nothing runs while the module is off, the Priority connection is MOCK / missing
or no «מעקב מתאריך» date is set. Tests never queue these tasks — they call `sync.run` with a fake reader.
"""
import logging
from typing import Optional

import redis

from app.celery_app import celery_app
from app.core.config import settings
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)
LOCK = "svc:sync"


def _redis():
    return redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=5)


def is_running() -> bool:
    try:
        return bool(_redis().exists(LOCK))
    except Exception:
        return False


async def _push() -> str:
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.priority_sync.port import SyncError, count, port_for
    from app.services.service_calls import outbox, sync

    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "service_calls"):
            return "module off"
        if not (await sync.get_or_create(db)).writes_enabled:
            return "writes off"
        try:
            port = await port_for(db)
        except SyncError as e:
            return f"no connection: {e}"
        if port.client.is_mock:
            return "priority is MOCK"
        return f"push: {await outbox.push(db, port.client, count)}"


async def _run(force_full: bool) -> str:
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.priority_sync.port import SyncError, count, port_for
    from app.services.service_calls import sync

    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "service_calls"):
            return "module off"
        from app.services.service_calls import routes
        await routes.return_stale_visits(db, routes.today_il())     # a past day's visits without an outcome → back to the pool
        from app.services.service_calls import rules
        await rules.evaluate(db)                                     # automatic rules: record + notify only (stage 2g)
        row = await sync.get_or_create(db)
        if not row.monitor_from:
            return "no monitor_from"
        if force_full:
            kind = "full"
        else:
            if not row.auto_sync:
                return "automatic sync off"
            kind = sync.due(row)
            if not kind:
                return "not due"
        try:
            port = await port_for(db)
        except SyncError as e:
            return f"no connection: {e}"
        if port.client.is_mock:
            return "priority is MOCK"
        res = await sync.run(db, sync.Reader(port.client, count), kind)
        return f"{kind}: {res.get('counts') or res.get('error')}"


async def _sla() -> str:
    """SLA every tick (the clock moves even when nothing is read): terms, pauses, statuses, warnings — records only."""
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.service_calls import sla
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "service_calls"):
            return "sla: module off"
        res = f"sla: {await sla.evaluate(db)}"
        from app.services.service_calls import calls
        if await calls.telephony_on(db):            # «לחזור» for missed calls of a ticket's contact (stage 4a) — the portal's journal only
            res += f"; calls: {await calls.missed_tasks(db)}"
        # «משימות» (owner 2026-11-28): what must not be forgotten becomes a task; recurring tasks, escalation, the morning e-mail —
        # each step on its own, a failure never stops the tick or the next step
        from app.services.service_calls import task_digest, task_recurring, task_reminders, tasks, wait_return
        # «ממתינה» more than a day → back to the pool with a mark (owner 2026-12-01) — before the sweep, which then closes its wait task
        for name, step in (("wait_return", wait_return.run), ("tasks", tasks.sweep), ("recurring", task_recurring.run),
                           ("escalated", task_digest.escalate), ("reminders", task_reminders.fire), ("digest", task_digest.digest)):
            try:
                out = await step(db)
                if name == "reminders" and not out:
                    continue
                if name == "wait_return":           # its writes go in this tick's `_push`
                    if out.get("returned") or out.get("skipped"):
                        res += f"; {name}: {out}"
                    continue
                if name != "digest" or out.get("sent") or out.get("failed"):
                    res += f"; {name}: {out}"
            except Exception as e:  # noqa: BLE001
                await db.rollback()
                res += f"; {name} failed: {e}"
        return res


async def _history() -> str:
    """The one-time history import, a batch per tick (services/service_calls/history.py) — only after a person queued it."""
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.priority_sync.port import SyncError, count, port_for
    from app.services.service_calls import history, sync
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "service_calls"):
            return "history: module off"
        row = await sync.get_or_create(db)
        if (row.history or {}).get("state") not in ("queued", "running"):
            return "history: -"
        if not row.auto_sync:             # no automatic Priority read while «סנכרון אוטומטי» is off (the test fixture relies on it)
            return "history: waiting — automatic sync off"
        try:
            port = await port_for(db)
        except SyncError as e:
            return f"history: no connection: {e}"
        if port.client.is_mock:
            return "history: priority is MOCK"
        return f"history: {await history.step(db, sync.Reader(port.client, count))}"


async def _files() -> str:
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.priority_sync.port import SyncError, count, port_for
    from app.services.service_calls import prio_files
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "service_calls"):
            return "files: module off"
        try:
            port = await port_for(db)
        except SyncError as e:
            await prio_files.fail_pending(db, str(e))
            return f"files: no connection: {e}"
        if port.client.is_mock:
            await prio_files.fail_pending(db, "החיבור ל-Priority במצב MOCK — אין ממנו קבצים")
            return "files: priority is MOCK"
        files = await prio_files.fetch_pending(db, port.client, count)
        return f"files: {files}, quote pdfs: {await prio_files.fetch_quote_pdfs(db, port.client, count)}"


async def _refresh(docno: str) -> str:
    """«רענון מ-Priority» of one ticket (services/service_calls/sync.refresh_one) — queued by a person's button."""
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.priority_sync.port import SyncError, count, port_for
    from app.services.service_calls import sync
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "service_calls"):
            return "refresh: module off"
        try:
            port = await port_for(db)
        except SyncError as e:
            return f"refresh: no connection: {e}"
        if port.client.is_mock:
            return "refresh: priority is MOCK"
        return f"refresh {docno}: {await sync.refresh_one(db, sync.Reader(port.client, count), docno)}"


def _locked(fn):
    r = _redis()
    if not r.set(LOCK, "1", nx=True, ex=900):
        return "already running"
    try:
        return fn()
    finally:
        r.delete(LOCK)


@celery_app.task(name="service_calls_tick")
def service_calls_tick():
    # the files a person asked for while the broker was down are fetched here too (no Priority call when none is waiting)
    return _locked(lambda: f"{run_async(_run(False))}; {run_async(_history())}; {run_async(_sla())}; {run_async(_push())}; {run_async(_files())}")


@celery_app.task(name="service_calls_push")
def service_calls_push():
    return _locked(lambda: run_async(_push()))


@celery_app.task(name="service_calls_sync_now")
def service_calls_sync_now(user_name: Optional[str] = None):
    log.info("service_calls: full sync asked by %s", user_name)
    return _locked(lambda: run_async(_run(True)))


@celery_app.task(name="service_calls_refresh_ticket", bind=True, max_retries=12)
def service_calls_refresh_ticket(self, docno: str):
    """One ticket from Priority now (a person's «רענון מ-Priority»); waits for a running read instead of being dropped."""
    out = _locked(lambda: run_async(_refresh(docno)))
    if out == "already running":
        raise self.retry(countdown=5)
    return out


@celery_app.task(name="service_calls_fetch_files")
def service_calls_fetch_files():
    r = _redis()
    if not r.set("svc:files", "1", nx=True, ex=300):
        return "already running"
    try:
        return run_async(_files())
    finally:
        r.delete("svc:files")
