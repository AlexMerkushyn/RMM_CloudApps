from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from app.core.limiter import limiter
from app.db.session import engine
from starlette.middleware.base import BaseHTTPMiddleware
from fastapi import Request, Response

from app.routers import companies, smtp_config, employees, employee_devices, knowledge, auth, users, company_notes, article_attachments, domains, domain_settings, domain_recipients, domain_integrations, network_topology, infrastructure_diagram, internal_kms, feedback, mfa, tls, mail2priority, mail_templates, whatsapp, wa_relay, firewall, acronis, acronis_data, portfolio_home, m365, acronis_billing, acronis_finance, priority_sync, ad_sync, priority_connection, employee_site, employee_view_templates, notifications, diagnostics, screenconnect, work_procedures, cdata, documents, employee_mail, telephony, voice_ai, health, service_calls, service_calls_public, service_calls_tasks
from fastapi.staticfiles import StaticFiles
import os

import app.celery_app
from app.core.config import settings
from starlette.exceptions import HTTPException as StarletteHTTPException

# A default or short JWT key would let anyone forge tokens: refuse to start
if settings.SECRET_KEY in ("default_secret", "") or len(settings.SECRET_KEY) < 32:
    raise RuntimeError("SECRET_KEY is not set (or shorter than 32 characters) in backend/.env")

from app.version import VERSION as APP_VERSION  # noqa: E402

app = FastAPI(
    title="Service Desk API",
    version=APP_VERSION,   # app/version.py — bumped on every release (CLAUDE.md «Releases»)
    debug=settings.DEBUG,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json"
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

SERVER_ERROR_TEXT = "שגיאת שרת. נסו שוב, ואם זה חוזר — פנו למנהל המערכת"
DB_DOWN_TEXT = "השרת אינו זמין כרגע: אין חיבור למסד הנתונים. פנו למנהל המערכת"


@app.exception_handler(Exception)
async def _unhandled_error(request: Request, exc: Exception):
    """
    An error no endpoint handled (incident 2026-11-20, docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md): the answer says what it is
    in Hebrew — 503 when the database is unreachable, else 500 — so the page never shows its own text for the action
    instead (the login screen said «שם משתמש או סיסמה שגויים» for 19 hours while the database was down). The error is
    still logged by the server as before; nothing of it goes to the client.
    """
    from fastapi.responses import JSONResponse
    from app.services import health
    if await health.db_down():
        return JSONResponse({"detail": DB_DOWN_TEXT, "code": "db_unavailable"}, status_code=503)
    return JSONResponse({"detail": SERVER_ERROR_TEXT, "code": "server_error"}, status_code=500)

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
    allow_credentials=False,     # the session cookie is same-origin only (SPA behind nginx / the vite proxy); Bearer needs no credentials mode
    allow_methods=["*"],
    allow_headers=["*"],
)

# Custom Security Headers Middleware
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        # HSTS is sent by nginx only when enabled in ניהול → SSL (routers/tls.py): a fixed header here pinned
        # browsers to HTTPS for a year even when HTTPS was off or not reachable from outside
        # Content Security Policy (CSP): the API answers JSON and files, never a page that needs scripts — everything is
        # blocked except the interactive docs (Swagger UI needs inline scripts); the SPA's own policy is set by nginx
        # (scripts/tls/servicedesk-nginx). Audit 2026-11-06 (2-M3): the old policy allowed unsafe-inline / unsafe-eval everywhere.
        if request.url.path.startswith(("/api/docs", "/api/redoc", "/api/openapi")):
            csp = (
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                "img-src 'self' data: https://fastapi.tiangolo.com; "
                "connect-src 'self'; frame-src 'none'; frame-ancestors 'none'"
            )
        else:
            csp = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        # Endpoints may set a stricter policy (e.g. diagram previews)
        if "content-security-policy" not in response.headers:
            response.headers["Content-Security-Policy"] = csp
        return response

app.add_middleware(SecurityHeadersMiddleware)


class RemoteAccessMiddleware(BaseHTTPMiddleware):
    """
    Cloudflare Tunnel ingress (services/remote_access.py, docs/REMOTE_ACCESS.md). Through the tunnel every API call
    needs a valid, signed Cloudflare Access JWT (except bypass paths such as webhooks); the claims go to
    request.state.cf_identity, compared with the portal user in dependencies.get_current_user.
    """
    async def dispatch(self, request: Request, call_next):
        from fastapi.responses import JSONResponse
        from app.services import remote_access as ra
        try:
            cfg = await ra.load()
        except Exception:
            if request.headers.get("x-portal-ingress") == "tunnel":
                return JSONResponse({"detail": "הגדרות הגישה מרחוק לא זמינות", "code": "cf_unavailable"}, status_code=503)
            cfg = ra.normalize({})
        request.state.remote_cfg = cfg
        request.state.ingress = ra.ingress(request, cfg)
        request.state.cf_identity = None
        path = request.url.path
        if path.startswith("/api") and ra.direct_refused(request, cfg):
            return JSONResponse({"detail": f"הפורטל זמין רק דרך {cfg['tunnel_url'] or 'Cloudflare'}", "code": "direct_locked",
                                 "url": cfg["tunnel_url"]}, status_code=403)
        if request.state.ingress == "tunnel" and path.startswith("/api") and not ra.bypassed(path, cfg) \
                and (cfg["verify_every_request"] or path.startswith("/api/auth/sso")):
            try:
                request.state.cf_identity = await ra.verify(request.headers.get("cf-access-jwt-assertion"), cfg)
            except ra.AccessDenied as e:
                return JSONResponse({"detail": str(e), "code": e.code}, status_code=401)
        return await call_next(request)


