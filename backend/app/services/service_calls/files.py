"""
Files kept by the portal in «קריאות שירות» (stage 5b-1, CONCEPT.md §6.2 / §11 / §13). Nothing here is ever sent to Priority or the
customer — except kind «reply» (owner 2026-11-25): a file a technician attaches to a reply to the customer goes to the ticket's
attachments in Priority, only through the outbox (`actions.reply_with_files` → `outbox._file`), ≤ PRIORITY_MAX_BYTES.
* KINDS: «internal» — an internal file of a ticket (the «עבודה פנימית» tab, like an internal note); «quote» — the quote's PDF made in
  Priority (step «נשלחה»); «quote_ok» — the customer's approval (step «אושרה»); «agreement» — the signed service agreement;
  «delivery» — the delivery note the customer signed on a visit (owner 2026-11-24: the visit's technician uploads it; `visit_id`).
* Only the types in ALLOWED (by extension AND by the first bytes — never HTML / SVG / scripts / programs), ≤ MAX_BYTES.
* Stored under STORE with a random name (0600); the original name is kept only for the download. Served only through the API
  (`attachment`, the type from ALLOWED, never the browser's) after the permission of the object it belongs to.
* Never deleted: «הסרה» hides the file (`removed_at` / `removed_by`) and the bytes stay — the module keeps its data forever.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcEvent, SvcFile
from app.models.user import User
from app.services.service_calls.actions import ActionError

STORE = Path("data/service_calls_files")      # outside data/uploads: nginx serves that folder as /static without a sign-in
MAX_BYTES = 25 * 1024 * 1024
KINDS = {"internal": "קובץ פנימי", "quote": "PDF ההצעה", "quote_ok": "אישור הלקוח", "agreement": "ההסכם החתום",
         "delivery": "תעודת משלוח חתומה", "reply": "קובץ בתשובה ללקוח", "task": "קובץ במשימה"}
# a file attached to a reply goes to the ticket's attachments in Priority (owner 2026-11-25) — a smaller limit there (base64 in one
# request), at most REPLY_MAX_FILES with one reply
PRIORITY_MAX_BYTES = 10 * 1024 * 1024
REPLY_MAX_FILES = 5

_PDF, _PNG, _JPG, _GIF, _ZIP, _OLE = b"%PDF-", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", (b"GIF87a", b"GIF89a"), b"PK\x03\x04", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
# extension → (served type, accepted first bytes; None = plain text — no NUL byte and no markup)
ALLOWED: dict[str, tuple[str, Optional[tuple[bytes, ...]]]] = {
    "pdf": ("application/pdf", (_PDF,)),
    "png": ("image/png", (_PNG,)),
    "jpg": ("image/jpeg", (_JPG,)),
    "jpeg": ("image/jpeg", (_JPG,)),
    "gif": ("image/gif", _GIF),
    "webp": ("image/webp", (b"RIFF",)),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", (_ZIP,)),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", (_ZIP,)),
    "doc": ("application/msword", (_OLE,)),
    "xls": ("application/vnd.ms-excel", (_OLE,)),
    "msg": ("application/vnd.ms-outlook", (_OLE,)),
    "zip": ("application/zip", (_ZIP,)),
    "txt": ("text/plain; charset=utf-8", None),
    "log": ("text/plain; charset=utf-8", None),
    "csv": ("text/csv; charset=utf-8", None),
    "eml": ("message/rfc822", None),
}
# the agreement and the quote files are documents — no archives / logs there
FOR_KIND = {"internal": set(ALLOWED), "task": set(ALLOWED), "quote": {"pdf"}, "quote_ok": {"pdf", "png", "jpg", "jpeg", "gif", "webp", "eml", "msg", "docx"},
            "agreement": {"pdf", "png", "jpg", "jpeg", "docx", "doc"},
            "delivery": {"pdf", "png", "jpg", "jpeg", "gif", "webp"},          # a scan or a phone photo
            "reply": {"pdf", "png", "jpg", "jpeg", "gif", "webp", "docx", "xlsx", "doc", "xls", "zip", "txt", "csv", "log", "eml", "msg"}}
_MARKUP = (b"<html", b"<script", b"<svg", b"<!doctype", b"<?xml", b"<iframe")


def ext_of(name: str) -> str:
    return Path(name or "").suffix.lower().lstrip(".")


def clean_name(name: str) -> str:
    base = Path(str(name or "").replace("\\", "/")).name
    base = "".join(ch for ch in base if ch.isprintable() and ch not in '"<>|:*?')[:200].strip(" .")
    return base or "file"


def check(kind: str, name: str, data: bytes) -> str:
    """The served type of an accepted file, else ActionError 422 / 413."""
    if kind not in KINDS:
        raise ActionError(422, "סוג קובץ לא מוכר")
    if not data:
        raise ActionError(422, "הקובץ ריק")
    limit = PRIORITY_MAX_BYTES if kind == "reply" else MAX_BYTES
    if len(data) > limit:
        raise ActionError(413, f"הקובץ גדול מדי (עד {limit // (1024 * 1024)}MB)")
    ext = ext_of(name)
    if ext not in FOR_KIND[kind]:
        raise ActionError(422, "סוג הקובץ לא מותר כאן: " + ", ".join(sorted(FOR_KIND[kind])))
    mime, heads = ALLOWED[ext]
    if heads is None:
        head = data[:4096].lower()
        if b"\x00" in head or any(m in head for m in _MARKUP):
            raise ActionError(422, "תוכן הקובץ לא מתאים לסוג שלו")
    elif not any(data.startswith(h) for h in heads) or (ext == "webp" and data[8:12] != b"WEBP"):
        raise ActionError(422, "תוכן הקובץ לא מתאים לסוג שלו")
    return mime


def path_of(f: SvcFile) -> Path:
    return STORE / f.stored


def _write(stored: str, data: bytes) -> None:
    STORE.mkdir(parents=True, exist_ok=True)
    fd = os.open(STORE / stored, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


async def save(db: AsyncSession, user: User, kind: str, name: str, data: bytes, *, ticket_id: Optional[int] = None,
               quote_id: Optional[int] = None, agreement_id: Optional[int] = None, visit_id: Optional[int] = None,
               message_id: Optional[int] = None, task_id: Optional[int] = None, commit: bool = True) -> SvcFile:
    """Check, store and record one file (the caller already checked the permission on the object). A ticket file is a timeline event."""
    from app.utils.disk_guard import ensure_free_space
    name = clean_name(name)
    mime = check(kind, name, data)
    STORE.mkdir(parents=True, exist_ok=True)
    ensure_free_space(STORE, len(data))
    stored = f"{uuid.uuid4().hex}.{ext_of(name)}"
    await asyncio.to_thread(_write, stored, data)
    f = SvcFile(kind=kind, ticket_id=ticket_id, quote_id=quote_id, agreement_id=agreement_id, visit_id=visit_id, message_id=message_id,
                task_id=task_id, filename=name, stored=stored, size=len(data), mime=mime, sha256=hashlib.sha256(data).hexdigest(), uploaded_by=user.id)
    db.add(f)
    if ticket_id:
        db.add(SvcEvent(ticket_id=ticket_id, kind="file", source="portal", user_id=user.id, at=datetime.now(timezone.utc),
                        data={"kind": KINDS[kind], "name": name}))
    if not commit:
        await db.flush()
        return f
    await db.commit()
    await db.refresh(f)
    return f


async def remove(db: AsyncSession, user: User, f: SvcFile) -> None:
    """Hide a file (the bytes stay). The caller checked who may: the uploader or a manager for a ticket file, agreements write for an agreement."""
    if f.removed_at is not None:
        return
    f.removed_at, f.removed_by = datetime.now(timezone.utc), user.id
    if f.ticket_id:
        db.add(SvcEvent(ticket_id=f.ticket_id, kind="file_removed", source="portal", user_id=user.id, at=datetime.now(timezone.utc),
                        data={"kind": KINDS.get(f.kind, f.kind), "name": f.filename}))
    await db.commit()


def row(f: SvcFile, names: dict) -> dict:
    return {"id": f.id, "kind": f.kind, "kind_label": KINDS.get(f.kind, f.kind), "name": f.filename, "size": f.size,
            "by": names.get(f.uploaded_by), "by_id": str(f.uploaded_by) if f.uploaded_by else None, "at": f.at.isoformat() if f.at else None}


async def of(db: AsyncSession, names: dict, *, ticket_id: Optional[int] = None, quote_id: Optional[int] = None,
             agreement_id: Optional[int] = None, visit_id: Optional[int] = None, kinds: tuple[str, ...] = (),
             task_id: Optional[int] = None) -> list[dict]:
    q = select(SvcFile).where(SvcFile.removed_at.is_(None))
    if task_id is not None:
        q = q.where(SvcFile.task_id == task_id)
    if ticket_id is not None:
        q = q.where(SvcFile.ticket_id == ticket_id)
    if quote_id is not None:
        q = q.where(SvcFile.quote_id == quote_id)
    if agreement_id is not None:
        q = q.where(SvcFile.agreement_id == agreement_id)
    if visit_id is not None:
        q = q.where(SvcFile.visit_id == visit_id)
    if kinds:
        q = q.where(SvcFile.kind.in_(kinds))
    return [row(f, names) for f in (await db.execute(q.order_by(SvcFile.id))).scalars().all()]


async def of_visits(db: AsyncSession, names: dict, visit_ids) -> dict:
    """The visible files of several visits in one query: visit id → rows (the boards list many visits)."""
    ids = {i for i in visit_ids if i}
    if not ids:
        return {}
    out: dict = {}
    rows = (await db.execute(select(SvcFile).where(SvcFile.visit_id.in_(ids), SvcFile.removed_at.is_(None)).order_by(SvcFile.id))).scalars().all()
    for f in rows:
        out.setdefault(f.visit_id, []).append(row(f, names))
    return out
