from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.db.session import engine

from app.routers import companies, smtp_config, forms, tickets, employees, knowledge, auth, users, company_notes, article_attachments, domains, domain_settings, domain_recipients, network_topology
from fastapi.staticfiles import StaticFiles
import os

import app.celery_app
app = FastAPI(
    title="Service Desk API",
    debug=True,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json"
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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
app.include_router(company_notes.router, prefix="/api")
app.include_router(article_attachments.router, prefix="/api")
app.include_router(domains.router, prefix="/api")
app.include_router(domain_settings.router, prefix="/api")
app.include_router(domain_recipients.router, prefix="/api")
app.include_router(network_topology.router, prefix="/api/topology", tags=["topology"])

from app.routers import backup
app.include_router(backup.router, prefix="/api")

@app.get("/")
async def root():
    return {"message": "Service Desk API is running"}
