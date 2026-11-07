"""
«ספריית מסמכים» (docs/DOCUMENTS.md, owner 2026-10-27): folders and documents the team uploads and keeps; the text of a document
is edited in the portal (the original file is kept too); a document can be attached to a mail (services/documents.attachment).

GET    /documents/tree                          folders + documents (no texts)                         documents read
GET    /documents/search?q=                     titles and texts                                       documents read
GET    /documents/{id}                          one document with its text                             documents read
GET    /documents/{id}/download?as=original|pdf  the file as it would be sent / the original / a PDF     documents read
POST   /documents                               a new text document                                    documents write
POST   /documents/upload?folder_id=             a file → a document (Word / PDF / text … become editable text)  idem
PUT    /documents/{id}                          title / text / folder                                  idem
POST   /documents/{id}/replace                  a newer file instead of the original                   idem
DELETE /documents/{id}                                                                                  idem
POST/PUT/DELETE /documents/folders…, PUT /documents/reorder                                             idem
"""
import os
import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.documents import DocFile, DocFolder
from app.models.user import User
from app.routers.knowledge import UPLOAD_DIR, _check_parent, _surviving_parent
from app.services import documents as docs
from app.utils import kb_import
from app.utils.audit_logger import log_audit_event
from app.utils.kb_html import prepare_article_html

router = APIRouter(prefix="/documents", tags=["documents"])
read = check_permission("documents", "read")
write = check_permission("documents", "write")
FOLDER_COLORS = {"red", "orange", "amber", "green", "teal", "blue", "indigo", "purple", "pink", "brown", "grey"}


def _iso(v):
    return v.isoformat() if v else None


def _short(d: DocFile) -> dict:
    return {"id": str(d.id), "title": d.title, "folder_id": str(d.folder_id) if d.folder_id else None, "order": d.order or 0,
            "is_pinned": bool(d.is_pinned), "tags": [], "company_id": "", "kind": d.kind, "orig_name": d.orig_name, "orig_size": d.orig_size,
            "has_original": bool(d.orig_size), "orig_stale": bool(d.orig_stale), "sent_as": docs.what_is_sent(d),
            "created_at": _iso(d.created_at), "created_by": d.created_by, "updated_at": _iso(d.updated_at), "updated_by": d.updated_by}


def _folder(f: DocFolder) -> dict:
    return {"id": str(f.id), "name": f.name, "parent_id": str(f.parent_id) if f.parent_id else None, "order": f.order or 0,
            "is_pinned": bool(f.is_pinned), "color": f.color, "company_id": "", "created_at": _iso(f.created_at)}


async def _parents(db: AsyncSession) -> dict:
    return {r.id: r.parent_id for r in (await db.execute(select(DocFolder.id, DocFolder.parent_id))).all()}


async def _doc(db: AsyncSession, doc_id: UUID) -> DocFile:
    d = await db.get(DocFile, doc_id)
    if d is None:
        raise HTTPException(status_code=404, detail="המסמך לא נמצא")
    return d


async def _audit(request: Request, user: User, action: str, doc: Optional[DocFile] = None, **details) -> None:
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="documents", target_id=str(doc.id) if doc else None,
                          ip_address=client_ip(request), details={**({"title": doc.title} if doc else {}), **details})


