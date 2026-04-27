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
from app.dependencies import get_current_user, check_permission, check_kms_enabled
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

import bleach
ALLOWED_TAGS = ['b', 'i', 'u', 'em', 'strong', 'a', 'p', 'div', 'span', 'br', 'hr', 'ul', 'ol', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'img', 'code', 'pre', 'blockquote']
ALLOWED_ATTRS = {
    '*': ['class', 'style', 'dir', 'align'],
    'a': ['href', 'title', 'target', 'class', 'data-id'],
    'img': ['src', 'alt', 'width', 'height']
}

def sanitize_html(html_str: str) -> str:
    if not html_str: return ""
    return bleach.clean(html_str, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS, strip=True)

# -----------------
# Helper functions
# -----------------
async def _check_zone_read(zone: str, current_user: User, db: AsyncSession, request_check=None):
    if zone == "personal":
        return True
    elif zone == "general":
        # We need to call the dependency manually since it returns an async func
        # Actually it's easier to just use the logic from check_permission
        # But wait, check_permission is a dependency that returns a callable.
        # Instead of doing that, we can just rely on the router endpoints.
        pass

def require_general_read(current_user: User = Depends(check_permission("internal_kms", "read"))):
    return current_user

def require_general_write(current_user: User = Depends(check_permission("internal_kms", "write"))):
    return current_user

async def verify_zone_access(zone: str, action: str, current_user: User, request_user_from_dep: Optional[User] = None):
    """
    If zone is 'personal', check is implicit (handled in query by owner_id).
    If zone is 'general', require request_user_from_dep (which is the output of check_permission)
    """
    if zone == "general" and request_user_from_dep is None:
        raise HTTPException(status_code=403, detail="General zone requires specific permissions")
    return True


# -----------------
# Folders API
# -----------------

@router.get("/folders", response_model=List[KmsFolderRead])
async def get_folders(
    zone: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    general_read_user: Optional[User] = Depends(check_permission("internal_kms", "read"))
):
    if zone == "general" and general_read_user is None:
        pass # The dependency already raises 403 if no read permission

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
    general_write_user: Optional[User] = Depends(check_permission("internal_kms", "write"))
):
    if folder.zone == "general" and general_write_user is None:
         pass # Dependency raises 403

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
    general_write_user: Optional[User] = Depends(check_permission("internal_kms", "write"))
):
    folder = await db.get(KmsFolder, folder_id)
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")
        
    if folder.zone == "personal" and folder.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    if folder.zone == "general" and general_write_user is None:
        raise HTTPException(status_code=403, detail="Access denied")

    update_data = folder_update.model_dump(exclude_unset=True)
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
    general_write_user: Optional[User] = Depends(check_permission("internal_kms", "write"))
):
    folder = await db.get(KmsFolder, folder_id)
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")
        
    if folder.zone == "personal" and folder.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    if folder.zone == "general" and general_write_user is None:
        raise HTTPException(status_code=403, detail="Access denied")

    # If general zone, articles inside should be soft-deleted. Personal zone = hard delete.
    if folder.zone == "general":
        await db.execute(update(KmsArticle).where(KmsArticle.folder_id == folder_id).values(deleted_at=datetime.now(timezone.utc)))
    else:
        # Personal zone articles are hard deleted via DB cascade ideally or here
        await db.execute(select(KmsArticle).where(KmsArticle.folder_id == folder_id)) # CASCADE takes care of it if set, but folder_id is SET NULL in model
        # We must explicitly delete them
        await db.execute(KmsArticle.__table__.delete().where(KmsArticle.folder_id == folder_id))

    await db.delete(folder)
    await db.commit()
    return {"ok": True}


# -----------------
# Articles API
# -----------------

