from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db
from app.models.company import Company
from app.schemas.company import CompanyCreate, CompanyRead, CompanyUpdate
from uuid import UUID
from app.dependencies import check_permission, check_any_permission, user_can
from app.models.user import User
from app.utils.excel_utils import parse_company_excel
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/companies", tags=["companies"])

# Everyone who works with a company's data needs its name and settings
COMPANY_READERS = ["companies", "portfolio.home", "portfolio.employees", "portfolio.kb", "portfolio.notes", "portfolio.network_map", "portfolio.diagram", "tickets.submit", "tickets.forms", "system.smtp"]

# Fields a portfolio editor may change without companies:write
PORTFOLIO_FIELDS = {"portfolio_data": "portfolio.home", "employee_settings": "portfolio.employees"}

@router.post("/import-excel")
async def import_companies_excel(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("companies", "write"))
):
    """Import companies from Excel file"""
    try:
        content = await file.read()
        companies_data = parse_company_excel(content)
        
        if not companies_data:
            # Re-read to get headers for debugging
            await file.seek(0)
            import openpyxl, io
            wb = openpyxl.load_workbook(io.BytesIO(await file.read()))
            headers = [str(cell.value) for cell in wb.active[1] if cell.value]
            raise HTTPException(status_code=400, detail=f"No valid companies found. Detected headers: {headers}. Required: 'name' and 'slug' (or Hebrew equivalents).")
            
        imported_count = 0
        skipped_count = 0
        
        # Check for existing slugs to avoid duplicates
        result = await db.execute(select(Company.slug))
        existing_slugs = set(result.scalars().all())
        
        for data in companies_data:
            if data['slug'] in existing_slugs:
                skipped_count += 1
                continue
                
            db_company = Company(**data)
            db.add(db_company)
            existing_slugs.add(data['slug'])
            imported_count += 1
            
        await db.commit()
        return {
            "message": f"Successfully imported {imported_count} companies",
            "imported": imported_count,
            "skipped": skipped_count
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error importing companies: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")

@router.post("/", response_model=CompanyRead)
async def create_company(
    company: CompanyCreate, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("companies", "write"))
):
    data = company.model_dump()
    logger.info(f"Creating company with data: {data}")
    db_company = Company(**data)
    db.add(db_company)
    await db.commit()
    await db.refresh(db_company)
    return db_company

@router.get("/", response_model=list[CompanyRead])
async def get_companies(
    skip: int = 0, limit: int = 100,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(check_any_permission(COMPANY_READERS, "read"))
):
    result = await db.execute(select(Company).offset(skip).limit(limit))
    return result.scalars().all()

@router.get("/{company_id}", response_model=CompanyRead)
async def get_company(
    company_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(check_any_permission(COMPANY_READERS, "read"))
):
    db_company = await db.get(Company, company_id)
    if not db_company:
        raise HTTPException(status_code=404, detail="Company not found")
    return db_company

@router.put("/{company_id}", response_model=CompanyRead)
async def update_company(
    company_id: UUID, 
    company_update: CompanyUpdate, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_any_permission(["companies", "portfolio.home", "portfolio.employees"], "write"))
):
    db_company = await db.get(Company, company_id)
    if not db_company:
        raise HTTPException(status_code=404, detail="Company not found")
    
    update_data = company_update.model_dump(exclude_unset=True)
    if not user_can(current_user, "companies", "write"):
        # Portfolio editors change only their own section of the company record
        for field in update_data:
            key = PORTFOLIO_FIELDS.get(field)
            if not key or not user_can(current_user, key, "write"):
                raise HTTPException(status_code=403, detail=f"Write permission required for {field}")
    logger.info(f"Updating company {company_id} with data: {update_data}")
    for key, value in update_data.items():
        setattr(db_company, key, value)
    
    await db.commit()
    await db.refresh(db_company)
    return db_company

@router.delete("/{company_id}")
async def delete_company(
    company_id: UUID, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("companies", "write"))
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
