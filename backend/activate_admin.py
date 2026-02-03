import os
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

load_dotenv()

engine = create_engine(os.getenv('DATABASE_URL'))
with engine.connect() as conn:
    conn.execute(text("UPDATE users SET is_active = TRUE WHERE username = 'admin'"))
    conn.commit()
    print("Admin user activated successfully.")