@router.get("/tree", response_model=KmsTreeResponse)
async def get_tree(
    zone: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    general_read_user: Optional[User] = Depends(check_permission("internal_kms", "read"))
):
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
    general_write_user: Optional[User] = Depends(check_permission("internal_kms", "write"))
):
    if zone == "general" and general_write_user is None:
        raise HTTPException(status_code=403, detail="Write permission required")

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
    general_write_user: Optional[User] = Depends(check_permission("internal_kms", "write"))
):
    if article.zone == "general" and general_write_user is None:
        raise HTTPException(status_code=403, detail="Write permission required")
        
    db_article = KmsArticle(
        id=uuid.uuid4(),
        zone=article.zone,
        owner_id=current_user.id if article.zone == "personal" else None,
        created_by=current_user.id,
        title=article.title,
        content=sanitize_html(article.content) if article.content else None,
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
    general_read_user: Optional[User] = Depends(check_permission("internal_kms", "read"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Article not found")
        
    if article.zone == "personal" and article.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    if article.zone == "general" and general_read_user is None:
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
    general_write_user: Optional[User] = Depends(check_permission("internal_kms", "write"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Article not found")
        
    if article.zone == "personal" and article.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    if article.zone == "general" and general_write_user is None:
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
    if 'content' in data:
        data['content'] = sanitize_html(data['content'])
        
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
    general_write_user: Optional[User] = Depends(check_permission("internal_kms", "write"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Article not found")
        
    if article.zone == "personal" and article.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    if article.zone == "general" and general_write_user is None:
        raise HTTPException(status_code=403, detail="Access denied")
        
    if article.zone == "general":
        article.deleted_at = datetime.now(timezone.utc)
        await db.commit()
    else:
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
    general_read_user: Optional[User] = Depends(check_permission("internal_kms", "read"))
):
    if not q:
        return []
    if zone == "general" and general_read_user is None:
        return [] # Safe return or exception? Dependency raises 403 anyway normally, but we made it Optional for the sake of personal logic.
                  # Actually since check_permission raises HTTPException, the endpoint won't be reached if no access!
                  # Wait, Dependency injected with Depends() will raise HTTP exception directly.
                  
    search_q = " & ".join(f"{word}:*" for word in q.split() if word)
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
    general_write_user: User = Depends(check_permission("internal_kms", "write"))
):
    query = select(KmsArticle).where(KmsArticle.zone == "general", KmsArticle.deleted_at.is_not(None)).order_by(desc(KmsArticle.deleted_at))
    return (await db.execute(query)).scalars().all()

@router.post("/trash/{article_id}/restore", response_model=KmsArticleRead)
async def restore_trash(
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    general_write_user: User = Depends(check_permission("internal_kms", "write"))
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
    general_write_user: User = Depends(check_permission("internal_kms", "write"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.zone != "general" or article.deleted_at is None:
        raise HTTPException(status_code=404)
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
    general_read_user: User = Depends(check_permission("internal_kms", "read"))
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
    general_read_user: User = Depends(check_permission("internal_kms", "read"))
):
    ver = await db.get(KmsArticleVersion, version_id)
    if not ver or ver.article_id != article_id:
        raise HTTPException(status_code=404)
    return ver

@router.post("/articles/{article_id}/versions/{version_id}/restore", response_model=KmsArticleRead)
async def restore_version(
    article_id: UUID, version_id: UUID,
    db: AsyncSession = Depends(get_db),
    general_write_user: User = Depends(check_permission("internal_kms", "write")),
    current_user: User = Depends(get_current_user)
):
    article = await db.get(KmsArticle, article_id)
    ver = await db.get(KmsArticleVersion, version_id)
    if not article or not ver or ver.article_id != article_id:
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
    general_write_user: User = Depends(check_permission("internal_kms", "write"))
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
    general_write_user: Optional[User] = Depends(check_permission("internal_kms", "write"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.deleted_at is not None:
        raise HTTPException(status_code=404)
        
    if article.zone == "personal" and article.owner_id != current_user.id:
        raise HTTPException(status_code=403)
    if article.zone == "general" and general_write_user is None:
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
    general_read_user: Optional[User] = Depends(check_permission("internal_kms", "read"))
):
    article = await db.get(KmsArticle, article_id)
    if not article or article.deleted_at is not None:
        raise HTTPException(status_code=404)
        
    if article.zone == "personal" and article.owner_id != current_user.id:
        raise HTTPException(status_code=403)
    if article.zone == "general" and general_read_user is None:
        raise HTTPException(status_code=403)
        
    return (await db.execute(
        select(KmsAttachment).where(KmsAttachment.article_id == article_id).order_by(desc(KmsAttachment.uploaded_at))
    )).scalars().all()

@router.get("/attachments/{attachment_id}/download")
async def download_attachment(
    attachment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    att = await db.get(KmsAttachment, attachment_id)
    if not att:
        raise HTTPException(status_code=404)
        
    file_path = UPLOAD_DIR / att.stored_filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")
        
    return FileResponse(path=file_path, filename=att.filename, media_type=att.mime_type)

@router.delete("/attachments/{attachment_id}")
async def delete_attachment(
    attachment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    general_write_user: Optional[User] = Depends(check_permission("internal_kms", "write"))
):
    att = await db.get(KmsAttachment, attachment_id)
    if not att:
        raise HTTPException(status_code=404)
        
    article = await db.get(KmsArticle, att.article_id)
    if article.zone == "personal" and article.owner_id != current_user.id:
        raise HTTPException(status_code=403)
    if article.zone == "general" and general_write_user is None:
        raise HTTPException(status_code=403)
        
    file_path = UPLOAD_DIR / att.stored_filename
    if file_path.exists():
        os.remove(file_path)
        
    await db.delete(att)
    await db.commit()
    return {"ok": True}
