"""
Company infrastructure diagrams (tab "דיאגרמה"), edited with the self-hosted draw.io editor.

- Content is draw.io XML; every content save sends `base_version` and gets 409 when someone else
  saved in between (no silent overwrite).
- Before content is overwritten, the previous content is kept as a version snapshot (at most one
  per SNAPSHOT_INTERVAL per user); versions can be listed, viewed and restored.
- The preview SVG is exported by the editor and served as an image for the list and read-only view.
"""
from datetime import datetime, timedelta, timezone
from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.db.session import get_db
from app.dependencies import check_permission, user_can
from app.models.company import Company
from app.models.infrastructure_diagram import ArticleDiagramLink, InfrastructureDiagram, InfrastructureDiagramVersion
from app.models.knowledge_article import KnowledgeArticle
from app.models.user import User
from app.schemas.infrastructure_diagram import (
    DiagramCreate, DiagramListItem, DiagramRead, DiagramSaveResult, DiagramUpdate,
    DiagramVersionItem, DiagramVersionRead,
)
from app.utils.diagram_convert import EMPTY_XML, InvalidDiagram, validate_preview, validate_xml
from app.utils.diagram_shapes import CATEGORY_TITLES, EDITOR_LIBRARIES, library_entries

router = APIRouter()

SNAPSHOT_INTERVAL = timedelta(minutes=10)
MAX_VERSIONS = 100

READ = check_permission("portfolio.diagram", "read")
WRITE = check_permission("portfolio.diagram", "write")


async def _get(db: AsyncSession, diagram_id: UUID) -> InfrastructureDiagram:
    diagram = await db.get(InfrastructureDiagram, diagram_id)
    if not diagram:
        raise HTTPException(status_code=404, detail="הדיאגרמה לא נמצאה")
    return diagram


async def _user_names(db: AsyncSession, ids) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = await db.execute(select(User.id, User.full_name, User.username).where(User.id.in_(ids)))
    return {r.id: (r.full_name or r.username) for r in rows}


def _xml_or_422(xml: str) -> str:
    try:
        return validate_xml(xml)
    except InvalidDiagram as e:
        raise HTTPException(status_code=422, detail=str(e))


async def _snapshot(db: AsyncSession, diagram: InfrastructureDiagram, user: User, reason: str, force: bool = False):
    """Keep the current content as a version before it is replaced."""
    if not force:
        last = (await db.execute(
            select(InfrastructureDiagramVersion)
            .where(InfrastructureDiagramVersion.diagram_id == diagram.id)
            .order_by(InfrastructureDiagramVersion.created_at.desc()).limit(1)
        )).scalars().first()
        recent = last and last.created_at and last.created_at > datetime.now(timezone.utc) - SNAPSHOT_INTERVAL
        if recent and last.created_by == user.id:
            return
    db.add(InfrastructureDiagramVersion(
        diagram_id=diagram.id, version=diagram.version, name=diagram.name, xml=diagram.xml,
        reason=reason, created_by=user.id,
    ))
    # Prune the oldest snapshots
    keep = select(InfrastructureDiagramVersion.id).where(
        InfrastructureDiagramVersion.diagram_id == diagram.id
    ).order_by(InfrastructureDiagramVersion.created_at.desc()).limit(MAX_VERSIONS - 1)
    await db.execute(delete(InfrastructureDiagramVersion).where(
        InfrastructureDiagramVersion.diagram_id == diagram.id,
        InfrastructureDiagramVersion.id.not_in(keep),
    ))


def _read(diagram: InfrastructureDiagram, names: dict) -> DiagramRead:
    return DiagramRead(
        id=diagram.id, company_id=diagram.company_id, name=diagram.name, xml=diagram.xml,
        version=diagram.version, has_preview=diagram.preview_svg is not None,
        updated_by_name=names.get(diagram.updated_by),
        created_at=diagram.created_at, updated_at=diagram.updated_at,
    )


