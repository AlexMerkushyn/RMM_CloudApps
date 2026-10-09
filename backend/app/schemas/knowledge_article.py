from pydantic import BaseModel, ConfigDict
from typing import Literal, Optional, List
from uuid import UUID
from datetime import datetime

class ArticleBase(BaseModel):
    title: str
    content: Optional[str] = None
    tags: List[str] = []
    is_pinned: Optional[bool] = False
    order: Optional[int] = 0
    folder_id: Optional[UUID] = None
    related_article_ids: Optional[List[UUID]] = []

class ArticleCreate(ArticleBase):
    is_procedure: Optional[bool] = False          # needs portfolio.procedures (routers/knowledge.py)

class ArticleUpdate(ArticleBase):
    title: Optional[str] = None
    content: Optional[str] = None
    tags: Optional[List[str]] = None
    is_pinned: Optional[bool] = None
    order: Optional[int] = None
    folder_id: Optional[UUID] = None
    change_summary: Optional[str] = None
    related_article_ids: Optional[List[UUID]] = None

class ArticleShort(BaseModel):
    id: UUID
    title: str
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)

class ArticlePreview(BaseModel):
    id: UUID
    title: str
    updated_at: datetime
    summary: str

class ArticleRead(ArticleBase):
    id: UUID
    company_id: UUID
    attachments_count: int = 0
    created_at: datetime
    updated_at: Optional[datetime] = None
    related_articles: List[ArticleShort] = []
    is_procedure: bool = False
    updated_by: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class ArticleImportResponse(ArticleRead):
    images_count: int
    warnings: List[str] = []

class BatchExportRequest(BaseModel):
    article_ids: List[UUID]
    format: str = "word"  # "word" or "pdf"

class ArticleOrderUpdate(BaseModel):
    article_id: UUID
    order: int

class ArticleSearchResult(ArticleRead):
    company_name: str

# Folder Schemas
FOLDER_COLORS = ("blue", "violet", "teal", "green", "amber", "orange", "rose", "slate")
FolderColor = Optional[Literal["blue", "violet", "teal", "green", "amber", "orange", "rose", "slate"]]


class FolderBase(BaseModel):
    name: str
    parent_id: Optional[UUID] = None
    is_pinned: Optional[bool] = False
    order: Optional[int] = 0
    color: FolderColor = None

class FolderCreate(FolderBase):
    pass

class FolderUpdate(FolderBase):
    name: Optional[str] = None
    parent_id: Optional[UUID] = None
    is_pinned: Optional[bool] = None
    order: Optional[int] = None
    color: FolderColor = None

class FolderRead(FolderBase):
    id: UUID
    company_id: UUID
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class KBTreeResponse(BaseModel):
    folders: List[FolderRead]
    articles: List[ArticleRead]

class KBItemOrderUpdate(BaseModel):
    id: UUID
    item_type: str # "article" or "folder"
    order: int
    parent_id: Optional[UUID] = None
    is_pinned: Optional[bool] = False
