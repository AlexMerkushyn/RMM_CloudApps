from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File
from fastapi.responses import StreamingResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
from uuid import UUID
import io

from app.db.session import get_db
from app.models.employee import Employee
from app.models.company import Company
from app.schemas.employee import EmployeeCreate, EmployeeRead, EmployeeUpdate, EmployeeBulkDelete
from app.utils.excel_utils import parse_employee_excel, generate_employee_excel, generate_employee_csv
from app.dependencies import check_permission
from app.models.user import User

router = APIRouter(prefix="/companies/{company_id}/employees", tags=["employees"])

@router.get("/", response_model=List[EmployeeRead])
async def get_employees(
    company_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(check_permission("portfolio.employees", "read"))
):
    # Verify company exists
    if not await db.get(Company, company_id):
        raise HTTPException(status_code=404, detail="Company not found")

    result = await db.execute(select(Employee).where(Employee.company_id == company_id))
    return result.scalars().all()

@router.post("/", response_model=EmployeeRead, status_code=status.HTTP_201_CREATED)
async def create_employee(
    company_id: UUID, 
    employee: EmployeeCreate, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.employees", "write"))
):
    if not await db.get(Company, company_id):
        raise HTTPException(status_code=404, detail="Company not found")

    new_employee = Employee(
        company_id=company_id,
        **employee.model_dump()
    )
    db.add(new_employee)
    await db.commit()
    await db.refresh(new_employee)
    return new_employee

@router.put("/{employee_id}", response_model=EmployeeRead)
async def update_employee(
    company_id: UUID, 
    employee_id: UUID, 
    employee_update: EmployeeUpdate, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.employees", "write"))
):
    stmt = select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id)
    result = await db.execute(stmt)
    employee = result.scalars().first()
    
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    update_data = employee_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(employee, key, value)

    await db.commit()
    await db.refresh(employee)
    return employee

@router.delete("/{employee_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_employee(
    company_id: UUID, 
    employee_id: UUID, 
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.employees", "write"))
):
    stmt = select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id)
    result = await db.execute(stmt)
    employee = result.scalars().first()
    
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    await db.delete(employee)
    await db.commit()

@router.post("/bulk-delete/", status_code=status.HTTP_204_NO_CONTENT)
async def bulk_delete_employees(
    company_id: UUID,
    bulk_data: EmployeeBulkDelete,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.employees", "write"))
):
    from sqlalchemy import delete
    stmt = delete(Employee).where(
        Employee.id.in_(bulk_data.ids),
        Employee.company_id == company_id
    )
    await db.execute(stmt)
    await db.commit()

@router.post("/import", status_code=status.HTTP_201_CREATED)
async def import_employees(
    company_id: UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("portfolio.employees", "write"))
):
    """Import employees from Excel file"""
    # Verify company exists
    company = await db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    
    # Check file type
    if not file.filename.endswith(('.xlsx', '.xls')):
        raise HTTPException(status_code=400, detail="File must be an Excel file (.xlsx or .xls)")
    
    # Read file content
    content = await file.read()
    
    # Get custom fields from company settings
    custom_fields = company.employee_settings.get('custom_fields', []) if company.employee_settings else []
    
    try:
        # Parse Excel
        employees_data = parse_employee_excel(content, custom_fields)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse Excel file: {str(e)}")
    
    # Create employees
    created_count = 0
    errors = []
    
    for idx, emp_data in enumerate(employees_data, start=1):
        try:
            # Ensure at least full_name if no other field
            if not emp_data.get('full_name'):
                # Try to construct from available data
                if emp_data.get('email'):
                    emp_data['full_name'] = emp_data['email'].split('@')[0]
                elif emp_data.get('username'):
                    emp_data['full_name'] = emp_data['username']
                else:
                    emp_data['full_name'] = f"Employee {idx}"
            
            new_employee = Employee(
                company_id=company_id,
                **emp_data
            )
            db.add(new_employee)
            created_count += 1
        except Exception as e:
            errors.append({"row": idx, "error": str(e)})
    
    if created_count > 0:
        await db.commit()
    
    return {
        "created": created_count,
        "errors": errors,
        "message": f"Successfully imported {created_count} employees"
    }

@router.get("/export")
async def export_employees(
    company_id: UUID,
    format: str = "excel",  # excel or csv
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(check_permission("portfolio.employees", "read"))
):
    """Export employees to Excel or CSV"""
    # Verify company exists
    company = await db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    
    # Get all employees
    result = await db.execute(select(Employee).where(Employee.company_id == company_id))
    employees = result.scalars().all()
    
    # Convert to dicts
    employees_data = [
        {
            "id": str(emp.id),
            "full_name": emp.full_name,
            "email": emp.email,
            "work_phone": emp.work_phone,
            "mobile_phone": emp.mobile_phone,
            "position": emp.position,
            "username": emp.username,
            "extra_data": emp.extra_data or {},
            "terminated_date": emp.terminated_date
        }
        for emp in employees
    ]
    
    # Get custom fields and labels
    custom_fields = company.employee_settings.get('custom_fields', []) if company.employee_settings else []
    labels = company.employee_settings.get('labels', {}) if company.employee_settings else {}
    
    if format.lower() == "csv":
        # Generate CSV
        csv_content = generate_employee_csv(employees_data, custom_fields, labels)
        return Response(
            content=csv_content,
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=employees_{company.slug}.csv"}
        )
    else:
        # Generate Excel
        excel_content = generate_employee_excel(employees_data, custom_fields, labels)
        return Response(
            content=excel_content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename=employees_{company.slug}.xlsx"}
        )
