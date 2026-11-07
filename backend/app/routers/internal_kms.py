"""
«מאגר מידע פנימי» — the internal knowledge base (docs/INTERNAL_KMS.md), prefix /api/kms.

Two zones:
- general («כללי»): the organization's articles, not tied to a customer — read with kms.general:read, written with
  kms.general:write (versions, trash, read confirmations);
- personal («אישי»): every user's own articles, how-tos, scripts and code snippets — only the owner sees them.
A personal article reaches the general zone only through a request approved by a user with kms.approve
(a copy is made in the general zone; the personal one is kept or moved to the owner's trash, as the requester chose).

Every check of an article goes through `_readable` / `_writable`; nothing here returns which user owns what.
"""
import asyncio
import logging
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import delete as sa_delete, desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.db.session import get_db
from app.dependencies import check_kms_enabled, check_permission, client_ip, get_current_user, user_can
from app.models.kms_article import KmsArticle
from app.models.kms_article_version import KmsArticleVersion
from app.models.kms_attachment import KmsAttachment
from app.models.kms_folder import KmsFolder
from app.models.kms_promotion import KmsFavorite, KmsPromotion
from app.models.kms_read_confirmation import KmsReadConfirmation
from app.models.user import User
from app.routers.knowledge import _check_parent as check_parent, _surviving_parent   # same tree rules as the company KB
from app.schemas.internal_kms import (
    KmsArticleCreate, KmsArticleRead, KmsArticleShort, KmsArticleUpdate, KmsArticleVersionList, KmsArticleVersionRead,
    KmsAttachmentRead, KmsDecisionIn, KmsFolderCreate, KmsFolderRead, KmsFolderUpdate, KmsItemOrderUpdate, KmsMyStatus,
    KmsConfirmIn, KmsConfirmRequestRow, KmsPromoteIn, KmsPromotionRead, KmsReadConfirmationRead, KmsTreeResponse,
)
from app.utils.audit_logger import log_audit_event
from app.utils.kb_html import prepare_article_html

log = logging.getLogger(__name__)
router = APIRouter(dependencies=[Depends(check_kms_enabled)])

UPLOAD_DIR = Path("data/uploads/kms_attachments")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_FILE_SIZE = 600 * 1024 * 1024
ZONES = ("personal", "general")
TRASH_DAYS = 30            # tasks/kms_tasks.py empties the trash after that


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ───────────────────────── access ─────────────────────────

def can_general(user: User, level: str) -> bool:
    return user_can(user, "kms.general", level)


def can_approve(user: User) -> bool:
    return user_can(user, "kms.approve", "write")


def can_request(user: User) -> bool:
    """«בקשת אישור קריאה»: ask users to read, understand and approve a general article."""
    return user_can(user, "kms.confirm_request", "write")


NO_REQUEST = "אין הרשאה לבקש אישור קריאה («בקשת אישור קריאה»)"
MAX_QUIZ, MAX_OPTIONS = 5, 6


def normalize_quiz(raw) -> Optional[list]:
    """The optional quiz before approving (docs/INTERNAL_KMS.md § Тест): up to 5 questions, 2–6 options each, one correct.
    Empty → None. Anything malformed → 422 (the editor shows which question)."""
    if not raw:
        return None
    if not isinstance(raw, list) or len(raw) > MAX_QUIZ:
        raise HTTPException(status_code=422, detail=f"עד {MAX_QUIZ} שאלות")
    out = []
    for n, q in enumerate(raw, 1):
        text = str((q or {}).get("q") or "").strip()[:300] if isinstance(q, dict) else ""
        opts = [str(o or "").strip()[:200] for o in (q.get("options") or [])] if isinstance(q, dict) and isinstance(q.get("options"), list) else []
        opts = [o for o in opts if o]
        try:
            correct = int(q.get("correct"))
        except (TypeError, ValueError, AttributeError):
            correct = -1
        if not text or not 2 <= len(opts) <= MAX_OPTIONS or not 0 <= correct < len(opts):
            raise HTTPException(status_code=422, detail=f"שאלה {n}: צריך טקסט, 2–{MAX_OPTIONS} תשובות ותשובה נכונה מסומנת")
        out.append({"q": text, "options": opts, "correct": correct})
    return out or None


def require_zone(zone: str, user: User, level: str) -> None:
    if zone not in ZONES:
        raise HTTPException(status_code=400, detail="אזור לא ידוע")
    if zone == "general" and not can_general(user, level):
        raise HTTPException(status_code=403, detail="אין הרשאה לאזור הכללי")


async def _pending_promotion(db: AsyncSession, article_id) -> Optional[KmsPromotion]:
    return (await db.execute(select(KmsPromotion).where(KmsPromotion.article_id == article_id, KmsPromotion.status == "pending"))).scalars().first()


async def _readable(db: AsyncSession, article: Optional[KmsArticle], user: User, trash: bool = False) -> KmsArticle:
    """The article, if the user may read it: general — kms.general:read; personal — the owner, or an approver while a
    request to move it is pending. Trashed articles only with trash=True."""
    if article is None or (article.deleted_at is not None) != trash:
        raise HTTPException(status_code=404, detail="המאמר לא נמצא")
    if article.zone == "general":
        if not can_general(user, "read"):
            raise HTTPException(status_code=403, detail="אין הרשאה לאזור הכללי")
    elif article.owner_id != user.id:
        if not (can_approve(user) and await _pending_promotion(db, article.id)):
            raise HTTPException(status_code=404, detail="המאמר לא נמצא")
    return article


def _writable(article: Optional[KmsArticle], user: User, trash: bool = False) -> KmsArticle:
    if article is None or (article.deleted_at is not None) != trash:
        raise HTTPException(status_code=404, detail="המאמר לא נמצא")
    if article.zone == "general":
        if not can_general(user, "write"):
            raise HTTPException(status_code=403, detail="אין הרשאת עריכה באזור הכללי")
    elif article.owner_id != user.id:
        raise HTTPException(status_code=404, detail="המאמר לא נמצא")
    return article


def _folder_writable(folder: Optional[KmsFolder], user: User) -> KmsFolder:
    if folder is None:
        raise HTTPException(status_code=404, detail="התיקייה לא נמצאה")
    if folder.zone == "general":
        if not can_general(user, "write"):
            raise HTTPException(status_code=403, detail="אין הרשאת עריכה באזור הכללי")
    elif folder.owner_id != user.id:
        raise HTTPException(status_code=404, detail="התיקייה לא נמצאה")
    return folder


async def zone_folders(db: AsyncSession, zone: str, owner_id) -> dict:
    """{folder_id: parent_id} of the folders visible in the zone (personal: only the owner's)."""
    q = select(KmsFolder.id, KmsFolder.parent_id).where(KmsFolder.zone == zone)
    if zone == "personal":
        q = q.where(KmsFolder.owner_id == owner_id)
    return {fid: pid for fid, pid in (await db.execute(q)).all()}


