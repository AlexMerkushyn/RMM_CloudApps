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
from app.dependencies import check_permission, client_ip, require_superuser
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
    from pathlib import Path
    return {"settings": ra.public(ra.normalize(row.remote_access)), "groups": await _groups(db),
            "nginx_managed": bool(row.tls_server_names), "server_names": (row.tls_server_names or "").split(),
            "root": str(Path(__file__).resolve().parents[3]), "portal_url": row.portal_url,
            "https_port": row.tls_https_port or 443}


@router.put("/settings")
async def save_settings(body: RemoteAccessIn, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_superuser)):
    row = await _row(db)
    before = ra.normalize(row.remote_access)
    cfg = ra.normalize({**before, **body.model_dump()})       # the wizard's keys (mode, cf, token…) are not in this form
    problems = ra.validate(cfg)
    if problems:
        raise HTTPException(status_code=422, detail=" · ".join(problems))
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
    return {"settings": ra.public(cfg), "nginx_applied": applied, "groups": await _groups(db),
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


async def _tunnel_ingress(port: int) -> dict:
    """Does nginx answer on 127.0.0.1:<tunnel_port> — the address cloudflared sends to? (Cloudflare shows 502 when not.)"""
    try:
        async with httpx.AsyncClient(timeout=4) as c:
            r = await c.get(f"http://127.0.0.1:{port}/")
        return {"ok": r.status_code < 500, "status": r.status_code}
    except httpx.HTTPError as e:
        return {"ok": False, "error": type(e).__name__}


@router.get("/test/cloudflared")
async def test_cloudflared(_u: User = Depends(require_superuser), db: AsyncSession = Depends(get_db)):
    """Whether the cloudflared service runs on this host and is connected to Cloudflare (its metrics /ready), whether
    nginx answers on the tunnel port, and whether the nginx helper is new enough to write that port."""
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
    connected = active == "active" and bool(ready) and ready.get("status") == 200
    cfg = ra.normalize((await _row(db)).remote_access)
    ingress = await _tunnel_ingress(cfg["tunnel_port"])
    from app.services import tls_service
    try:
        stale = tls_service.helper_outdated(await tls_service.helper("status"))
    except Exception:
        stale = None
    ok = connected and ingress["ok"] and not stale
    if not connected:
        msg = ("השירות cloudflared לא מותקן או לא רץ (sudo bash scripts/install_cloudflared.sh <token>)" if active != "active"
               else "השירות רץ אבל לא מחובר ל-Cloudflare (בדקו את ה-token ואת הגישה החוצה ל-443/7844)")
    elif not ingress["ok"]:
        msg = (f"cloudflared מחובר, אבל nginx לא עונה בכניסת המנהרה 127.0.0.1:{cfg['tunnel_port']} — Cloudflare יציג 502. "
               + ("הגישה מרחוק כבויה בפורטל — הפעילו ושמרו." if not cfg["enabled"] else stale or
                  "שמרו שוב את ההגדרות (או «החל על האתר» בתעודת SSL) כדי שהכניסה תיכתב ל-nginx."))
    elif stale:
        msg = stale
    else:
        msg = "cloudflared פעיל ומחובר" + (f" ({connections} חיבורים)" if connections is not None else "") + f", nginx עונה ב-127.0.0.1:{cfg['tunnel_port']}"
    return {"ok": ok, "message": msg, "details": [f"systemctl: {active}", f"metrics: {ready}" if ready else "metrics: לא זמין",
                                                  f"nginx 127.0.0.1:{cfg['tunnel_port']}: {ingress.get('status') or ingress.get('error')}"]}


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


# ---------- the setup wizard (services/cloudflare_setup.py, docs/REMOTE_ACCESS.md «אשף ההגדרה») ----------

from app.core.security import decrypt_password, encrypt_password  # noqa: E402
from app.services import cloudflare_setup as cfs  # noqa: E402


async def _save(db: AsyncSession, row: SystemSettings, cfg: dict, user: User) -> Optional[bool]:
    """Saves the settings; when the tunnel switch / port changed — nginx through the SSL helper (rolled back on failure)."""
    before = ra.normalize(row.remote_access)
    nginx_change = any(before[k] != cfg[k] for k in NGINX_KEYS)
    if nginx_change and not row.tls_server_names:
        raise HTTPException(status_code=409, detail="nginx של הפורטל לא מנוהל עדיין — פעם אחת: «אבטחה וגישה» ← «תעודת SSL» ← «החל על האתר»")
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
    return applied


def _token(cfg: dict) -> str:
    if not cfg["cf_token_enc"]:
        raise HTTPException(status_code=409, detail="אין טוקן Cloudflare — שלב «חיבור ל-Cloudflare»")
    try:
        return decrypt_password(cfg["cf_token_enc"].encode())
    except Exception:
        raise HTTPException(status_code=409, detail="הטוקן השמור לא נפתח — הזינו אותו שוב")


def _cf_fail(e: Exception) -> HTTPException:
    return HTTPException(status_code=502, detail=f"Cloudflare: {e}")


class ModeIn(BaseModel):
    mode: str = Field(..., pattern="^(off|hybrid|cloudflare_only)$")


@router.put("/wizard/mode")
async def wizard_mode(body: ModeIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    row = await _row(db)
    cfg = ra.normalize(row.remote_access)
    if cfg["enabled"] and cfg["mode"] != "off" and body.mode != cfg["mode"] and cfg["direct_lock"]:
        raise HTTPException(status_code=409, detail="קודם פתחו את הגישה הישירה (השלב האחרון)")
    cfg["mode"] = body.mode
    if body.mode != "cloudflare_only":
        cfg["direct_lock"] = False
    await _save(db, row, ra.normalize(cfg), user)
    return {"settings": ra.public(ra.normalize(row.remote_access))}


class ConnectIn(BaseModel):
    token: Optional[str] = Field(None, max_length=200)
    account_id: Optional[str] = Field(None, max_length=64)       # only when the portal cannot find the account itself


@router.post("/wizard/connect")
async def wizard_connect(body: ConnectIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """Checks the API token (a new one, or the saved one) and lists the accounts and domains it sees; a new token is saved encrypted."""
    row = await _row(db)
    cfg = ra.normalize(row.remote_access)
    token = (body.token or "").strip() or _token(cfg)
    try:
        res = await cfs.connect(cfs.CF(token), body.account_id or (cfg["cf"] or {}).get("account_id"))
    except cfs.CFError as e:
        raise HTTPException(status_code=422, detail=f"הטוקן לא עובד: {e}")
    if body.token:
        cfg["cf_token_enc"] = encrypt_password(token).decode()
        row.remote_access = cfg
        await db.commit()
        ra.invalidate()
        await log_audit_event(user_id=user.id, user_name=user.username, action="REMOTE_ACCESS_CF_TOKEN", module="system",
                              ip_address=client_ip(request), details={"accounts": len(res["accounts"])})
    return {**res, "cf": cfg["cf"]}


@router.delete("/wizard/token")
async def wizard_forget(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    row = await _row(db)
    cfg = ra.normalize(row.remote_access)
    cfg["cf_token_enc"] = ""
    row.remote_access = cfg
    await db.commit()
    ra.invalidate()
    await log_audit_event(user_id=user.id, user_name=user.username, action="REMOTE_ACCESS_CF_TOKEN_DELETE", module="system", ip_address=client_ip(request))
    return {"ok": True}


class AccountIn(BaseModel):
    account_id: str = Field(..., max_length=64)
    zone_id: Optional[str] = Field(None, max_length=64)
    host: Optional[str] = Field(None, max_length=200)


@router.post("/wizard/check")
async def wizard_check(body: AccountIn, db: AsyncSession = Depends(get_db), _u: User = Depends(require_superuser)):
    """What the token may do in that account / domain, the login methods of Zero Trust, the portal users, the DNS of the host."""
    cfg = ra.normalize((await _row(db)).remote_access)
    cf = cfs.CF(_token(cfg))
    perms = await cfs.permissions(cf, body.account_id, body.zone_id)
    out = {"permissions": perms, "idps": [], "team": None, "dns": None}
    try:
        out["idps"] = await cfs.identity_providers(cf, body.account_id)
        out["team"] = await cfs.team(cf, body.account_id)
    except cfs.CFError as e:
        out["team_error"] = str(e)
    if body.zone_id and body.host:
        try:
            out["dns"] = await cfs.dns_state(cf, body.zone_id, body.host.strip().lower())
        except cfs.CFError as e:
            out["dns_error"] = str(e)
    users = (await db.execute(select(User).where(User.is_active.is_(True), User.email.isnot(None)).order_by(User.username))).scalars().all()
    out["users"] = [{"username": u.username, "name": u.full_name, "email": u.email} for u in users if "@" in (u.email or "")]
    return out


class ApplyIn(BaseModel):
    account_id: str = Field(..., max_length=64)
    zone_id: str = Field(..., max_length=64)
    host: str = Field(..., max_length=200, pattern=r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
    idps: List[str] = Field(default_factory=list, max_length=10)
    emails: List[str] = Field(default_factory=list, max_length=500)
    domains: List[str] = Field(default_factory=list, max_length=10)
    replace_dns: bool = False


@router.post("/wizard/apply")
async def wizard_apply(body: ApplyIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """Creates / updates everything in Cloudflare, then the portal side: team, AUD, the address, the system paths, nginx."""
    row = await _row(db)
    cfg = ra.normalize(row.remote_access)
    if cfg["mode"] == "off":
        raise HTTPException(status_code=409, detail="קודם בחרו מסלול (השלב הראשון)")
    emails = sorted({e.strip().lower() for e in body.emails if "@" in e})
    res = await cfs.apply(cfs.CF(_token(cfg)), cfg, {**body.model_dump(), "emails": emails, "mode": cfg["mode"], "port": cfg["tunnel_port"]})
    cfg["cf"] = {**res["cf"], "emails": emails, "domains": body.domains}
    ok = all(s["ok"] for s in res["steps"] if s["key"] != "bots") and res["aud"]
    if ok:
        cfg["team_domain"] = res["team"]
        cfg["audiences"] = [res["aud"]]
        cfg["tunnel_url"] = f"https://{body.host}"
        if cfg["mode"] == "cloudflare_only":
            cfg["bypass_paths"] = sorted(set(cfg["bypass_paths"]) | set(cfs.MACHINE_PATHS))
        cfg["enabled"] = True
    await _save(db, row, ra.normalize(cfg), user)
    await log_audit_event(user_id=user.id, user_name=user.username, action="REMOTE_ACCESS_WIZARD_APPLY", module="system", ip_address=client_ip(request),
                          details={"mode": cfg["mode"], "host": body.host, "ok": bool(ok), "steps": [(s["key"], s["ok"]) for s in res["steps"]]})
    return {"ok": bool(ok), "steps": res["steps"], "settings": ra.public(ra.normalize(row.remote_access)),
            "command": f"sudo bash scripts/install_cloudflared.sh {res['token']}" if res.get("token") else None}


@router.get("/wizard/connector")
async def wizard_connector(db: AsyncSession = Depends(get_db), _u: User = Depends(require_superuser)):
    """The install command (with the tunnel token, fetched now — not stored) and whether the tunnel is connected."""
    cfg = ra.normalize((await _row(db)).remote_access)
    st = cfg["cf"]
    if not st.get("tunnel_id"):
        raise HTTPException(status_code=409, detail="ה-Tunnel עוד לא נוצר — שלב «יצירה ב-Cloudflare»")
    cf = cfs.CF(_token(cfg))
    try:
        tok = await cfs.connector_token(cf, st["account_id"], st["tunnel_id"])
        remote = await cfs.tunnel_status(cf, st["account_id"], st["tunnel_id"])
    except cfs.CFError as e:
        raise _cf_fail(e)
    local = await test_cloudflared(_u, db)
    return {"command": f"sudo bash scripts/install_cloudflared.sh {tok}", "tunnel": remote, "local": local,
            "connected": remote["connections"] > 0 and local["ok"]}


@router.post("/wizard/probe")
async def wizard_probe(db: AsyncSession = Depends(get_db), _u: User = Depends(require_superuser)):
    cfg = ra.normalize((await _row(db)).remote_access)
    host = (cfg["cf"].get("host") or cfg["tunnel_url"].removeprefix("https://")).split(":")[0]
    if not host:
        raise HTTPException(status_code=409, detail="אין כתובת Cloudflare עדיין")
    return {"checks": await cfs.probe(host, cfg["team_domain"], cfg["mode"])}


class EditorFixIn(BaseModel):
    token: Optional[str] = Field(None, max_length=200)          # a Cloudflare API token (stored, Fernet) when none is stored
    account_id: Optional[str] = Field(None, max_length=40)


@router.get("/editor-path")
async def editor_path_status(db: AsyncSession = Depends(get_db), _u: User = Depends(require_superuser)):
    """The diagram editor through Cloudflare (services/editor_path.py): the live check from outside and what the portal knows."""
    from app.services import editor_path
    return await editor_path.status(db)


@router.post("/editor-path")
async def editor_path_fix(body: EditorFixIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """Creates «<host>/drawio» with Bypass — for a wizard setup and a hand-made one; with the stored token or one given now."""
    from app.services import editor_path
    try:
        res = await editor_path.fix(db, body.token, body.account_id, actor=user.username)
    except editor_path.FixError as e:
        raise HTTPException(status_code=422, detail={"message": str(e), "need": e.need, "accounts": e.accounts})
    except cfs.CFError as e:
        raise _cf_fail(e)
    await log_audit_event(user_id=user.id, user_name=user.username, action="REMOTE_ACCESS_EDITOR_PATH", module="system", ip_address=client_ip(request),
                          details={"host": res["host"], "path": cfs.EDITOR_PATH, "ok": res["check"]["ok"], "new_token": bool(body.token)})
    return res


@router.post("/editor-path/stuck")
async def editor_path_stuck(_u: User = Depends(check_permission("portfolio.diagram", "read"))):
    """Someone's diagram editor did not load: run the check (and the automatic fix) now — at most once in 2 minutes."""
    try:
        import redis
        from app.core.config import settings
        if not redis.from_url(settings.REDIS_URL, socket_timeout=2).set("ra:editor:stuck", "1", nx=True, ex=120):
            return {"queued": False}
        from app.tasks.remote_access_tasks import remote_access_editor_check
        remote_access_editor_check.delay()
    except Exception:
        return {"queued": False}
    return {"queued": True}


@router.post("/wizard/editor-path")
async def wizard_editor_path(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """The same as POST /editor-path with the stored token (kept for the wizard's alert)."""
    return await editor_path_fix(EditorFixIn(), request, db, user)


@router.get("/wizard/migrate")
async def wizard_migrate(db: AsyncSession = Depends(get_db), _u: User = Depends(require_superuser)):
    """What still uses the old address: the portal address (e-mails, FortiGate blocks, AD scripts, Duo, M365), every
    connected FortiGate and AD script (by the address of its last push), Microsoft 365's return address."""
    from app.models.ad_sync import AdSyncSource
    from app.models.company import Company
    from app.models.firewall import FwSource
    from app.models.m365 import M365Settings
    row = await _row(db)
    cfg = ra.normalize(row.remote_access)
    host = cfg["tunnel_url"].removeprefix("https://").split(":")[0]
    names = {c.id: c.name for c in (await db.execute(select(Company))).scalars()}

    def item(company_id, portal_host, last):
        h = (portal_host or "").split(":")[0]
        return {"company_id": str(company_id), "company": names.get(company_id), "portal_host": portal_host,
                "last_push_at": last.isoformat() if last else None, "ok": bool(host and h == host)}
    fws = [item(s.company_id, s.portal_host, s.last_push_at) for s in (await db.execute(select(FwSource).where(FwSource.token_hash.isnot(None)))).scalars()]
    ads = [item(s.company_id, s.portal_host, s.last_push_at) for s in (await db.execute(select(AdSyncSource).where(AdSyncSource.token_hash.isnot(None)))).scalars()]
    m = (await db.execute(select(M365Settings).limit(1))).scalars().first()
    redirect = f"{cfg['tunnel_url']}/m365/consent" if cfg["tunnel_url"] else None
    return {"portal_url": row.portal_url, "tunnel_url": cfg["tunnel_url"], "portal_url_ok": bool(cfg["tunnel_url"] and (row.portal_url or "").rstrip("/") == cfg["tunnel_url"]),
            "firewalls": fws, "ad": ads,
            "m365": {"client_id": m.client_id if m else None, "redirect": redirect,
                     "link": f"https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationMenuBlade/~/Authentication/appId/{m.client_id}" if m and m.client_id else None}}


@router.post("/wizard/portal-url")
async def wizard_portal_url(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """«Only through Cloudflare»: the portal address (links in e-mails, FortiGate blocks, AD scripts, Duo, M365) → the Cloudflare one."""
    row = await _row(db)
    cfg = ra.normalize(row.remote_access)
    if cfg["mode"] != "cloudflare_only" or not cfg["tunnel_url"] or not cfg["enabled"]:
        raise HTTPException(status_code=409, detail="רק במסלול «הכול דרך Cloudflare», אחרי שהכתובת נוצרה")
    old = row.portal_url
    row.portal_url = cfg["tunnel_url"]
    cfg["links_via"] = "tunnel"
    row.remote_access = cfg
    await db.commit()
    ra.invalidate()
    await log_audit_event(user_id=user.id, user_name=user.username, action="REMOTE_ACCESS_PORTAL_URL", module="system", ip_address=client_ip(request),
                          details={"from": old, "to": row.portal_url})
    return {"portal_url": row.portal_url, "previous": old}


@router.get("/wizard/meta")
async def wizard_meta(db: AsyncSession = Depends(get_db), _u: User = Depends(require_superuser)):
    from app.services import meta_webhook
    return {"bots": await meta_webhook.status(db)}


@router.post("/wizard/meta")
async def wizard_meta_move(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """On the person's click only: Meta's webhook URL(s) of the bots → the same path on the Cloudflare address."""
    from app.services import meta_webhook
    cfg = ra.normalize((await _row(db)).remote_access)
    if not cfg["tunnel_url"] or cfg["mode"] != "cloudflare_only":
        raise HTTPException(status_code=409, detail="רק במסלול «הכול דרך Cloudflare», אחרי שהכתובת נוצרה")
    res = await meta_webhook.move(db, cfg["tunnel_url"])
    await log_audit_event(user_id=user.id, user_name=user.username, action="REMOTE_ACCESS_META_WEBHOOK", module="system",
                          ip_address=client_ip(request), details={"results": [(r["label"], r["ok"]) for r in res]})
    return {"results": res}


class LockIn(BaseModel):
    lock: bool
    allow: List[str] = Field(default_factory=list, max_length=30)


@router.put("/wizard/lock")
async def wizard_lock(body: LockIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """Locks / opens the direct address. Locking is accepted only from a request that came through Cloudflare with a
    valid Access login — so it can't lock out the person doing it."""
    row = await _row(db)
    cfg = ra.normalize(row.remote_access)
    if body.lock:
        if cfg["mode"] != "cloudflare_only" or not cfg["enabled"]:
            raise HTTPException(status_code=409, detail="נעילה רק במסלול «הכול דרך Cloudflare» כשהוא פעיל")
        if getattr(request.state, "ingress", "direct") != "tunnel" or not getattr(request.state, "cf_identity", None):
            raise HTTPException(status_code=409, detail="כדי שלא תינעלו בחוץ — נועלים רק כשנכנסים דרך הכתובת של Cloudflare. "
                                                        f"פתחו {cfg['tunnel_url']} והמשיכו משם")
    cfg["direct_lock"] = body.lock
    if body.allow or not body.lock:
        cfg["direct_allow"] = body.allow
    cfg = ra.normalize(cfg)
    problems = ra.validate(cfg)
    if problems:
        raise HTTPException(status_code=422, detail=" · ".join(problems))
    row.remote_access = cfg
    await db.commit()
    ra.invalidate()
    await log_audit_event(user_id=user.id, user_name=user.username, action="REMOTE_ACCESS_DIRECT_LOCK", module="system",
                          ip_address=client_ip(request), details={"lock": body.lock, "allow": cfg["direct_allow"]})
    return {"settings": ra.public(cfg)}


@router.post("/wizard/remove")
async def wizard_remove(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """Undo: deletes what the wizard made in Cloudflare (by the saved ids; a replaced DNS record comes back) and turns the
    remote access off. The portal address is not changed back by itself — the result says what it is."""
    row = await _row(db)
    cfg = ra.normalize(row.remote_access)
    removed = []
    if cfg["cf"].get("account_id"):
        removed = await cfs.remove(cfs.CF(_token(cfg)), cfg["cf"])
    cfg.update(cf={}, enabled=False, mode="off", direct_lock=False, audiences=[], tunnel_url="", links_via="direct",
               bypass_paths=["/api/whatsapp/webhook/"])
    await _save(db, row, ra.normalize(cfg), user)
    await log_audit_event(user_id=user.id, user_name=user.username, action="REMOTE_ACCESS_WIZARD_REMOVE", module="system",
                          ip_address=client_ip(request), details={"removed": [(r["label"], r["ok"]) for r in removed]})
    return {"removed": removed, "portal_url": row.portal_url}