@router.get("/tree")
async def tree(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    folders = (await db.execute(select(DocFolder).order_by(DocFolder.order, DocFolder.name))).scalars().all()
    files = (await db.execute(select(DocFile).order_by(DocFile.order, DocFile.title))).scalars().all()
    return {"folders": [_folder(f) for f in folders], "articles": [_short(d) for d in files]}


@router.get("/search")
async def search(q: str = Query("", max_length=100), db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    words = [w for w in re.findall(r"\w+", q or "")][:6]
    if not words:
        return []
    conds = [or_(DocFile.title.ilike(f"%{w}%"), DocFile.content.ilike(f"%{w}%")) for w in words]
    rows = (await db.execute(select(DocFile).where(*conds).order_by(DocFile.title).limit(50))).scalars().all()
    return [{**_short(d), "content": docs.text_of(d.content)[:400]} for d in rows]


class DocIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    content: str = ""
    folder_id: Optional[UUID] = None


class DocUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=255)
    content: Optional[str] = None
    folder_id: Optional[UUID] = None
    move: bool = False                      # folder_id may be null (the top level) — only when `move` says so


@router.post("")
async def create(body: DocIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    _check_parent(await _parents(db), None, body.folder_id)
    d = DocFile(title=body.title.strip(), folder_id=body.folder_id, kind="doc", created_by=user.username, updated_by=user.username,
                content=await run_in_threadpool(prepare_article_html, body.content or ""))
    db.add(d)
    await db.commit()
    await _audit(request, user, "DOC_CREATE", d)
    return {**_short(d), "content": d.content}


def _import_file(name: str, data: bytes):
    """kb_import, except a PDF whose text layer is damaged: its recovered text is unreliable (a designed guide came out as
    fragments, owner 2026-10-31), so the document shows the pages as pictures; the original file is kept and is what gets sent."""
    res = kb_import.import_document(name, data, UPLOAD_DIR, None)
    if name.lower().endswith(".pdf") and any("פגומה" in w for w in res.warnings):
        from app.utils.kb_pdf import pdf_pages_html
        res.html = pdf_pages_html(data, UPLOAD_DIR)
        res.warnings = ["שכבת הטקסט ב-PDF פגומה, לכן המסמך מוצג כתמונות של העמודים. הקובץ המקורי נשמר ונשלח כמו שהוא."]
    return res


@router.post("/upload")
async def upload(request: Request, file: UploadFile = File(...), folder_id: Optional[UUID] = None, db: AsyncSession = Depends(get_db),
                 user: User = Depends(write)):
    """One file → one document: Word / PDF / Excel / text / HTML become editable text (the original is kept), an image becomes a
    document with the picture, anything else is kept as a file only."""
    _check_parent(await _parents(db), None, folder_id)
    data = await file.read(docs.MAX_UPLOAD_BYTES + 1)
    if not data:
        raise HTTPException(status_code=422, detail="הקובץ ריק")
    if len(data) > docs.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="הקובץ גדול מדי (מקסימום 25MB)")
    name = os.path.basename(file.filename or "קובץ")[:255]
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    title, html, kind, warnings = os.path.splitext(name)[0].strip() or "מסמך", "", "file", []
    try:
        if ext in docs.IMAGE_EXT:
            url = kb_import._save_image_bytes(data, "jpg" if ext == "jpeg" else ext, UPLOAD_DIR, "doc")
            import html as _html
            html, kind = f'<p><img src="{_html.escape(url, quote=True)}" alt="{_html.escape(title, quote=True)}"></p>', "doc"
        elif ext in kb_import.EXTENSIONS:
            res = await run_in_threadpool(_import_file, name, data)
            html, kind, title, warnings = await run_in_threadpool(prepare_article_html, res.html), "doc", res.title, res.warnings
    except kb_import.ImportFailed as e:
        raise HTTPException(status_code=422, detail=str(e))
    d = DocFile(title=title[:255], folder_id=folder_id, content=html, kind=kind, orig_name=name, orig_mime=docs.guess_mime(name, file.content_type),
                orig_size=len(data), orig_data=data, orig_stale=False, created_by=user.username, updated_by=user.username)
    db.add(d)
    await db.commit()
    await _audit(request, user, "DOC_UPLOAD", d, file=name, size=len(data), kind=kind)
    return {**_short(d), "warnings": warnings}


@router.put("/reorder")
async def reorder(updates: List[dict], request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    parents = await _parents(db)
    planned = dict(parents)
    items = []
    for u in updates:
        try:
            items.append({"id": UUID(str(u["id"])), "type": u["item_type"], "order": int(u["order"]), "is_pinned": bool(u.get("is_pinned")),
                          "parent_id": UUID(str(u["parent_id"])) if u.get("parent_id") else None})
        except (KeyError, ValueError, TypeError):
            raise HTTPException(status_code=422, detail="בקשה לא תקינה")
        if items[-1]["type"] not in ("article", "folder"):
            raise HTTPException(status_code=422, detail="item_type must be article or folder")
        if items[-1]["type"] == "folder":
            if items[-1]["id"] not in parents:
                raise HTTPException(status_code=404, detail="התיקייה לא נמצאה")
            planned[items[-1]["id"]] = items[-1]["parent_id"]
    for it in items:
        _check_parent(planned if it["type"] == "folder" else parents, it["id"] if it["type"] == "folder" else None, it["parent_id"])
    files = {d.id: d for d in (await db.execute(select(DocFile).where(DocFile.id.in_([i["id"] for i in items if i["type"] == "article"])))).scalars().all()}
    folders = {f.id: f for f in (await db.execute(select(DocFolder).where(DocFolder.id.in_([i["id"] for i in items if i["type"] == "folder"])))).scalars().all()}
    for it in items:
        row = files.get(it["id"]) if it["type"] == "article" else folders.get(it["id"])
        if row is None:
            raise HTTPException(status_code=404, detail="הפריט לא נמצא")
        row.order, row.is_pinned = it["order"], it["is_pinned"]
        if it["type"] == "article":
            row.folder_id = it["parent_id"]
        else:
            row.parent_id = it["parent_id"]
    await db.commit()
    return {"ok": True}


class FolderIn(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    parent_id: Optional[UUID] = None
    color: Optional[str] = None


@router.post("/folders")
async def folder_create(body: FolderIn, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    if not (body.name or "").strip():
        raise HTTPException(status_code=422, detail="יש לתת שם לתיקייה")
    _check_parent(await _parents(db), None, body.parent_id)
    f = DocFolder(name=body.name.strip(), parent_id=body.parent_id)
    db.add(f)
    await db.commit()
    return _folder(f)


@router.put("/folders/{fid}")
async def folder_update(fid: UUID, body: FolderIn, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    f = await db.get(DocFolder, fid)
    if f is None:
        raise HTTPException(status_code=404, detail="התיקייה לא נמצאה")
    if body.name is not None:
        f.name = body.name.strip() or f.name
    fields = body.model_fields_set
    if "color" in fields:
        if body.color and body.color not in FOLDER_COLORS:
            raise HTTPException(status_code=422, detail="צבע לא מוכר")
        f.color = body.color or None
    if "parent_id" in fields:
        _check_parent(await _parents(db), fid, body.parent_id)
        f.parent_id = body.parent_id
    await db.commit()
    return _folder(f)


@router.delete("/folders/{fid}")
async def folder_delete(fid: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    """The documents and subfolders of the folder move up to its parent; nothing is deleted with it."""
    f = await db.get(DocFolder, fid)
    if f is None:
        raise HTTPException(status_code=404, detail="התיקייה לא נמצאה")
    parents = await _parents(db)
    up = _surviving_parent(parents, fid)
    for d in (await db.execute(select(DocFile).where(DocFile.folder_id == fid))).scalars().all():
        d.folder_id = up
    for s in (await db.execute(select(DocFolder).where(DocFolder.parent_id == fid))).scalars().all():
        s.parent_id = up
    await db.flush()
    await db.delete(f)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="DOC_FOLDER_DELETE", module="documents", target_id=str(fid),
                          ip_address=client_ip(request), details={"name": f.name})
    return {"ok": True}


@router.get("/{doc_id}")
async def get_one(doc_id: UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    d = await _doc(db, doc_id)
    return {**_short(d), "content": d.content}


@router.put("/{doc_id}")
async def update(doc_id: UUID, body: DocUpdate, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    d = await _doc(db, doc_id)
    changed = []
    if body.title is not None and body.title.strip() and body.title.strip() != d.title:
        d.title = body.title.strip()
        changed.append("title")
    if body.content is not None:
        if d.kind == "file":
            raise HTTPException(status_code=422, detail="למסמך הזה אין טקסט לעריכה — אפשר להחליף את הקובץ")
        new = await run_in_threadpool(prepare_article_html, body.content)
        if new != (d.content or ""):
            d.content = new
            if d.orig_size:
                d.orig_stale = True
            changed.append("content")
    if body.move:
        _check_parent(await _parents(db), None, body.folder_id)
        d.folder_id = body.folder_id
        changed.append("folder")
    if changed:
        d.updated_by = user.username
        d.updated_at = datetime.now(timezone.utc)
    await db.commit()
    if changed:
        await _audit(request, user, "DOC_UPDATE", d, changed=changed)
    return {**_short(d), "content": d.content}


@router.post("/{doc_id}/replace")
async def replace(doc_id: UUID, request: Request, file: UploadFile = File(...), db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    """A newer file instead of the original: the text is rebuilt from it (a file-only document keeps just the file)."""
    d = await _doc(db, doc_id)
    data = await file.read(docs.MAX_UPLOAD_BYTES + 1)
    if not data or len(data) > docs.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=422 if not data else 413, detail="הקובץ ריק" if not data else "הקובץ גדול מדי (מקסימום 25MB)")
    name = os.path.basename(file.filename or "קובץ")[:255]
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    if ext in kb_import.EXTENSIONS:
        try:
            res = await run_in_threadpool(_import_file, name, data)
        except kb_import.ImportFailed as e:
            raise HTTPException(status_code=422, detail=str(e))
        d.content, d.kind = await run_in_threadpool(prepare_article_html, res.html), "doc"
    elif d.kind == "doc":
        raise HTTPException(status_code=422, detail="סוג הקובץ לא נתמך לטקסט; העלו אותו כמסמך חדש")
    d.orig_name, d.orig_mime, d.orig_size, d.orig_data = name, docs.guess_mime(name, file.content_type), len(data), data
    d.orig_stale, d.updated_by, d.updated_at = False, user.username, datetime.now(timezone.utc)
    await db.commit()
    await _audit(request, user, "DOC_REPLACE", d, file=name, size=len(data))
    return {**_short(d), "content": d.content}


@router.get("/{doc_id}/download")
async def download(doc_id: UUID, request: Request, as_: str = Query("sent", alias="as", pattern="^(sent|original|pdf)$"), db: AsyncSession = Depends(get_db),
                   user: User = Depends(read)):
    d = await _doc(db, doc_id)
    try:
        if as_ == "pdf":
            if d.kind == "file":
                raise docs.DocumentError("למסמך הזה אין טקסט ל-PDF")
            name, mime, data = docs.safe_filename(d.title, "pdf"), "application/pdf", await run_in_threadpool(docs.pdf_of, d)
        elif as_ == "original":
            await db.refresh(d, attribute_names=["orig_data"])
            if not d.orig_data:
                raise docs.DocumentError("אין קובץ מקורי למסמך")
            name, mime, data = d.orig_name or "file", d.orig_mime or "application/octet-stream", bytes(d.orig_data)
        else:
            name, mime, data = await docs.attachment(db, d)
    except docs.DocumentError as e:
        raise HTTPException(status_code=422, detail=str(e))
    await _audit(request, user, "DOC_DOWNLOAD", d, as_=as_)
    return Response(content=data, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.delete("/{doc_id}")
async def delete(doc_id: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    d = await _doc(db, doc_id)
    await _audit(request, user, "DOC_DELETE", d, file=d.orig_name)
    await db.delete(d)
    await db.commit()
    return {"ok": True}
