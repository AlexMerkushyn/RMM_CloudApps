"""
SSL of the portal's own site — Creator only (docs/PROJECT_STATE.md §5.14).
Upload (PEM/DER/PFX), self-signed, Let's Encrypt (HTTP-01 / DNS-01 Cloudflare, Celery), activation through
the root helper, HTTP→HTTPS redirect, HSTS, live check, history.
"""
import os
import secrets
from datetime import datetime, timedelta
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import client_ip, require_superuser
from app.models.domain_scan import DomainIntegration
from app.models.system_settings import SystemSettings
from app.models.tls import TlsCertificate, TlsEvent
from app.models.user import User
from app.services import tls_service as tls
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/tls", tags=["tls"])
CONFIRM_SECONDS = 180


class CertOut(BaseModel):
    id: UUID
    name: str
    source: str
    status: str
    domains: list
    issuer: Optional[str] = None
    subject: Optional[str] = None
    not_before: Optional[datetime] = None
    not_after: Optional[datetime] = None
    serial: Optional[str] = None
    fingerprint: Optional[str] = None
    key_type: Optional[str] = None
    acme_email: Optional[str] = None
    acme_challenge: Optional[str] = None
    acme_integration_id: Optional[UUID] = None
    acme_staging: bool = False
    auto_renew: bool = False
    last_renew_at: Optional[datetime] = None
    last_error: Optional[str] = None
    last_log: Optional[str] = None
    created_at: Optional[datetime] = None
    is_active: bool = False

    class Config:
        from_attributes = True


class EventOut(BaseModel):
    id: UUID
    certificate_id: Optional[UUID] = None
    created_at: datetime
    action: str
    ok: bool
    message: Optional[str] = None
    user_name: Optional[str] = None

    class Config:
        from_attributes = True


class SelfSignedIn(BaseModel):
    name: Optional[str] = Field(default=None, max_length=200)
    domains: List[str] = Field(min_length=1, max_length=20)
    days: int = Field(default=825, ge=1, le=3650)


class LetsEncryptIn(BaseModel):
    name: Optional[str] = Field(default=None, max_length=200)
    domains: List[str] = Field(min_length=1, max_length=20)
    email: EmailStr
    challenge: str = Field(default="http-01", pattern="^(http-01|dns-cloudflare)$")
    integration_id: Optional[UUID] = None
    staging: bool = False
    auto_renew: bool = True


class SettingsIn(BaseModel):
    https: bool
    redirect: bool = True
    hsts: bool = False
    server_names: List[str] = Field(min_length=1, max_length=20)
    active_cert_id: Optional[UUID] = None
    https_port: int = Field(default=443, ge=1, le=65535)


class HttpTestIn(BaseModel):
    domain: str = Field(min_length=1, max_length=253)


def _bad(detail: str, code: int = 400):
    raise HTTPException(status_code=code, detail=detail)


async def _settings(db: AsyncSession) -> SystemSettings:
    row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
    if row is None:
        row = SystemSettings(id=1)
        db.add(row)
        await db.flush()
    return row


async def _event(db: AsyncSession, user: User | None, action: str, ok: bool, message: str, cert_id=None):
    db.add(TlsEvent(certificate_id=cert_id, action=action, ok=ok, message=(message or "")[:4000],
                    user_name=user.username if user else "system"))


def _out(c: TlsCertificate, active_id) -> CertOut:
    o = CertOut.model_validate(c)
    o.is_active = active_id is not None and c.id == active_id
    return o


async def _get(db, cert_id) -> TlsCertificate:
    c = await db.get(TlsCertificate, cert_id)
    if not c:
        _bad("Certificate not found", 404)
    return c


def _save(cert_id, fullchain: bytes, key_pem: bytes):
    try:
        tls.save(cert_id, fullchain, key_pem)
    except OSError as e:
        _bad(f"לא ניתן לשמור את התעודה בשרת ({tls.STORE}): {e.strerror or e}. אם השירות רץ עם ProtectSystem — "
             "יש להריץ שוב sudo bash scripts/install_tls_helper.sh (מוסיף הרשאת כתיבה)", 500)


