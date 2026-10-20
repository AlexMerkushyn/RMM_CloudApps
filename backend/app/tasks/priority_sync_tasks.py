"""
Employees ↔ Priority contacts (services/priority_sync/, docs/PRIORITY_SYNC.md).
- priority_sync_tick (beat, every 5 minutes): deletions whose waiting time ended (always — they were asked for), then the
  companies whose sync is due (every `interval_hours`, default 48) while the sync is on
- priority_sync_run: «סנכרון עכשיו» of one company
One run at a time (Redis lock); a run of one company never overlaps another of the same company.
"""
from typing import Optional
import logging
from datetime import datetime, timedelta, timezone

import redis

from app.celery_app import celery_app
from app.core.config import settings
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)
LOCK = "priority_sync:run"


def _redis():
    return redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=5)


def _locked(fn, wait_note="busy"):
    r = _redis()
    if not r.set(LOCK, "1", nx=True, ex=3600):
        return wait_note
    try:
        return fn()
    finally:
        r.delete(LOCK)


async def due_companies(db, opts) -> list:
    from sqlalchemy import select
    from app.models.company import Company
    from app.models.priority_sync import PrioritySyncCompany
    from app.services import portfolio_home as ph
    states = {s.company_id: s for s in (await db.execute(select(PrioritySyncCompany))).scalars().all()}
    if opts["companies"] == "all":
        companies = [c for c in (await db.execute(select(Company).where(Company.is_active.isnot(False)))).scalars().all()
                     if ph.custname_of(c.portfolio_data) and (c.id not in states or states[c.id].enabled)]
    else:
        ids = [cid for cid, s in states.items() if s.enabled]
        companies = (await db.execute(select(Company).where(Company.id.in_(ids)))).scalars().all() if ids else []
    now = datetime.now(timezone.utc)
    every = timedelta(hours=opts["interval_hours"])
    return [c for c in companies if c.id not in states or not states[c.id].last_run_at or now - states[c.id].last_run_at >= every]


async def _cleanup(db) -> None:
    """The run logs do not grow for ever (2026-10-19): runs older than 90 days go; dry runs («בדיקה», the approval tabs'
    plans) keep their rows 2 days; the M365 / AD approval history 180 days."""
    from sqlalchemy import delete, update
    from app.models.m365 import M365PushRun
    from app.models.priority_sync import PrioritySyncRun
    now = datetime.now(timezone.utc)
    await db.execute(delete(PrioritySyncRun).where(PrioritySyncRun.started_at < now - timedelta(days=90)))
    await db.execute(update(PrioritySyncRun).where(PrioritySyncRun.dry_run.is_(True), PrioritySyncRun.rows.isnot(None),
                                                   PrioritySyncRun.started_at < now - timedelta(days=2)).values(rows=None))
    await db.execute(delete(M365PushRun).where(M365PushRun.started_at < now - timedelta(days=180)))
    await db.commit()


async def _module_on(db) -> bool:
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    return module_enabled(await get_module_settings(db), "priority_sync")