@router.get("/library")
async def editor_library(_user: User = Depends(READ)):
    """Editor configuration: our "CloudApps MSP" shape library and the default draw.io libraries."""
    return {
        "libraries": EDITOR_LIBRARIES,
        "title": "CloudApps MSP",
        "categories": CATEGORY_TITLES,
        "entries": library_entries(),
    }


@router.get("/company/{company_id}", response_model=List[DiagramListItem])
async def list_diagrams(company_id: UUID, db: AsyncSession = Depends(get_db), _user: User = Depends(READ)):
    rows = (await db.execute(
        select(InfrastructureDiagram.id, InfrastructureDiagram.company_id, InfrastructureDiagram.name,
               InfrastructureDiagram.version, InfrastructureDiagram.updated_by,
               InfrastructureDiagram.created_at, InfrastructureDiagram.updated_at,
               (InfrastructureDiagram.preview_svg.is_not(None)).label("has_preview"))
        .where(InfrastructureDiagram.company_id == company_id)
        .order_by(InfrastructureDiagram.updated_at.desc())
    )).all()
    names = await _user_names(db, [r.updated_by for r in rows])
    return [DiagramListItem(id=r.id, company_id=r.company_id, name=r.name, version=r.version,
                            has_preview=r.has_preview, updated_by_name=names.get(r.updated_by),
                            created_at=r.created_at, updated_at=r.updated_at) for r in rows]


@router.post("/", response_model=DiagramRead, status_code=201)
async def create_diagram(data: DiagramCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(WRITE)):
    if not await db.get(Company, data.company_id):
        raise HTTPException(status_code=404, detail="Company not found")
    diagram = InfrastructureDiagram(
        company_id=data.company_id, name=data.name.strip(),
        xml=_xml_or_422(data.xml) if data.xml else EMPTY_XML,
        version=1, updated_by=current_user.id,
    )
    db.add(diagram)
    await db.commit()
    await db.refresh(diagram)
    return _read(diagram, await _user_names(db, [diagram.updated_by]))


@router.get("/{diagram_id}", response_model=DiagramRead)
async def get_diagram(diagram_id: UUID, db: AsyncSession = Depends(get_db), _user: User = Depends(READ)):
    diagram = await _get(db, diagram_id)
    return _read(diagram, await _user_names(db, [diagram.updated_by]))


@router.get("/{diagram_id}/preview.svg")
async def get_preview(diagram_id: UUID, db: AsyncSession = Depends(get_db), _user: User = Depends(READ)):
    svg = (await db.execute(
        select(InfrastructureDiagram.preview_svg).where(InfrastructureDiagram.id == diagram_id)
    )).scalar()
    if not svg:
        raise HTTPException(status_code=404, detail="No preview")
    # Served for <img>/blob use only; the CSP keeps it inert even if opened directly
    return Response(content=svg, media_type="image/svg+xml", headers={
        "Content-Security-Policy": "default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:",
        "Cache-Control": "private, no-cache",
    })


@router.put("/{diagram_id}", response_model=DiagramSaveResult)
async def update_diagram(diagram_id: UUID, data: DiagramUpdate, db: AsyncSession = Depends(get_db),
                         current_user: User = Depends(WRITE)):
    diagram = await _get(db, diagram_id)
    previous_updated_at = diagram.updated_at
    if data.name is not None:
        diagram.name = data.name.strip()
    if data.xml is not None:
        if data.base_version is None:
            raise HTTPException(status_code=422, detail="base_version is required when saving content")
        if data.base_version != diagram.version:
            names = await _user_names(db, [diagram.updated_by])
            raise HTTPException(status_code=409, detail={
                "message": "הדיאגרמה נשמרה בינתיים על ידי משתמש אחר",
                "version": diagram.version,
                "updated_by": names.get(diagram.updated_by),
                "updated_at": diagram.updated_at.isoformat() if diagram.updated_at else None,
            })
        xml = _xml_or_422(data.xml)
        if xml != diagram.xml:
            await _snapshot(db, diagram, current_user, "edit")
            diagram.xml = xml
            diagram.version += 1
            diagram.updated_by = current_user.id
    if data.preview_svg is not None:
        try:
            diagram.preview_svg = validate_preview(data.preview_svg) if data.preview_svg else None
        except InvalidDiagram as e:
            raise HTTPException(status_code=422, detail=str(e))
        if data.name is None and data.xml is None:
            # A new preview alone is not an edit: keep "updated" as it was
            diagram.updated_at = previous_updated_at
            flag_modified(diagram, "updated_at")  # sent explicitly, so onupdate=now() is not applied
    await db.commit()
    await db.refresh(diagram)
    return DiagramSaveResult(id=diagram.id, name=diagram.name, version=diagram.version, updated_at=diagram.updated_at)


