"""Schemas of the internal knowledge base «מאגר מידע פנימי» (routers/internal_kms.py, docs/INTERNAL_KMS.md)."""
from datetime import date, datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.knowledge_article import FolderColor

KINDS = ("article", "howto", "script", "code")


def _title(v):
    if v is None:
        return v
    v = str(v).strip()
    if not v:
        raise ValueError("כותרת חובה")
    return v[:300]


class KmsFolderBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    zone: str
    parent_id: Optional[UUID] = None
    order: int = 0
    is_pinned: bool = False
    color: FolderColor = None

    _n = field_validator("name")(_title)


class KmsFolderCreate(KmsFolderBase):
    pass


class KmsFolderUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=200)
    parent_id: Optional[UUID] = None
    order: Optional[int] = None
    is_pinned: Optional[bool] = None
    color: FolderColor = None

    _n = field_validator("name")(_title)


class KmsFolderRead(BaseModel):
    id: UUID
    name: str
    zone: str
    parent_id: Optional[UUID] = None
    order: int = 0
    is_pinned: bool = False
    color: Optional[str] = None
    owner_id: Optional[UUID] = None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class KmsArticleBase(BaseModel):
    title: str = Field(..., max_length=300)
    content: Optional[str] = None
    tags: List[str] = []
    is_pinned: bool = False
    order: int = 0
    folder_id: Optional[UUID] = None
    requires_read_confirmation: bool = False
    confirm_due_at: Optional[date] = None
    confirm_quiz: Optional[List[dict]] = None      # routers/internal_kms.normalize_quiz
    kind: str = "article"
    language: Optional[str] = Field(None, max_length=30)

    _t = field_validator("title")(_title)

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        return v if v in KINDS else "article"


class KmsArticleCreate(KmsArticleBase):
    zone: str
    assignees: Optional[List[UUID]] = None


class KmsArticleUpdate(BaseModel):
    title: Optional[str] = Field(None, max_length=300)
    content: Optional[str] = None
    tags: Optional[List[str]] = None
    is_pinned: Optional[bool] = None
    order: Optional[int] = None
    folder_id: Optional[UUID] = None
    requires_read_confirmation: Optional[bool] = None
    confirm_due_at: Optional[date] = None
    confirm_quiz: Optional[List[dict]] = None
    kind: Optional[str] = None
    language: Optional[str] = Field(None, max_length=30)
    change_summary: Optional[str] = Field(None, max_length=300)
    assignees: Optional[List[UUID]] = None     # None = keep; a list = exactly these users (confirmed ones keep their date)
    reconfirm: bool = False                    # ask everyone to confirm again (the content changed meaningfully)

    _t = field_validator("title")(_title)

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        return v if v is None or v in KINDS else "article"


class KmsArticleShort(BaseModel):
    id: UUID
    title: str
    zone: str
    folder_id: Optional[UUID] = None
    tags: Optional[List[str]] = None
    is_pinned: bool = False
    order: int = 0
    kind: str = "article"
    language: Optional[str] = None
    requires_read_confirmation: bool = False
    confirm_due_at: Optional[date] = None
    updated_at: Optional[datetime] = None
    created_at: datetime
    deleted_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class KmsPromotionState(BaseModel):
    id: UUID
    status: str
    requested_at: datetime
    decided_at: Optional[datetime] = None
    decision_note: Optional[str] = None
    decided_by_name: Optional[str] = None
    result_article_id: Optional[UUID] = None


class KmsArticleRead(KmsArticleShort):
    content: Optional[str] = None
    confirm_quiz: Optional[List[dict]] = None          # without «correct» for those who answer it
    owner_id: Optional[UUID] = None
    created_by: Optional[UUID] = None
    created_by_name: Optional[str] = None
    updated_by_name: Optional[str] = None
    origin_article_id: Optional[UUID] = None
    attachments_count: int = 0
    is_favorite: bool = False
    promotion: Optional[KmsPromotionState] = None     # the latest request of a personal article (owner / approver)
    can_edit: bool = False


class KmsArticleVersionRead(BaseModel):
    id: UUID
    version_number: int
    title: str
    content: Optional[str] = None
    tags: Optional[List[str]] = []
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
    status: str = "pending"
    comment: Optional[str] = None
    responded_at: Optional[datetime] = None
    reminded_at: Optional[datetime] = None
    quiz_attempts: int = 0
    model_config = ConfigDict(from_attributes=True)


class KmsMyStatus(BaseModel):
    needs_confirmation: bool                  # asked and not confirmed yet (pending or a question)
    confirmation_id: Optional[UUID] = None
    status: Optional[str] = None
    comment: Optional[str] = None
    due: Optional[date] = None


class KmsConfirmIn(BaseModel):
    status: str = "confirmed"                 # confirmed | question
    comment: Optional[str] = Field(None, max_length=2000)
    answers: Optional[List[int]] = None       # the quiz: the chosen option of every question (when the article has one)


class KmsConfirmRequestRow(BaseModel):
    """«אישורי קריאה»: one general article that asks users to read and approve it."""
    id: UUID
    title: str
    kind: str = "article"
    created_by_name: Optional[str] = None
    requested_by_name: Optional[str] = None
    confirm_due_at: Optional[date] = None
    total: int
    confirmed: int
    questions: int
    pending: int
    overdue: bool
    updated_at: Optional[datetime] = None


class KmsTreeResponse(BaseModel):
    folders: List[KmsFolderRead]
    articles: List[KmsArticleShort]


class KmsItemOrderUpdate(BaseModel):
    id: UUID
    item_type: str  # 'article' or 'folder'
    order: int
    parent_id: Optional[UUID] = None
    is_pinned: bool = False


class KmsPromoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=2000)
    target_folder_id: Optional[UUID] = None
    keep_copy: bool = True


class KmsDecisionIn(BaseModel):
    note: Optional[str] = Field(None, max_length=2000)
    folder_id: Optional[UUID] = None          # approve: the general folder (default: the requested one)
    title: Optional[str] = Field(None, max_length=300)   # approve: an edited title

    _t = field_validator("title")(_title)


class KmsPromotionRead(BaseModel):
    id: UUID
    article_id: UUID
    article_title: str
    article_kind: str = "article"
    requested_by_name: Optional[str] = None
    requested_at: datetime
    note: Optional[str] = None
    target_folder_id: Optional[UUID] = None
    target_folder_name: Optional[str] = None
    keep_copy: bool = True
    status: str
    decided_by_name: Optional[str] = None
    decided_at: Optional[datetime] = None
    decision_note: Optional[str] = None
    result_article_id: Optional[UUID] = None