def _fill(c: TlsCertificate, info: dict):
    for k in ("domains", "issuer", "subject", "not_before", "not_after", "serial", "fingerprint", "key_type"):
        setattr(c, k, info[k])


@router.get("/status")
async def status(db: AsyncSession = Depends(get_db), _user=Depends(require_superuser)):
    s = await _settings(db)
    try:
        helper = await tls.helper("status")
    except Exception as e:     # the page must still open and show what is wrong
        helper = {"ok": False, "installed": os.path.exists(tls.HELPER), "error": f"{type(e).__name__}: {e}"[:500]}
    names = (s.tls_server_names or "").split() or (helper.get("state") or {}).get("server_names") or tls.nginx_server_names()
    active = await db.get(TlsCertificate, s.tls_active_cert_id) if s.tls_active_cert_id else None
    applied = helper.get("state") or {}
    unmanaged_https = not helper.get("managed") and tls.nginx_unmanaged_https()
    # the name to check: one the active certificate covers (names[0] is often "localhost" → "name mismatch")
    probe = next((n for n in names if active and tls.covers(active.domains or [], n)), None) \
        or next((n for n in names if n != "localhost" and not tls.is_ip(n)), names[0] if names else None)
    live = await tls.live_check(probe) if probe and (applied.get("https") or unmanaged_https) else None
    await db.commit()
    return {
        "helper": {"installed": helper.get("installed", False), "ok": helper.get("ok", False), "managed": helper.get("managed", False),
                   "error": helper.get("error"), "applied": applied, "unmanaged_https": unmanaged_https,
                   "version": helper.get("version"), "min_version": tls.MIN_HELPER_VERSION, "outdated": tls.helper_outdated(helper)},
        "settings": {"https": bool(s.tls_https), "redirect": s.tls_redirect is not False, "hsts": bool(s.tls_hsts),
                     "server_names": names, "active_cert_id": s.tls_active_cert_id, "applied_at": s.tls_applied_at,
                     "https_port": int(s.tls_https_port or 443)},
        "pending": {"deadline": s.tls_pending["deadline"]} if s.tls_pending else None,
        "active": _out(active, s.tls_active_cert_id).model_dump() if active else None,
        "live": live,
    }


@router.get("/certificates", response_model=List[CertOut])
async def list_certs(db: AsyncSession = Depends(get_db), _user=Depends(require_superuser)):
    s = await _settings(db)
    rows = (await db.execute(select(TlsCertificate).order_by(TlsCertificate.created_at.desc()))).scalars().all()
    return [_out(c, s.tls_active_cert_id) for c in rows]


@router.get("/events", response_model=List[EventOut])
async def events(limit: int = Query(100, ge=1, le=500), db: AsyncSession = Depends(get_db), _user=Depends(require_superuser)):
    return (await db.execute(select(TlsEvent).order_by(TlsEvent.created_at.desc()).limit(limit))).scalars().all()


@router.post("/certificates/upload", response_model=CertOut, status_code=201)
async def upload(
    name: str = Form(default=""),
    password: str = Form(default=""),
    certificate_text: str = Form(default=""),
    private_key_text: str = Form(default=""),
    chain_text: str = Form(default=""),
    certificate: Optional[UploadFile] = File(default=None),
    private_key: Optional[UploadFile] = File(default=None),
    chain: Optional[UploadFile] = File(default=None),
    pfx: Optional[UploadFile] = File(default=None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_superuser),
):
    """PEM/DER certificate + key (+ chain) as files or pasted text, or a PFX/P12 with its password."""
    async def read(f: Optional[UploadFile], text: str) -> bytes | None:
        if f is not None and f.filename:
            return await f.read(tls.MAX_PEM + 1)
        return text.encode() if text.strip() else None
    try:
        fullchain, key_pem, info = tls.build_bundle(
            await read(certificate, certificate_text), await read(private_key, private_key_text),
            await read(chain, chain_text), await read(pfx, ""), password or None)
    except tls.TlsError as e:
        _bad(str(e))
    c = TlsCertificate(name=name.strip() or info["domains"][0], source="upload", status="valid")
    _fill(c, info)
    db.add(c)
    await db.flush()
    _save(c.id, fullchain, key_pem)
    await _event(db, user, "upload", True, f"{', '.join(info['domains'])} · {info['issuer']} · עד {info['not_after']:%d/%m/%Y}", c.id)
    await db.commit()
    await db.refresh(c)
    return _out(c, None)


