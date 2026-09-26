from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db
from app.models.form_schema import FormSchema
from app.models.company import Company
from app.schemas.form import FormSchemaCreate, FormSchemaRead, FormSchemaCopy
from uuid import UUID
from app.dependencies import check_any_permission, check_permission
from app.models.user import User

router = APIRouter(prefix="/forms", tags=["forms"])

@router.get("/schema/{company_id}", response_model=FormSchemaRead)
async def get_form_schema(
    company_id: UUID, 
    schema_type: str = "TICKET", 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_any_permission(["tickets.submit", "tickets.forms"], "read"))
):
    result = await db.execute(
        select(FormSchema)
        .where(FormSchema.company_id == company_id)
        .where(FormSchema.schema_type == schema_type)
        .order_by(FormSchema.version.desc())
    )
    schema = result.scalars().first()
    
    if not schema:
        raise HTTPException(status_code=404, detail="Schema not found for this company")
    
    return schema

@router.put("/schema/{company_id}", response_model=FormSchemaRead)
async def save_form_schema(
    company_id: UUID, 
    schema_in: FormSchemaCreate, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("tickets.forms", "write"))
):
    # Verify company exists
    if not await db.get(Company, company_id):
        raise HTTPException(status_code=404, detail="Company not found")

    # Check for existing latest version to bump or update
    result = await db.execute(
        select(FormSchema)
        .where(FormSchema.company_id == company_id)
        .where(FormSchema.schema_type == schema_in.schema_type)
        .order_by(FormSchema.version.desc())
    )
    latest_schema = result.scalars().first()
    
    new_version = 1
    if latest_schema:
        # Simple strategy: Always create new version for history
        new_version = latest_schema.version + 1
        
    new_schema = FormSchema(
        company_id=company_id,
        schema_type=schema_in.schema_type,
        json_schema=schema_in.json_schema,
        ui_schema=schema_in.ui_schema,
        excel_export_config=schema_in.excel_export_config,
        version=new_version
    )
    
    db.add(new_schema)
    await db.commit()
    await db.refresh(new_schema)
    
    return new_schema

@router.post("/schema/{target_company_id}/copy", response_model=FormSchemaRead)
async def copy_form_schema(
    target_company_id: UUID,
    copy_in: FormSchemaCopy,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("tickets.forms", "write"))
):
    # Verify target company exists
    if not await db.get(Company, target_company_id):
        raise HTTPException(status_code=404, detail="Target Company not found")

    # Verify source company exists
    if not await db.get(Company, copy_in.source_company_id):
        raise HTTPException(status_code=404, detail="Source Company not found")

    # Fetch latest schema of source
    result = await db.execute(
        select(FormSchema)
        .where(FormSchema.company_id == copy_in.source_company_id)
        .where(FormSchema.schema_type == copy_in.schema_type)
        .order_by(FormSchema.version.desc())
    )
    source_schema = result.scalars().first()

    if not source_schema:
        raise HTTPException(status_code=404, detail="No schema found for source company")

    # Check for existing latest version of target to bump
    result_target = await db.execute(
        select(FormSchema)
        .where(FormSchema.company_id == target_company_id)
        .where(FormSchema.schema_type == copy_in.schema_type)
        .order_by(FormSchema.version.desc())
    )
    latest_target_schema = result_target.scalars().first()
    
    new_version = 1
    if latest_target_schema:
        new_version = latest_target_schema.version + 1

    # Create new schema for target
    new_schema = FormSchema(
        company_id=target_company_id,
        schema_type=copy_in.schema_type,
        json_schema=source_schema.json_schema,
        ui_schema=source_schema.ui_schema,
        excel_export_config=source_schema.excel_export_config,
        version=new_version
    )
    
    db.add(new_schema)
    await db.commit()
    await db.refresh(new_schema)
    
    return new_schema