async def _tick():
    from app.db.session import AsyncSessionLocal
    from app.services.priority_sync import deletions, engine
    from app.services.priority_sync.port import SyncError, port_for
    from app.services.priority_sync.settings import load
    out = []
    async with AsyncSessionLocal() as db:
        if not await _module_on(db):              # «ניהול» → «מודולים»: off stops everything, also waiting deletions
            return ["module disabled"]
        _row, opts = await load(db)
        try:
            done = await deletions.process_due(db, port_for, opts)
        except SyncError as e:
            done = []
            out.append(f"deletions: {e}")
        if done:
            await deletions.notify_done(db, done, opts)
            out.append(f"deleted {len(done)}")
        await _cleanup(db)
        companies = await due_companies(db, opts) if opts["enabled"] else []
        if not companies and not opts["customers"]["enabled"]:
            return "; ".join(out) or ("off" if not opts["enabled"] else "not due")
        try:
            port = await port_for(db)
        except SyncError as e:
            return f"{e}"
        from fastapi.concurrency import run_in_threadpool
        from app.services import portfolio_home as ph
        from app.services.mail2priority.priority_client import PriorityError
        names = [ph.custname_of(c.portfolio_data) for c in companies]
        try:                                     # contacts of 20 companies per call instead of 2 calls per company
            batch = await run_in_threadpool(port.read_many, [n for n in names if n]) if companies else {}
        except PriorityError as e:
            batch = {}
            out.append(f"batch read: {e}")
        for c, n in zip(companies, names):
            # the schedule only reads FROM Priority and keeps what the portal did not send (owner 2026-10-18)
            rec = await engine.run(db, c, port, opts, "schedule", "מערכת", contacts=batch.get(n), mode="pull")
            out.append(f"{c.name}: {rec.status}")
        if opts["customers"]["enabled"]:            # company data ↔ the Priority customers (customers.py)
            from app.services.priority_sync import customers
            res = await customers.sync_all(db, port, opts, "schedule", "מערכת", only_due=True)
            if res:
                out.append(f"companies: {sum(r['action'] == 'update' for r in res)} updated, {sum(r['action'] == 'error' for r in res)} errors")
    return "; ".join(out) or "not due"


async def _run_one(company_id: str, user_name: str):
    import uuid
    from app.db.session import AsyncSessionLocal
    from app.models.company import Company
    from app.services.priority_sync import engine
    from app.services.priority_sync.port import SyncError, port_for
    from app.services.priority_sync.settings import load
    async with AsyncSessionLocal() as db:
        _row, opts = await load(db)
        company = await db.get(Company, uuid.UUID(company_id))
        if not company:
            return "no company"
        try:
            port = await port_for(db)
        except SyncError as e:
            return str(e)
        # «קבלת נתונים מ-Priority»: like the schedule — what the portal did not send stays waiting; contradictions are marked
        rec = await engine.run(db, company, port, opts, "manual", user_name, mode="pull")
        return rec.status


async def _customers(company_ids, user_name: str):
    from app.db.session import AsyncSessionLocal
    from app.services.priority_sync import customers
    from app.services.priority_sync.port import SyncError, port_for
    from app.services.priority_sync.settings import load
    async with AsyncSessionLocal() as db:
        _row, opts = await load(db)
        try:
            port = await port_for(db)
        except SyncError as e:
            return str(e)
        res = await customers.sync_all(db, port, opts, "manual", user_name, company_ids=company_ids)
        return f"{sum(r['action'] == 'update' for r in res)} updated, {sum(r['action'] == 'error' for r in res)} errors"


@celery_app.task(name="priority_customers_sync", bind=True, max_retries=30)
def priority_customers_sync(self, company_ids, user_name: str):
    """«סנכרון נתוני חברות» — the given companies (None = every linked one)."""
    res = _locked(lambda: run_async(_customers(company_ids, user_name)), wait_note="__busy__")
    if res == "__busy__":
        raise self.retry(countdown=20)
    return res


@celery_app.task(name="priority_sync_tick")
def priority_sync_tick():
    return _locked(lambda: run_async(_tick()))


@celery_app.task(name="priority_sync_run", bind=True, max_retries=30)
def priority_sync_run(self, company_id: str, user_name: str):
    res = _locked(lambda: run_async(_run_one(company_id, user_name)), wait_note="__busy__")
    if res == "__busy__":
        raise self.retry(countdown=20)          # another run holds the lock: try again shortly
    return res


def is_running() -> bool:
    try:
        return bool(_redis().exists(LOCK))
    except redis.RedisError:
        return False