@router.post("/certificates/self-signed", response_model=CertOut, status_code=201)
async def create_self_signed(body: SelfSignedIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    try:
        names = tls.validate_names(body.domains)
    except tls.TlsError as e:
        _bad(str(e))
    fullchain, key_pem, info = tls.self_signed(names, body.days)
    c = TlsCertificate(name=(body.name or "").strip() or f"{names[0]} (חתימה עצמית)", source="self_signed", status="valid")
    _fill(c, info)
    db.add(c)
    await db.flush()
    _save(c.id, fullchain, key_pem)
    await _event(db, user, "self_signed", True, ", ".join(names), c.id)
    await db.commit()
    await db.refresh(c)
    return _out(c, None)


@router.post("/certificates/letsencrypt", response_model=CertOut, status_code=202)
async def letsencrypt(body: LetsEncryptIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """Creates a pending certificate and issues it in Celery (tls_issue); poll GET /tls/certificates."""
    try:
        names = tls.validate_names(body.domains)
    except tls.TlsError as e:
        _bad(str(e))
    if any(n.replace(".", "").isdigit() for n in names):
        _bad("Let's Encrypt לא מנפיק תעודות לכתובות IP")
    if body.challenge == "http-01" and any(n.startswith("*.") for n in names):
        _bad("תעודת Wildcard דורשת אימות DNS (Cloudflare)")
    if body.challenge == "dns-cloudflare":
        integ = await db.get(DomainIntegration, body.integration_id) if body.integration_id else None
        if not integ or integ.provider != "cloudflare":
            _bad("יש לבחור חשבון Cloudflare (מעקב דומיינים → אינטגרציות)")
    helper = await tls.helper("status")
    if body.challenge == "http-01" and not helper.get("managed"):
        _bad("לאימות HTTP-01 nginx צריך להיות מנוהל ע״י הפורטל: יש להחיל קודם את הגדרות האתר (לשונית הגדרות)")
    c = TlsCertificate(name=(body.name or "").strip() or f"{names[0]} (Let's Encrypt)", source="letsencrypt", status="pending",
                       domains=names, acme_email=str(body.email), acme_challenge=body.challenge,
                       acme_integration_id=body.integration_id, acme_staging=body.staging, auto_renew=body.auto_renew)
    db.add(c)
    await db.flush()
    await _event(db, user, "issue", True, f"בקשה ל-Let's Encrypt: {', '.join(names)} ({body.challenge}{', staging' if body.staging else ''})", c.id)
    await db.commit()
    await db.refresh(c)
    from app.tasks import tls_tasks
    try:
        tls_tasks.queue_issue(str(c.id), False)
    except Exception:
        c.status, c.last_error = "error", "שירות הרקע (Celery) אינו זמין"
        await db.commit()
    return _out(c, None)


@router.post("/certificates/{cert_id}/renew", response_model=CertOut)
async def renew(cert_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    c = await _get(db, cert_id)
    if c.source != "letsencrypt":
        _bad("חידוש אוטומטי קיים רק לתעודות Let's Encrypt")
    if c.status == "pending":
        _bad("התעודה כבר בתהליך")
    c.status, c.last_error = "pending", None
    await _event(db, user, "renew", True, "חידוש ידני", c.id)
    await db.commit()
    from app.tasks import tls_tasks
    tls_tasks.queue_issue(str(c.id), True)
    s = await _settings(db)
    await db.refresh(c)
    return _out(c, s.tls_active_cert_id)


@router.post("/certificates/{cert_id}/auto-renew", response_model=CertOut)
async def set_auto_renew(cert_id: UUID, enabled: bool = Query(...), db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_superuser)):
    c = await _get(db, cert_id)
    if c.source != "letsencrypt":
        _bad("חידוש אוטומטי קיים רק לתעודות Let's Encrypt")
    c.auto_renew = enabled
    await db.commit()
    s = await _settings(db)
    await db.refresh(c)
    return _out(c, s.tls_active_cert_id)


@router.get("/certificates/{cert_id}/download")
async def download(cert_id: UUID, db: AsyncSession = Depends(get_db), _user=Depends(require_superuser)):
    """The public certificate chain only — the private key never leaves the server."""
    c = await _get(db, cert_id)
    try:
        data = tls.read_fullchain(c.id)
    except OSError:
        _bad("הקובץ לא נמצא", 404)
    return Response(content=data, media_type="application/x-pem-file",
                    headers={"Content-Disposition": f'attachment; filename="{(c.domains or ["certificate"])[0].replace("*", "wildcard")}.pem"'})


@router.delete("/certificates/{cert_id}")
async def delete_cert(cert_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    c = await _get(db, cert_id)
    s = await _settings(db)
    if s.tls_active_cert_id == c.id:
        if s.tls_https:
            _bad("לא ניתן למחוק את התעודה הפעילה — יש להפעיל תעודה אחרת או לכבות HTTPS")
        s.tls_active_cert_id = None
    if c.source == "letsencrypt":
        await tls.certbot_delete(c.id)
    tls.remove(c.id)
    await _event(db, user, "delete", True, c.name, None)
    await db.delete(c)
    await db.commit()
    return {"message": "deleted"}


@router.post("/http01-test")
async def http01_test(body: HttpTestIn, _user=Depends(require_superuser)):
    try:
        name = tls.validate_names([body.domain])[0]
    except tls.TlsError as e:
        _bad(str(e))
    ok, msg = await tls.http01_selftest(name)
    return {"ok": ok, "message": msg}


async def apply_settings(db: AsyncSession, s: SystemSettings, user: User | None) -> dict:
    """Pushes the stored settings to nginx through the helper; records the result."""
    names = (s.tls_server_names or "").split()
    request = {"https": bool(s.tls_https), "redirect": s.tls_redirect is not False, "hsts": bool(s.tls_hsts),
               "server_names": names, "cert_id": str(s.tls_active_cert_id) if s.tls_https and s.tls_active_cert_id else None,
               "https_port": int(s.tls_https_port or 443)}
    from app.services.remote_access import normalize as remote_cfg
    ra = remote_cfg(s.remote_access)
    request["tunnel"] = {"enabled": ra["enabled"], "port": ra["tunnel_port"]}   # loopback ingress for cloudflared
    result = await tls.helper("apply", request)
    stale = tls.helper_outdated(result, request)
    if stale:       # an old helper applied part of it and said ok (production 2026-10-13) — that is a failure
        result = {**result, "ok": False, "error": stale, "outdated": True}
    msg = ("HTTPS " + ("פעיל" if request["https"] else "כבוי") + f" · {' '.join(names)}") if result.get("ok") \
        else f"{result.get('error')}\n{result.get('detail') or ''}".strip()
    if result.get("ok"):
        s.tls_applied_at = datetime.utcnow()
    await _event(db, user, "apply", bool(result.get("ok")), msg, s.tls_active_cert_id)
    await db.commit()
    return result


@router.put("/settings")
async def update_settings(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_superuser)):
    try:
        names = tls.validate_names(body.server_names)
    except tls.TlsError as e:
        _bad(str(e))
    cert = None
    if body.https:
        if not body.active_cert_id:
            _bad("להפעלת HTTPS יש לבחור תעודה")
        cert = await _get(db, body.active_cert_id)
        if cert.status != "valid" or (cert.not_after and cert.not_after < datetime.utcnow()):
            _bad("התעודה שנבחרה אינה תקפה")
        # localhost and IP addresses are served too (nginx default server), but a public CA never covers them
        missing = [n for n in names if not tls.covers(cert.domains or [], n) and n != "localhost" and not tls.is_ip(n)]
        if not missing and not any(tls.covers(cert.domains or [], n) for n in names):
            example = next((d.replace("*.", "portal.", 1) for d in (cert.domains or []) if d), "")
            _bad(f"התעודה ({', '.join(cert.domains or [])}) לא כוללת אף אחד משמות האתר. יש להוסיף לשמות האתר את השם "
                 f"שבו נכנסים לפורטל{f', למשל {example}' if example else ''}")
        if missing:
            _bad(f"התעודה לא כוללת את השמות: {', '.join(missing)}")
    s = await _settings(db)
    previous = _snapshot(s)
    if body.https_port == 80:
        _bad("פורט 80 שמור ל-HTTP")
    s.tls_https, s.tls_redirect, s.tls_hsts = body.https, body.redirect, body.hsts and body.https
    s.tls_server_names = " ".join(names)
    port_changed = int(previous.get("https_port") or 443) != body.https_port
    s.tls_https_port = body.https_port
    s.tls_active_cert_id = body.active_cert_id if body.https else (body.active_cert_id or s.tls_active_cert_id)
    # a change that can lock the browser out waits for confirmation from the new address (auto-revert)
    risky = (bool(previous["https"]) != body.https or (body.https and bool(previous["redirect"]) != body.redirect)
             or (body.hsts and body.https and not previous["hsts"]) or (body.https and port_changed))
    s.tls_pending = {"token": secrets.token_urlsafe(16), "previous": previous,
                     "deadline": (datetime.utcnow() + timedelta(seconds=CONFIRM_SECONDS)).isoformat()} if risky else None
    await db.flush()
    result = await apply_settings(db, s, user)
    await log_audit_event(user_id=user.id, user_name=user.username, action="TLS_APPLY", module="system",
                          status=200 if result.get("ok") else 500, ip_address=client_ip(request),
                          details={"https": body.https, "redirect": body.redirect, "hsts": body.hsts, "server_names": names,
                                   "https_port": body.https_port,
                                   "cert": str(body.active_cert_id) if body.active_cert_id else None, "ok": bool(result.get("ok"))})
    if not result.get("ok"):
        s.tls_pending = None
        await db.commit()
        _bad(f"החלת ההגדרות נכשלה: {result.get('error')}", 502)
    if s.tls_pending:
        from app.tasks import tls_tasks
        try:
            tls_tasks.queue_revert(s.tls_pending["token"], CONFIRM_SECONDS)
        except Exception:
            pass   # without Celery there is no automatic revert; the page still asks for confirmation
    return {"ok": True, "applied": result.get("state"), "pending_confirm": bool(s.tls_pending),
            "confirm_seconds": CONFIRM_SECONDS if s.tls_pending else None}


@router.post("/confirm")
async def confirm(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """Called by the SSL page after it loaded at the new address: the change works, keep it."""
    s = await _settings(db)
    if not s.tls_pending:
        return {"ok": True, "pending": False}
    s.tls_pending = None
    await _event(db, user, "apply", True, f"השינוי אושר מהדפדפן ({request.url.scheme}://{request.headers.get('host', '')})", s.tls_active_cert_id)
    await db.commit()
    return {"ok": True, "pending": False}


def _snapshot(s: SystemSettings) -> dict:
    return {"https": bool(s.tls_https), "redirect": s.tls_redirect is not False, "hsts": bool(s.tls_hsts),
            "server_names": s.tls_server_names, "active_cert_id": str(s.tls_active_cert_id) if s.tls_active_cert_id else None,
            "https_port": int(s.tls_https_port or 443)}


async def revert_pending(db: AsyncSession, token: str) -> bool:
    """Restores the settings saved before an unconfirmed risky change (Celery, after CONFIRM_SECONDS)."""
    s = await _settings(db)
    pending = s.tls_pending or {}
    if pending.get("token") != token:
        return False          # confirmed, or replaced by a newer change
    prev = pending.get("previous") or {}
    s.tls_https, s.tls_redirect, s.tls_hsts = prev.get("https", False), prev.get("redirect", True), prev.get("hsts", False)
    s.tls_server_names = prev.get("server_names") or s.tls_server_names
    s.tls_https_port = prev.get("https_port") or 443
    s.tls_active_cert_id = UUID(prev["active_cert_id"]) if prev.get("active_cert_id") else s.tls_active_cert_id
    s.tls_pending = None
    await _event(db, None, "apply", False,
                 f"השינוי לא אושר תוך {CONFIRM_SECONDS} שניות (האתר לא נפתח בכתובת החדשה) — ההגדרות הקודמות שוחזרו", s.tls_active_cert_id)
    await db.flush()
    await apply_settings(db, s, None)
    return True
