from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import desc, select
from typing import List
from uuid import UUID
import shutil
import os
from datetime import datetime, timezone
import uuid

from app.db.session import get_db
from app.models.knowledge_article import KnowledgeArticle
from app.schemas.knowledge_article import ArticleCreate, ArticleRead, ArticleUpdate
from app.models.company import Company
from app.schemas.knowledge_article import ArticleSearchResult
from sqlalchemy import or_
from app.dependencies import get_current_privileged_user
from app.models.user import User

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
    
    query = select(KnowledgeArticle, Company.name.label("company_name"))\
        .join(Company, KnowledgeArticle.company_id == Company.id)\
        .filter(
            or_(
                KnowledgeArticle.title.ilike(f"%{q}%"),
                KnowledgeArticle.content.ilike(f"%{q}%"),
                # For tags (JSONB list), basic text search might need casting or specific operators. 
                # For simplicity in this quick implementation, sticking to text fields or checking plain text representation if supported, 
                # but pure text search on JSONB might be Postgres specific.
                # Let's start with Title/Content search which is most important.
            )
        )\
        .order_by(desc(KnowledgeArticle.updated_at))\
        .limit(50)

    result = await db.execute(query)
    
    # map result (Row) to Schema
    # result.all() returns list of Rows. Each row has (KnowledgeArticle, company_name)
    rows = result.all()
    
    response = []
    for row in rows:
        article = row[0]
        c_name = row[1]
        # Pydantic create. Convert SQLAlchemy model to dict and add company_name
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
        .order_by(desc(KnowledgeArticle.updated_at))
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
    
    update_data = article_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(db_article, key, value)
    
    await db.commit()
    await db.refresh(db_article)
    return db_article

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
