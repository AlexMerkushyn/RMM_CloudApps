from pydantic import BaseModel, ConfigDict
from typing import Optional, List
from uuid import UUID
from datetime import datetime

class ArticleBase(BaseModel):
    title: str
    content: Optional[str] = None
    tags: List[str] = []

class ArticleCreate(ArticleBase):
    pass

class ArticleUpdate(ArticleBase):
    title: Optional[str] = None
    content: Optional[str] = None
    tags: Optional[List[str]] = None

class ArticleRead(ArticleBase):
    id: UUID
    company_id: UUID
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class ArticleSearchResult(ArticleRead):
    company_name: str
