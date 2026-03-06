from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import desc, select
from typing import List
from uuid import UUID
import shutil
import os
import json
from datetime import datetime, timezone
import uuid

from app.db.session import get_db
from app.models.knowledge_article import KnowledgeArticle
from app.schemas.knowledge_article import ArticleCreate, ArticleRead, ArticleUpdate, ArticleImportResponse, BatchExportRequest, ArticleOrderUpdate
from app.models.company import Company
from app.schemas.knowledge_article import ArticleSearchResult
from sqlalchemy import or_
from app.utils import knowledge_utils
from app.models.article_version import ArticleVersion
from app.schemas.article_version import ArticleVersionRead, ArticleVersionList
from sqlalchemy import func
from app.models.user import User
from app.dependencies import get_current_privileged_user

router = APIRouter()

UPLOAD_DIR = "data/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

@router.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_privileged_user)
):
    # Validate file type
    if not file.content_type.startswith(('image/', 'video/')):
        raise HTTPException(status_code=400, detail="Only image and video files are allowed.")
    try:
        # Generate safe filename
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        filename = f"{timestamp}_{file.filename}"
        file_path = os.path.join(UPLOAD_DIR, filename)
        
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
            
        # Return relative URL/path for frontend to use
        # Assuming we will serve /static/ from data/uploads
        return {"url": f"/static/{filename}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not upload file: {str(e)}")



@router.get("/search", response_model=List[ArticleSearchResult])
async def search_articles(q: str, db: AsyncSession = Depends(get_db)):
    if not q:
        return []
    
    # Advanced search using search_vector (GIN index)
    # We append ':*' to each word in the query for prefix matching
    # and use 'to_tsquery' with 'simple' configuration
    search_q = " & ".join(f"{word}:*" for word in q.split() if word)
    search_query = func.to_tsquery('simple', search_q)
    
    query = select(
        KnowledgeArticle, 
        Company.name.label("company_name"),
        func.ts_rank(KnowledgeArticle.search_vector, search_query).label("rank")
    )\
    .join(Company, KnowledgeArticle.company_id == Company.id)\
    .filter(KnowledgeArticle.search_vector.bool_op("@@")(search_query))\
    .order_by(desc("rank"))\
    .limit(50)

    result = await db.execute(query)
    rows = result.all()
    
    response = []
    for row in rows:
        article = row[0]
        c_name = row[1]
        article_dict = {
            "id": article.id,
            "company_id": article.company_id,
            "title": article.title,
            "content": article.content,
            "tags": article.tags,
            "created_at": article.created_at,
            "updated_at": article.updated_at,
            "company_name": c_name
        }
        response.append(article_dict)
        
    return response

@router.get("/companies/{company_id}/articles", response_model=List[ArticleRead])
async def get_articles(company_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(KnowledgeArticle)
        .filter(KnowledgeArticle.company_id == company_id)
        .order_by(
            desc(KnowledgeArticle.is_pinned),
            KnowledgeArticle.order,
            desc(KnowledgeArticle.updated_at)
        )
    )
    return result.scalars().all()

@router.post("/companies/{company_id}/articles", response_model=ArticleRead)
async def create_article(
    company_id: UUID, 
    article: ArticleCreate, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_privileged_user)
):
    new_id = uuid.uuid4()
    db_article = KnowledgeArticle(
        id=new_id,
        **article.model_dump(), 
        company_id=company_id,
        created_at=datetime.now(timezone.utc)
    )
    db.add(db_article)
    await db.commit()
    await db.refresh(db_article)
    return db_article

@router.put("/companies/{company_id}/articles/reorder")
async def reorder_articles(
    company_id: UUID,
    updates: List[ArticleOrderUpdate],
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_privileged_user)
):
    # Fetch all articles to ensure they belong to the company
    article_ids = [u.article_id for u in updates]
    result = await db.execute(
        select(KnowledgeArticle)
        .filter(
            KnowledgeArticle.company_id == company_id,
            KnowledgeArticle.id.in_(article_ids)
        )
    )
    articles_db = {a.id: a for a in result.scalars().all()}
    
    for update in updates:
        if update.article_id in articles_db:
            articles_db[update.article_id].order = update.order
            
    await db.commit()
    return {"ok": True}

