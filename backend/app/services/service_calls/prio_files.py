"""
The attachments of a ticket in Priority (EXTFILES_SUBFORM) — owner 2026-11-22: shown in «התכתבות».
* The LIST is read with the body (`sync.Reader.bodies`, `sync.FILE_SELECT`, the same call) into svc_prio_files (`sync.apply_files`).
* The BYTES are read only when a person opens a file: `request` marks it «pending» and the router queues the Celery task, which calls
  `fetch_pending` — one counted GET per file (op `svc_file`), `…/EXTFILES_SUBFORM(<num>)` with `$select=EXTFILENAME` (Priority returns the
  file as a `data:` URI). A file Priority keeps on its own server (no `data:` URI) is «unavailable» — never guessed.
* The copy is kept like the portal's files (`files.STORE`, a random name, 0600) and served only through the API, always as `attachment`
  with the type checked by extension AND first bytes (`files.ALLOWED`), otherwise `application/octet-stream`. Never written to Priority.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcPrioFile, SvcTicket
from app.services.service_calls import files as svc_files

log = logging.getLogger(__name__)

STATES = {"pending": "מוריד מ-Priority…", "ready": "", "failed": "ההורדה נכשלה", "unavailable": "לא ניתן להוריד דרך ה-API"}
RETRY_AFTER = timedelta(minutes=2)        # a «pending» older than this is asked again (the worker was down)
STALE = timedelta(minutes=15)             # the worker skips requests older than this (nobody waits any more)
BATCH = 5
UNAVAILABLE = "הקובץ שמור בשרת של Priority ולא נשלח דרך ה-API — פותחים אותו ב-Priority."


def row(f: SvcPrioFile) -> dict:
    return {"id": f.id, "num": f.num, "name": f.name, "size": f.size, "at": f.prio_at.isoformat() if f.prio_at else None,
            "state": f.state, "state_label": STATES.get(f.state or "", ""), "error": f.error}


async def of(db: AsyncSession, ticket_id: int) -> list[dict]:
    q = select(SvcPrioFile).where(SvcPrioFile.ticket_id == ticket_id, SvcPrioFile.gone_at.is_(None)).order_by(SvcPrioFile.num)
    return [row(f) for f in (await db.execute(q)).scalars().all()]


def ready(f: SvcPrioFile) -> bool:
    return f.state == "ready" and bool(f.stored) and svc_files.STORE.joinpath(f.stored).exists()


async def request(db: AsyncSession, f: SvcPrioFile, now: Optional[datetime] = None) -> bool:
    """A person opens the file: True when the worker must be asked (it is not kept yet and not already on its way)."""
    now = now or datetime.now(timezone.utc)
    if ready(f) or f.state == "unavailable":
        return False
    if f.state == "pending" and f.requested_at and now - f.requested_at < RETRY_AFTER:
        return False
    f.state, f.error, f.requested_at = "pending", None, now
    await db.commit()
    return True


def parse(value: Any) -> Optional[tuple[str, bytes]]:
    """(the type Priority named, the bytes) of a `data:` URI; None when it is not one (a path on Priority's server)."""
    if not isinstance(value, str) or not value.startswith("data:") or "," not in value:
        return None
    head, payload = value[5:].split(",", 1)
    if not head.endswith(";base64"):
        return None
    try:
        return head[:-7][:100], base64.b64decode(payload, validate=False)
    except (binascii.Error, ValueError):
        return None


def served_type(name: str, data: bytes) -> str:
    """The type from `files.ALLOWED` when the extension AND the first bytes agree, else a plain download."""
    ext = svc_files.ext_of(name)
    if ext in svc_files.ALLOWED:
        try:
            return svc_files.check("internal", name, data)
        except Exception:   # noqa: BLE001 — not what its extension says: still the customer's file, served as bytes
            return "application/octet-stream"
    return "application/octet-stream"


async def fetch_one(db: AsyncSession, client: Any, counter: Callable[[str], None], f: SvcPrioFile, docno: str, now: datetime) -> str:
    from app.utils.disk_guard import ensure_free_space
    from app.services.mail2priority.priority_client import PriorityAPIClient
    key = PriorityAPIClient._ticket_key(docno)          # the quoting of the shared client (a classmethod)
    counter("svc_file")
    try:
        r = await asyncio.to_thread(client._request, "GET", f"{key}/EXTFILES_SUBFORM({int(f.num)})", params={"$select": "EXTFILENUM,EXTFILEDES,EXTFILENAME"}, retries=1)
    except Exception as e:   # noqa: BLE001 — Priority's own text to the person
        f.state, f.error = "failed", str(e)[:300]
        return "failed"
    got = parse((r or {}).get("EXTFILENAME"))
    if got is None:
        f.state, f.error = "unavailable", UNAVAILABLE
        return "unavailable"
    _, data = got
    if not data:
        f.state, f.error = "failed", "הקובץ ריק"
        return "failed"
    if len(data) > svc_files.MAX_BYTES:
        f.state, f.error = "failed", f"הקובץ גדול מדי (עד {svc_files.MAX_BYTES // (1024 * 1024)}MB) — פותחים אותו ב-Priority"
        return "failed"
    name = svc_files.clean_name(f.name)
    ext = svc_files.ext_of(name) or (f.suffix or "").lower().strip(".")[:10]
    stored = f"{uuid.uuid4().hex}.{ext or 'bin'}"
    svc_files.STORE.mkdir(parents=True, exist_ok=True)
    ensure_free_space(svc_files.STORE, len(data))
    await asyncio.to_thread(svc_files._write, stored, data)
    f.stored, f.mime, f.sha256 = stored, served_type(name, data), hashlib.sha256(data).hexdigest()
    f.state, f.error, f.fetched_at = "ready", None, now
    return "ready"


async def fetch_pending(db: AsyncSession, client: Any, counter: Callable[[str], None], now: Optional[datetime] = None) -> dict:
    """The worker: the files people asked for in the last STALE minutes, at most BATCH per run."""
    now = now or datetime.now(timezone.utc)
    q = (select(SvcPrioFile, SvcTicket.docno).join(SvcTicket, SvcTicket.id == SvcPrioFile.ticket_id)
         .where(SvcPrioFile.state == "pending", SvcPrioFile.requested_at >= now - STALE).order_by(SvcPrioFile.requested_at).limit(BATCH))
    counts: dict[str, int] = {}
    for f, docno in (await db.execute(q)).all():
        res = await fetch_one(db, client, counter, f, docno, now)
        counts[res] = counts.get(res, 0) + 1
        await db.commit()
    return counts


async def fail_pending(db: AsyncSession, why: str) -> None:
    """No usable connection: the waiting requests end with the reason instead of waiting forever."""
    for f in (await db.execute(select(SvcPrioFile).where(SvcPrioFile.state == "pending"))).scalars().all():
        f.state, f.error = "failed", why[:300]
    await db.commit()