@router.post("/{diagram_id}/duplicate", response_model=DiagramRead, status_code=201)
async def duplicate_diagram(diagram_id: UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(WRITE)):
    src = await _get(db, diagram_id)
    copy = InfrastructureDiagram(
        company_id=src.company_id, name=f"{src.name} (עותק)"[:255], xml=src.xml,
        preview_svg=src.preview_svg, version=1, updated_by=current_user.id,
    )
    db.add(copy)
    await db.commit()
    await db.refresh(copy)
    return _read(copy, await _user_names(db, [copy.updated_by]))


@router.get("/{diagram_id}/versions", response_model=List[DiagramVersionItem])
async def list_versions(diagram_id: UUID, db: AsyncSession = Depends(get_db), _user: User = Depends(READ)):
    await _get(db, diagram_id)
    rows = (await db.execute(
        select(InfrastructureDiagramVersion.id, InfrastructureDiagramVersion.version,
               InfrastructureDiagramVersion.name, InfrastructureDiagramVersion.reason,
               InfrastructureDiagramVersion.created_by, InfrastructureDiagramVersion.created_at)
        .where(InfrastructureDiagramVersion.diagram_id == diagram_id)
        .order_by(InfrastructureDiagramVersion.created_at.desc())
    )).all()
    names = await _user_names(db, [r.created_by for r in rows])
    return [DiagramVersionItem(id=r.id, version=r.version, name=r.name, reason=r.reason,
                               created_by_name=names.get(r.created_by), created_at=r.created_at) for r in rows]


async def _get_version(db: AsyncSession, diagram_id: UUID, version_id: UUID) -> InfrastructureDiagramVersion:
    ver = await db.get(InfrastructureDiagramVersion, version_id)
    if not ver or ver.diagram_id != diagram_id:
        raise HTTPException(status_code=404, detail="Version not found")
    return ver


@router.get("/{diagram_id}/versions/{version_id}", response_model=DiagramVersionRead)
async def get_version(diagram_id: UUID, version_id: UUID, db: AsyncSession = Depends(get_db), _user: User = Depends(READ)):
    ver = await _get_version(db, diagram_id, version_id)
    names = await _user_names(db, [ver.created_by])
    return DiagramVersionRead(id=ver.id, version=ver.version, name=ver.name, reason=ver.reason, xml=ver.xml,
                              created_by_name=names.get(ver.created_by), created_at=ver.created_at)


@router.post("/{diagram_id}/versions/{version_id}/restore", response_model=DiagramSaveResult)
async def restore_version(diagram_id: UUID, version_id: UUID, db: AsyncSession = Depends(get_db),
                          current_user: User = Depends(WRITE)):
    diagram = await _get(db, diagram_id)
    ver = await _get_version(db, diagram_id, version_id)
    await _snapshot(db, diagram, current_user, "restore", force=True)
    diagram.xml = ver.xml
    diagram.version += 1
    diagram.updated_by = current_user.id
    diagram.preview_svg = None  # regenerated by the editor on next open
    await db.commit()
    await db.refresh(diagram)
    return DiagramSaveResult(id=diagram.id, name=diagram.name, version=diagram.version, updated_at=diagram.updated_at)


@router.delete("/{diagram_id}", status_code=204)
async def delete_diagram(diagram_id: UUID, db: AsyncSession = Depends(get_db), _user: User = Depends(WRITE)):
    diagram = await _get(db, diagram_id)
    await db.delete(diagram)
    await db.commit()


