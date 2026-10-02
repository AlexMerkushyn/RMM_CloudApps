"""
«ניהול» → «גישה מרחוק» (docs/REMOTE_ACCESS.md): Cloudflare Tunnel + Access (Duo) and the seamless login. Creator only.
Saving pushes the tunnel ingress to nginx through the SSL helper (routers/tls.apply_settings).
"""
import asyncio
import time
from typing import List, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import client_ip, require_superuser
from app.models.audit_log import AuditLog
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import remote_access as ra
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/remote-access", tags=["remote-access"])
NGINX_KEYS = ("enabled", "tunnel_port")


class RemoteAccessIn(BaseModel):
    enabled: bool = False
    tunnel_port: int = Field(8088, ge=1024, le=65535)
    direct_url: str = Field("", max_length=255)
    tunnel_url: str = Field("", max_length=255)
    links_via: str = Field("direct", pattern="^(direct|tunnel)$")
    team_domain: str = Field("", max_length=120)
    audiences: List[str] = Field(default_factory=list, max_length=10)
    verify_every_request: bool = True
    bypass_paths: List[str] = Field(default_factory=lambda: ["/api/whatsapp/webhook/"], max_length=20)
    sso_enabled: bool = False
    sso_match: str = Field("email", pattern="^(email|username)$")
    sso_groups: List[str] = Field(default_factory=list, max_length=100)
    trust_cf_mfa: bool = True
    sso_tunnel_only: bool = True
    sso_session_hours: int = Field(12, ge=1, le=336)
    logout_via_access: bool = True
    sso_fallback_form: bool = True
    trusted_proxies: List[str] = Field(default_factory=lambda: ["127.0.0.1", "::1"], max_length=20)
    leeway_seconds: int = Field(60, ge=0, le=300)


async def _row(db: AsyncSession) -> SystemSettings:
    row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
    if row is None:
        row = SystemSettings(id=1)
        db.add(row)
        await db.flush()
    return row


async def _groups(db: AsyncSession) -> list:
    return [{"id": str(g.id), "name": g.name} for g in (await db.execute(select(UserGroup).order_by(UserGroup.name))).scalars()]


@router.get("/settings")
async def get_settings(db: AsyncSession = Depends(get_db), _u: User = Depends(require_superuser)):
    row = await _row(db)
    return {"settings": ra.normalize(row.remote_access), "groups": await _groups(db),
            "nginx_managed": bool(row.tls_server_names), "server_names": (row.tls_server_names or "").split()}


@router.put("/settings")
async def save_settings(body: RemoteAccessIn, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_superuser)):
    cfg = ra.normalize(body.model_dump())
    problems = ra.validate(cfg)
    if problems:
        raise HTTPException(status_code=422, detail=" · ".join(problems))
    row = await _row(db)
    before = ra.normalize(row.remote_access)
    nginx_change = any(before[k] != cfg[k] for k in NGINX_KEYS)
    if nginx_change and not row.tls_server_names:
        raise HTTPException(status_code=409, detail="nginx של הפורטל לא מנוהל עדיין — יש להחיל קודם את הגדרות האתר בדף «תעודת SSL»")
    row.remote_access = cfg
    await db.flush()
    applied = None
    if nginx_change:
        from app.routers.tls import apply_settings
        result = await apply_settings(db, row, user)
        if not result.get("ok"):
            row.remote_access = before
            await db.commit()
            ra.invalidate()
            raise HTTPException(status_code=502, detail=f"החלה על nginx נכשלה, ההגדרות הקודמות נשמרו: {result.get('error')}")
        applied = True
    await db.commit()
    ra.invalidate()
    await log_audit_event(user_id=user.id, user_name=user.username, action="REMOTE_ACCESS_UPDATE", module="system",
                          ip_address=client_ip(request), details={"enabled": cfg["enabled"], "sso": cfg["sso_enabled"],
                                                                  "nginx": bool(applied)})
    return {"settings": cfg, "nginx_applied": applied, "groups": await _groups(db),
            "nginx_managed": bool(row.tls_server_names), "server_names": (row.tls_server_names or "").split()}


class JwksIn(BaseModel):
    team_domain: str = Field(..., max_length=120)


@router.post("/test/jwks")
async def test_jwks(body: JwksIn, _u: User = Depends(require_superuser)):
    team = body.team_domain.strip().lower().removeprefix("https://").rstrip("/")
    if not ra.TEAM_RE.match(team):
        return {"ok": False, "message": "Team domain חייב להיות בצורה <team>.cloudflareaccess.com", "details": []}
    t = time.monotonic()
    try:
        keys = await ra.fetch_jwks(team)
    except Exception as e:
        return {"ok": False, "message": f"לא ניתן לטעון את המפתחות מ-https://{team}/cdn-cgi/access/certs: {type(e).__name__} {str(e)[:200]}", "details": []}
    return {"ok": True, "message": f"נטענו {len(keys)} מפתחות ({int((time.monotonic() - t) * 1000)} ms)", "details": [f"kid: {k}" for k in keys]}


