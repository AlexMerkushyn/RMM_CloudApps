"""
Optional integrations of the domain module (Cloudflare, SecurityTrails, VirusTotal, OTX,
Safe Browsing, AbuseIPDB). Secrets are Fernet-encrypted and never returned; everything works
without any of them (docs/PROJECT_STATE.md §5.7).
"""
from datetime import datetime
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_password, encrypt_password
from app.db.session import get_db
from app.dependencies import check_permission
from app.models.domain import Domain
from app.models.domain_scan import DomainIntegration
from app.routers.domains import _add_urls
from app.schemas.domain import CloudflareImport, IntegrationCreate, IntegrationResponse, IntegrationUpdate
from app.services.domain_intel import integrations as ig
from app.services.domain_intel.common import USER_AGENT, short_error

router = APIRouter(prefix="/domain-integrations", tags=["domain-integrations"])
CONFIG_KEYS = {"scheduled"}


def _out(i: DomainIntegration) -> IntegrationResponse:
    return IntegrationResponse(id=i.id, provider=i.provider, name=i.name, enabled=i.enabled, has_secret=bool(i.secret_enc),
                               config=i.config or {}, last_test_at=i.last_test_at, last_test_ok=i.last_test_ok,
                               last_test_message=i.last_test_message)


def _config(provider: str, config: dict) -> dict:
    unknown = set(config) - CONFIG_KEYS
    if unknown:
        raise HTTPException(status_code=422, detail=f"הגדרות לא מוכרות: {', '.join(sorted(unknown))}")
    return {**ig.PROVIDERS[provider].get("default_config", {}), **{k: bool(v) for k, v in config.items()}}


async def _get(db, integration_id) -> DomainIntegration:
    i = await db.get(DomainIntegration, integration_id)
    if not i:
        raise HTTPException(status_code=404, detail="Integration not found")
    return i


def _secret(i: DomainIntegration) -> str:
    try:
        return decrypt_password(bytes(i.secret_enc))
    except Exception:
        raise HTTPException(status_code=400, detail="לא ניתן לפענח את המפתח (ENCRYPTION_KEY השתנה?) — יש להזין אותו מחדש")


@router.get("")
async def list_integrations(db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "read"))):
    rows = (await db.execute(select(DomainIntegration).order_by(DomainIntegration.provider, DomainIntegration.name))).scalars().all()
    return {
        "providers": [{"key": k, **{m: v for m, v in meta.items() if m != "default_config"},
                       "default_config": meta.get("default_config", {})} for k, meta in ig.PROVIDERS.items()],
        "keyless": [{"key": k, **meta} for k, meta in ig.KEYLESS_SOURCES.items()],
        "items": [_out(i) for i in rows],
    }


@router.post("", response_model=IntegrationResponse, status_code=201)
async def create_integration(data: IntegrationCreate, db: AsyncSession = Depends(get_db),
                             _user=Depends(check_permission("domains", "write"))):
    if data.provider not in ig.PROVIDERS:
        raise HTTPException(status_code=422, detail="ספק לא מוכר")
    if not ig.PROVIDERS[data.provider]["multiple"]:
        if (await db.execute(select(DomainIntegration.id).where(DomainIntegration.provider == data.provider))).first():
            raise HTTPException(status_code=400, detail="אינטגרציה זו כבר מוגדרת — יש לערוך את הקיימת")
    i = DomainIntegration(provider=data.provider, name=data.name.strip(), enabled=data.enabled,
                          secret_enc=encrypt_password(data.secret.strip()), config=_config(data.provider, data.config))
    db.add(i)
    await db.commit()
    await db.refresh(i)
    return _out(i)


@router.put("/{integration_id}", response_model=IntegrationResponse)
async def update_integration(integration_id: UUID, data: IntegrationUpdate, db: AsyncSession = Depends(get_db),
                             _user=Depends(check_permission("domains", "write"))):
    i = await _get(db, integration_id)
    if data.name is not None:
        i.name = data.name.strip()
    if data.secret is not None:
        i.secret_enc = encrypt_password(data.secret.strip())
        i.last_test_at = i.last_test_ok = i.last_test_message = None
    if data.enabled is not None:
        i.enabled = data.enabled
    if data.config is not None:
        i.config = _config(i.provider, data.config)
    await db.commit()
    await db.refresh(i)
    return _out(i)


@router.delete("/{integration_id}")
async def delete_integration(integration_id: UUID, db: AsyncSession = Depends(get_db),
                             _user=Depends(check_permission("domains", "write"))):
    i = await _get(db, integration_id)
    await db.delete(i)
    await db.commit()
    return {"message": "Integration deleted"}


@router.post("/{integration_id}/test", response_model=IntegrationResponse)
async def test_integration(integration_id: UUID, db: AsyncSession = Depends(get_db),
                           _user=Depends(check_permission("domains", "write"))):
    i = await _get(db, integration_id)
    secret = _secret(i)
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=20) as client:
        try:
            message = await ig.TESTERS[i.provider](client, secret)
            ok = True
        except Exception as e:
            message, ok = short_error(e), False
    i.last_test_at = datetime.utcnow()
    i.last_test_ok = ok
    i.last_test_message = message[:500]
    await db.commit()
    await db.refresh(i)
    return _out(i)


@router.get("/{integration_id}/zones")
async def cloudflare_zones(integration_id: UUID, db: AsyncSession = Depends(get_db),
                           _user=Depends(check_permission("domains", "write"))):
    """Zones of a Cloudflare account, with a flag for those already monitored (for the import dialog)."""
    i = await _get(db, integration_id)
    if i.provider != "cloudflare":
        raise HTTPException(status_code=400, detail="רק לאינטגרציית Cloudflare")
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}) as client:
        try:
            zones = await ig.cloudflare_list_zones(client, _secret(i))
        except ig.IntegrationError as e:
            raise HTTPException(status_code=502, detail=str(e))
        except httpx.HTTPError as e:
            raise HTTPException(status_code=502, detail=f"Cloudflare: {short_error(e)}")
    tracked = set((await db.execute(select(Domain.url))).scalars().all())
    return [{"name": z["name"], "status": z.get("status"), "plan": (z.get("plan") or {}).get("name"),
             "tracked": z["name"] in tracked} for z in sorted(zones, key=lambda z: z["name"])]


@router.post("/import-cloudflare")
async def import_cloudflare(data: CloudflareImport, db: AsyncSession = Depends(get_db),
                            _user=Depends(check_permission("domains", "write"))):
    i = await _get(db, data.integration_id)
    if i.provider != "cloudflare":
        raise HTTPException(status_code=400, detail="רק לאינטגרציית Cloudflare")
    created, skipped = await _add_urls(db, data.zones)
    return {"count": len(created), "skipped": [s.model_dump() for s in skipped]}
