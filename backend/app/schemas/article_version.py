from pydantic import BaseModel, ConfigDict
from uuid import UUID
from datetime import datetime
from typing import List, Optional

class ArticleVersionBase(BaseModel):
    version_number: int
    title: str
    content: Optional[str] = None
    tags: List[str] = []
    change_summary: Optional[str] = None

class ArticleVersionRead(ArticleVersionBase):
    id: UUID
    article_id: UUID
    created_at: datetime
    created_by: Optional[UUID] = None

    model_config = ConfigDict(from_attributes=True)

class ArticleVersionList(BaseModel):
    id: UUID
    version_number: int
    created_at: datetime
    created_by_name: Optional[str] = None
    change_summary: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)
