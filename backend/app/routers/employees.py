from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
from uuid import UUID

from app.db.session import get_db
from app.models.employee import Employee
from app.models.company import Company
from app.schemas.employee import EmployeeCreate, EmployeeRead, EmployeeUpdate

router = APIRouter(prefix="/companies/{company_id}/employees", tags=["employees"])

@router.get("/", response_model=List[EmployeeRead])
async def get_employees(company_id: UUID, db: AsyncSession = Depends(get_db)):
    # Verify company exists
    if not await db.get(Company, company_id):
        raise HTTPException(status_code=404, detail="Company not found")

    result = await db.execute(select(Employee).where(Employee.company_id == company_id))
    return result.scalars().all()

@router.post("/", response_model=EmployeeRead, status_code=status.HTTP_201_CREATED)
async def create_employee(company_id: UUID, employee_in: EmployeeCreate, db: AsyncSession = Depends(get_db)):
    if not await db.get(Company, company_id):
        raise HTTPException(status_code=404, detail="Company not found")

    new_employee = Employee(
        company_id=company_id,
        **employee_in.model_dump()
    )
    db.add(new_employee)
    await db.commit()
    await db.refresh(new_employee)
    return new_employee

@router.put("/{employee_id}", response_model=EmployeeRead)
async def update_employee(company_id: UUID, employee_id: UUID, employee_in: EmployeeUpdate, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id)
    )
    employee = result.scalars().first()
    
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    update_data = employee_in.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(employee, key, value)

    await db.commit()
    await db.refresh(employee)
    return employee

@router.delete("/{employee_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_employee(company_id: UUID, employee_id: UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id)
    )
    employee = result.scalars().first()
    
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    await db.delete(employee)
    await db.commit()