async def _auto_deactivate(company_id: str, source: str):
    import uuid
    from app.db.session import AsyncSessionLocal
    from app.models.company import Company
    from app.services.priority_sync import approval
    from app.services.priority_sync.port import SyncError, port_for
    from app.services.priority_sync.settings import load
    async with AsyncSessionLocal() as db:
        if not await _module_on(db):
            return "module disabled"
        company = await db.get(Company, uuid.UUID(company_id))
        if not company:
            return "no company"
        _row, opts = await load(db)
        try:
            run = await approval.auto_deactivate(db, company, await port_for(db), opts, source=source)
        except SyncError as e:
            return str(e)
        return f"deactivated {run.counts}" if run else "nobody left"


@celery_app.task(name="priority_auto_deactivate")
def priority_auto_deactivate(company_id: str, source: str):
    """«לא פעיל» to Priority for the employees AD (or M365) says left — the source's «auto_deactivate» (owner 2026-10-19:
    AD like M365). Only the status goes; nothing else."""
    return run_async(_auto_deactivate(company_id, source))


PUSH_KEY = "prio:push:{}"
PUSH_COMPANY = "prio:push:company:{}"          # the job of a company running now (2026-10-20: a second click while it runs)


def push_running(company_id: str) -> Optional[str]:
    """The job of this company that is still running, if any."""
    try:
        job = _redis().get(PUSH_COMPANY.format(company_id))
    except redis.RedisError:
        return None
    if job and (push_state(job) or {}).get("status") == "running":
        return job
    return None


def push_start(company_id: str, job: str) -> bool:
    """Claim the company for this job; False when another one runs."""
    try:
        r = _redis()
        if r.set(PUSH_COMPANY.format(company_id), job, nx=True, ex=900):
            return True
        if push_running(company_id):
            return False
        r.set(PUSH_COMPANY.format(company_id), job, ex=900)
        return True
    except redis.RedisError:
        return True


def push_state(job: str) -> Optional[dict]:
    import json
    try:
        raw = _redis().get(PUSH_KEY.format(job))
        return json.loads(raw) if raw else None
    except redis.RedisError:
        return None


def _push_set(job: str, state: dict) -> None:
    import json
    try:
        _redis().set(PUSH_KEY.format(job), json.dumps(state, ensure_ascii=False, default=str), ex=3600)
    except redis.RedisError:
        log.warning("priority push job %s: state not saved", job)


async def _push_job(job: str, company_id: str, ids: list, user_name: str) -> dict:
    """«שליחה ל-Priority» of a person (owner 2026-10-20: in Celery, not in the API process): the one writer for the chosen
    employees (approval.execute → engine.run(mode="push") under the company lock); the result is kept 1 h for the page."""
    import uuid
    from app.db.session import AsyncSessionLocal
    from app.models.company import Company
    from app.services.priority_sync import approval
    from app.services.priority_sync.port import SyncError, port_for
    from app.services.priority_sync.settings import load
    state = {"status": "error", "error": "שגיאה"}
    try:
        async with AsyncSessionLocal() as db:
            company = await db.get(Company, uuid.UUID(company_id))
            if company is None:
                state = {"status": "error", "error": "החברה לא נמצאה"}
            else:
                _row, opts = await load(db)
                run = await approval.execute(db, company, await port_for(db), opts, set(ids), user_name, trigger="proposals")
                state = {"status": "done", "result": {"counts": run.counts, "rows": run.rows}}
    except SyncError as e:
        state = {"status": "error", "error": str(e)}
    except Exception as e:           # never leave the page waiting for ever
        log.exception("priority push job %s", job)
        state = {"status": "error", "error": f"{type(e).__name__}: {e}"[:300]}
    state["company_id"] = company_id
    _push_set(job, state)
    try:
        r = _redis()
        if r.get(PUSH_COMPANY.format(company_id)) == job:
            r.delete(PUSH_COMPANY.format(company_id))
    except redis.RedisError:
        pass
    return state


@celery_app.task(name="priority_sync_push")
def priority_sync_push(job: str, company_id: str, ids: list, user_name: str):
    return run_async(_push_job(job, company_id, ids, user_name))
