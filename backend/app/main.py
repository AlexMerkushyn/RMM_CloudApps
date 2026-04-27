from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from app.core.limiter import limiter
from app.db.session import engine
from starlette.middleware.base import BaseHTTPMiddleware
from fastapi import Request, Response

from app.routers import companies, smtp_config, forms, tickets, employees, knowledge, auth, users, company_notes, article_attachments, domains, domain_settings, domain_recipients, network_topology, infrastructure_diagram, internal_kms
from fastapi.staticfiles import StaticFiles
import os

import app.celery_app
from app.core.rbac_middleware import RBACMiddleware

app = FastAPI(
    title="Service Desk API",
    debug=True,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json"
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Configure CORS
origins = [
    "http://getupway.com",
    "https://getupway.com",
    "http://www.getupway.com",
    "https://www.getupway.com",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
    "http://172.22.15.120",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Custom Security Headers Middleware
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        # Content Security Policy (CSP)
        csp = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob: *; "
            "font-src 'self' data:; "
            "connect-src 'self' *; "
            "frame-src 'none';"
        )
        response.headers["Content-Security-Policy"] = csp
        return response

app.add_middleware(SecurityHeadersMiddleware)

# Add Custom Middleware
app.add_middleware(RBACMiddleware)

# Ensure directories exist
os.makedirs("data/uploads", exist_ok=True)
os.makedirs("app/static/rmm_template", exist_ok=True)

app.mount("/static", StaticFiles(directory="data/uploads"), name="static")
app.mount("/rmm-bin", StaticFiles(directory="app/static/rmm_template"), name="rmm_binaries")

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
app.include_router(infrastructure_diagram.router, prefix="/api/infra-diagrams", tags=["infrastructure-diagrams"])

from app.routers import backup, rmm, rmm_ws, rbac, audit
app.include_router(backup.router, prefix="/api")
app.include_router(rbac.router, prefix="/api")
app.include_router(audit.router, prefix="/api")
app.include_router(internal_kms.router, prefix="/api/kms", tags=["Internal-KMS"])
app.include_router(rmm.router, prefix="/api/rmm", tags=["RMM"])

app.include_router(rmm_ws.router, prefix="/api/ws", tags=["RMM-WS"])

@app.get("/")
async def root():
    return {"message": "Service Desk API is running"}
