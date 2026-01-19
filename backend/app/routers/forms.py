from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db
from app.models.form_schema import FormSchema
from app.models.company import Company
from app.schemas.form import FormSchemaCreate, FormSchemaRead
from uuid import UUID

router = APIRouter(prefix="/forms", tags=["forms"])

@router.get("/schema/{company_id}", response_model=FormSchemaRead)
async def get_form_schema(company_id: UUID, schema_type: str = "TICKET", db: AsyncSession = Depends(get_db)):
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
    db: AsyncSession = Depends(get_db)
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
        version=new_version
    )
    
    db.add(new_schema)
    await db.commit()
    await db.refresh(new_schema)
    
    return new_schema
