from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
from uuid import UUID
import uuid
import os
import shutil
from pathlib import Path
from datetime import datetime

from app.db.session import get_db
from app.dependencies import check_permission
from app.models.user import User
from app.models.article_attachment import ArticleAttachment
from app.models.knowledge_article import KnowledgeArticle
from pydantic import BaseModel


# Pydantic Schemas
class AttachmentResponse(BaseModel):
    id: UUID
    article_id: UUID
    filename: str
    file_size: int
    mime_type: str
    uploaded_at: datetime
    uploaded_by: UUID | None = None

    class Config:
        from_attributes = True


router = APIRouter()

# Configuration
UPLOAD_DIR = Path("data/uploads/attachments")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_FILE_SIZE = 600 * 1024 * 1024  # 600 MB


@router.post("/articles/{article_id}/attachments", response_model=AttachmentResponse, status_code=status.HTTP_201_CREATED)
async def upload_attachment(
    article_id: UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.kb", "write"))
):
    """Upload a file attachment to an article"""
    result = await db.execute(select(KnowledgeArticle).where(KnowledgeArticle.id == article_id))
    article = result.scalars().first()
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    from app.routers.knowledge import guard_procedure
    guard_procedure(current_user, article)          # «נהלי החברה»: files of a procedure need its permission
    
    file.file.seek(0, 2)
    file_size = file.file.tell()
    file.file.seek(0)
    
    if file_size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File size exceeds maximum allowed size of {MAX_FILE_SIZE / 1024 / 1024} MB"
        )
    
    original_filename = file.filename or "unnamed_file"
    file_ext = Path(original_filename).suffix
    stored_filename = f"{uuid.uuid4()}{file_ext}"
    file_path = UPLOAD_DIR / stored_filename
    
    try:
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not save file: {str(e)}")
    finally:
        file.file.close()
    
    try:
        attachment = ArticleAttachment(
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
    except Exception as db_err:
        if file_path.exists():
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=f"Database error: {str(db_err)}")


@router.get("/articles/{article_id}/attachments", response_model=List[AttachmentResponse])
async def get_article_attachments(
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.kb", "read"))
):
    """Get all attachments for an article"""
    result = await db.execute(
        select(ArticleAttachment)
        .where(ArticleAttachment.article_id == article_id)
        .order_by(ArticleAttachment.uploaded_at.desc())
    )
    attachments = result.scalars().all()
    return attachments


@router.get("/attachments/{attachment_id}/download")
async def download_attachment(
    attachment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.kb", "read"))
):
    """Download an attachment file"""
    result = await db.execute(
        select(ArticleAttachment).where(ArticleAttachment.id == attachment_id)
    )
    attachment = result.scalars().first()
    
    if not attachment:
        raise HTTPException(status_code=404, detail="Attachment not found")
    
    file_path = UPLOAD_DIR / attachment.stored_filename
    
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")
    
    return FileResponse(
        path=file_path,
        filename=attachment.filename,
        media_type=attachment.mime_type
    )


@router.delete("/attachments/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_attachment(
    attachment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.kb", "write"))
):
    """Delete an attachment"""
    result = await db.execute(
        select(ArticleAttachment).where(ArticleAttachment.id == attachment_id)
    )
    attachment = result.scalars().first()
    
    if not attachment:
        raise HTTPException(status_code=404, detail="Attachment not found")
    from app.routers.knowledge import guard_procedure
    guard_procedure(current_user, await db.get(KnowledgeArticle, attachment.article_id))
    
    file_path = UPLOAD_DIR / attachment.stored_filename
    if file_path.exists():
        try:
            os.remove(file_path)
        except Exception as e:
            print(f"Error deleting file {file_path}: {e}")
    
    await db.delete(attachment)
    await db.commit()
    
    return None
