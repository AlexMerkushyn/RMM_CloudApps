"""
ScreenConnect → sc_machines (docs/screenconnect/README.md). Runs only in Celery (tasks/screenconnect_tasks.py), one at
a time under the Redis lock, except a person's «רענון» of one computer.

- full:  every Access session (on our server 2827 sessions, 10 MB, ~1.3 s) — new / changed / gone computers
- delta: the sessions with an event since the last read (`LastEventTime > …`; 15 minutes ≈ 600 sessions) — online /
         offline and fresh data in between. A delta never removes anything.
A computer is «removed» only after MISSING_TO_REMOVE full lists in a row without it, and not when a full list is much
shorter than what we have (SHRINK_GUARD: an error / a filter problem in ScreenConnect must not empty the portal) — unless
the next full list has the same size (a real change in ScreenConnect).
"""
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.screenconnect import ScMachine, ScSettings
from app.services.screenconnect import parse
from app.services.screenconnect.client import ScClient, quote

FULL_FILTER = "SessionType = 'Access'"
CHECK_FILTER = "SessionID = '00000000-0000-0000-0000-000000000000'"
MISSING_TO_REMOVE = 2
SHRINK_GUARD = 0.5
DELTA_MARGIN = timedelta(minutes=2)
DELTA_MAX_GAP = timedelta(hours=6)       # longer without a read → a full list instead


def delta_filter(since: datetime) -> str:
    # UTC; if the server read the literal as its local time (Israel) the answer is only larger, never smaller
    return f"{FULL_FILTER} AND LastEventTime > {quote(since.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'))}"


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _upsert(db: AsyncSession, sessions: list, now: datetime) -> tuple[dict, set]:
    rows = [parse.machine(s) for s in sessions if isinstance(s, dict) and s.get("SessionType") in (2, "Access", None)]
    rows = [r for r in rows if r["session_id"]]
    ids = [r["session_id"] for r in rows]
    have = {m.session_id: m for m in (await db.execute(select(ScMachine).where(ScMachine.session_id.in_(ids)))).scalars()} if ids else {}
    counts = {"added": 0, "updated": 0, "restored": 0}
    for r in rows:
        m = have.get(r["session_id"])
        if m is None:
            m = ScMachine(session_id=r["session_id"], first_seen_at=now)
            db.add(m)
            have[r["session_id"]] = m
            counts["added"] += 1
        else:
            counts["updated"] += 1
            if m.removed_at is not None:
                counts["restored"] += 1
        for k, v in r.items():
            if k != "session_id":
                setattr(m, k, v)
        m.synced_at, m.missing_count, m.removed_at = now, 0, None
    return counts, set(ids)


async def run_full(db: AsyncSession, client: ScClient, prev_guard_total: Optional[int] = None) -> dict:
    """prev_guard_total: the size of the last full list that hit the guard — the same size twice in a row is a real
    change in ScreenConnect (e.g. its clean-up of old sessions), so it is accepted."""
    started, t0 = _now(), time.monotonic()
    sessions = await client.sessions(FULL_FILTER)
    counts, seen = await _upsert(db, sessions, started)
    active = (await db.execute(select(ScMachine).where(ScMachine.removed_at.is_(None)))).scalars().all()
    missing = [m for m in active if m.session_id not in seen]
    counts.update(total=len(seen), missing=len(missing), removed=0, guard=False)
    before = len(active) - counts["added"]
    confirmed = prev_guard_total is not None and abs(len(seen) - prev_guard_total) <= max(5, prev_guard_total * 0.05)
    if before > 20 and len(seen) < before * SHRINK_GUARD and not confirmed:
        counts["guard"] = True          # much shorter than what we have — nothing is marked missing this time
    else:
        for m in missing:
            m.missing_count = (m.missing_count or 0) + 1
            if m.missing_count >= MISSING_TO_REMOVE:
                m.removed_at = started
                counts["removed"] += 1
    counts["duration_ms"] = int((time.monotonic() - t0) * 1000)
    await db.commit()
    return counts


async def run_delta(db: AsyncSession, client: ScClient, since: datetime) -> dict:
    started, t0 = _now(), time.monotonic()
    sessions = await client.sessions(delta_filter(since - DELTA_MARGIN))
    counts, seen = await _upsert(db, sessions, started)
    counts.update(total=len(seen), duration_ms=int((time.monotonic() - t0) * 1000))
    await db.commit()
    return counts


async def refresh_one(db: AsyncSession, client: ScClient, session_id: str) -> Optional[ScMachine]:
    data = await client.call("GetSessionBySessionID", session_id)
    sessions = data if isinstance(data, list) else [data] if isinstance(data, dict) else []
    sessions = [s for s in sessions if str((s or {}).get("SessionID") or "").lower() == session_id.lower()]
    if not sessions:
        return None
    await _upsert(db, sessions, _now())
    await db.commit()
    return await db.get(ScMachine, session_id.lower())


async def check(client: ScClient) -> dict:
    """The connection test: a filter that matches nothing — the secret, the extension and the answer format."""
    t0 = time.monotonic()
    data = await client.sessions(CHECK_FILTER)
    return {"ok": True, "items": len(data), "duration_ms": int((time.monotonic() - t0) * 1000)}


def due(row: ScSettings, now: Optional[datetime] = None) -> Optional[tuple[str, Optional[datetime]]]:
    """What the scheduler should do now: ('full', None) / ('delta', since) / None.

    0 minutes = never by itself (owner 2026-10-22): full 0 → full lists only by «סנכרון עכשיו» (the changes then go on from
    the last manual one, none before the first); both 0 → nothing automatic at all."""
    now = now or _now()
    full_m = 60 if row.full_minutes is None else int(row.full_minutes)
    delta_m = 5 if row.delta_minutes is None else int(row.delta_minutes)
    if full_m > 0 and (not row.last_full_at or now - row.last_full_at >= timedelta(minutes=max(15, min(full_m, 1440)))):
        return "full", None
    if delta_m <= 0 or not row.last_full_at:
        return None
    last = max(t for t in (row.last_full_at, row.last_delta_at) if t)
    if full_m > 0 and now - last >= DELTA_MAX_GAP:
        return "full", None
    if now - last >= timedelta(minutes=max(1, min(delta_m, 120))):
        return "delta", last
    return None


async def record(db: AsyncSession, kind: str, started: datetime, counts: Optional[dict] = None, error: Optional[str] = None,
                 trigger: str = "schedule") -> None:
    row = await db.get(ScSettings, 1)
    if row is None:
        return
    row.last_sync = {"kind": kind, "at": started.isoformat(), "ok": error is None, "counts": counts or {}, "error": error,
                     "trigger": trigger}
    if error is None:
        if kind == "full":
            row.last_full_at = started
        row.last_delta_at = started
    await db.commit()