# ---------------------------------------------------------------------------
# Links between KB articles and diagrams (shown under the article)
# Linking changes what the article shows, so it needs portfolio.kb:write; viewing a link list needs
# read on both modules (a side without permission just gets an empty list).
# ---------------------------------------------------------------------------

class ArticleLinkCreate(BaseModel):
    article_id: UUID


class LinkedArticle(BaseModel):
    id: UUID
    title: str


class LinkedDiagram(BaseModel):
    id: UUID
    company_id: UUID
    name: str
    version: int
    has_preview: bool
    updated_at: datetime


def _require_kb_write(user: User):
    if not user_can(user, "portfolio.kb", "write"):
        raise HTTPException(status_code=403, detail="Write permission required for the knowledge base")


@router.get("/{diagram_id}/articles", response_model=List[LinkedArticle])
async def list_linked_articles(diagram_id: UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(READ)):
    await _get(db, diagram_id)
    if not user_can(current_user, "portfolio.kb", "read"):
        return []
    rows = (await db.execute(
        select(KnowledgeArticle.id, KnowledgeArticle.title)
        .join(ArticleDiagramLink, ArticleDiagramLink.article_id == KnowledgeArticle.id)
        .where(ArticleDiagramLink.diagram_id == diagram_id)
        .order_by(KnowledgeArticle.title)
    )).all()
    return [LinkedArticle(id=r.id, title=r.title) for r in rows]


@router.post("/{diagram_id}/articles", response_model=List[LinkedArticle], status_code=201)
async def link_article(diagram_id: UUID, data: ArticleLinkCreate, db: AsyncSession = Depends(get_db),
                       current_user: User = Depends(READ)):
    _require_kb_write(current_user)
    diagram = await _get(db, diagram_id)
    article = await db.get(KnowledgeArticle, data.article_id)
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if article.company_id != diagram.company_id:
        raise HTTPException(status_code=400, detail="המאמר והדיאגרמה שייכים לחברות שונות")
    exists = (await db.execute(select(ArticleDiagramLink.id).where(
        ArticleDiagramLink.article_id == article.id, ArticleDiagramLink.diagram_id == diagram.id))).first()
    if not exists:
        db.add(ArticleDiagramLink(article_id=article.id, diagram_id=diagram.id, created_by=current_user.id))
        await db.commit()
    return await list_linked_articles(diagram_id, db, current_user)


@router.delete("/{diagram_id}/articles/{article_id}", status_code=204)
async def unlink_article(diagram_id: UUID, article_id: UUID, db: AsyncSession = Depends(get_db),
                         current_user: User = Depends(READ)):
    _require_kb_write(current_user)
    await db.execute(delete(ArticleDiagramLink).where(
        ArticleDiagramLink.diagram_id == diagram_id, ArticleDiagramLink.article_id == article_id))
    await db.commit()


@router.get("/by-article/{article_id}", response_model=List[LinkedDiagram])
async def diagrams_of_article(article_id: UUID, db: AsyncSession = Depends(get_db),
                              current_user: User = Depends(check_permission("portfolio.kb", "read"))):
    """Diagrams linked to an article (for the block under the article)."""
    if not user_can(current_user, "portfolio.diagram", "read"):
        return []
    rows = (await db.execute(
        select(InfrastructureDiagram.id, InfrastructureDiagram.company_id, InfrastructureDiagram.name,
               InfrastructureDiagram.version, InfrastructureDiagram.updated_at,
               (InfrastructureDiagram.preview_svg.is_not(None)).label("has_preview"))
        .join(ArticleDiagramLink, ArticleDiagramLink.diagram_id == InfrastructureDiagram.id)
        .where(ArticleDiagramLink.article_id == article_id)
        .order_by(InfrastructureDiagram.name)
    )).all()
    return [LinkedDiagram(id=r.id, company_id=r.company_id, name=r.name, version=r.version,
                          has_preview=r.has_preview, updated_at=r.updated_at) for r in rows]

