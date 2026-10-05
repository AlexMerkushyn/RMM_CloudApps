from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import and_, select
from typing import List
from uuid import UUID
from datetime import datetime

from app.db.session import get_db
from app.dependencies import check_permission
from app.models.user import User
from app.models.company_note import CompanyNote
from pydantic import BaseModel, Field


# Pydantic Schemas
class NoteBase(BaseModel):
    title: str = Field(default="", max_length=200)
    content: str = Field(default="")
    color: str = Field(default="#fff740", max_length=20)
    position_x: int = Field(default=0)
    position_y: int = Field(default=0)


class NoteCreate(NoteBase):
    pass


class NoteUpdate(BaseModel):
    title: str | None = None
    content: str | None = None
    color: str | None = None
    position_x: int | None = None
    position_y: int | None = None


class NoteResponse(NoteBase):
    id: UUID
    company_id: UUID
    created_at: datetime
    updated_at: datetime | None
    created_by: UUID | None

    class Config:
        from_attributes = True


router = APIRouter()


@router.get("/companies/{company_id}/notes", response_model=List[NoteResponse])
async def get_company_notes(
    company_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.notes", "read"))
):
    """Get all company notes"""
    result = await db.execute(
        select(CompanyNote)
        .where(CompanyNote.company_id == company_id)
        .order_by(CompanyNote.created_at.desc())
    )
    notes = result.scalars().all()
    return notes


@router.post("/companies/{company_id}/notes", response_model=NoteResponse, status_code=status.HTTP_201_CREATED)
async def create_note(
    company_id: UUID,
    note: NoteCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.notes", "write"))
):
    """Create a new note"""
    from app.models.company import Company
    if not await db.get(Company, company_id):
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    db_note = CompanyNote(
        company_id=company_id,
        title=note.title,
        content=note.content,
        color=note.color,
        position_x=note.position_x,
        position_y=note.position_y,
        created_by=current_user.id
    )
    db.add(db_note)
    await db.commit()
    await db.refresh(db_note)
    return db_note


@router.patch("/companies/{company_id}/notes/{note_id}", response_model=NoteResponse)
async def update_note(
    company_id: UUID,
    note_id: UUID,
    note_update: NoteUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.notes", "write"))
):
    """Update a note"""
    result = await db.execute(
        select(CompanyNote).where(
            and_(
                CompanyNote.id == note_id,
                CompanyNote.company_id == company_id
            )
        )
    )
    db_note = result.scalars().first()
    
    if not db_note:
        raise HTTPException(status_code=404, detail="ההערה לא נמצאה")
    
    update_data = note_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_note, field, value)
    
    db_note.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(db_note)
    return db_note


@router.delete("/companies/{company_id}/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    company_id: UUID,
    note_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.notes", "write"))
):
    """Delete a note"""
    result = await db.execute(
        select(CompanyNote).where(
            and_(
                CompanyNote.id == note_id,
                CompanyNote.company_id == company_id
            )
        )
    )
    db_note = result.scalars().first()
    
    if not db_note:
        raise HTTPException(status_code=404, detail="ההערה לא נמצאה")
    
    await db.delete(db_note)
    await db.commit()
    return None