@router.get("/companies/{company_id}/articles/{article_id}", response_model=ArticleRead)
async def get_article(company_id: UUID, article_id: UUID, db: AsyncSession = Depends(get_db)):
    db_article = await db.get(KnowledgeArticle, article_id)
    if not db_article or db_article.company_id != company_id:
        raise HTTPException(status_code=404, detail="Article not found")
    return db_article

@router.put("/companies/{company_id}/articles/{article_id}", response_model=ArticleRead)
async def update_article(
    company_id: UUID, 
    article_id: UUID, 
    article_update: ArticleUpdate, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_privileged_user)
):
    db_article = await db.get(KnowledgeArticle, article_id)
    if not db_article or db_article.company_id != company_id:
        raise HTTPException(status_code=404, detail="Article not found")
    
    # Create a version before updating
    # 1. Get current max version number
    version_count_result = await db.execute(
        select(func.count(ArticleVersion.id)).filter(ArticleVersion.article_id == article_id)
    )
    next_version = version_count_result.scalar() + 1
    
    # 2. Save current state as version
    version = ArticleVersion(
        id=uuid.uuid4(),
        article_id=db_article.id,
        version_number=next_version,
        title=db_article.title,
        content=db_article.content,
        tags=db_article.tags,
        created_at=db_article.updated_at or db_article.created_at,
        created_by=current_user.id,
        change_summary=article_update.change_summary if hasattr(article_update, 'change_summary') else "Update"
    )
    db.add(version)
    
    update_data = article_update.model_dump(exclude_unset=True)
    if 'change_summary' in update_data:
        del update_data['change_summary']
        
    for key, value in update_data.items():
        setattr(db_article, key, value)
    
    await db.commit()
    await db.refresh(db_article)
    return db_article

@router.get("/companies/{company_id}/articles/{article_id}/versions", response_model=List[ArticleVersionList])
async def get_article_versions(
    company_id: UUID,
    article_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_privileged_user)
):
    # Verify article belongs to company
    article = await db.get(KnowledgeArticle, article_id)
    if not article or article.company_id != company_id:
        raise HTTPException(status_code=404, detail="Article not found")

    result = await db.execute(
        select(ArticleVersion, User.full_name.label("created_by_name"))
        .join(User, ArticleVersion.created_by == User.id, isouter=True)
        .filter(ArticleVersion.article_id == article_id)
        .order_by(desc(ArticleVersion.version_number))
    )
    
    versions = []
    for row in result.all():
        ver = row[0]
        creator = row[1]
        versions.append({
            "id": ver.id,
            "version_number": ver.version_number,
            "created_at": ver.created_at,
            "created_by_name": creator or "Unknown",
            "change_summary": ver.change_summary
        })
    return versions

@router.get("/companies/{company_id}/articles/{article_id}/versions/{version_id}", response_model=ArticleVersionRead)
async def get_article_version(
    company_id: UUID,
    article_id: UUID,
    version_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_privileged_user)
):
    version = await db.get(ArticleVersion, version_id)
    if not version or version.article_id != article_id:
        raise HTTPException(status_code=404, detail="Version not found")
    
    # Check company ownership
    article = await db.get(KnowledgeArticle, article_id)
    if not article or article.company_id != company_id:
        raise HTTPException(status_code=404, detail="Article not found")
        
    return version

@router.post("/companies/{company_id}/articles/{article_id}/versions/{version_id}/restore", response_model=ArticleRead)
async def restore_article_version(
    company_id: UUID,
    article_id: UUID,
    version_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_privileged_user)
):
    version = await db.get(ArticleVersion, version_id)
    if not version or version.article_id != article_id:
        raise HTTPException(status_code=404, detail="Version not found")
    
    article = await db.get(KnowledgeArticle, article_id)
    if not article or article.company_id != company_id:
        raise HTTPException(status_code=404, detail="Article not found")

    # Create a version of the CURRENT state before restoring
    version_count_result = await db.execute(
        select(func.count(ArticleVersion.id)).filter(ArticleVersion.article_id == article_id)
    )
    next_num = version_count_result.scalar() + 1
    
    current_state_ver = ArticleVersion(
        id=uuid.uuid4(),
        article_id=article.id,
        version_number=next_num,
        title=article.title,
        content=article.content,
        tags=article.tags,
        created_at=article.updated_at or article.created_at,
        created_by=current_user.id,
        change_summary=f"Snapshot before restore to v{version.version_number}"
    )
    db.add(current_state_ver)

    # Restore values
    article.title = version.title
    article.content = version.content
    article.tags = version.tags
    
    await db.commit()
    await db.refresh(article)
    return article

