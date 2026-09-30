import re
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File
from fastapi.responses import StreamingResponse, FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, or_, and_, update, func
from sqlalchemy.orm import selectinload
from typing import List, Optional
from uuid import UUID
import uuid
import os
import shutil
from pathlib import Path
from datetime import datetime, timezone

from app.db.session import get_db
from app.models.user import User
from app.dependencies import get_current_user, check_permission, check_kms_enabled, user_can
from app.models.kms_folder import KmsFolder
from app.models.kms_article import KmsArticle
from app.models.kms_article_version import KmsArticleVersion
from app.models.kms_attachment import KmsAttachment
from app.models.kms_read_confirmation import KmsReadConfirmation

from app.schemas.internal_kms import (
    KmsFolderCreate, KmsFolderUpdate, KmsFolderRead,
    KmsArticleCreate, KmsArticleUpdate, KmsArticleRead, KmsArticleShort,
    KmsArticleVersionRead, KmsArticleVersionList,
    KmsAttachmentRead, KmsReadConfirmationRead, KmsMyStatus,
    KmsTreeResponse, KmsItemOrderUpdate
)

router = APIRouter(dependencies=[Depends(check_kms_enabled)])

UPLOAD_DIR = Path("data/uploads/kms_attachments")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_FILE_SIZE = 600 * 1024 * 1024

from app.utils.kb_html import prepare_article_html
from app.routers.knowledge import _check_parent as check_parent   # same tree rules as the company KB

# -----------------
# Helper functions
# -----------------
ZONES = ("personal", "general")


def kms_general_access(level: str):
    """
    Whether the user has kms.general at `level`, without raising: the personal zone is open to
    every signed-in user (own items only), the general zone needs the permission.
    """
    async def dependency(current_user: User = Depends(get_current_user)) -> bool:
        return user_can(current_user, "kms.general", level)
    return dependency


def require_zone(zone: str, allowed_general: bool):
    if zone not in ZONES:
        raise HTTPException(status_code=400, detail="Unknown zone")
    if zone == "general" and not allowed_general:
        raise HTTPException(status_code=403, detail="Access denied")


def require_item_access(item, current_user: User, allowed_general: bool):
    """Personal items: owner only. General items: kms.general at the endpoint's level."""
    if item.zone == "personal" and item.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    if item.zone == "general" and not allowed_general:
        raise HTTPException(status_code=403, detail="Access denied")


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
    for name in names:
        try:
            (UPLOAD_DIR / name).unlink(missing_ok=True)
        except OSError:
            pass


# -----------------
# Folders API
# -----------------

@router.get("/folders", response_model=List[KmsFolderRead])
async def get_folders(
    zone: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_read_general: bool = Depends(kms_general_access("read"))
):
    require_zone(zone, can_read_general)

    query = select(KmsFolder).where(KmsFolder.zone == zone)
    if zone == "personal":
        query = query.where(KmsFolder.owner_id == current_user.id)
        
    query = query.order_by(KmsFolder.order)
    result = await db.execute(query)
    return result.scalars().all()


@router.post("/folders", response_model=KmsFolderRead)
async def create_folder(
    folder: KmsFolderCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_write_general: bool = Depends(kms_general_access("write"))
):
    require_zone(folder.zone, can_write_general)
    check_parent(await zone_folders(db, folder.zone, current_user.id), None, folder.parent_id)

    db_folder = KmsFolder(
        **folder.model_dump(),
        owner_id=current_user.id if folder.zone == "personal" else None
    )
    db.add(db_folder)
    await db.commit()
    await db.refresh(db_folder)
    return db_folder


@router.put("/folders/{folder_id}", response_model=KmsFolderRead)
async def update_folder(
    folder_id: UUID,
    folder_update: KmsFolderUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_write_general: bool = Depends(kms_general_access("write"))
):
    folder = await db.get(KmsFolder, folder_id)
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")
        
    if folder.zone == "personal" and folder.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    if folder.zone == "general" and not can_write_general:
        raise HTTPException(status_code=403, detail="Access denied")

    update_data = folder_update.model_dump(exclude_unset=True)
    if "parent_id" in update_data:
        check_parent(await zone_folders(db, folder.zone, current_user.id), folder.id, update_data["parent_id"])
    for k, v in update_data.items():
        setattr(folder, k, v)
        
    await db.commit()
    await db.refresh(folder)
    return folder


