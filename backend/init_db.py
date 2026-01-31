import asyncio
import sys
import os
sys.path.append(os.getcwd())

from app.db.session import engine
from app.models.base import Base
# Import all models to register them
from app.models.user import User
from app.models.company import Company
from app.models.employee import Employee
from app.models.smtp import SmtpConfig
from app.models.ticket import Ticket
from app.models.knowledge_article import KnowledgeArticle
from app.models.form_schema import FormSchema

async def init_db():
    async with engine.begin() as conn:
        print("Creating all tables...")
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        print("Tables created.")

if __name__ == "__main__":
    asyncio.run(init_db())
