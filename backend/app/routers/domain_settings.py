"""Domain module settings: SMTP (module or system), notification days and types, keyless sources."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_password
from app.db.session import get_db
from app.dependencies import check_permission
from app.models.domain_settings import DEFAULT_NOTIFY_TYPES
from app.schemas.domain_settings import SettingsResponse, SettingsUpdate
from app.services import domain_service as svc
from app.services.domain_email_service import (
    SmtpNotConfigured, get_default_template, render_template, resolve_smtp, send_html,
)
from app.services.domain_intel.integrations import KEYLESS_SOURCES

router = APIRouter(prefix="/domain-settings", tags=["domain-settings"])


async def _response(db: AsyncSession, s) -> SettingsResponse:
    from app.services.system_mail import is_server, system_config
    system = is_server(await system_config(db))
    from app.models.domain_settings import DEFAULT_AUTO_EXCLUDE
    base = SettingsResponse(default_template=get_default_template(), notify_types=svc.notify_types(s),
                            sources=svc.sources(s), system_smtp_configured=system, auto_exclude=list(DEFAULT_AUTO_EXCLUDE))
    if s is None:
        return base
    return base.model_copy(update={
        "id": s.id, "smtp_source": s.smtp_source or "module", "smtp_host": s.smtp_host, "smtp_port": s.smtp_port,
        "smtp_username": s.smtp_username, "has_password": bool(s.smtp_password_enc), "sender_email": s.sender_email,
        "email_template": s.email_template, "notify_days_before": sorted(s.notify_days_before or [1, 2, 7], reverse=True),
        "updated_at": s.updated_at, "digest_enabled": bool(s.digest_enabled), "digest_hour": s.digest_hour if s.digest_hour is not None else 8,
        "digest_last_at": s.digest_last_at, "auto_add": bool(s.auto_add), "auto_exclude": list(s.auto_exclude or []),
    })


@router.get("", response_model=SettingsResponse)
async def get_settings(db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "read"))):
    """No side effects: without a stored row the defaults are returned (M11)."""
    return await _response(db, await svc.get_settings(db))


@router.put("", response_model=SettingsResponse)
async def update_settings(data: SettingsUpdate, db: AsyncSession = Depends(get_db),
                          _user=Depends(check_permission("domains", "write"))):
    s = await svc.get_settings(db, create=True)
    fields = data.model_dump(exclude_unset=True)
    password = fields.pop("smtp_password", None)
    if password is not None:
        s.smtp_password_enc = encrypt_password(password) if password else None
    if "notify_types" in fields:
        unknown = set(fields["notify_types"] or {}) - set(DEFAULT_NOTIFY_TYPES)
        if unknown:
            raise HTTPException(status_code=422, detail=f"סוגי התראות לא מוכרים: {', '.join(sorted(unknown))}")
        fields["notify_types"] = {**svc.notify_types(s), **(fields["notify_types"] or {})}
    if "sources" in fields:
        unknown = set(fields["sources"] or {}) - set(KEYLESS_SOURCES)
        if unknown:
            raise HTTPException(status_code=422, detail=f"מקורות לא מוכרים: {', '.join(sorted(unknown))}")
        fields["sources"] = {**svc.sources(s), **(fields["sources"] or {})}
    if fields.get("email_template") == "":
        fields["email_template"] = None
    if fields.get("digest_enabled") and not s.digest_enabled:
        s.digest_last_at = None          # switched on: the first digest goes at the next chosen hour (domain_digest.send)
    for k, v in fields.items():
        setattr(s, k, v)
    await db.commit()
    await db.refresh(s)
    if fields.get("auto_add") or "auto_exclude" in fields:
        from app.services import home_domains
        home_domains.queue()                 # switched on / the list changed: the pages are read again now
    return await _response(db, s)


@router.post("/test-smtp")
async def test_smtp(db: AsyncSession = Depends(get_db), current_user=Depends(check_permission("domains", "write"))):
    """Send a test e-mail to the current user with the stored settings."""
    try:
        smtp = await resolve_smtp(db)
    except SmtpNotConfigured as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not current_user.email:
        raise HTTPException(status_code=400, detail="למשתמש שלך אין כתובת מייל")
    settings = await svc.get_settings(db)
    body = render_template(settings.email_template if settings else None, domain="test.example.com",
                           expiry_type="SMTP Configuration Test", ssl_expiry="2030-12-31", domain_expiry="2030-12-31")
    ok, err = await send_html(smtp, [current_user.email], "SMTP Test: test.example.com", body)
    if not ok:
        raise HTTPException(status_code=502, detail=f"שליחת המייל נכשלה: {err}")
    return {"message": f"Test email sent to {current_user.email}"}


@router.post("/digest/send")
async def digest_send(db: AsyncSession = Depends(get_db), _user=Depends(check_permission("domains", "write"))):
    """The daily digest now (to the recipients), whatever the hour; the scheduled one still goes at its hour."""
    from app.services import domain_digest
    res = await domain_digest.send(db, force=True)
    if not res.get("sent"):
        raise HTTPException(status_code=409 if res.get("reason") == "nothing to report" else 502,
                            detail={"nothing to report": "אין כרגע על מה לדווח", "no recipients": "אין נמענים פעילים"}.get(res.get("reason"), res.get("reason") or res.get("error") or "השליחה נכשלה"))
    return res