async def remove_attachment_files(db: AsyncSession, article_ids) -> None:
    """Delete attachment files of articles that are about to be hard-deleted (DB rows cascade)."""
    ids = list(article_ids)
    if not ids:
        return
    names = (await db.execute(select(KmsAttachment.stored_filename).where(KmsAttachment.article_id.in_(ids)))).scalars().all()

    def _rm():
        for name in names:
            try:
                (UPLOAD_DIR / name).unlink(missing_ok=True)
            except OSError:
                pass
    await asyncio.to_thread(_rm)


async def _audit(request: Optional[Request], user: User, action: str, details: dict) -> None:
    await log_audit_event(user_id=user.id, user_name=user.username, action=action, module="kms",
                          ip_address=client_ip(request) if request else None, details=details)


async def _names(db: AsyncSession, ids) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {i: (n or u) for i, n, u in (await db.execute(select(User.id, User.full_name, User.username).where(User.id.in_(ids)))).all()}


async def _out(db: AsyncSession, article: KmsArticle, user: User) -> dict:
    """The full article for the page: who wrote / edited it, files, favorite, the latest move request, can_edit."""
    data = KmsArticleRead.model_validate(article, from_attributes=True).model_dump()
    names = await _names(db, [article.created_by, article.updated_by])
    data["created_by_name"], data["updated_by_name"] = names.get(article.created_by), names.get(article.updated_by)
    data["attachments_count"] = (await db.execute(select(func.count(KmsAttachment.id)).where(KmsAttachment.article_id == article.id))).scalar() or 0
    data["is_favorite"] = (await db.execute(select(KmsFavorite.article_id).where(KmsFavorite.user_id == user.id, KmsFavorite.article_id == article.id))).first() is not None
    if data.get("confirm_quiz") and not (can_request(user) or can_general(user, "write")):    # never the answers to who takes it
        data["confirm_quiz"] = [{"q": q["q"], "options": q["options"]} for q in data["confirm_quiz"]]
    data["can_edit"] = article.deleted_at is None and (article.owner_id == user.id if article.zone == "personal" else can_general(user, "write"))
    if article.zone == "personal":
        p = (await db.execute(select(KmsPromotion).where(KmsPromotion.article_id == article.id).order_by(desc(KmsPromotion.requested_at)).limit(1))).scalars().first()
        if p:
            data["promotion"] = {"id": p.id, "status": p.status, "requested_at": p.requested_at, "decided_at": p.decided_at,
                                 "decision_note": p.decision_note, "result_article_id": p.result_article_id,
                                 "decided_by_name": (await _names(db, [p.decided_by])).get(p.decided_by)}
    return data


async def _snapshot(db: AsyncSession, article: KmsArticle, user: User, summary: str) -> None:
    """A version of the article as it is now (before a change of its title / text / tags)."""
    n = (await db.execute(select(func.coalesce(func.max(KmsArticleVersion.version_number), 0)).where(KmsArticleVersion.article_id == article.id))).scalar() or 0
    db.add(KmsArticleVersion(article_id=article.id, version_number=n + 1, title=article.title, content=article.content,
                             tags=article.tags, changed_by=user.id, change_summary=summary[:300],
                             created_at=article.updated_at or article.created_at))


async def _assignable(db: AsyncSession, ids) -> list:
    """Users that may be asked to confirm reading: active and able to read the general zone (others would get 403)."""
    ids = list(dict.fromkeys(ids or []))
    if not ids:
        return []
    from sqlalchemy.orm import selectinload
    users = (await db.execute(select(User).options(selectinload(User.group)).where(User.id.in_(ids), User.is_active.isnot(False)))).scalars().all()
    return [u.id for u in users if can_general(u, "read")]


async def _notify_assigned(db: AsyncSession, article: KmsArticle, user_ids, by: User) -> None:
    """E-mail to users newly asked to confirm reading a general article (never blocks the save)."""
    ids = list(user_ids or [])
    if not ids:
        return
    to = [e for (e,) in (await db.execute(select(User.email).where(User.id.in_(ids), User.email.isnot(None)))).all() if e]
    url = await _portal_url(db)
    await _mail(db, to, f"לקריאה ואישור: {article.title}",
                f"<div dir='rtl' style='font-family:Arial,sans-serif'><p>{_esc(by.full_name or by.username)} ביקש/ה ממך לקרוא, להבין ולאשר את המאמר "
                f"«{_esc(article.title)}» במאגר המידע הפנימי"
                + (f" עד {article.confirm_due_at.strftime('%d/%m/%Y')}" if article.confirm_due_at else "") + ".</p>"
                + (f"<p><a href='{url}/internal-kms?zone=general&open={article.id}'>לפתיחת המאמר</a> — בסופו «קראתי, הבנתי ומאשר/ת» (או «יש לי שאלה»).</p>" if url else "") + "</div>")


async def _copy_attachments(db: AsyncSession, src_id, dst_id, user_id) -> None:
    rows = (await db.execute(select(KmsAttachment).where(KmsAttachment.article_id == src_id))).scalars().all()
    for a in rows:
        new_name = f"{uuid.uuid4()}{Path(a.filename).suffix}"
        try:
            await asyncio.to_thread(shutil.copyfile, UPLOAD_DIR / a.stored_filename, UPLOAD_DIR / new_name)
        except OSError:
            continue
        db.add(KmsAttachment(article_id=dst_id, filename=a.filename, stored_filename=new_name, file_size=a.file_size,
                             mime_type=a.mime_type, uploaded_by=user_id))


# ───────────────────────── folders ─────────────────────────