@router.delete("/folders/{folder_id}")
async def delete_folder(
    folder_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_write_general: bool = Depends(kms_general_access("write"))
):
    folder = await db.get(KmsFolder, folder_id)
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")
        
    if folder.zone == "personal" and folder.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    if folder.zone == "general" and not can_write_general:
        raise HTTPException(status_code=403, detail="Access denied")

    # Subfolders move up to the deleted folder's parent (the DB cascade used to delete them and drop their
    # articles to the top level); the folder's own articles follow the zone rule below.
    await db.execute(update(KmsFolder).where(KmsFolder.parent_id == folder_id).values(parent_id=folder.parent_id))
    # If general zone, articles inside should be soft-deleted. Personal zone = hard delete.
    if folder.zone == "general":
        await db.execute(update(KmsArticle).where(KmsArticle.folder_id == folder_id).values(deleted_at=datetime.now(timezone.utc)))
    else:
        # Personal zone articles are hard deleted via DB cascade ideally or here
        # folder_id is SET NULL in the model, so personal articles are deleted explicitly
        ids = (await db.execute(select(KmsArticle.id).where(KmsArticle.folder_id == folder_id))).scalars().all()
        await remove_attachment_files(db, ids)
        await db.execute(KmsArticle.__table__.delete().where(KmsArticle.folder_id == folder_id))

    moved_to = folder.parent_id
    await db.flush()
    db.expire(folder)
    await db.delete(folder)
    await db.commit()
    return {"ok": True, "moved_to": moved_to}


# -----------------
# Articles API
# -----------------

@router.get("/tree", response_model=KmsTreeResponse)
async def get_tree(
    zone: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_read_general: bool = Depends(kms_general_access("read"))
):
    require_zone(zone, can_read_general)
    # Retrieve folders and articles for tree view
    folder_query = select(KmsFolder).where(KmsFolder.zone == zone).order_by(KmsFolder.order)
    article_query = select(KmsArticle).where(KmsArticle.zone == zone, KmsArticle.deleted_at.is_(None)).order_by(KmsArticle.order)
    
    if zone == "personal":
        folder_query = folder_query.where(KmsFolder.owner_id == current_user.id)
        article_query = article_query.where(KmsArticle.owner_id == current_user.id)
        
    folders = (await db.execute(folder_query)).scalars().all()
    articles = (await db.execute(article_query)).scalars().all()
    
    return {"folders": folders, "articles": articles}

@router.put("/reorder")
async def reorder_items(
    updates: List[KmsItemOrderUpdate],
    zone: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_write_general: bool = Depends(kms_general_access("write"))
):
    require_zone(zone, can_write_general)
    if any(u.item_type not in ("article", "folder") for u in updates):
        raise HTTPException(status_code=422, detail="item_type must be article or folder")
    parents = await zone_folders(db, zone, current_user.id)
    planned = dict(parents)
    for u in updates:
        if u.item_type == "folder":
            if u.id not in parents:
                raise HTTPException(status_code=404, detail="Folder not found")
            planned[u.id] = u.parent_id
    for u in updates:
        check_parent(planned if u.item_type == "folder" else parents, u.id if u.item_type == "folder" else None, u.parent_id)

    article_ids = [u.id for u in updates if u.item_type == "article"]
    folder_ids = [u.id for u in updates if u.item_type == "folder"]
    
    articles_db = {}
    if article_ids:
        q = select(KmsArticle).filter(KmsArticle.id.in_(article_ids), KmsArticle.zone == zone)
        if zone == "personal": q = q.filter(KmsArticle.owner_id == current_user.id)
        articles_db = {a.id: a for a in (await db.execute(q)).scalars().all()}
        
    folders_db = {}
    if folder_ids:
        q = select(KmsFolder).filter(KmsFolder.id.in_(folder_ids), KmsFolder.zone == zone)
        if zone == "personal": q = q.filter(KmsFolder.owner_id == current_user.id)
        folders_db = {f.id: f for f in (await db.execute(q)).scalars().all()}
        
    if len(articles_db) != len(set(article_ids)):
        raise HTTPException(status_code=404, detail="Article not found")

    for update_ in updates:
        if update_.item_type == "article" and update_.id in articles_db:
            articles_db[update_.id].order = update_.order
            articles_db[update_.id].folder_id = update_.parent_id
            articles_db[update_.id].is_pinned = update_.is_pinned
        elif update_.item_type == "folder" and update_.id in folders_db:
            folders_db[update_.id].order = update_.order
            folders_db[update_.id].parent_id = update_.parent_id
            folders_db[update_.id].is_pinned = update_.is_pinned
            
    await db.commit()
    return {"ok": True}

