from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import uuid4

from app.db.session import get_db
from app.models.domain_settings import DomainSettings
from app.schemas.domain_settings import SettingsUpdate, SettingsResponse
from app.dependencies import check_permission
from app.services.domain_email_service import send_domain_email

router = APIRouter(prefix="/domain-settings", tags=["domain-settings"])


@router.get("", response_model=SettingsResponse)
async def get_settings(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(check_permission("domain_tracking", "read"))
):
    """Get domain monitoring settings"""
    result = await db.execute(select(DomainSettings))
    settings = result.scalars().first()
    
    if not settings:
        # Create default settings
        settings = DomainSettings(id=uuid4())
        db.add(settings)
        await db.commit()
        await db.refresh(settings)
    
    return settings


@router.put("", response_model=SettingsResponse)
async def update_settings(
    settings_data: SettingsUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(check_permission("domain_tracking", "write"))
):
    """Update domain monitoring settings"""
    print(f"DEBUG: UPDATE settings by user: {current_user.get('username') if isinstance(current_user, dict) else getattr(current_user, 'username', 'Unknown')}")
    result = await db.execute(select(DomainSettings))
    settings = result.scalars().first()
    
    if not settings:
        settings = DomainSettings(id=uuid4())
        db.add(settings)
    
    # Update fields
    update_data = settings_data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(settings, field, value)
    
    await db.commit()
    await db.refresh(settings)
    return settings


@router.post("/test-smtp")
async def test_smtp(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(check_permission("domain_tracking", "write"))
):
    """Test SMTP configuration"""
    result = await db.execute(select(DomainSettings))
    settings = result.scalars().first()
    
    if not settings or not settings.smtp_host:
        raise HTTPException(status_code=400, detail="SMTP not configured")
    
    # Send test email
    success = await send_domain_email(
        smtp_host=settings.smtp_host,
        smtp_port=settings.smtp_port,
        smtp_username=settings.smtp_username,
        smtp_password=settings.smtp_password,
        sender_email=settings.sender_email,
        to_emails=[current_user.get('email')] if isinstance(current_user, dict) else ([current_user.email] if hasattr(current_user, 'email') else ['test@example.com']),
        subject="SMTP Test",
        domain_url="test.example.com",
        ssl_expiry="2024-12-31",
        domain_expiry="2025-12-31",
        expiry_type="SMTP Configuration Test",
        email_template=settings.email_template
    )
    
    if not success:
        raise HTTPException(status_code=500, detail="Failed to send test email")
    
    return {"message": "Test email sent successfully"}
