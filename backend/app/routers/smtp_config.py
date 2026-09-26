from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db
from app.models.smtp import SmtpConfig
from app.models.company import Company
from app.schemas.smtp import SmtpConfigCreate, SmtpConfigUpdate, SmtpConfigRead
from app.core.security import encrypt_password
from uuid import UUID
from app.dependencies import get_current_user, check_permission
from app.models.user import User

router = APIRouter(prefix="/companies", tags=["smtp"])

@router.get("/{company_id}/smtp", response_model=SmtpConfigRead)
async def get_company_smtp(
    company_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(check_permission("system.smtp", "read")),
):
    # Verify company exists
    if not await db.get(Company, company_id):
        raise HTTPException(status_code=404, detail="Company not found")

    result = await db.execute(select(SmtpConfig).where(SmtpConfig.company_id == company_id))
    smtp_config = result.scalars().first()
    
    if not smtp_config:
        raise HTTPException(status_code=404, detail="SMTP Config not set for this company")
    
    return SmtpConfigRead(
        host=smtp_config.host,
        port=smtp_config.port,
        username=smtp_config.username,
        use_tls=smtp_config.use_tls,
        sender_email=smtp_config.sender_email,
        recipients=smtp_config.recipients,
        is_password_set=True,
        id=smtp_config.id,
        company_id=smtp_config.company_id
    )

@router.put("/{company_id}/smtp", response_model=SmtpConfigRead)
async def upsert_company_smtp(
    company_id: UUID, 
    config_in: SmtpConfigCreate | SmtpConfigUpdate, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("system.smtp", "write"))
):
    # Verify company exists
    if not await db.get(Company, company_id):
        raise HTTPException(status_code=404, detail="Company not found")

    result = await db.execute(select(SmtpConfig).where(SmtpConfig.company_id == company_id))
    smtp_config = result.scalars().first()

    if not smtp_config:
        # Create new
        if isinstance(config_in, SmtpConfigUpdate):
             raise HTTPException(status_code=400, detail="Cannot update non-existent config. Use Create schema.")
        
        smtp_config = SmtpConfig(
            company_id=company_id,
            host=config_in.host,
            port=config_in.port,
            username=config_in.username,
            password_enc=encrypt_password(config_in.password),
            use_tls=config_in.use_tls,
            sender_email=config_in.sender_email,
            recipients=config_in.recipients
        )
        db.add(smtp_config)
    else:
        # Update existing
        update_data = config_in.model_dump(exclude_unset=True)
        if 'password' in update_data and update_data['password']:
            smtp_config.password_enc = encrypt_password(update_data['password'])
        
        for field in ['host', 'port', 'username', 'use_tls', 'verify_certs', 'sender_email', 'recipients']:
            if field in update_data:
                setattr(smtp_config, field, update_data[field])

    await db.commit()
    await db.refresh(smtp_config)
    
    return SmtpConfigRead(
        host=smtp_config.host,
        port=smtp_config.port,
        username=smtp_config.username,
        use_tls=smtp_config.use_tls,
        sender_email=smtp_config.sender_email,
        recipients=smtp_config.recipients,
        is_password_set=True,
        id=smtp_config.id,
        company_id=smtp_config.company_id
    )

@router.post("/{company_id}/smtp/test")
async def test_smtp(
    company_id: UUID, 
    config_in: SmtpConfigUpdate, 
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(check_permission("system.smtp", "write")),
):
    from app.services.email_service import EmailService

    # Fetch existing config if any
    result = await db.execute(select(SmtpConfig).where(SmtpConfig.company_id == company_id))
    db_config = result.scalars().first()
    
    if not db_config and not config_in.password:
         raise HTTPException(status_code=400, detail="Must provide full config including password for initial test")

    # Prepare temp config logic
    # We will use db_config as base, and override with config_in fields provided
    temp_config = SmtpConfig(
        host=config_in.host or (db_config.host if db_config else None),
        port=config_in.port or (db_config.port if db_config else None),
        username=config_in.username or (db_config.username if db_config else None),
        use_tls=config_in.use_tls if config_in.use_tls is not None else (db_config.use_tls if db_config else True),
        verify_certs=config_in.verify_certs if config_in.verify_certs is not None else (db_config.verify_certs if db_config else True),
        sender_email=config_in.sender_email or (db_config.sender_email if db_config else None),
        recipients=config_in.recipients or (db_config.recipients if db_config else None),
        password_enc=db_config.password_enc if db_config else "dummy" # Will be ignored if plain_password passed
    )

    if not temp_config.host or not temp_config.username:
         raise HTTPException(status_code=400, detail="Missing required SMTP fields (host, username)")

    plain_pass = config_in.password
    # If no plain pass provided, check if we have one in DB
    if not plain_pass and db_config:
        # EmailService will decrypt db_config.password_enc
        pass
    elif not plain_pass and not db_config:
        raise HTTPException(status_code=400, detail="Password required")

    try:
        EmailService.send_email(
            temp_config, 
            "SMTP Test Connection", 
            "Success! Your SMTP connection is configured correctly.", 
            plain_password=plain_pass
        )
        return {"ok": True, "message": "Test email sent successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Connection failed: {str(e)}")