app.add_middleware(RemoteAccessMiddleware)

# Authorization is enforced by endpoint dependencies only (app/dependencies.py);
# the former URL-prefix RBACMiddleware was removed on 2026-09-26.

# Ensure directories exist
os.makedirs("data/uploads", exist_ok=True)


class PublicUploads(StaticFiles):
    """
    Article images and videos (/static/<name>). Attachments live in subfolders of the same
    directory and are served only through their permission-checked download endpoints.
    """
    PRIVATE_DIRS = ("attachments", "kms_attachments")

    async def get_response(self, path, scope):
        first = path.replace("\\", "/").lstrip("/").split("/", 1)[0]
        if first in self.PRIVATE_DIRS:
            raise StarletteHTTPException(status_code=404)
        return await super().get_response(path, scope)


app.mount("/static", PublicUploads(directory="data/uploads"), name="static")

app.include_router(auth.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(companies.router, prefix="/api")
app.include_router(smtp_config.global_router, prefix="/api")
app.include_router(employee_devices.router, prefix="/api")
app.include_router(employees.router, prefix="/api")
app.include_router(employee_site.router, prefix="/api")
app.include_router(work_procedures.router, prefix="/api")
app.include_router(documents.router, prefix="/api")
app.include_router(employee_mail.router, prefix="/api")
app.include_router(employee_view_templates.router, prefix="/api")
app.include_router(notifications.router, prefix="/api")
app.include_router(diagnostics.router, prefix="/api")
app.include_router(health.router, prefix="/api")
app.include_router(screenconnect.router, prefix="/api")
app.include_router(service_calls.router, prefix="/api")
app.include_router(service_calls_tasks.router, prefix="/api")      # «משימות» (owner 2026-11-28) — every signed-in user, scoped
app.include_router(service_calls_public.router, prefix="/api")     # the survey page — no sign-in (token only)
app.include_router(telephony.router, prefix="/api")
app.include_router(voice_ai.router, prefix="/api")
app.include_router(cdata.router, prefix="/api")
app.include_router(knowledge.router, prefix="/api")
app.include_router(company_notes.router, prefix="/api")
app.include_router(article_attachments.router, prefix="/api")
app.include_router(domains.router, prefix="/api")
app.include_router(domain_settings.router, prefix="/api")
app.include_router(domain_recipients.router, prefix="/api")
app.include_router(domain_integrations.router, prefix="/api")
app.include_router(feedback.router, prefix="/api")
app.include_router(mfa.router, prefix="/api")
app.include_router(tls.router, prefix="/api")
app.include_router(mail2priority.router, prefix="/api")
app.include_router(priority_connection.router, prefix="/api")
app.include_router(mail_templates.router, prefix="/api")
app.include_router(whatsapp.router, prefix="/api")
app.include_router(wa_relay.router, prefix="/api")
app.include_router(firewall.router, prefix="/api")
app.include_router(acronis.router, prefix="/api")
app.include_router(acronis_data.router, prefix="/api")
app.include_router(network_topology.router, prefix="/api/topology", tags=["topology"])
app.include_router(infrastructure_diagram.router, prefix="/api/infra-diagrams", tags=["infrastructure-diagrams"])

from app.routers import backup, rbac, audit, system, remote_access, release_mail, password_help
app.include_router(release_mail.router, prefix="/api")
app.include_router(password_help.router, prefix="/api")
app.include_router(backup.router, prefix="/api")
app.include_router(rbac.router, prefix="/api")
app.include_router(audit.router, prefix="/api")
app.include_router(system.router, prefix="/api")
app.include_router(remote_access.router, prefix="/api")
app.include_router(portfolio_home.router, prefix="/api")
app.include_router(m365.router, prefix="/api")
app.include_router(priority_sync.router, prefix="/api")
app.include_router(ad_sync.router, prefix="/api")
app.include_router(acronis_billing.router, prefix="/api")
app.include_router(acronis_finance.router, prefix="/api")
app.include_router(internal_kms.router, prefix="/api/kms", tags=["Internal-KMS"])

@app.get("/")
async def root():
    return {"message": "Service Desk API is running"}



@app.on_event("startup")
async def _refuse_weak_secrets():
    """The API does not start with the default / invalid SECRET_KEY or ENCRYPTION_KEY (backend/.env)."""
    import sys
    from app.core.config import settings, weak_secrets
    bad = weak_secrets()
    if bad and "pytest" not in sys.modules and not settings.DEBUG:
        raise RuntimeError(f"{', '.join(bad)} in backend/.env is missing, default or invalid — set a strong value (see .env.example)")


@app.on_event("startup")
async def _firewall_sftp_receiver():
    """The SFTP receiver of FortiGate backups (services/firewall/sftp.py) — listens only while it is on with an approved port."""
    import asyncio
    import sys
    if "pytest" in sys.modules:
        return
    from app.services.firewall.sftp import listener
    app.state.fw_sftp = asyncio.create_task(listener.run())