@router.get("/folders", response_model=List[KmsFolderRead])
async def get_folders(zone: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Folders of a zone (the move dialog and the «move to general» request pick a folder here)."""
    require_zone(zone, user, "read")
    q = select(KmsFolder).where(KmsFolder.zone == zone).order_by(KmsFolder.order, KmsFolder.name)
    if zone == "personal":
        q = q.where(KmsFolder.owner_id == user.id)
    return (await db.execute(q)).scalars().all()


@router.post("/folders", response_model=KmsFolderRead)
async def create_folder(folder: KmsFolderCreate, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    require_zone(folder.zone, user, "write")
    check_parent(await zone_folders(db, folder.zone, user.id), None, folder.parent_id)
    row = KmsFolder(**folder.model_dump(), owner_id=user.id if folder.zone == "personal" else None)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


@router.put("/folders/{folder_id}", response_model=KmsFolderRead)
async def update_folder(folder_id: UUID, body: KmsFolderUpdate, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    folder = _folder_writable(await db.get(KmsFolder, folder_id), user)
    data = body.model_dump(exclude_unset=True)
    if data.get("name") is None:
        data.pop("name", None)
    if "parent_id" in data:
        check_parent(await zone_folders(db, folder.zone, user.id), folder.id, data["parent_id"])
    for k, v in data.items():
        setattr(folder, k, v)
    await db.commit()
    await db.refresh(folder)
    return folder


@router.delete("/folders/{folder_id}")
async def delete_folder(folder_id: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Subfolders move up one level; the folder's articles go to the trash of their zone (restorable 30 days)."""
    folder = _folder_writable(await db.get(KmsFolder, folder_id), user)
    parent_id = _surviving_parent(await zone_folders(db, folder.zone, folder.owner_id), folder_id)   # a looped chain → top level
    await db.execute(update(KmsFolder).where(KmsFolder.id == folder_id).values(parent_id=None))
    await db.execute(update(KmsFolder).where(KmsFolder.parent_id == folder_id).values(parent_id=parent_id))
    trashed = (await db.execute(update(KmsArticle).where(KmsArticle.folder_id == folder_id, KmsArticle.deleted_at.is_(None))
                                .values(deleted_at=_now(), folder_id=None).returning(KmsArticle.id))).scalars().all()
    moved_to, zone, name = parent_id, folder.zone, folder.name
    await db.flush()
    db.expire(folder)
    await db.delete(folder)
    await db.commit()
    if zone == "general":
        await _audit(request, user, "KMS_FOLDER_DELETE", {"folder": name, "articles_to_trash": len(trashed)})
    return {"ok": True, "moved_to": moved_to, "trashed": len(trashed)}


# ───────────────────────── tree / search / lists ─────────────────────────

SHORT_COLS = (KmsArticle.id, KmsArticle.title, KmsArticle.zone, KmsArticle.folder_id, KmsArticle.tags, KmsArticle.is_pinned,
              KmsArticle.order, KmsArticle.kind, KmsArticle.language, KmsArticle.requires_read_confirmation, KmsArticle.confirm_due_at,
              KmsArticle.updated_at, KmsArticle.created_at, KmsArticle.deleted_at)


@router.get("/tree", response_model=KmsTreeResponse)
async def get_tree(zone: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    require_zone(zone, user, "read")
    fq = select(KmsFolder).where(KmsFolder.zone == zone).order_by(KmsFolder.order)
    aq = select(KmsArticle).options(load_only(*SHORT_COLS)).where(KmsArticle.zone == zone, KmsArticle.deleted_at.is_(None)).order_by(KmsArticle.order)
    if zone == "personal":
        fq, aq = fq.where(KmsFolder.owner_id == user.id), aq.where(KmsArticle.owner_id == user.id)
    return {"folders": (await db.execute(fq)).scalars().all(), "articles": (await db.execute(aq)).scalars().all()}


@router.put("/reorder")
async def reorder_items(updates: List[KmsItemOrderUpdate], zone: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    require_zone(zone, user, "write")
    if any(u.item_type not in ("article", "folder") for u in updates):
        raise HTTPException(status_code=422, detail="item_type must be article or folder")
    parents = await zone_folders(db, zone, user.id)
    planned = dict(parents)
    for u in updates:
        if u.item_type == "folder":
            if u.id not in parents:
                raise HTTPException(status_code=404, detail="התיקייה לא נמצאה")
            planned[u.id] = u.parent_id
    for u in updates:
        check_parent(planned if u.item_type == "folder" else parents, u.id if u.item_type == "folder" else None, u.parent_id)
    article_ids = [u.id for u in updates if u.item_type == "article"]
    folder_ids = [u.id for u in updates if u.item_type == "folder"]
    articles_db, folders_db = {}, {}
    if article_ids:
        q = select(KmsArticle).where(KmsArticle.id.in_(article_ids), KmsArticle.zone == zone, KmsArticle.deleted_at.is_(None))
        if zone == "personal":
            q = q.where(KmsArticle.owner_id == user.id)
        articles_db = {a.id: a for a in (await db.execute(q)).scalars().all()}
    if folder_ids:
        q = select(KmsFolder).where(KmsFolder.id.in_(folder_ids), KmsFolder.zone == zone)
        if zone == "personal":
            q = q.where(KmsFolder.owner_id == user.id)
        folders_db = {f.id: f for f in (await db.execute(q)).scalars().all()}
    if len(articles_db) != len(set(article_ids)):
        raise HTTPException(status_code=404, detail="המאמר לא נמצא")
    for u in updates:
        row = articles_db.get(u.id) if u.item_type == "article" else folders_db.get(u.id)
        if row is None:
            continue
        row.order, row.is_pinned = u.order, u.is_pinned
        if u.item_type == "article":
            row.folder_id = u.parent_id
        else:
            row.parent_id = u.parent_id
    await db.commit()
    return {"ok": True}


@router.get("/search", response_model=List[KmsArticleShort])
async def search_articles(q: str, zone: str, kind: Optional[str] = None, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Full-text search (title, text, tags; every word as a prefix). zone=all — my personal + the general zone (if I may).
    Returns the list fields, not the texts."""
    if zone != "all":
        require_zone(zone, user, "read")
    words = re.findall(r"\w+", q or "")      # only word characters reach to_tsquery
    if not words:
        return []
    tsq = func.to_tsquery("simple", " & ".join(f"{w}:*" for w in words))
    query = (select(KmsArticle).options(load_only(*SHORT_COLS))
             .where(KmsArticle.deleted_at.is_(None), KmsArticle.search_vector.bool_op("@@")(tsq))
             .order_by(desc(func.ts_rank(KmsArticle.search_vector, tsq))).limit(50))
    if zone in ZONES:
        query = query.where(KmsArticle.zone == zone)
    if zone == "personal":
        query = query.where(KmsArticle.owner_id == user.id)
    elif zone == "all":
        from sqlalchemy import or_
        mine = (KmsArticle.zone == "personal") & (KmsArticle.owner_id == user.id)
        query = query.where(or_(mine, KmsArticle.zone == "general") if can_general(user, "read") else mine)
    if kind:
        query = query.where(KmsArticle.kind == kind)
    return (await db.execute(query)).scalars().all()


# ───────────────────────── articles ─────────────────────────

@router.post("/articles", response_model=KmsArticleRead)
async def create_article(article: KmsArticleCreate, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    require_zone(article.zone, user, "write")
    if article.folder_id is not None:
        check_parent(await zone_folders(db, article.zone, user.id), None, article.folder_id)
    general = article.zone == "general"
    if general and article.requires_read_confirmation and not can_request(user):
        raise HTTPException(status_code=403, detail=NO_REQUEST)
    row = KmsArticle(id=uuid.uuid4(), zone=article.zone, owner_id=None if general else user.id, created_by=user.id, updated_by=user.id,
                     title=article.title, content=prepare_article_html(article.content) if article.content else None,
                     tags=[t.strip() for t in article.tags if t and t.strip()][:30], is_pinned=article.is_pinned, order=article.order,
                     folder_id=article.folder_id, kind=article.kind, language=(article.language or None),
                     requires_read_confirmation=bool(article.requires_read_confirmation and general),
                     confirm_due_at=article.confirm_due_at if article.requires_read_confirmation and general else None,
                     confirm_quiz=normalize_quiz(article.confirm_quiz) if article.requires_read_confirmation and general else None)
    db.add(row)
    assigned = await _assignable(db, article.assignees) if row.requires_read_confirmation else []
    for uid in assigned:
        db.add(KmsReadConfirmation(article_id=row.id, user_id=uid, assigned_by=user.id))
    await db.commit()                          # one commit: the article and its confirmations together
    await db.refresh(row)
    await _notify_assigned(db, row, assigned, user)
    if general:
        await _audit(request, user, "KMS_ARTICLE_CREATE", {"title": row.title, "kind": row.kind})
    return await _out(db, row, user)


@router.get("/articles/{article_id}", response_model=KmsArticleRead)
async def get_article(article_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    article = await _readable(db, await db.get(KmsArticle, article_id), user)
    return await _out(db, article, user)


@router.put("/articles/{article_id}", response_model=KmsArticleRead)
async def update_article(article_id: UUID, body: KmsArticleUpdate, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    article = _writable(await db.get(KmsArticle, article_id), user)
    data = body.model_dump(exclude_unset=True, exclude={"change_summary", "assignees", "reconfirm"})
    for k in ("title", "kind"):                  # explicit nulls of required fields are ignored (they used to give a 500)
        if k in data and data[k] is None:
            data.pop(k)
    if data.get("tags") is None:
        data.pop("tags", None)
    if data.get("folder_id") is not None:
        check_parent(await zone_folders(db, article.zone, user.id), None, data["folder_id"])
    if "content" in data:
        data["content"] = prepare_article_html(data["content"] or "")
    if "confirm_quiz" in data:
        data["confirm_quiz"] = normalize_quiz(data["confirm_quiz"])
    if article.zone == "personal":
        data.pop("requires_read_confirmation", None)
        data.pop("confirm_due_at", None)
        data.pop("confirm_quiz", None)
    elif not can_request(user):                  # an editor without «בקשת אישור קריאה» keeps the request as it is
        existing_ids = set((await db.execute(select(KmsReadConfirmation.user_id).where(KmsReadConfirmation.article_id == article.id))).scalars().all())
        if (("requires_read_confirmation" in data and bool(data["requires_read_confirmation"]) != bool(article.requires_read_confirmation))
                or ("confirm_due_at" in data and data["confirm_due_at"] != article.confirm_due_at)
                or ("confirm_quiz" in data and data["confirm_quiz"] != article.confirm_quiz)
                or (body.assignees is not None and set(body.assignees) != existing_ids) or body.reconfirm):
            raise HTTPException(status_code=403, detail=NO_REQUEST)
    changed_text = any(k in data and data[k] != getattr(article, k) for k in ("title", "content", "tags"))
    if changed_text:                             # a version only when the text really changed (not a move / pin)
        await _snapshot(db, article, user, body.change_summary or "עריכה")
    for k, v in data.items():
        setattr(article, k, v)
    article.updated_by = user.id
    notify: list = []
    if article.zone == "general":
        if not article.requires_read_confirmation:
            await db.execute(sa_delete(KmsReadConfirmation).where(KmsReadConfirmation.article_id == article.id))
        else:
            existing = {c.user_id: c for c in (await db.execute(select(KmsReadConfirmation).where(KmsReadConfirmation.article_id == article.id))).scalars().all()}
            if body.assignees is not None:       # exactly these users; the ones who already confirmed keep their date
                wanted = set(await _assignable(db, body.assignees))
                for uid, c in existing.items():
                    if uid not in wanted:
                        await db.delete(c)
                for uid in wanted - set(existing):
                    db.add(KmsReadConfirmation(article_id=article.id, user_id=uid, assigned_by=user.id))
                    notify.append(uid)
            if body.reconfirm:                   # everyone confirms the new text again
                await db.execute(update(KmsReadConfirmation).where(KmsReadConfirmation.article_id == article.id)
                                 .values(confirmed_at=None, status="pending", comment=None, responded_at=None, reminded_at=None, quiz_attempts=0,
                                         assigned_at=_now(), assigned_by=user.id))
                notify = list(set(notify) | set(existing))
    await db.commit()
    await db.refresh(article)
    await _notify_assigned(db, article, notify, user)
    if article.zone == "general":
        await _audit(request, user, "KMS_ARTICLE_UPDATE", {"title": article.title, "text_changed": changed_text, "reconfirm": body.reconfirm})
    return await _out(db, article, user)


@router.delete("/articles/{article_id}")
async def delete_article(article_id: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """To the trash of its zone (both zones; restorable for 30 days)."""
    article = _writable(await db.get(KmsArticle, article_id), user)
    article.deleted_at = _now()
    await db.execute(update(KmsPromotion).where(KmsPromotion.article_id == article.id, KmsPromotion.status == "pending")
                     .values(status="cancelled", decided_at=_now(), decision_note="המאמר נמחק"))
    await db.commit()
    if article.zone == "general":
        await _audit(request, user, "KMS_ARTICLE_DELETE", {"title": article.title})
    return {"ok": True, "trash_days": TRASH_DAYS}


@router.post("/articles/{article_id}/copy-to-personal", response_model=KmsArticleRead)
async def copy_to_personal(article_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """A personal copy of a general article (to adapt for yourself); files are copied too."""
    src = await _readable(db, await db.get(KmsArticle, article_id), user)
    if src.zone != "general":
        raise HTTPException(status_code=400, detail="רק מאמר מהאזור הכללי")
    row = KmsArticle(id=uuid.uuid4(), zone="personal", owner_id=user.id, created_by=user.id, updated_by=user.id, title=src.title,
                     content=src.content, tags=list(src.tags or []), kind=src.kind, language=src.language, origin_article_id=src.id)
    db.add(row)
    await db.flush()
    await _copy_attachments(db, src.id, row.id, user.id)
    await db.commit()
    await db.refresh(row)
    return await _out(db, row, user)


@router.put("/articles/{article_id}/favorite")
async def set_favorite(article_id: UUID, on: bool = True, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await _readable(db, await db.get(KmsArticle, article_id), user)
    if on:
        if not (await db.execute(select(KmsFavorite).where(KmsFavorite.user_id == user.id, KmsFavorite.article_id == article_id))).first():
            db.add(KmsFavorite(user_id=user.id, article_id=article_id))
    else:
        await db.execute(sa_delete(KmsFavorite).where(KmsFavorite.user_id == user.id, KmsFavorite.article_id == article_id))
    await db.commit()
    return {"ok": True, "is_favorite": on}


@router.get("/favorites", response_model=List[KmsArticleShort])
async def favorites(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """My favorites from both zones (only what I can still read)."""
    q = (select(KmsArticle).options(load_only(*SHORT_COLS, KmsArticle.owner_id)).join(KmsFavorite, KmsFavorite.article_id == KmsArticle.id)
         .where(KmsFavorite.user_id == user.id, KmsArticle.deleted_at.is_(None)).order_by(desc(KmsFavorite.created_at)))
    out = []
    for a in (await db.execute(q)).scalars().all():
        if (a.zone == "general" and can_general(user, "read")) or (a.zone == "personal" and a.owner_id == user.id):
            out.append(a)
    return out


# ───────────────────────── trash (both zones) ─────────────────────────

@router.get("/trash", response_model=List[KmsArticleShort])
async def get_trash(zone: str = "general", db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    require_zone(zone, user, "write")
    q = select(KmsArticle).options(load_only(*SHORT_COLS)).where(KmsArticle.zone == zone, KmsArticle.deleted_at.isnot(None)).order_by(desc(KmsArticle.deleted_at))
    if zone == "personal":
        q = q.where(KmsArticle.owner_id == user.id)
    return (await db.execute(q)).scalars().all()


@router.post("/trash/{article_id}/restore", response_model=KmsArticleRead)
async def restore_trash(article_id: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    article = _writable(await db.get(KmsArticle, article_id), user, trash=True)
    article.deleted_at = None
    if article.folder_id and not await db.get(KmsFolder, article.folder_id):
        article.folder_id = None
    await db.commit()
    await db.refresh(article)
    if article.zone == "general":
        await _audit(request, user, "KMS_ARTICLE_RESTORE", {"title": article.title})
    return await _out(db, article, user)


@router.delete("/trash/{article_id}")
async def hard_delete_trash(article_id: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    article = _writable(await db.get(KmsArticle, article_id), user, trash=True)
    title, zone = article.title, article.zone
    await remove_attachment_files(db, [article.id])
    await db.delete(article)
    await db.commit()
    if zone == "general":
        await _audit(request, user, "KMS_ARTICLE_PURGE", {"title": title})
    return {"ok": True}


# ───────────────────────── versions (both zones) ─────────────────────────

@router.get("/articles/{article_id}/versions", response_model=List[KmsArticleVersionList])
async def get_versions(article_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await _readable(db, await db.get(KmsArticle, article_id), user)
    rows = (await db.execute(select(KmsArticleVersion, User.full_name, User.username).outerjoin(User, User.id == KmsArticleVersion.changed_by)
                             .where(KmsArticleVersion.article_id == article_id).order_by(desc(KmsArticleVersion.version_number)))).all()
    return [{"id": v.id, "version_number": v.version_number, "created_at": v.created_at, "created_by_name": fn or un or "—",
             "change_summary": v.change_summary} for v, fn, un in rows]


@router.get("/articles/{article_id}/versions/{version_id}", response_model=KmsArticleVersionRead)
async def get_version(article_id: UUID, version_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await _readable(db, await db.get(KmsArticle, article_id), user)
    ver = await db.get(KmsArticleVersion, version_id)
    if not ver or ver.article_id != article_id:
        raise HTTPException(status_code=404, detail="הגרסה לא נמצאה")
    return ver


@router.post("/articles/{article_id}/versions/{version_id}/restore", response_model=KmsArticleRead)
async def restore_version(article_id: UUID, version_id: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    article = _writable(await db.get(KmsArticle, article_id), user)
    ver = await db.get(KmsArticleVersion, version_id)
    if not ver or ver.article_id != article_id:
        raise HTTPException(status_code=404, detail="הגרסה לא נמצאה")
    await _snapshot(db, article, user, f"לפני שחזור גרסה {ver.version_number}")
    article.title, article.content, article.tags, article.updated_by = ver.title, ver.content, ver.tags, user.id
    await db.commit()
    await db.refresh(article)
    if article.zone == "general":
        await _audit(request, user, "KMS_VERSION_RESTORE", {"title": article.title, "version": ver.version_number})
    return await _out(db, article, user)


# ───────────────────────── read confirmations ─────────────────────────

@router.get("/assignable-users")
async def assignable_users(db: AsyncSession = Depends(get_db), user: User = Depends(check_permission("kms.confirm_request", "write"))):
    """Who can be asked to confirm reading (active users who can read the general zone) — without needing users:read."""
    from sqlalchemy.orm import selectinload
    rows = (await db.execute(select(User).options(selectinload(User.group)).where(User.is_active.isnot(False)).order_by(User.full_name))).scalars().all()
    return [{"id": str(u.id), "name": u.full_name or u.username, "username": u.username, "group_id": str(u.group_id) if u.group_id else None,
             "group": u.group.name if u.group else None} for u in rows if can_general(u, "read")]


@router.get("/articles/{article_id}/confirmations", response_model=List[KmsReadConfirmationRead])
async def get_confirmations(article_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Who was asked, who approved, who asked a question (editors of the general zone and «בקשת אישור קריאה»)."""
    article = await _readable(db, await db.get(KmsArticle, article_id), user)
    if article.zone != "general":
        return []
    if not (can_request(user) or can_general(user, "write")):
        raise HTTPException(status_code=403, detail=NO_REQUEST)
    return await _confirmation_rows(db, article_id)


async def _confirmation_rows(db: AsyncSession, article_id) -> list:
    order = {"question": 0, "pending": 1, "confirmed": 2}
    rows = (await db.execute(select(KmsReadConfirmation, User.full_name, User.username).outerjoin(User, User.id == KmsReadConfirmation.user_id)
                             .where(KmsReadConfirmation.article_id == article_id))).all()
    out = []
    for c, fn, un in rows:
        d = KmsReadConfirmationRead.model_validate(c).model_dump()
        d["user_name"] = fn or un
        out.append(d)
    return sorted(out, key=lambda d: (order.get(d["status"], 3), d["user_name"] or ""))


@router.post("/articles/{article_id}/confirmations/confirm")
async def confirm_read(article_id: UUID, body: Optional[KmsConfirmIn] = None, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """My answer: «קראתי, הבנתי ומאשר/ת» (confirmed), or «יש לי שאלה» (question + comment → an e-mail to who asked)."""
    article = await _readable(db, await db.get(KmsArticle, article_id), user)
    body = body or KmsConfirmIn()
    conf = (await db.execute(select(KmsReadConfirmation).where(KmsReadConfirmation.article_id == article_id, KmsReadConfirmation.user_id == user.id))).scalars().first()
    if not conf:
        return {"ok": True, "status": None}
    comment = (body.comment or "").strip() or None
    if body.status != "question" and article.confirm_quiz:       # the quiz first: approved only when every answer is right
        conf.quiz_attempts = (conf.quiz_attempts or 0) + 1
        answers = list(body.answers or [])
        wrong = [i for i, q in enumerate(article.confirm_quiz) if i >= len(answers) or answers[i] != q["correct"]]
        if wrong:
            await db.commit()
            return {"ok": False, "status": conf.status, "wrong": wrong, "attempts": conf.quiz_attempts}
    if body.status == "question":
        if not comment:
            raise HTTPException(status_code=422, detail="כתבו את השאלה או ההערה")
        conf.status, conf.comment, conf.confirmed_at, conf.responded_at = "question", comment, None, _now()
    else:
        conf.status, conf.comment, conf.confirmed_at, conf.responded_at = "confirmed", comment, _now(), _now()
    asker = await db.get(User, conf.assigned_by) if conf.assigned_by else None
    await db.commit()
    if body.status == "question" and asker and asker.email:
        url = await _portal_url(db)
        await _mail(db, [asker.email], f"שאלה על «{article.title}»",
                    f"<div dir='rtl' style='font-family:Arial,sans-serif'><p><b>{_esc(user.full_name or user.username)}</b> לא אישר/ה עדיין את "
                    f"«{_esc(article.title)}» ושאל/ה:</p><blockquote>{_esc(comment)}</blockquote>"
                    + (f"<p><a href='{url}/internal-kms?zone=general&open={article.id}'>לפתיחת המאמר</a></p>" if url else "") + "</div>")
    return {"ok": True, "status": conf.status}


@router.get("/articles/{article_id}/my-status", response_model=KmsMyStatus)
async def my_confirmation_status(article_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    article = await _readable(db, await db.get(KmsArticle, article_id), user)
    conf = (await db.execute(select(KmsReadConfirmation).where(KmsReadConfirmation.article_id == article_id, KmsReadConfirmation.user_id == user.id))).scalars().first()
    if not conf or not article.requires_read_confirmation:
        return {"needs_confirmation": False}
    return {"needs_confirmation": conf.status != "confirmed", "confirmation_id": conf.id, "status": conf.status,
            "comment": conf.comment, "due": article.confirm_due_at}


@router.post("/articles/{article_id}/confirmations/remind")
async def remind(article_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """«שליחת תזכורת»: an e-mail to everyone who did not approve yet (not again within an hour)."""
    article = await _readable(db, await db.get(KmsArticle, article_id), user)
    if not can_request(user):
        raise HTTPException(status_code=403, detail=NO_REQUEST)
    sent = await send_reminders(db, article, user)
    return {"ok": True, "sent": sent}


async def send_reminders(db: AsyncSession, article: KmsArticle, by: Optional[User], min_gap_hours: int = 1) -> int:
    from datetime import timedelta
    rows = (await db.execute(select(KmsReadConfirmation, User.email).join(User, User.id == KmsReadConfirmation.user_id)
                             .where(KmsReadConfirmation.article_id == article.id, KmsReadConfirmation.status == "pending",
                                    User.is_active.isnot(False)))).all()
    rows = [(c, e) for c, e in rows if e and (not c.reminded_at or _now() - c.reminded_at > timedelta(hours=min_gap_hours))]
    if not rows:
        return 0
    url = await _portal_url(db)
    due = f" עד {article.confirm_due_at.strftime('%d/%m/%Y')}" if article.confirm_due_at else ""
    overdue = article.confirm_due_at and article.confirm_due_at < _now().date()
    await _mail(db, [e for _, e in rows], f"{'באיחור: ' if overdue else 'תזכורת: '}לקרוא ולאשר את «{article.title}»",
                f"<div dir='rtl' style='font-family:Arial,sans-serif'><p>תזכורת{(' מ-' + _esc(by.full_name or by.username)) if by else ''}: "
                f"יש לקרוא את «{_esc(article.title)}» במאגר המידע הפנימי ולאשר{due}.</p>"
                + (f"<p><a href='{url}/internal-kms?zone=general&open={article.id}'>לפתיחת המאמר</a> — בסופו «קראתי, הבנתי ומאשר/ת».</p>" if url else "") + "</div>")
    for c, _ in rows:
        c.reminded_at = _now()
    await db.commit()
    return len(rows)


@router.get("/articles/{article_id}/confirmations.csv")
async def confirmations_csv(article_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Who approved / asked / did not answer — a CSV (Excel, UTF-8 with BOM)."""
    import csv, io
    from fastapi.responses import Response
    article = await _readable(db, await db.get(KmsArticle, article_id), user)
    if not (can_request(user) or can_general(user, "write")):
        raise HTTPException(status_code=403, detail=NO_REQUEST)
    label = {"confirmed": "אישר/ה", "question": "שאלה", "pending": "ממתין"}
    buf = io.StringIO()
    w = csv.writer(buf)
    from app.utils.spreadsheet import safe_row
    w.writerow(["משתמש", "מצב", "תאריך תשובה", "הערה", "נשלח", "תזכורת אחרונה", "ניסיונות בבוחן"])
    fmt = lambda d: d.astimezone().strftime("%d/%m/%Y %H:%M") if d else ""
    for r in await _confirmation_rows(db, article_id):
        w.writerow(safe_row([r["user_name"], label.get(r["status"], r["status"]), fmt(r["responded_at"]), r["comment"] or "", fmt(r["assigned_at"]), fmt(r["reminded_at"]),
                             r.get("quiz_attempts") or ""]))
    from urllib.parse import quote
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=confirmations.csv; filename*=UTF-8''{quote(article.title[:60] + ' - אישורים.csv')}"})


@router.get("/confirmation-requests", response_model=List[KmsConfirmRequestRow])
async def confirmation_requests(mine: bool = False, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """«אישורי קריאה»: the general articles that ask for approval, with their progress (mine — the ones I asked)."""
    if not can_request(user):
        raise HTTPException(status_code=403, detail=NO_REQUEST)
    arts = (await db.execute(select(KmsArticle).options(load_only(*SHORT_COLS, KmsArticle.created_by))
                             .where(KmsArticle.zone == "general", KmsArticle.deleted_at.is_(None), KmsArticle.requires_read_confirmation.is_(True))
                             .order_by(desc(KmsArticle.updated_at)))).scalars().all()
    if not arts:
        return []
    confs = (await db.execute(select(KmsReadConfirmation).where(KmsReadConfirmation.article_id.in_([a.id for a in arts])))).scalars().all()
    by: dict = {}
    for c in confs:
        by.setdefault(c.article_id, []).append(c)
    askers = {a.id: next((c.assigned_by for c in by.get(a.id, []) if c.assigned_by), None) for a in arts}
    names = await _names(db, [a.created_by for a in arts] + list(askers.values()))
    today = _now().date()
    out = []
    for a in arts:
        cs = by.get(a.id, [])
        if mine and user.id not in {a.created_by, askers[a.id]} and not any(c.assigned_by == user.id for c in cs):
            continue
        pending = sum(1 for c in cs if c.status == "pending")
        out.append({"id": a.id, "title": a.title, "kind": a.kind, "created_by_name": names.get(a.created_by), "requested_by_name": names.get(askers[a.id]),
                    "confirm_due_at": a.confirm_due_at, "total": len(cs), "confirmed": sum(1 for c in cs if c.status == "confirmed"),
                    "questions": sum(1 for c in cs if c.status == "question"), "pending": pending,
                    "overdue": bool(a.confirm_due_at and a.confirm_due_at < today and pending), "updated_at": a.updated_at})
    return out


@router.get("/my-confirmations", response_model=List[KmsArticleShort])
async def my_pending_confirmations(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """General articles I was asked to read and did not confirm yet («לקריאה»)."""
    if not can_general(user, "read"):
        return []
    q = (select(KmsArticle).options(load_only(*SHORT_COLS)).join(KmsReadConfirmation, KmsReadConfirmation.article_id == KmsArticle.id)
         .where(KmsReadConfirmation.user_id == user.id, KmsReadConfirmation.status != "confirmed", KmsArticle.deleted_at.is_(None),
                KmsArticle.zone == "general", KmsArticle.requires_read_confirmation.is_(True))
         .order_by(desc(KmsReadConfirmation.assigned_at)))
    return (await db.execute(q)).scalars().all()


# ───────────────────────── personal → general ─────────────────────────

async def _approvers(db: AsyncSession) -> list[str]:
    from sqlalchemy.orm import selectinload
    users = (await db.execute(select(User).options(selectinload(User.group)).where(User.is_active.isnot(False)))).scalars().all()
    return [u.email for u in users if u.email and can_approve(u)]


async def _mail(db: AsyncSession, to: list[str], subject: str, html: str) -> None:
    """Portal mail through the system SMTP; a failed or unconfigured mail never blocks the request."""
    if not to:
        return
    try:
        from app.services import system_mail
        from app.services.domain_email_service import send_html
        if not system_mail.is_server(await system_mail.system_config(db)):
            return
        await send_html(await system_mail.system_smtp(db), to, subject, html)
    except Exception as e:
        log.warning("kms mail: %s", e)


async def _portal_url(db: AsyncSession) -> str:
    from app.routers.backup import get_or_create_settings
    return ((await get_or_create_settings(db)).portal_url or "").rstrip("/")


def _esc(s) -> str:
    import html
    return html.escape(str(s or ""))


async def _promotion_out(db: AsyncSession, rows: list[KmsPromotion]) -> list[dict]:
    arts = {a.id: a for a in (await db.execute(select(KmsArticle).options(load_only(KmsArticle.id, KmsArticle.title, KmsArticle.kind))
                                                .where(KmsArticle.id.in_([p.article_id for p in rows] or [uuid.uuid4()])))).scalars().all()}
    folders = {f.id: f.name for f in (await db.execute(select(KmsFolder).where(KmsFolder.id.in_([p.target_folder_id for p in rows if p.target_folder_id] or [uuid.uuid4()])))).scalars().all()}
    names = await _names(db, [p.requested_by for p in rows] + [p.decided_by for p in rows])
    return [{"id": p.id, "article_id": p.article_id, "article_title": arts[p.article_id].title if p.article_id in arts else "—",
             "article_kind": arts[p.article_id].kind if p.article_id in arts else "article", "requested_by_name": names.get(p.requested_by),
             "requested_at": p.requested_at, "note": p.note, "target_folder_id": p.target_folder_id, "target_folder_name": folders.get(p.target_folder_id),
             "keep_copy": p.keep_copy, "status": p.status, "decided_by_name": names.get(p.decided_by), "decided_at": p.decided_at,
             "decision_note": p.decision_note, "result_article_id": p.result_article_id} for p in rows]


@router.post("/articles/{article_id}/promote", response_model=KmsPromotionRead)
async def request_promotion(article_id: UUID, body: KmsPromoteIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """The owner asks to move a personal article to the general zone; users with kms.approve get an e-mail."""
    article = _writable(await db.get(KmsArticle, article_id), user)
    if article.zone != "personal":
        raise HTTPException(status_code=400, detail="רק מאמר אישי")
    if await _pending_promotion(db, article.id):
        raise HTTPException(status_code=409, detail="כבר יש בקשה ממתינה למאמר הזה")
    folder = None
    if body.target_folder_id:
        folder = await db.get(KmsFolder, body.target_folder_id)
        if not folder or folder.zone != "general":
            raise HTTPException(status_code=404, detail="התיקייה לא נמצאה")
    p = KmsPromotion(article_id=article.id, requested_by=user.id, note=(body.note or "").strip() or None,
                     target_folder_id=folder.id if folder else None, keep_copy=body.keep_copy)
    db.add(p)
    await db.commit()
    await db.refresh(p)
    await _audit(request, user, "KMS_PROMOTION_REQUEST", {"title": article.title})
    url = await _portal_url(db)
    await _mail(db, await _approvers(db), f"בקשה להעברת מאמר לאזור הכללי: {article.title}",
                f"<div dir='rtl' style='font-family:Arial,sans-serif'><h3>בקשה חדשה במאגר המידע הפנימי</h3>"
                f"<p><b>{_esc(user.full_name or user.username)}</b> מבקש להעביר לאזור הכללי את המאמר «{_esc(article.title)}».</p>"
                + (f"<p>הערה: {_esc(p.note)}</p>" if p.note else "")
                + (f"<p><a href='{url}/internal-kms?requests=1'>לבקשות הממתינות</a></p>" if url else "") + "</div>")
    return (await _promotion_out(db, [p]))[0]


@router.get("/promotions", response_model=List[KmsPromotionRead])
async def list_promotions(state: str = "pending", db: AsyncSession = Depends(get_db), user: User = Depends(check_permission("kms.approve", "write"))):
    q = select(KmsPromotion).order_by(desc(KmsPromotion.requested_at)).limit(200)
    if state != "all":
        q = q.where(KmsPromotion.status == state)
    return await _promotion_out(db, (await db.execute(q)).scalars().all())


@router.get("/promotions/mine", response_model=List[KmsPromotionRead])
async def my_promotions(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (await db.execute(select(KmsPromotion).where(KmsPromotion.requested_by == user.id).order_by(desc(KmsPromotion.requested_at)).limit(100))).scalars().all()
    return await _promotion_out(db, rows)


@router.get("/promotions/count")
async def promotions_count(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Pending requests (for approvers — the badge) and my own still pending."""
    pending = (await db.execute(select(func.count()).select_from(KmsPromotion).where(KmsPromotion.status == "pending"))).scalar() if can_approve(user) else 0
    mine = (await db.execute(select(func.count()).select_from(KmsPromotion).where(KmsPromotion.status == "pending", KmsPromotion.requested_by == user.id))).scalar()
    confirm = len(await my_pending_confirmations(db, user))
    return {"to_approve": pending or 0, "mine_pending": mine or 0, "to_confirm": confirm, "can_approve": can_approve(user)}


async def _decide(db: AsyncSession, promotion_id: UUID) -> tuple[KmsPromotion, KmsArticle]:
    p = await db.get(KmsPromotion, promotion_id)
    if not p or p.status != "pending":
        raise HTTPException(status_code=404, detail="הבקשה לא נמצאה או שכבר טופלה")
    article = await db.get(KmsArticle, p.article_id)
    if not article or article.deleted_at is not None:
        raise HTTPException(status_code=404, detail="המאמר לא נמצא")
    return p, article


@router.post("/promotions/{promotion_id}/approve", response_model=KmsPromotionRead)
async def approve_promotion(promotion_id: UUID, body: KmsDecisionIn, request: Request, db: AsyncSession = Depends(get_db),
                            user: User = Depends(check_permission("kms.approve", "write"))):
    """A copy in the general zone (author = the requester, files copied); the personal article stays or goes to the
    requester's trash, as asked. The requester gets an e-mail."""
    p, src = await _decide(db, promotion_id)
    folder_id = body.folder_id or p.target_folder_id
    if folder_id:
        f = await db.get(KmsFolder, folder_id)
        if not f or f.zone != "general":
            raise HTTPException(status_code=404, detail="התיקייה לא נמצאה")
    row = KmsArticle(id=uuid.uuid4(), zone="general", owner_id=None, created_by=p.requested_by, updated_by=user.id,
                     title=body.title or src.title, content=src.content, tags=list(src.tags or []), kind=src.kind, language=src.language,
                     folder_id=folder_id, origin_article_id=src.id)
    db.add(row)
    await db.flush()
    await _copy_attachments(db, src.id, row.id, p.requested_by)
    p.status, p.decided_by, p.decided_at, p.decision_note, p.result_article_id = "approved", user.id, _now(), (body.note or "").strip() or None, row.id
    if not p.keep_copy:
        src.deleted_at = _now()
    await db.commit()
    await _audit(request, user, "KMS_PROMOTION_APPROVE", {"title": row.title})
    requester = await db.get(User, p.requested_by) if p.requested_by else None
    url = await _portal_url(db)
    if requester and requester.email:
        await _mail(db, [requester.email], f"המאמר «{row.title}» אושר לאזור הכללי",
                    f"<div dir='rtl' style='font-family:Arial,sans-serif'><p>הבקשה שלך אושרה ע״י {_esc(user.full_name or user.username)}: "
                    f"המאמר «{_esc(row.title)}» נמצא עכשיו באזור הכללי של מאגר המידע הפנימי.</p>"
                    + (f"<p>{_esc(p.decision_note)}</p>" if p.decision_note else "")
                    + (f"<p><a href='{url}/internal-kms?zone=general&open={row.id}'>לפתיחת המאמר</a></p>" if url else "") + "</div>")
    return (await _promotion_out(db, [p]))[0]


@router.post("/promotions/{promotion_id}/reject", response_model=KmsPromotionRead)
async def reject_promotion(promotion_id: UUID, body: KmsDecisionIn, request: Request, db: AsyncSession = Depends(get_db),
                           user: User = Depends(check_permission("kms.approve", "write"))):
    p, src = await _decide(db, promotion_id)
    p.status, p.decided_by, p.decided_at, p.decision_note = "rejected", user.id, _now(), (body.note or "").strip() or None
    await db.commit()
    await _audit(request, user, "KMS_PROMOTION_REJECT", {"title": src.title})
    requester = await db.get(User, p.requested_by) if p.requested_by else None
    if requester and requester.email:
        await _mail(db, [requester.email], f"הבקשה להעביר את «{src.title}» לאזור הכללי נדחתה",
                    f"<div dir='rtl' style='font-family:Arial,sans-serif'><p>הבקשה נדחתה ע״י {_esc(user.full_name or user.username)}.</p>"
                    + (f"<p>סיבה: {_esc(p.decision_note)}</p>" if p.decision_note else "") + "<p>המאמר נשאר באזור האישי שלך.</p></div>")
    return (await _promotion_out(db, [p]))[0]


@router.delete("/promotions/{promotion_id}")
async def cancel_promotion(promotion_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    p = await db.get(KmsPromotion, promotion_id)
    if not p or p.requested_by != user.id or p.status != "pending":
        raise HTTPException(status_code=404, detail="הבקשה לא נמצאה")
    p.status, p.decided_at = "cancelled", _now()
    await db.commit()
    return {"ok": True}


# ───────────────────────── attachments ─────────────────────────

@router.post("/articles/{article_id}/attachments", response_model=KmsAttachmentRead, status_code=status.HTTP_201_CREATED)
async def upload_attachment(article_id: UUID, file: UploadFile = File(...), db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    _writable(await db.get(KmsArticle, article_id), user)
    file.file.seek(0, 2)
    size = file.file.tell()
    file.file.seek(0)
    if size > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="הקובץ גדול מדי (עד 600MB)")
    from app.utils.disk_guard import KMS_USER_QUOTA, ensure_free_space
    ensure_free_space(UPLOAD_DIR, size)
    used = (await db.execute(select(func.coalesce(func.sum(KmsAttachment.file_size), 0)).where(KmsAttachment.uploaded_by == user.id))).scalar() or 0
    if used + size > KMS_USER_QUOTA:
        raise HTTPException(status_code=413, detail="חרגתם ממכסת הקבצים האישית (2GB) — מחקו קבצים ישנים")
    original = Path(file.filename or "file").name[:255] or "file"
    stored = f"{uuid.uuid4()}{Path(original).suffix[:16]}"

    def _write():
        with open(UPLOAD_DIR / stored, "wb") as buf:
            shutil.copyfileobj(file.file, buf)
    try:
        await asyncio.to_thread(_write)
    finally:
        file.file.close()
    att = KmsAttachment(article_id=article_id, filename=original, stored_filename=stored, file_size=size,
                        mime_type=(file.content_type or "application/octet-stream")[:100], uploaded_by=user.id)
    db.add(att)
    await db.commit()
    await db.refresh(att)
    return att


@router.get("/articles/{article_id}/attachments", response_model=List[KmsAttachmentRead])
async def get_attachments(article_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await _readable(db, await db.get(KmsArticle, article_id), user)
    return (await db.execute(select(KmsAttachment).where(KmsAttachment.article_id == article_id).order_by(desc(KmsAttachment.uploaded_at)))).scalars().all()


@router.get("/attachments/{attachment_id}/download")
async def download_attachment(attachment_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    att = await db.get(KmsAttachment, attachment_id)
    if not att:
        raise HTTPException(status_code=404, detail="הקובץ לא נמצא")
    await _readable(db, await db.get(KmsArticle, att.article_id), user)
    path = UPLOAD_DIR / att.stored_filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="הקובץ לא נמצא בשרת")
    return FileResponse(path=path, filename=att.filename, media_type=att.mime_type)


@router.delete("/attachments/{attachment_id}")
async def delete_attachment(attachment_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    att = await db.get(KmsAttachment, attachment_id)
    if not att:
        raise HTTPException(status_code=404, detail="הקובץ לא נמצא")
    _writable(await db.get(KmsArticle, att.article_id), user)
    name = att.stored_filename
    await db.delete(att)
    await db.commit()
    await asyncio.to_thread(lambda: (UPLOAD_DIR / name).unlink(missing_ok=True))
    return {"ok": True}