# Global Router
global_router = APIRouter(prefix="/smtp", tags=["smtp"])

@global_router.get("/global", response_model=SmtpConfigRead)
async def get_global_smtp(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(check_permission("system.smtp", "read")),
):
    result = await db.execute(select(SmtpConfig).where(SmtpConfig.company_id == None))
    smtp_config = result.scalars().first()
    
    if not smtp_config:
        # The UI falls back to an empty form on 404 (an empty placeholder failed EmailStr validation -> 500)
        raise HTTPException(status_code=404, detail="Global SMTP config not set")
    
    return SmtpConfigRead(
        host=smtp_config.host,
        port=smtp_config.port,
        username=smtp_config.username,
        use_tls=smtp_config.use_tls,
        sender_email=smtp_config.sender_email,
        recipients=smtp_config.recipients,
        is_password_set=True,
        id=smtp_config.id,
        company_id=None
    )

@global_router.put("/global", response_model=SmtpConfigRead)
async def upsert_global_smtp(
    config_in: SmtpConfigCreate | SmtpConfigUpdate, 
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(check_permission("system.smtp", "write")),
):
    result = await db.execute(select(SmtpConfig).where(SmtpConfig.company_id == None))
    smtp_config = result.scalars().first()

    if not smtp_config:
        # Create new
        if isinstance(config_in, SmtpConfigUpdate):
             # For global, we allow update schema to create if not exists for usability
             pass
        
        smtp_config = SmtpConfig(
            company_id=None,
            host=config_in.host,
            port=config_in.port,
            username=config_in.username,
            password_enc=encrypt_password(config_in.password or "dummy"), # Handle empty if not provided better?
            use_tls=config_in.use_tls,
            sender_email=config_in.sender_email,
            recipients=config_in.recipients
        )
        if config_in.password:
             smtp_config.password_enc = encrypt_password(config_in.password)
        db.add(smtp_config)
    else:
        # Update existing
        update_data = config_in.model_dump(exclude_unset=True)
        if 'password' in update_data and update_data['password']:
            smtp_config.password_enc = encrypt_password(update_data['password'])
        
        for field in ['host', 'port', 'username', 'use_tls', 'verify_certs', 'sender_email', 'recipients']:
            if field in update_data:
                setattr(smtp_config, field, update_data[field])

    await db.commit()
    await db.refresh(smtp_config)
    
    return SmtpConfigRead(
        host=smtp_config.host,
        port=smtp_config.port,
        username=smtp_config.username,
        use_tls=smtp_config.use_tls,
        sender_email=smtp_config.sender_email,
        recipients=smtp_config.recipients,
        is_password_set=True,
        id=smtp_config.id,
        company_id=None
    )

@global_router.post("/global/test")
async def test_global_smtp(
    config_in: SmtpConfigUpdate, 
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(check_permission("system.smtp", "write")),
):
    from app.services.email_service import EmailService

    result = await db.execute(select(SmtpConfig).where(SmtpConfig.company_id == None))
    db_config = result.scalars().first()
    
    if not db_config and not config_in.password:
         raise HTTPException(status_code=400, detail="Must provide full config including password for initial test")

    temp_config = SmtpConfig(
        host=config_in.host or (db_config.host if db_config else None),
        port=config_in.port or (db_config.port if db_config else None),
        username=config_in.username or (db_config.username if db_config else None),
        use_tls=config_in.use_tls if config_in.use_tls is not None else (db_config.use_tls if db_config else True),
        verify_certs=config_in.verify_certs if config_in.verify_certs is not None else (db_config.verify_certs if db_config else True),
        sender_email=config_in.sender_email or (db_config.sender_email if db_config else None),
        recipients=config_in.recipients or (db_config.recipients if db_config else None),
        password_enc=db_config.password_enc if db_config else "dummy"
    )

    if not temp_config.host or not temp_config.username:
         raise HTTPException(status_code=400, detail="Missing required SMTP fields")

    plain_pass = config_in.password
    if not plain_pass and not db_config:
        raise HTTPException(status_code=400, detail="Password required")

    try:
        EmailService.send_email(
            temp_config, 
            "Global SMTP Test", 
            "Success! Global SMTP connection is configured correctly.", 
            plain_password=plain_pass
        )
        return {"ok": True, "message": "Test email sent successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Connection failed: {str(e)}")
