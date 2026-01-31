from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db
from app.models.company import Company
from app.schemas.company import CompanyCreate, CompanyRead, CompanyUpdate
from uuid import UUID

router = APIRouter(prefix="/companies", tags=["companies"])

from app.dependencies import get_current_admin_user, get_current_privileged_user
from app.models.user import User

@router.post("/", response_model=CompanyRead)
async def create_company(
    company: CompanyCreate, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_admin_user)
):
    db_company = Company(**company.model_dump())
    db.add(db_company)
    await db.commit()
    await db.refresh(db_company)
    return db_company

@router.get("/", response_model=list[CompanyRead])
async def get_companies(skip: int = 0, limit: int = 100, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Company).offset(skip).limit(limit))
    return result.scalars().all()

@router.get("/{company_id}", response_model=CompanyRead)
async def get_company(company_id: UUID, db: AsyncSession = Depends(get_db)):
    db_company = await db.get(Company, company_id)
    if not db_company:
        raise HTTPException(status_code=404, detail="Company not found")
    return db_company

@router.put("/{company_id}", response_model=CompanyRead)
async def update_company(
    company_id: UUID, 
    company_update: CompanyUpdate, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_privileged_user)
):
    db_company = await db.get(Company, company_id)
    if not db_company:
        raise HTTPException(status_code=404, detail="Company not found")
    
    update_data = company_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(db_company, key, value)
    
    await db.commit()
    await db.refresh(db_company)
    return db_company

@router.delete("/{company_id}")
async def delete_company(
    company_id: UUID, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_admin_user)
):
    db_company = await db.get(Company, company_id)
    if not db_company:
        raise HTTPException(status_code=404, detail="Company not found")
    
    # Manual Cascade Delete
    from app.models.smtp import SmtpConfig
    from app.models.ticket import Ticket
    from app.models.form_schema import FormSchema
    from sqlalchemy import delete

    # 1. Delete SMTP Config
    await db.execute(delete(SmtpConfig).where(SmtpConfig.company_id == company_id))
    
    # 2. Delete Tickets
    await db.execute(delete(Ticket).where(Ticket.company_id == company_id))

    # 3. Delete Form Schemas
    await db.execute(delete(FormSchema).where(FormSchema.company_id == company_id))
    
    # 4. Delete Company
    await db.delete(db_company)
    await db.commit()
    return {"ok": True}
