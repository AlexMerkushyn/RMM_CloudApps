from pydantic import BaseModel, ConfigDict
from typing import Optional, List
from uuid import UUID
from datetime import datetime

class ArticleBase(BaseModel):
    title: str
    content: Optional[str] = None
    tags: List[str] = []
    is_pinned: Optional[bool] = False
    order: Optional[int] = 0

class ArticleCreate(ArticleBase):
    pass

class ArticleUpdate(ArticleBase):
    title: Optional[str] = None
    content: Optional[str] = None
    tags: Optional[List[str]] = None
    is_pinned: Optional[bool] = None
    order: Optional[int] = None
    change_summary: Optional[str] = None

class ArticleRead(ArticleBase):
    id: UUID
    company_id: UUID
    attachments_count: int = 0
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class ArticleImportResponse(ArticleRead):
    images_count: int

class BatchExportRequest(BaseModel):
    article_ids: List[UUID]
    format: str = "word"  # "word" or "pdf"

class ArticleOrderUpdate(BaseModel):
    article_id: UUID
    order: int

class ArticleSearchResult(ArticleRead):
    company_name: str
