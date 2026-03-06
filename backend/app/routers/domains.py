from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
from uuid import UUID

from app.db.session import get_db
from app.models.domain import Domain
from app.models.domain_notification_log import DomainNotificationLog
from app.schemas.domain import DomainCreate, DomainResponse, DomainUpdate
from app.dependencies import require_role
from app.models.user import UserRole
from app.services.ssl_checker import get_ssl_expiry_date
from app.services.whois_checker import get_domain_info
from app.services.domain_email_service import send_domain_email
from app.models.domain_settings import DomainSettings
from app.models.domain_recipient import DomainRecipient
from datetime import datetime
from app.utils.excel_utils import parse_domain_excel

router = APIRouter(prefix="/domains", tags=["domains"])


@router.get("", response_model=List[DomainResponse])
async def list_domains(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role([UserRole.ADMIN, UserRole.TECHNICIAN, UserRole.HELPDESK, UserRole.SYSTEM]))
):
    """List all domains"""
    result = await db.execute(select(Domain).order_by(Domain.created_at.desc()))
    domains = result.scalars().all()
    return domains


@router.post("", response_model=List[DomainResponse])
async def create_domains(
    domain_data: DomainCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role([UserRole.ADMIN, UserRole.TECHNICIAN, UserRole.HELPDESK, UserRole.SYSTEM]))
):
    """Create multiple domains (bulk)"""
    created_domains = []
    
    for url in domain_data.urls:
        # Check if domain already exists
        result = await db.execute(select(Domain).where(Domain.url == url))
        existing = result.scalars().first()
        
        if existing:
            continue  # Skip duplicates
        
        # Create new domain
        domain = Domain(url=url, last_check_status='pending')
        db.add(domain)
        created_domains.append(domain)
    
    await db.commit()
    
    # Refresh all created domains
    for domain in created_domains:
        await db.refresh(domain)
    
    return created_domains


@router.post("/import")
async def import_domains(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role([UserRole.ADMIN, UserRole.TECHNICIAN, UserRole.HELPDESK, UserRole.SYSTEM]))
):
    """Import domains from Excel file"""
    if not file.filename.endswith(('.xlsx', '.xls')):
        raise HTTPException(status_code=400, detail="File must be an Excel file (.xlsx or .xls)")
    
    content = await file.read()
    try:
        urls = parse_domain_excel(content)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse Excel file: {str(e)}")
        
    if not urls:
        raise HTTPException(status_code=400, detail="No domain URLs found in the file")
        
    created_count = 0
    for url in urls:
        # Check if domain already exists
        result = await db.execute(select(Domain).where(Domain.url == url))
        existing = result.scalars().first()
        
        if not existing:
            domain = Domain(url=url, last_check_status='pending')
            db.add(domain)
            created_count += 1
            
    if created_count > 0:
        await db.commit()
        
    return {
        "message": f"Successfully imported {created_count} domains",
        "count": created_count
    }


@router.get("/{domain_id}", response_model=DomainResponse)
async def get_domain(
    domain_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role([UserRole.ADMIN, UserRole.TECHNICIAN, UserRole.HELPDESK, UserRole.SYSTEM]))
):
    """Get domain details"""
    domain = await db.get(Domain, domain_id)
    if not domain:
        raise HTTPException(status_code=404, detail="Domain not found")
    return domain


@router.delete("/{domain_id}")
async def delete_domain(
    domain_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role([UserRole.ADMIN, UserRole.TECHNICIAN]))
):
    """Delete a domain"""
    print(f"DEBUG: DELETE action by user: {current_user.username}, role: {current_user.role}")
    domain = await db.get(Domain, domain_id)
    if not domain:
        raise HTTPException(status_code=404, detail="Domain not found")
    
    await db.delete(domain)
    await db.commit()
    print(f"DEBUG: Domain {domain_id} deleted successfully by {current_user.username}")
    return {"message": "Domain deleted successfully"}


