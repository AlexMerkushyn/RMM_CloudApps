"""
Acronis Cyber Protect Cloud — read-only integration (docs/acronis/). Stage 1: connection settings, the check,
the tenant tree, a GET-only API explorer (Creator) and the log of every API call.
Nothing is ever created / changed / deleted in Acronis: services/acronis/client.py sends only GET (+ the token request).
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_password
from app.db.session import get_db
from app.dependencies import check_permission, client_ip, require_superuser
from app.models.acronis import AcronisRequest
from app.models.user import User
from app.services.acronis.client import AcronisError, ReadOnlyViolation
from app.services.acronis.store import build_client, get_or_create
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/acronis", tags=["acronis"])
view = check_permission("acronis.view", "read")
settings_read = check_permission("acronis.settings", "read")
settings_write = check_permission("acronis.settings", "write")


def _out(row) -> dict:
    return {"enabled": row.enabled, "datacenter_url": row.datacenter_url, "client_id": row.client_id,
            "client_secret_is_set": bool(row.client_secret_enc), "tenant_id": row.tenant_id, "tenant_name": row.tenant_name,
            "tenant_kind": row.tenant_kind, "last_check_at": row.last_check_at.isoformat() if row.last_check_at else None,
            "last_check_ok": row.last_check_ok, "last_error": row.last_error, "options": row.options or {},
            "updated_at": row.updated_at.isoformat() if row.updated_at else None, "updated_by": row.updated_by}


class SettingsIn(BaseModel):
    enabled: bool = False
    datacenter_url: str = Field("", max_length=255)
    client_id: str = Field("", max_length=64)
    client_secret: Optional[str] = Field(None, max_length=255)    # empty = keep the stored one


@router.get("/settings")
async def get_settings(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    return _out(await get_or_create(db))


@router.put("/settings")
async def save_settings(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    row = await get_or_create(db)
    url = body.datacenter_url.strip().rstrip("/")
    if url and not url.startswith("https://"):
        raise HTTPException(status_code=422, detail="כתובת מרכז הנתונים חייבת להתחיל ב-https://")
    changed_identity = url != (row.datacenter_url or "") or body.client_id.strip() != (row.client_id or "") or bool(body.client_secret)
    row.enabled = body.enabled
    row.datacenter_url = url or None
    row.client_id = body.client_id.strip() or None
    if body.client_secret:
        row.client_secret_enc = encrypt_password(body.client_secret.strip())
    if changed_identity:
        row.tenant_id = row.tenant_name = row.tenant_kind = None
        row.last_check_ok = None
    row.updated_by = user.username
    await db.commit()
    await db.refresh(row)
    await log_audit_event(user_id=user.id, user_name=user.username, action="ACRONIS_SETTINGS_UPDATE", module="acronis",
                          ip_address=client_ip(request), details={"enabled": row.enabled, "datacenter_url": row.datacenter_url})
    return _out(row)


class TestIn(BaseModel):
    settings: Optional[SettingsIn] = None


@router.post("/test")
async def test_connection(body: TestIn, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """Token → the API client (/api/2/clients/{id}) → its tenant → how many direct children. GET only."""
    row = await get_or_create(db)
    s = body.settings
    try:
        client = build_client(row, "check", user.username, base_url=(s.datacenter_url.strip() if s and s.datacenter_url else None),
                              client_id=(s.client_id.strip() if s and s.client_id else None), secret=(s.client_secret if s and s.client_secret else None))
        await client.token()
        details = ["קבלת אסימון (OAuth2 client credentials) — תקין"]
        info = await client.get(f"/api/2/clients/{client.client_id}")
        tenant_id = (info or {}).get("tenant_id")
        details.append(f"API client: {(info or {}).get('type', '')} · tenant {tenant_id}")
        tenant = await client.get(f"/api/2/tenants/{tenant_id}") if tenant_id else {}
        name, kind = tenant.get("name"), tenant.get("kind")
        details.append(f"שייך ל: {name} ({kind})")
        try:
            children = await client.get(f"/api/2/tenants/{tenant_id}/children")
            items = (children or {}).get("items") or []
            details.append(f"לקוחות/תתי-חשבונות ישירים: {len(items)}")
        except AcronisError as e:
            details.append(f"רשימת תתי-חשבונות לא זמינה: {e}")
    except ReadOnlyViolation as e:
        raise HTTPException(status_code=400, detail=str(e))
    except AcronisError as e:
        if not s:
            row.last_check_at, row.last_check_ok, row.last_error = datetime.now(timezone.utc), False, str(e)
            await db.commit()
        return {"ok": False, "message": str(e), "details": []}
    if not s or (s and not s.client_secret and s.client_id.strip() == (row.client_id or "")):
        row.tenant_id, row.tenant_name, row.tenant_kind = tenant_id, name, kind
        row.last_check_at, row.last_check_ok, row.last_error = datetime.now(timezone.utc), True, None
        await db.commit()
    return {"ok": True, "message": f"מחובר ל-Acronis: {name}", "details": details, "tenant": {"id": tenant_id, "name": name, "kind": kind}}


@router.get("/tenants")
async def tenants(parent_id: Optional[str] = None, db: AsyncSession = Depends(get_db), user: User = Depends(view)):
    """Direct children of a tenant (default: the API client's tenant) with name / kind / status. Read-only."""
    row = await get_or_create(db)
    if not row.enabled:
        raise HTTPException(status_code=409, detail="האינטגרציה עם Acronis כבויה")
    parent = parent_id or row.tenant_id
    if not parent:
        raise HTTPException(status_code=409, detail="יש לבדוק את החיבור קודם (כדי לזהות את החשבון הראשי)")
    try:
        client = build_client(row, "tenants", user.username)
        ids = ((await client.get(f"/api/2/tenants/{parent}/children")) or {}).get("items") or []
        items = []
        for i in range(0, len(ids), 100):
            chunk = ids[i:i + 100]
            data = await client.get("/api/2/tenants", params={"uuids": ",".join(chunk)})
            items += (data or {}).get("items") or []
    except AcronisError as e:
        raise HTTPException(status_code=502, detail=f"Acronis: {e}")
    keep = ("id", "name", "kind", "enabled", "parent_id", "customer_type", "ancestral_access", "has_children", "language",
            "mfa_status", "pricing_mode", "created_at", "updated_at", "customer_id", "brand_id")
    out = [{k: t.get(k) for k in keep if k in t} for t in items]
    out.sort(key=lambda t: (t.get("kind") != "folder", t.get("kind") != "partner", (t.get("name") or "").lower()))
    return {"parent_id": parent, "items": out}


@router.get("/explorer")
async def explorer(path: str = Query(..., max_length=1000), tenant_scope: Optional[str] = Query(None, max_length=64),
                   db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """Creator only: a GET to any /api/... path of Acronis (for studying the API). Nothing but GET can be sent."""
    row = await get_or_create(db)
    try:
        client = build_client(row, "explorer", user.username)
        return {"ok": True, "data": await client.get(path, tenant_id=tenant_scope or None)}
    except ReadOnlyViolation as e:
        raise HTTPException(status_code=400, detail=str(e))
    except AcronisError as e:
        return {"ok": False, "status": e.status, "error": str(e), "data": e.body}


@router.get("/requests")
async def requests_log(limit: int = Query(200, ge=1, le=1000), db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    rows = (await db.execute(select(AcronisRequest).order_by(desc(AcronisRequest.id)).limit(limit))).scalars().all()
    return [{"at": r.created_at.isoformat() if r.created_at else None, "method": r.method, "path": r.path, "status": r.status,
             "ms": r.duration_ms, "tenant_scope": r.tenant_scope, "error": r.error, "source": r.source, "user": r.user_name} for r in rows]
