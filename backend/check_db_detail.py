import asyncio
import os
from sqlalchemy import text, inspect
from app.db.session import engine

async def check_db():
    async with engine.connect() as conn:
        # Check employees
        print("--- Employees Table ---")
        res = await conn.execute(text("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'employees'"))
        for row in res:
            print(f"Col: {row[0]}, Type: {row[1]}")
        
        # Check knowledge_articles
        print("\n--- Knowledge Articles Table ---")
        res = await conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_name = 'knowledge_articles'"))
        exists = res.scalar() is not None
        print(f"Exists: {exists}")
        if exists:
            res = await conn.execute(text("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'knowledge_articles'"))
            for row in res:
                print(f"Col: {row[0]}, Type: {row[1]}")
            
            res = await conn.execute(text("SELECT count(*) FROM knowledge_articles"))
            print(f"Count: {res.scalar()}")

if __name__ == "__main__":
    asyncio.run(check_db())