@router.put("/{domain_id}", response_model=DomainResponse)
async def update_domain(
    domain_id: UUID,
    domain_update: DomainUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role([UserRole.ADMIN]))
):
    """Update a domain"""
    print(f"DEBUG: UPDATE domain {domain_id} by user: {current_user.username}, role: {current_user.role}")
    domain = await db.get(Domain, domain_id)
    if not domain:
        raise HTTPException(status_code=404, detail="Domain not found")
    
    update_data = domain_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(domain, key, value)
    
    # If the URL changed, we might want to clear old check results or re-check
    # For now, just commit the change.
    
    await db.commit()
    await db.refresh(domain)
    print(f"DEBUG: Domain {domain_id} updated successfully by {current_user.username}")
    return domain


@router.post("/{domain_id}/check", response_model=DomainResponse)
async def check_domain(
    domain_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role([UserRole.ADMIN, UserRole.TECHNICIAN, UserRole.HELPDESK, UserRole.SYSTEM]))
):
    """Manually trigger domain check"""
    domain = await db.get(Domain, domain_id)
    if not domain:
        raise HTTPException(status_code=404, detail="Domain not found")
    
    # Check SSL
    ssl_expiry, ssl_error = get_ssl_expiry_date(domain.url)
    if ssl_expiry:
        domain.ssl_expiry_date = ssl_expiry
    
    # Check WHOIS
    domain_expiry, registrar, whois_error = get_domain_info(domain.url)
    if domain_expiry:
        domain.domain_expiry_date = domain_expiry
    if registrar:
        domain.registrar_name = registrar
    
    # Update status
    domain.last_check_at = datetime.utcnow()
    if ssl_error or whois_error:
        domain.last_check_status = 'error'
        domain.error_message = f"SSL: {ssl_error or 'OK'}, WHOIS: {whois_error or 'OK'}"
    else:
        domain.last_check_status = 'success'
        domain.error_message = None
    
    await db.commit()
    await db.refresh(domain)
    return domain


@router.post("/{domain_id}/notify")
async def notify_domain(
    domain_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_role([UserRole.ADMIN, UserRole.TECHNICIAN, UserRole.HELPDESK, UserRole.SYSTEM]))
):
    """Manually send notification for a domain"""
    domain = await db.get(Domain, domain_id)
    if not domain:
        raise HTTPException(status_code=404, detail="Domain not found")
    
    # Get settings
    result = await db.execute(select(DomainSettings))
    settings = result.scalars().first()
    
    if not settings or not settings.smtp_host:
        raise HTTPException(status_code=400, detail="SMTP not configured")
    
    # Get recipients
    result = await db.execute(select(DomainRecipient).where(DomainRecipient.is_active == True))
    recipients = result.scalars().all()
    
    if not recipients:
        raise HTTPException(status_code=400, detail="No active recipients")
    
    # Send email
    recipient_emails = [r.email for r in recipients]
    ssl_expiry_str = domain.ssl_expiry_date.strftime('%Y-%m-%d') if domain.ssl_expiry_date else 'N/A'
    domain_expiry_str = domain.domain_expiry_date.strftime('%Y-%m-%d') if domain.domain_expiry_date else 'N/A'
    
    success = await send_domain_email(
        smtp_host=settings.smtp_host,
        smtp_port=settings.smtp_port,
        smtp_username=settings.smtp_username,
        smtp_password=settings.smtp_password,
        sender_email=settings.sender_email,
        to_emails=recipient_emails,
        subject="Manual Domain Notification",
        domain_url=domain.url,
        ssl_expiry=ssl_expiry_str,
        domain_expiry=domain_expiry_str,
        expiry_type="Manual Notification",
        email_template=settings.email_template
    )
    
    # Log notification
    for email in recipient_emails:
        log = DomainNotificationLog(
            domain_id=domain.id,
            recipient_email=email,
            notification_type='manual',
            status='sent' if success else 'failed'
        )
        db.add(log)
    
    await db.commit()
    
    return {"message": "Notification sent" if success else "Failed to send notification", "success": success}
