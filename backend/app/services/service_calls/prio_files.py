"""
The attachments of a ticket in Priority (EXTFILES_SUBFORM) — owner 2026-11-22: shown in «התכתבות».
* The LIST is read with the body (`sync.Reader.bodies`, `sync.FILE_SELECT`, the same call) into svc_prio_files (`sync.apply_files`).
* The BYTES are read only when a person opens a file: `request` marks it «pending» and the router queues the Celery task, which calls
  `fetch_pending` — one counted GET per file (op `svc_file`), `…/EXTFILES_SUBFORM(<num>)` with `$select=EXTFILENAME` (Priority returns the
  file as a `data:` URI). A file Priority keeps on its own server (no `data:` URI) is «unavailable» — never guessed.
* The copy is kept like the portal's files (`files.STORE`, a random name, 0600) and served only through the API, always as `attachment`
  with the type checked by extension AND first bytes (`files.ALLOWED`), otherwise `application/octet-stream`. Never written to Priority.
* The PDF of a quote (owner 2026-11-23, `fetch_quote_pdfs`): by the quote's Priority number — ONE counted GET (op `svc_quote_pdf`)
  of `CPROF` with its attachments (`EXTFILES_SUBFORM`, with `EXTFILENAME`); the newest PDF becomes the quote's file «PDF ההצעה»
  (svc_files kind `quote`) — the lab downloads it. No PDF attached there → «none», the person attaches it by hand.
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

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcPrioFile, SvcQuote, SvcTicket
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
    for q in (await db.execute(select(SvcQuote).where(SvcQuote.pdf_state == "pending"))).scalars().all():
        q.pdf_state, q.pdf_error = "failed", why[:300]
    await db.commit()


NO_QUOTE_PDF = "ב-Priority אין PDF מצורף להצעה הזאת — מצרפים אותו ידנית («PDF ההצעה»)"
# Priority's «לא ניתן להפעיל API למסך זה» for CPROF (checked 2026-11-24 on PQ260001): the API user may not open the quotes
# screen — like TECHNICIANS / SERVCONT. Then no call for a day: approvals do not ask, the button is hidden (one call proves it again).
CPROF_BLOCKED = ("Priority לא פותח את מסך הצעות המחיר לחיבור של הפורטל. ב-Priority: «הדפסה» ← «שמירה כ-PDF», "
                 "ומצרפים את הקובץ כאן («PDF ההצעה»)")
BLOCK_FOR = timedelta(days=1)


CLOSED_MARK = "API למסך"     # in Priority's «לא ניתן להפעיל API למסך זה»


def _screen_closed(e: Exception) -> bool:
    return CLOSED_MARK in str(e)


def quote_pdf_error(err: Optional[str]) -> Optional[str]:
    """What the person reads — Priority's raw refusal of the screen (stored before 2026-11-24) said in Hebrew words."""
    return CPROF_BLOCKED if err and CLOSED_MARK in err else err


async def cprof_blocked(db: AsyncSession, now: Optional[datetime] = None, tickets: Any = None) -> bool:
    """Priority refused the quotes screen in the last day (a quote's PDF ended «unavailable» with CPROF_BLOCKED).
    `tickets` (a select of ticket ids) — only the tests narrow it to their own tickets."""
    now = now or datetime.now(timezone.utc)
    stmt = select(SvcQuote.id).where(or_(SvcQuote.pdf_error == CPROF_BLOCKED, SvcQuote.pdf_error.contains(CLOSED_MARK)), SvcQuote.pdf_at >= now - BLOCK_FOR)
    if tickets is not None:
        stmt = stmt.where(SvcQuote.ticket_id.in_(tickets))
    return bool((await db.execute(stmt.limit(1))).scalar())


def _is_pdf(x: dict) -> bool:
    return (x.get("SUFFIX") or "").lower().strip(".") == "pdf" or (x.get("EXTFILEDES") or "").lower().endswith(".pdf")


async def fetch_quote_pdf(db: AsyncSession, client: Any, counter: Callable[[str], None], q: SvcQuote, now: datetime) -> str:
    from app.models.user import User
    from app.services.mail2priority.priority_client import PriorityAPIClient
    counter("svc_quote_pdf")
    params = {"$filter": f"CPROFNUM eq {PriorityAPIClient._quote_literal(q.prio_number or '')}", "$select": "CPROFNUM",
              "$expand": "EXTFILES_SUBFORM($select=EXTFILENUM,EXTFILEDES,SUFFIX,EXTFILENAME)"}
    try:
        r = await asyncio.to_thread(client._request, "GET", "CPROF", params=params, retries=1)
    except Exception as e:   # noqa: BLE001 — Priority's own text to the person
        if _screen_closed(e):
            q.pdf_state, q.pdf_error = "unavailable", CPROF_BLOCKED
            return "unavailable"
        q.pdf_state, q.pdf_error = "failed", str(e)[:300]
        return "failed"
    found = (r or {}).get("value") or []
    if not found:
        q.pdf_state, q.pdf_error = "failed", f"ב-Priority אין הצעת מחיר {q.prio_number} — בודקים את המספר"
        return "failed"
    pdfs = sorted((x for x in (found[0].get("EXTFILES_SUBFORM") or []) if _is_pdf(x)), key=lambda x: x.get("EXTFILENUM") or 0)
    if not pdfs:
        q.pdf_state, q.pdf_error = "none", NO_QUOTE_PDF
        return "none"
    x = pdfs[-1]
    got = parse(x.get("EXTFILENAME"))
    if got is None:
        q.pdf_state, q.pdf_error = "unavailable", UNAVAILABLE
        return "unavailable"
    name = svc_files.clean_name(x.get("EXTFILEDES") or f"{q.prio_number}.pdf")
    if not name.lower().endswith(".pdf"):
        name = f"{name}.pdf"
    user = await db.get(User, q.pdf_by) if q.pdf_by else None
    if user is None:
        q.pdf_state, q.pdf_error = "failed", "מי שביקש את הקובץ כבר לא קיים — מבקשים שוב"
        return "failed"
    try:
        await svc_files.save(db, user, "quote", name, got[1], ticket_id=q.ticket_id, quote_id=q.id)
    except Exception as e:   # noqa: BLE001 — not a PDF / too big: the reason to the person
        q.pdf_state, q.pdf_error = "failed", (getattr(e, "message", None) or str(e))[:300]
        return "failed"
    q.pdf_state, q.pdf_error = "ready", None
    return "ready"


async def fetch_quote_pdfs(db: AsyncSession, client: Any, counter: Callable[[str], None], now: Optional[datetime] = None) -> dict:
    """The worker: the quote PDFs people asked for (or an approval asked for) in the last day, at most BATCH per run."""
    now = now or datetime.now(timezone.utc)
    rows = (await db.execute(select(SvcQuote).where(SvcQuote.pdf_state == "pending", SvcQuote.pdf_at >= now - timedelta(days=1))
                             .order_by(SvcQuote.pdf_at).limit(BATCH))).scalars().all()
    counts: dict[str, int] = {}
    for q in rows:
        if await cprof_blocked(db, now):     # the screen closed earlier in this run — the rest without a call
            q.pdf_state, q.pdf_error, q.pdf_at = "unavailable", CPROF_BLOCKED, None   # only the real refusal dates the block
            res = "unavailable"
        else:
            res = await fetch_quote_pdf(db, client, counter, q, now)
        counts[res] = counts.get(res, 0) + 1
        await db.commit()
    return counts
