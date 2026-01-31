import asyncio
import sys
import os
sys.path.append(os.getcwd())

from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.employee import Employee
from app.models.user import User, UserRole
from app.core.security import get_password_hash
from sqlalchemy import select
import uuid

async def seed_data():
    async with AsyncSessionLocal() as session:
        # Check if companies exist
        result = await session.execute(select(Company))
        if result.scalars().first():
            print("Companies already exist. Skipping.")
            return

        print("Seeding companies...")
        
        # Company 1: TechCorp
        comp1_id = uuid.uuid4()
        comp1 = Company(
            id=comp1_id,
            name="TechCorp Solutions",
            slug="techcorp",
            is_active=True,
            portfolio_data={
                "general": [{"label": "Status", "value": "Platinum"}],
                "services_location": [{"label": "HQ", "value": "New York"}],
                "used_services": [{"label": "Cloud", "value": "AWS"}]
            }
        )
        
        # Company 2: GreenEnergy
        comp2_id = uuid.uuid4()
        comp2 = Company(
            id=comp2_id,
            name="Green Energy Ltd",
            slug="green",
            is_active=True
        )

        session.add(comp1)
        session.add(comp2)
        
        # Employees for TechCorp
        emp1 = Employee(
            company_id=comp1_id,
            full_name="John Doe",
            email="john@techcorp.com",
            position="Manager"
        )
        emp2 = Employee(
            company_id=comp1_id,
            full_name="Jane Smith",
            email="jane@techcorp.com",
            position="Engineer"
        )
        
        session.add(emp1)
        session.add(emp2)

        # Create a Technician user too
        tech_user = User(
            username="tech",
            email="tech@example.com",
            hashed_password=get_password_hash("tech123"),
            full_name="Technician User",
            role=UserRole.TECHNICIAN
        )
        session.add(tech_user)

        await session.commit()
        print("Seeding complete: TechCorp, Green Energy, and Technician user (tech/tech123) created.")

if __name__ == "__main__":
    asyncio.run(seed_data())