@router.post("/articles", response_model=KmsArticleRead)
async def create_article(
    article: KmsArticleCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_write_general: bool = Depends(kms_general_access("write"))
):
    require_zone(article.zone, can_write_general)
    if article.folder_id is not None:
        check_parent(await zone_folders(db, article.zone, current_user.id), None, article.folder_id)

    db_article = KmsArticle(
        id=uuid.uuid4(),
        zone=article.zone,
        owner_id=current_user.id if article.zone == "personal" else None,
        created_by=current_user.id,
        title=article.title,
        content=prepare_article_html(article.content) if article.content else None,
        tags=article.tags,
        is_pinned=article.is_pinned,
        order=article.order,
        folder_id=article.folder_id,
        requires_read_confirmation=article.requires_read_confirmation if article.zone == "general" else False
    )
    db.add(db_article)
    await db.commit()
    
    # Handle read confirmations for general zone
    if db_article.zone == "general" and db_article.requires_read_confirmation and article.assignees:
        for u_id in article.assignees:
            conf = KmsReadConfirmation(
                article_id=db_article.id,
                user_id=u_id,
                assigned_by=current_user.id
            )
            db.add(conf)
        await db.commit()
    
    await db.refresh(db_article)
    db_article.attachments_count = 0
    return db_article

@router.get("/articles/{article_id}", response_model=KmsArticleRead)
async def get_article(
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_read_general: bool = Depends(kms_general_access("read"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Article not found")
        
    if article.zone == "personal" and article.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    if article.zone == "general" and not can_read_general:
        raise HTTPException(status_code=403, detail="Access denied")
        
    count_res = await db.execute(select(func.count(KmsAttachment.id)).filter(KmsAttachment.article_id == article.id))
    article.attachments_count = count_res.scalar() or 0
    return article

@router.put("/articles/{article_id}", response_model=KmsArticleRead)
async def update_article(
    article_id: UUID,
    update_data: KmsArticleUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_write_general: bool = Depends(kms_general_access("write"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Article not found")
        
    if article.zone == "personal" and article.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    if article.zone == "general" and not can_write_general:
        raise HTTPException(status_code=403, detail="Access denied")

    # Snapshot version for general zone
    if article.zone == "general":
        v_count = (await db.execute(select(func.count(KmsArticleVersion.id)).filter(KmsArticleVersion.article_id == article.id))).scalar()
        version = KmsArticleVersion(
            article_id=article.id,
            version_number=v_count + 1,
            title=article.title,
            content=article.content,
            tags=article.tags,
            changed_by=current_user.id,
            change_summary=update_data.change_summary or "Update",
            created_at=article.updated_at or article.created_at
        )
        db.add(version)

    data = update_data.model_dump(exclude_unset=True, exclude={'change_summary', 'assignees'})
    if data.get('folder_id') is not None:
        check_parent(await zone_folders(db, article.zone, current_user.id), None, data['folder_id'])
    if 'content' in data:
        data['content'] = prepare_article_html(data['content'])
        
    for k, v in data.items():
        setattr(article, k, v)
        
    if 'requires_read_confirmation' in data and article.zone == 'general':
        # Update assignees
        if update_data.assignees is not None:
            # Delete existing unconfirmed? Or just add new? Let's just reset
            await db.execute(KmsReadConfirmation.__table__.delete().where(KmsReadConfirmation.article_id == article.id))
            for u_id in update_data.assignees:
                db.add(KmsReadConfirmation(article_id=article.id, user_id=u_id, assigned_by=current_user.id))

    await db.commit()
    await db.refresh(article)
    
    count_res = await db.execute(select(func.count(KmsAttachment.id)).filter(KmsAttachment.article_id == article.id))
    article.attachments_count = count_res.scalar() or 0
    return article

@router.delete("/articles/{article_id}")
async def delete_article(
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_write_general: bool = Depends(kms_general_access("write"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Article not found")
        
    if article.zone == "personal" and article.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    if article.zone == "general" and not can_write_general:
        raise HTTPException(status_code=403, detail="Access denied")
        
    if article.zone == "general":
        article.deleted_at = datetime.now(timezone.utc)
        await db.commit()
    else:
        await remove_attachment_files(db, [article.id])
        await db.delete(article)
        await db.commit()
    return {"ok": True}

# -----------------
# Search
# -----------------
@router.get("/search", response_model=List[KmsArticleRead])
async def search_articles(
    q: str,
    zone: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_read_general: bool = Depends(kms_general_access("read"))
):
    if not q:
        return []
    require_zone(zone, can_read_general)
    # only word characters reach to_tsquery ("'", ":", "&" in user input used to raise a 500)
    words = re.findall(r"\w+", q)
    if not words:
        return []
    search_q = " & ".join(f"{word}:*" for word in words)
    search_query = func.to_tsquery('simple', search_q)
    
    query = select(KmsArticle).where(
        KmsArticle.zone == zone,
        KmsArticle.deleted_at.is_(None),
        KmsArticle.search_vector.bool_op("@@")(search_query)
    ).order_by(desc(func.ts_rank(KmsArticle.search_vector, search_query))).limit(50)
    
    if zone == "personal":
        query = query.where(KmsArticle.owner_id == current_user.id)
        
    result = await db.execute(query)
    articles = result.scalars().all()
    # Mock attachments_count
    for a in articles: a.attachments_count = 0
    return articles

# -----------------
# Trash (General Zone Only)
# -----------------
@router.get("/trash", response_model=List[KmsArticleShort])
async def get_trash(
    db: AsyncSession = Depends(get_db),
    general_write_user: User = Depends(check_permission("kms.general", "write"))
):
    query = select(KmsArticle).where(KmsArticle.zone == "general", KmsArticle.deleted_at.is_not(None)).order_by(desc(KmsArticle.deleted_at))
    return (await db.execute(query)).scalars().all()

@router.post("/trash/{article_id}/restore", response_model=KmsArticleRead)
async def restore_trash(
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    general_write_user: User = Depends(check_permission("kms.general", "write"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.zone != "general":
        raise HTTPException(status_code=404)
    article.deleted_at = None
    await db.commit()
    await db.refresh(article)
    article.attachments_count = 0
    return article

@router.delete("/trash/{article_id}")
async def hard_delete_trash(
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    general_write_user: User = Depends(check_permission("kms.general", "write"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.zone != "general" or article.deleted_at is None:
        raise HTTPException(status_code=404)
    await remove_attachment_files(db, [article.id])
    await db.delete(article)
    await db.commit()
    return {"ok": True}

# -----------------
# Versions
# -----------------
@router.get("/articles/{article_id}/versions", response_model=List[KmsArticleVersionList])
async def get_versions(
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    general_read_user: User = Depends(check_permission("kms.general", "read"))
):
    result = await db.execute(
        select(KmsArticleVersion, User.full_name)
        .outerjoin(User, User.id == KmsArticleVersion.changed_by)
        .where(KmsArticleVersion.article_id == article_id)
        .order_by(desc(KmsArticleVersion.version_number))
    )
    res = []
    for ver, fname in result.all():
        res.append({
            "id": ver.id,
            "version_number": ver.version_number,
            "created_at": ver.created_at,
            "created_by_name": fname or "Unknown",
            "change_summary": ver.change_summary
        })
    return res

@router.get("/articles/{article_id}/versions/{version_id}", response_model=KmsArticleVersionRead)
async def get_version(
    article_id: UUID, version_id: UUID,
    db: AsyncSession = Depends(get_db),
    general_read_user: User = Depends(check_permission("kms.general", "read"))
):
    ver = await db.get(KmsArticleVersion, version_id)
    if not ver or ver.article_id != article_id:
        raise HTTPException(status_code=404)
    return ver

@router.post("/articles/{article_id}/versions/{version_id}/restore", response_model=KmsArticleRead)
async def restore_version(
    article_id: UUID, version_id: UUID,
    db: AsyncSession = Depends(get_db),
    general_write_user: User = Depends(check_permission("kms.general", "write")),
    current_user: User = Depends(get_current_user)
):
    article = await db.get(KmsArticle, article_id)
    ver = await db.get(KmsArticleVersion, version_id)
    if not article or not ver or ver.article_id != article_id or article.zone != "general":
        raise HTTPException(status_code=404)

    # Snapshot current
    v_count = (await db.execute(select(func.count(KmsArticleVersion.id)).filter(KmsArticleVersion.article_id == article.id))).scalar()
    snap = KmsArticleVersion(
        article_id=article.id,
        version_number=v_count + 1,
        title=article.title,
        content=article.content,
        tags=article.tags,
        changed_by=current_user.id,
        change_summary=f"Restore from v{ver.version_number}",
        created_at=article.updated_at or article.created_at
    )
    db.add(snap)
    
    article.title = ver.title
    article.content = ver.content
    article.tags = ver.tags
    await db.commit()
    await db.refresh(article)
    article.attachments_count = 0
    return article

# -----------------
# Confirmations
# -----------------
@router.get("/articles/{article_id}/confirmations", response_model=List[KmsReadConfirmationRead])
async def get_confirmations(
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    general_write_user: User = Depends(check_permission("kms.general", "write"))
):
    result = await db.execute(
        select(KmsReadConfirmation, User.full_name)
        .outerjoin(User, User.id == KmsReadConfirmation.user_id)
        .where(KmsReadConfirmation.article_id == article_id)
    )
    res = []
    for c, fname in result.all():
        cdict = KmsReadConfirmationRead.model_validate(c).model_dump()
        cdict['user_name'] = fname
        res.append(cdict)
    return res

@router.post("/articles/{article_id}/confirmations/confirm")
async def confirm_read(
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    conf = (await db.execute(
        select(KmsReadConfirmation)
        .where(KmsReadConfirmation.article_id == article_id, KmsReadConfirmation.user_id == current_user.id)
    )).scalars().first()
    if conf and not conf.confirmed_at:
        conf.confirmed_at = datetime.now(timezone.utc)
        await db.commit()
    return {"ok": True}

@router.get("/articles/{article_id}/my-status", response_model=KmsMyStatus)
async def my_confirmation_status(
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    conf = (await db.execute(
        select(KmsReadConfirmation)
        .where(KmsReadConfirmation.article_id == article_id, KmsReadConfirmation.user_id == current_user.id)
    )).scalars().first()
    if conf and not conf.confirmed_at:
        return {"needs_confirmation": True, "confirmation_id": conf.id}
    return {"needs_confirmation": False, "confirmation_id": None}

# -----------------
# Attachments
# -----------------
@router.post("/articles/{article_id}/attachments", response_model=KmsAttachmentRead, status_code=status.HTTP_201_CREATED)
async def upload_attachment(
    article_id: UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_write_general: bool = Depends(kms_general_access("write"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.deleted_at is not None:
        raise HTTPException(status_code=404)
        
    if article.zone == "personal" and article.owner_id != current_user.id:
        raise HTTPException(status_code=403)
    if article.zone == "general" and not can_write_general:
        raise HTTPException(status_code=403)
        
    file.file.seek(0, 2)
    file_size = file.file.tell()
    file.file.seek(0)
    
    if file_size > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="File too large")
        
    original_filename = file.filename or "unnamed_file"
    stored_filename = f"{uuid.uuid4()}{Path(original_filename).suffix}"
    file_path = UPLOAD_DIR / stored_filename
    
    try:
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    finally:
        file.file.close()
        
    attachment = KmsAttachment(
        article_id=article_id,
        filename=original_filename,
        stored_filename=stored_filename,
        file_size=file_size,
        mime_type=file.content_type or "application/octet-stream",
        uploaded_by=current_user.id
    )
    db.add(attachment)
    await db.commit()
    await db.refresh(attachment)
    return attachment

@router.get("/articles/{article_id}/attachments", response_model=List[KmsAttachmentRead])
async def get_attachments(
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_read_general: bool = Depends(kms_general_access("read"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.deleted_at is not None:
        raise HTTPException(status_code=404)
        
    if article.zone == "personal" and article.owner_id != current_user.id:
        raise HTTPException(status_code=403)
    if article.zone == "general" and not can_read_general:
        raise HTTPException(status_code=403)
        
    return (await db.execute(
        select(KmsAttachment).where(KmsAttachment.article_id == article_id).order_by(desc(KmsAttachment.uploaded_at))
    )).scalars().all()

@router.get("/attachments/{attachment_id}/download")
async def download_attachment(
    attachment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_read_general: bool = Depends(kms_general_access("read"))
):
    att = await db.get(KmsAttachment, attachment_id)
    if not att:
        raise HTTPException(status_code=404)
    article = await db.get(KmsArticle, att.article_id)
    if not article:
        raise HTTPException(status_code=404)
    require_item_access(article, current_user, can_read_general)

    file_path = UPLOAD_DIR / att.stored_filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")
        
    return FileResponse(path=file_path, filename=att.filename, media_type=att.mime_type)

@router.delete("/attachments/{attachment_id}")
async def delete_attachment(
    attachment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    can_write_general: bool = Depends(kms_general_access("write"))
):
    att = await db.get(KmsAttachment, attachment_id)
    if not att:
        raise HTTPException(status_code=404)
        
    article = await db.get(KmsArticle, att.article_id)
    if article.zone == "personal" and article.owner_id != current_user.id:
        raise HTTPException(status_code=403)
    if article.zone == "general" and not can_write_general:
        raise HTTPException(status_code=403)
        
    file_path = UPLOAD_DIR / att.stored_filename
    if file_path.exists():
        os.remove(file_path)
        
    await db.delete(att)
    await db.commit()
    return {"ok": True}
