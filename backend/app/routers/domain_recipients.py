from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
from uuid import UUID

from app.db.session import get_db
from app.models.domain_recipient import DomainRecipient
from app.schemas.domain import RecipientCreate, RecipientResponse
from app.dependencies import check_permission

router = APIRouter(prefix="/domain-recipients", tags=["domain-recipients"])


@router.get("", response_model=List[RecipientResponse])
async def list_recipients(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(check_permission("domain_tracking", "read"))
):
    """List all email recipients"""
    result = await db.execute(select(DomainRecipient).order_by(DomainRecipient.created_at.desc()))
    recipients = result.scalars().all()
    return recipients


@router.post("", response_model=RecipientResponse)
async def create_recipient(
    recipient_data: RecipientCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(check_permission("domain_tracking", "write"))
):
    """Add a new email recipient"""
    print(f"DEBUG: CREATE recipient by user: {current_user.get('username') if isinstance(current_user, dict) else getattr(current_user, 'username', 'Unknown')}")
    result = await db.execute(
        select(DomainRecipient).where(DomainRecipient.email == recipient_data.email)
    )
    existing = result.scalars().first()
    
    if existing:
        raise HTTPException(status_code=400, detail="Email already exists")
    
    recipient = DomainRecipient(**recipient_data.model_dump())
    db.add(recipient)
    await db.commit()
    await db.refresh(recipient)
    return recipient


@router.delete("/{recipient_id}")
async def delete_recipient(
    recipient_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(check_permission("domain_tracking", "write"))
):
    """Delete an email recipient"""
    print(f"DEBUG: DELETE recipient by user: {current_user.get('username') if isinstance(current_user, dict) else getattr(current_user, 'username', 'Unknown')}")
    recipient = await db.get(DomainRecipient, recipient_id)
    if not recipient:
        raise HTTPException(status_code=404, detail="Recipient not found")
    
    await db.delete(recipient)
    await db.commit()
    return {"message": "Recipient deleted successfully"}


@router.patch("/{recipient_id}/toggle")
async def toggle_recipient(
    recipient_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(check_permission("domain_tracking", "write"))
):
    """Toggle recipient active status"""
    print(f"DEBUG: TOGGLE recipient by user: {current_user.get('username') if isinstance(current_user, dict) else getattr(current_user, 'username', 'Unknown')}")
    recipient = await db.get(DomainRecipient, recipient_id)
    if not recipient:
        raise HTTPException(status_code=404, detail="Recipient not found")
    
    recipient.is_active = not recipient.is_active
    await db.commit()
    await db.refresh(recipient)
    return recipient
