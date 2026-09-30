from pydantic import BaseModel, ConfigDict
from typing import List, Optional, Any
from app.schemas.knowledge_article import FolderColor
from uuid import UUID
from datetime import datetime

class KmsFolderBase(BaseModel):
    name: str
    zone: str
    parent_id: Optional[UUID] = None
    order: int = 0
    is_pinned: bool = False
    color: FolderColor = None

class KmsFolderCreate(KmsFolderBase):
    pass

class KmsFolderUpdate(BaseModel):
    name: Optional[str] = None
    parent_id: Optional[UUID] = None
    order: Optional[int] = None
    is_pinned: Optional[bool] = None
    color: FolderColor = None

class KmsFolderRead(KmsFolderBase):
    id: UUID
    owner_id: Optional[UUID] = None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)

class KmsArticleBase(BaseModel):
    title: str
    content: Optional[str] = None
    tags: List[str] = []
    is_pinned: bool = False
    order: int = 0
    folder_id: Optional[UUID] = None
    requires_read_confirmation: bool = False

class KmsArticleCreate(KmsArticleBase):
    zone: str
    assignees: Optional[List[UUID]] = None

class KmsArticleUpdate(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    tags: Optional[List[str]] = None
    is_pinned: Optional[bool] = None
    order: Optional[int] = None
    folder_id: Optional[UUID] = None
    requires_read_confirmation: Optional[bool] = None
    change_summary: Optional[str] = None
    assignees: Optional[List[UUID]] = None

class KmsArticleShort(BaseModel):
    id: UUID
    title: str
    zone: str
    # folder_id was missing: the article list of a folder was always empty in the UI
    folder_id: Optional[UUID] = None
    tags: Optional[List[str]] = None
    is_pinned: bool
    order: int
    updated_at: Optional[datetime] = None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)

class KmsArticleRead(KmsArticleBase):
    id: UUID
    zone: str
    owner_id: Optional[UUID] = None
    created_by: Optional[UUID] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    deleted_at: Optional[datetime] = None
    attachments_count: int = 0
    model_config = ConfigDict(from_attributes=True)

class KmsArticleVersionRead(BaseModel):
    id: UUID
    version_number: int
    title: str
    content: Optional[str] = None
    tags: List[str] = []
    created_at: datetime
    changed_by: Optional[UUID] = None
    change_summary: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)

class KmsArticleVersionList(BaseModel):
    id: UUID
    version_number: int
    created_at: datetime
    created_by_name: str
    change_summary: Optional[str] = None

class KmsAttachmentRead(BaseModel):
    id: UUID
    article_id: UUID
    filename: str
    file_size: int
    mime_type: str
    uploaded_at: datetime
    uploaded_by: Optional[UUID] = None
    model_config = ConfigDict(from_attributes=True)

class KmsReadConfirmationRead(BaseModel):
    id: UUID
    user_id: UUID
    user_name: Optional[str] = None
    assigned_at: datetime
    confirmed_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)

class KmsMyStatus(BaseModel):
    needs_confirmation: bool
    confirmation_id: Optional[UUID] = None

class KmsTreeResponse(BaseModel):
    folders: List[KmsFolderRead]
    articles: List[KmsArticleShort]

class KmsItemOrderUpdate(BaseModel):
    id: UUID
    item_type: str # 'article' or 'folder'
    order: int
    parent_id: Optional[UUID] = None
    is_pinned: bool = False
