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


# The three note colors (owner's rule 2026-10-09): the site's status palette, light tones (frontend theme/colors.ts
# success / warning / error .light) — the same green / yellow / red as everywhere on the portal. Any other value
# (old notes, old clients) becomes the nearest of them.
NOTE_COLORS = {"green": "#69F0AE", "yellow": "#FFD54F", "red": "#FF8A80"}
DEFAULT_NOTE_COLOR = NOTE_COLORS["yellow"]
_OLD_TO_NEW = {"#ccff90": "green", "#69f0ae": "green", "#ff80ab": "red", "#ff8a80": "red"}


def note_color(value: str | None) -> str:
    v = (value or "").strip().lower()
    if v in NOTE_COLORS:
        return NOTE_COLORS[v]
    for hex_ in NOTE_COLORS.values():
        if v == hex_.lower():
            return hex_
    return NOTE_COLORS[_OLD_TO_NEW.get(v, "yellow")]


# Pydantic Schemas
class NoteBase(BaseModel):
    title: str = Field(default="", max_length=200)
    content: str = Field(default="")
    color: str = Field(default=DEFAULT_NOTE_COLOR, max_length=20)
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
        color=note_color(note.color),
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
    if "color" in update_data:
        update_data["color"] = note_color(update_data["color"])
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
