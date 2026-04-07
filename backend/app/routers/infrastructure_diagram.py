from fastapi import APIRouter, Depends, HTTPException, status
from app.dependencies import get_current_user, check_permission
from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession
from uuid import UUID

from app.db.session import get_db
from app.models.user import User
from app.models.infrastructure_diagram import InfrastructureDiagram
from app.schemas.infrastructure_diagram import DiagramCreate, DiagramUpdate, DiagramRead, DiagramListItem
from typing import List

router = APIRouter()


@router.get("/company/{company_id}", response_model=List[DiagramListItem])
async def list_diagrams(
    company_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: None = Depends(check_permission("portfolio.diagram", "read"))
):
    """Список диаграмм компании."""
    stmt = select(InfrastructureDiagram).where(
        InfrastructureDiagram.company_id == company_id
    ).order_by(InfrastructureDiagram.updated_at.desc())
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("/", response_model=DiagramRead, status_code=201)
async def create_diagram(
    data: DiagramCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: None = Depends(check_permission("portfolio.diagram", "write"))
):
    """Создать новую диаграмму."""
    diagram = InfrastructureDiagram(
        company_id=data.company_id,
        name=data.name,
        nodes=[],
        edges=[],
        viewport={"x": 0, "y": 0, "zoom": 1}
    )
    db.add(diagram)
    await db.commit()
    await db.refresh(diagram)
    return diagram


@router.get("/{diagram_id}", response_model=DiagramRead)
async def get_diagram(
    diagram_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: None = Depends(check_permission("portfolio.diagram", "read"))
):
    """Получить диаграмму по ID."""
    stmt = select(InfrastructureDiagram).where(InfrastructureDiagram.id == diagram_id)
    result = await db.execute(stmt)
    diagram = result.scalars().first()
    if not diagram:
        raise HTTPException(status_code=404, detail="Диаграмма не найдена")
    return diagram


@router.put("/{diagram_id}", response_model=DiagramRead)
async def update_diagram(
    diagram_id: UUID,
    data: DiagramUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: None = Depends(check_permission("portfolio.diagram", "write"))
):
    """Обновить диаграмму (полная замена графа)."""
    stmt = select(InfrastructureDiagram).where(InfrastructureDiagram.id == diagram_id)
    result = await db.execute(stmt)
    diagram = result.scalars().first()
    if not diagram:
        raise HTTPException(status_code=404, detail="Диаграмма не найдена")

    update_data = data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(diagram, key, value)

    await db.commit()
    await db.refresh(diagram)
    return diagram


@router.delete("/{diagram_id}", status_code=204)
async def delete_diagram(
    diagram_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: None = Depends(check_permission("portfolio.diagram", "write"))
):
    """Удалить диаграмму."""
    stmt = select(InfrastructureDiagram).where(InfrastructureDiagram.id == diagram_id)
    result = await db.execute(stmt)
    diagram = result.scalars().first()
    if not diagram:
        raise HTTPException(status_code=404, detail="Диаграмма не найдена")
    await db.delete(diagram)
    await db.commit()
