from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os

from app.routers import (
    companies, auth, users, employees, smtp, 
    article_forms, articles, company_notes,
    domains, topology
)

app = FastAPI(
    title="Service Desk API",
    version="1.2.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json"
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # В продакшене ограничить до вашего домена
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API Routers
app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(users.router, prefix="/api/users", tags=["Users"])
app.include_router(companies.router, prefix="/api", tags=["Companies"])
app.include_router(employees.router, prefix="/api", tags=["Employees"])
app.include_router(smtp.router, prefix="/api", tags=["SMTP"])
app.include_router(article_forms.router, prefix="/api", tags=["Article Forms"])
app.include_router(articles.router, prefix="/api", tags=["Articles"])
app.include_router(company_notes.router, prefix="/api", tags=["Company Notes"])
app.include_router(domains.router, prefix="/api/domains", tags=["Domains"])
app.include_router(topology.router, prefix="/api/topology", tags=["Topology"])

# Serve static files for article images
os.makedirs("uploads/articles", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

@app.get("/api/")
async def root():
    return {"message": "Service Desk API v1.2.0 is running"}
