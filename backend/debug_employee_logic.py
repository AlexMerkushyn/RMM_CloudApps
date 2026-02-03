import asyncio
import traceback
from uuid import UUID
from app.db.session import AsyncSessionLocal
from app.models.employee import Employee
from app.schemas.employee import EmployeeUpdate
from sqlalchemy import select

async def debug_update():
    company_id = UUID("508971e3-cf43-480c-b355-c8f2c985acbb")
    employee_id = UUID("847a9b36-be1f-4514-ad7d-f4c88b99ede5")
    employee_update = EmployeeUpdate(terminated_date="2026-02-01T20:00:00Z")
    
    async with AsyncSessionLocal() as db:
        try:
            print(f"Fetching employee {employee_id}...")
            stmt = select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id)
            result = await db.execute(stmt)
            employee = result.scalars().first()
            
            if not employee:
                print("Employee not found!")
                return

            print(f"Updating employee... Current terminated_date: {employee.terminated_date}")
            update_data = employee_update.model_dump(exclude_unset=True)
            for key, value in update_data.items():
                print(f"Setting {key} to {value} (type: {type(value)})")
                setattr(employee, key, value)

            print("Committing...")
            await db.commit()
            await db.refresh(employee)
            print(f"Success! New terminated_date: {employee.terminated_date}")
            
        except Exception as e:
            print("--- ERROR DETECTED ---")
            print(f"Exception: {type(e).__name__}: {str(e)}")
            traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(debug_update())