@router.delete("/companies/{company_id}/articles/{article_id}")
async def delete_article(
    company_id: UUID, 
    article_id: UUID, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_privileged_user)
):
    db_article = await db.get(KnowledgeArticle, article_id)
    if not db_article or db_article.company_id != company_id:
        raise HTTPException(status_code=404, detail="Article not found")
    
    await db.delete(db_article)
    await db.commit()
    return {"ok": True}

@router.get("/companies/{company_id}/articles/{article_id}/export")
async def export_article(
    company_id: UUID,
    article_id: UUID,
    format: str, # "word" or "pdf"
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_privileged_user)
):
    db_article = await db.get(KnowledgeArticle, article_id)
    if not db_article or db_article.company_id != company_id:
        raise HTTPException(status_code=404, detail="Article not found")
    
    if format == "word":
        file_stream = knowledge_utils.export_to_docx(db_article.title, db_article.content)
        filename = f"{db_article.title}.docx"
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif format == "pdf":
        file_stream = knowledge_utils.export_to_pdf(db_article.title, db_article.content)
        filename = f"{db_article.title}.pdf"
        media_type = "application/pdf"
    else:
        raise HTTPException(status_code=400, detail="Invalid format. Use 'word' or 'pdf'.")
    
    return StreamingResponse(
        file_stream,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@router.post("/companies/{company_id}/articles/batch-export")
async def batch_export_articles(
    company_id: UUID,
    request: BatchExportRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_privileged_user)
):
    # Fetch articles
    query = select(KnowledgeArticle).filter(
        KnowledgeArticle.company_id == company_id,
        KnowledgeArticle.id.in_(request.article_ids)
    )
    result = await db.execute(query)
    articles = result.scalars().all()
    
    if not articles:
        raise HTTPException(status_code=404, detail="No articles found to export")
    
    articles_data = []
    for article in articles:
        articles_data.append({
            "title": article.title,
            "content": article.content,
            "format": request.format
        })
    
    zip_stream = knowledge_utils.create_batch_export_zip(articles_data)
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    zip_filename = f"kb_export_{timestamp}.zip"
    
    return StreamingResponse(
        zip_stream,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={zip_filename}"}
    )

@router.post("/companies/{company_id}/articles/import", response_model=ArticleImportResponse)
async def import_article_endpoint(
    company_id: UUID,
    format: str, # "word" or "pdf"
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_privileged_user)
):
    content = await file.read()
    images_count = 0
    
    try:
        if format == "word":
            suggested_title, html_content, images_count = knowledge_utils.import_from_docx(content, UPLOAD_DIR)
        elif format == "pdf":
            suggested_title, html_content, images_count = knowledge_utils.import_from_pdf(content, UPLOAD_DIR)
        else:
            raise HTTPException(status_code=400, detail="Invalid format. Use 'word' or 'pdf'.")
            
        # Use filename as title, strip extension
        article_title = os.path.splitext(file.filename)[0] if file.filename else suggested_title
        
        # Create a new article with the imported content
        new_id = uuid.uuid4()
        db_article = KnowledgeArticle(
            id=new_id,
            company_id=company_id,
            title=article_title,
            content=html_content,
            tags=["imported"],
            created_at=datetime.now(timezone.utc)
        )
        db.add(db_article)
        await db.commit()
        await db.refresh(db_article)
        
        # Add property to match ArticleImportResponse
        db_article.images_count = images_count
        return db_article
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Import failed: {str(e)}")
