from fastapi import FastAPI
from app.db.session import engine

from app.routers import companies, smtp_config, forms, tickets, employees, knowledge, auth, users
from fastapi.staticfiles import StaticFiles
import os

app = FastAPI(title="Service Desk API")

# Ensure upload directory exists
os.makedirs("data/uploads", exist_ok=True)
app.mount("/static", StaticFiles(directory="data/uploads"), name="static")

app.include_router(auth.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(companies.router, prefix="/api")
app.include_router(smtp_config.router, prefix="/api")
app.include_router(smtp_config.global_router, prefix="/api")
app.include_router(forms.router, prefix="/api")
app.include_router(tickets.router, prefix="/api")
app.include_router(employees.router, prefix="/api")
app.include_router(knowledge.router, prefix="/api")

@app.on_event("startup")
async def startup():
    # Check DB connection
    async with engine.begin() as conn:
        print("Database connection established")

@app.get("/")
async def root():
    return {"message": "Service Desk API is running"}