@router.get("/test/me")
async def test_me(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """What the portal sees for THIS request: ingress, client address, Cloudflare identity and the decisions."""
    cfg = ra.normalize((await _row(db)).remote_access)
    ingress = ra.ingress(request, cfg)
    token = request.headers.get("cf-access-jwt-assertion")
    out = {"ingress": ingress, "client_ip": client_ip(request), "peer": request.client.host if request.client else None,
           "peer_trusted": ra.peer_trusted(request, cfg), "header_present": bool(token), "enabled": cfg["enabled"],
           "claims": None, "error": None, "matched_user": None, "decisions": []}
    if token and ingress == "tunnel":
        try:
            claims = await ra.verify(token, cfg)
            out["claims"] = {k: claims.get(k) for k in ("email", "iss", "aud", "exp", "iat", "country", "identity_nonce", "sub")}
            email = (claims.get("email") or "").lower()
            match = (await db.execute(select(User).where(User.email.ilike(email)))).scalars().all()
            out["matched_user"] = [u.username for u in match]
        except ra.AccessDenied as e:
            out["error"] = str(e)
    d = out["decisions"]
    if ingress == "direct":
        d.append("הבקשה הגיעה ישירות (לא דרך המנהרה): כותרות Cloudflare מתעלמים מהן לגמרי")
    else:
        d.append("הבקשה הגיעה דרך המנהרה (nginx סימן אותה)")
        d.append("כל קריאת API דורשת אסימון Access תקף" if cfg["verify_every_request"] else "אסימון נבדק רק בכניסה האוטומטית")
        d.append("כניסה אוטומטית: " + ("פעילה" if cfg["sso_enabled"] else "כבויה"))
        if out["claims"] and (out["claims"]["email"] or "").lower() != (user.email or "").lower():
            d.append(f"שימו לב: הדוא\"ל שלך בפורטל ({user.email}) שונה מזה של Cloudflare — דרך המנהרה החיבור יידחה")
    return out


@router.get("/test/cloudflared")
async def test_cloudflared(_u: User = Depends(require_superuser)):
    """Whether the cloudflared service runs on this host and is connected to Cloudflare (its metrics /ready)."""
    proc = await asyncio.create_subprocess_exec("systemctl", "is-active", "cloudflared", stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.STDOUT)
    try:
        out_b, _ = await asyncio.wait_for(proc.communicate(), 5)
        active = out_b.decode().strip()
    except asyncio.TimeoutError:
        proc.kill()
        active = "unknown"
    ready = None
    async with httpx.AsyncClient(timeout=2) as c:
        for port in (20241, 20242, 20243, 20244, 20245):
            try:
                r = await c.get(f"http://127.0.0.1:{port}/ready")
            except httpx.HTTPError:
                continue
            try:
                ready = {"port": port, "status": r.status_code, **(r.json() if r.content else {})}
            except ValueError:
                ready = {"port": port, "status": r.status_code}
            break
    connections = (ready or {}).get("readyConnections")
    ok = active == "active" and bool(ready) and ready.get("status") == 200
    msg = ("cloudflared פעיל ומחובר" + (f" ({connections} חיבורים)" if connections is not None else "")) if ok else \
        ("השירות cloudflared לא מותקן או לא רץ (sudo bash scripts/install_cloudflared.sh <token>)" if active != "active"
         else "השירות רץ אבל לא מחובר ל-Cloudflare (בדקו את ה-token ואת הגישה החוצה ל-443/7844)")
    return {"ok": ok, "message": msg, "details": [f"systemctl: {active}", f"metrics: {ready}" if ready else "metrics: לא זמין"]}


@router.get("/logins")
async def recent_logins(limit: int = 50, db: AsyncSession = Depends(get_db), _u: User = Depends(require_superuser)):
    """Remote logins and refusals (audit_logs)."""
    rows = (await db.execute(select(AuditLog).where(AuditLog.action.in_(("LOGIN", "SSO_DENIED"))).order_by(desc(AuditLog.timestamp))
                             .limit(400))).scalars().all()
    out = []
    for r in rows:
        det = r.details or {}
        if r.action == "SSO_DENIED" or det.get("ingress") == "tunnel" or det.get("mfa") == "cloudflare":
            out.append({"at": r.timestamp.isoformat() if r.timestamp else None, "action": r.action, "user": r.user_name,
                        "ip": r.ip_address, "method": det.get("mfa"), "reason": det.get("reason"), "cf_email": det.get("cf_email")})
        if len(out) >= min(limit, 200):
            break
    return out
