import uuid
from sqlalchemy import Column, String, Text, DateTime, ForeignKey, Boolean, Integer, Table, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB, TSVECTOR
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.models.base import Base

# Association table for related articles
kb_article_relations = Table(
    "kb_article_relations",
    Base.metadata,
    Column("article_id", UUID(as_uuid=True), ForeignKey("knowledge_articles.id", ondelete="CASCADE"), primary_key=True),
    Column("related_id", UUID(as_uuid=True), ForeignKey("knowledge_articles.id", ondelete="CASCADE"), primary_key=True),
    UniqueConstraint("article_id", "related_id")
)

class KnowledgeArticle(Base):
    __tablename__ = "knowledge_articles"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    folder_id = Column(UUID(as_uuid=True), ForeignKey("kb_folders.id", ondelete="SET NULL"), nullable=True)
    title = Column(String, nullable=False)
    content = Column(Text, nullable=True)  # HTML/Markdown content
    tags = Column(JSONB, default=list)
    is_pinned = Column(Boolean, default=False)
    # «נהלי החברה» (2026-10-09): up to MAX_PROCEDURES per company, shown on top of the KB; changed only with portfolio.procedures
    is_procedure = Column(Boolean, nullable=False, default=False, server_default="false")
    updated_by = Column(String(255), nullable=True)
    order = Column(Integer, default=0)
    search_vector = Column(TSVECTOR)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    attachments = relationship("ArticleAttachment", back_populates="article", cascade="all, delete-orphan")
    folder = relationship("KnowledgeFolder", back_populates="articles")
    
    # Many-to-Many self-referential relationship for related articles
    related_articles = relationship(
        "KnowledgeArticle",
        secondary=kb_article_relations,
        primaryjoin=id == kb_article_relations.c.article_id,
        secondaryjoin=id == kb_article_relations.c.related_id,
        backref="linked_to"
    )
