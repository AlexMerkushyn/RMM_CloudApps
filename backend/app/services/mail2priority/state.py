"""
app/services/mail2priority/state.py — worker state shared by the API and the Celery worker (Redis).

The original service kept worker_state in the memory of its single process and ran passes in a
ThreadPoolExecutor(1). Here passes run in Celery, so the same fields live in Redis:

  m2p:lock      — a pass is running (token, TTL refreshed before every email); one pass at a time
  m2p:queued    — a manual pass was requested and waits for a worker (shown as "running")
  m2p:state     — last_run_at, last_run_status (success | partial | error), last_run_log,
                  processed_count, error_count (since the counters were last reset)
  m2p:next_run  — ISO time of the next scheduled pass, m2p:interval — the interval it was planned with
  m2p:stop      — scanning was paused from the panel: a running pass stops before its next email
  m2p:phonebook — generation of the Priority contacts; the contact import bumps it so the worker
                  drops its PHONEBOOK cache (the original shared one in-process cache)

Without Redis a pass does not start (fail closed: two passes could open the same ticket twice).
"""
import logging
import secrets
from datetime import datetime, timedelta, timezone

import redis

from app.core.config import settings

logger = logging.getLogger(__name__)

LOCK_KEY = "m2p:lock"
QUEUED_KEY = "m2p:queued"
STATE_KEY = "m2p:state"
NEXT_RUN_KEY = "m2p:next_run"
INTERVAL_KEY = "m2p:interval"
PHONEBOOK_KEY = "m2p:phonebook"
STOP_KEY = "m2p:stop"

LOCK_TTL = 600        # seconds; refreshed before every email of a pass
QUEUED_TTL = 120

_client: redis.Redis | None = None


def r() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(settings.REDIS_URL, socket_timeout=5, socket_connect_timeout=5,
                                       decode_responses=True)
    return _client


# ─── Pass lock ────────────────────────────────────────────────────────────────
def acquire_lock() -> str | None:
    token = secrets.token_hex(8)
    return token if r().set(LOCK_KEY, token, nx=True, ex=LOCK_TTL) else None


def refresh_lock(token: str) -> None:
    try:
        if r().get(LOCK_KEY) == token:
            r().expire(LOCK_KEY, LOCK_TTL)
    except redis.RedisError as exc:
        logger.warning("Mail2Priority lock refresh failed: %s", exc)


def release_lock(token: str) -> None:
    try:
        if r().get(LOCK_KEY) == token:
            r().delete(LOCK_KEY)
    except redis.RedisError as exc:
        logger.warning("Mail2Priority lock release failed: %s", exc)


def mark_queued() -> None:
    r().set(QUEUED_KEY, "1", ex=QUEUED_TTL)


def clear_queued() -> None:
    try:
        r().delete(QUEUED_KEY)
    except redis.RedisError:
        pass


def is_running() -> bool:
    try:
        return bool(r().exists(LOCK_KEY) or r().exists(QUEUED_KEY))
    except redis.RedisError:
        return False


# ─── Pause: stop a running pass ───────────────────────────────────────────────
def request_stop() -> None:
    r().set(STOP_KEY, "1")


def clear_stop() -> None:
    r().delete(STOP_KEY)


def stop_requested() -> bool:
    try:
        return bool(r().exists(STOP_KEY))
    except redis.RedisError:
        return False


def pass_heartbeat(token: str) -> bool:
    """Called before every email of a pass: keeps the lock; False = the pass must stop."""
    refresh_lock(token)
    return not stop_requested()


# ─── Last run and counters ────────────────────────────────────────────────────
def get_state() -> dict:
    try:
        raw = r().hgetall(STATE_KEY)
    except redis.RedisError as exc:
        logger.warning("Mail2Priority state read failed: %s", exc)
        raw = {}
    return {
        "is_running": is_running(),
        "last_run_at": raw.get("last_run_at") or None,
        "last_run_status": raw.get("last_run_status") or None,
        "last_run_log": raw.get("last_run_log") or "",
        "processed_count": int(raw.get("processed_count") or 0),
        "error_count": int(raw.get("error_count") or 0),
    }


def run_started() -> None:
    r().hset(STATE_KEY, "last_run_at", datetime.now(timezone.utc).isoformat())


def run_finished(status: str, log: str, processed: int, errors: int) -> None:
    pipe = r().pipeline()
    pipe.hset(STATE_KEY, mapping={"last_run_status": status, "last_run_log": log})
    pipe.hincrby(STATE_KEY, "processed_count", processed)
    pipe.hincrby(STATE_KEY, "error_count", errors)
    pipe.execute()


def reset_stats() -> None:
    r().delete(STATE_KEY)


# ─── Schedule ─────────────────────────────────────────────────────────────────
def get_schedule() -> tuple[datetime | None, int | None]:
    try:
        nxt, interval = r().mget(NEXT_RUN_KEY, INTERVAL_KEY)
    except redis.RedisError:
        return None, None
    return (datetime.fromisoformat(nxt) if nxt else None), (int(interval) if interval else None)


def set_schedule(next_run: datetime, interval: int) -> None:
    r().mset({NEXT_RUN_KEY: next_run.isoformat(), INTERVAL_KEY: str(interval)})


def reschedule(interval: int) -> None:
    """The interval changed (settings saved): the next pass is one new interval from now."""
    try:
        set_schedule(datetime.now(timezone.utc) + timedelta(seconds=interval), interval)
    except redis.RedisError as exc:
        logger.warning("Mail2Priority reschedule failed: %s", exc)


def due(interval: int, now: datetime | None = None) -> bool:
    """
    Beat tick: True when a scheduled pass is due. Like APScheduler's IntervalTrigger the plan
    advances by whole intervals (missed runs are not caught up), and a new or changed interval
    starts one interval from now.
    """
    now = now or datetime.now(timezone.utc)
    nxt, planned = get_schedule()
    if nxt is None or planned != interval:
        set_schedule(now + timedelta(seconds=interval), interval)
        return False
    if now < nxt:
        return False
    while nxt <= now:
        nxt += timedelta(seconds=interval)
    set_schedule(nxt, interval)
    return True


# ─── PHONEBOOK cache generation ───────────────────────────────────────────────
def phonebook_generation() -> str:
    try:
        return r().get(PHONEBOOK_KEY) or "0"
    except redis.RedisError:
        return "0"


def bump_phonebook() -> None:
    try:
        r().incr(PHONEBOOK_KEY)
    except redis.RedisError as exc:
        logger.warning("Mail2Priority phonebook invalidation failed: %s", exc)
