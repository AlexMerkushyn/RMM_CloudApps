from sqlalchemy import Column, String, DateTime, ForeignKey, Integer, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
import uuid

from app.models.base import Base


class InfrastructureDiagram(Base):
    """A company diagram edited with the embedded draw.io editor (XML in `xml`)."""
    __tablename__ = "infrastructure_diagrams"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    company_id = Column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    name = Column(String(255), nullable=False, default="Новая диаграмма")

    # draw.io document (<mxfile>), validated by app.utils.diagram_convert.validate_xml
    xml = Column(Text, nullable=False)
    # SVG exported by the editor (images embedded); shown only through <img>
    preview_svg = Column(Text, nullable=True)
    # Optimistic concurrency: every content save must send the version it was based on
    version = Column(Integer, nullable=False, default=1, server_default="1")
    updated_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # Former React Flow graph {nodes, edges, viewport}, kept by the conversion migration for downgrade
    legacy_json = Column(JSONB, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    company = relationship("Company", back_populates="infrastructure_diagrams")
    versions = relationship("InfrastructureDiagramVersion", back_populates="diagram",
                            cascade="all, delete-orphan", passive_deletes=True)


class InfrastructureDiagramVersion(Base):
    """Snapshot of a diagram's previous content (taken before overwriting, at most every few minutes)."""
    __tablename__ = "infrastructure_diagram_versions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    diagram_id = Column(UUID(as_uuid=True), ForeignKey("infrastructure_diagrams.id", ondelete="CASCADE"),
                        nullable=False, index=True)
    version = Column(Integer, nullable=False)
    name = Column(String(255), nullable=False)
    xml = Column(Text, nullable=False)
    reason = Column(String(20), nullable=False, default="edit")  # edit | restore | migration
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    diagram = relationship("InfrastructureDiagram", back_populates="versions")


class ArticleDiagramLink(Base):
    """A company KB article linked to a diagram (shown under the article as "linked diagrams")."""
    __tablename__ = "kb_article_diagram_links"
    __table_args__ = (UniqueConstraint("article_id", "diagram_id", name="uq_kb_article_diagram"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    article_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_articles.id", ondelete="CASCADE"),
                        nullable=False, index=True)
    diagram_id = Column(UUID(as_uuid=True), ForeignKey("infrastructure_diagrams.id", ondelete="CASCADE"),
                        nullable=False, index=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
