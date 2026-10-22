"""
Remote access through Cloudflare Tunnel + Access with Duo (docs/REMOTE_ACCESS.md). Off by default.

Ingress: nginx alone decides it. The direct server strips `X-Portal-Ingress` and Cloudflare's headers; the loopback
server for cloudflared (scripts/tls/servicedesk-nginx, 127.0.0.1:<port>) sets `X-Portal-Ingress: tunnel`. uvicorn
listens on 127.0.0.1 only, so every request reaching it came through nginx; the mark counts only while the feature is on.
(uvicorn already replaces request.client with the X-Forwarded-For client of nginx — through the tunnel that is the real
remote address, so the peer address can't tell the ingress.)

Identity: only the signed `Cf-Access-Jwt-Assertion` (RS256, keys from https://<team>/cdn-cgi/access/certs, aud = the
Access application's AUD tag, iss = https://<team>) — never `Cf-Access-Authenticated-User-Email`.
"""
import asyncio
import hashlib
import ipaddress
import logging
import re
import time
from copy import deepcopy
from typing import Any, Optional

import httpx
from fastapi import Request
from jose import jwt
from jose.exceptions import JWTError

log = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    "enabled": False,                 # the whole feature (tunnel ingress in nginx + checks)
    "tunnel_port": 8088,              # nginx listens on 127.0.0.1:<port> for cloudflared
    "direct_url": "",                 # e.g. https://portal.cloudapps.co.il:4444
    "tunnel_url": "",                 # e.g. https://portal2.cloudapps.co.il
    "links_via": "direct",            # which address goes into e-mails: direct | tunnel
    "team_domain": "",                # <team>.cloudflareaccess.com
    "audiences": [],                  # Access application AUD tags
    "verify_every_request": True,     # every API call through the tunnel needs a valid Access JWT of the same user
    "bypass_paths": ["/api/whatsapp/webhook/"],   # no Access JWT required (Bypass policy in Cloudflare)
    "sso_enabled": False,             # seamless login: Access identity → portal session without the form
    "sso_match": "email",             # email | username
    "sso_groups": [],                 # portal group ids allowed to use SSO; [] = all
    "trust_cf_mfa": True,             # don't ask the portal's Duo after Cloudflare (Duo) login
    "sso_tunnel_only": True,          # SSO sessions are refused on the direct ingress
    "sso_session_hours": 12,
    "logout_via_access": True,        # logout also ends the Access session (/cdn-cgi/access/logout)
    "sso_fallback_form": True,        # unknown user / SSO refused → show the normal login form
    "trusted_proxies": ["127.0.0.1", "::1"],
    "leeway_seconds": 60,
    # the setup wizard (services/cloudflare_setup.py)
    "mode": "off",                    # off | hybrid (direct + a Cloudflare address) | cloudflare_only (everything through Cloudflare)
    "direct_lock": False,             # cloudflare_only: the direct address answers only `direct_allow` (+ this server)
    "direct_allow": ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"],
    "cf": {},                         # what the wizard made: account / zone / host / tunnel / Access ids
    "cf_token_enc": "",               # the Cloudflare API token, Fernet — never returned
    "editor_auto": {},                # the diagram editor's path, last check / fix (services/editor_path.py): at, ok, by, message
}
LOOPBACK = ["127.0.0.0/8", "::1/128"]
TEAM_RE = re.compile(r"^[a-z0-9-]{1,63}\.cloudflareaccess\.com$")
AUD_RE = re.compile(r"^[A-Za-z0-9]{16,128}$")
URL_RE = re.compile(r"^https://[A-Za-z0-9.-]+(:\d{1,5})?$")

_cache: dict = {"at": 0.0, "value": None}
CACHE_SECONDS = 10


class AccessDenied(Exception):
    """Hebrew reason; `code` for the frontend / audit."""
    def __init__(self, message: str, code: str = "cf_access"):
        super().__init__(message)
        self.code = code


def normalize(saved: Any) -> dict:
    out = deepcopy(DEFAULTS)
    for k, v in (saved or {}).items() if isinstance(saved, dict) else []:
        if k in out and v is not None:
            out[k] = v
    out["enabled"] = bool(out["enabled"])
    try:
        out["tunnel_port"] = int(out["tunnel_port"])
    except (TypeError, ValueError):
        out["tunnel_port"] = 8088
    out["team_domain"] = str(out["team_domain"]).strip().lower().removeprefix("https://").rstrip("/")
    out["audiences"] = [str(a).strip() for a in out["audiences"] or [] if str(a).strip()]
    out["bypass_paths"] = [str(p).strip() for p in out["bypass_paths"] or [] if str(p).strip().startswith("/api/")]
    out["sso_groups"] = [str(g) for g in out["sso_groups"] or []]
    out["trusted_proxies"] = [str(x).strip() for x in out["trusted_proxies"] or [] if str(x).strip()] or ["127.0.0.1", "::1"]
    out["links_via"] = out["links_via"] if out["links_via"] in ("direct", "tunnel") else "direct"
    out["mode"] = out["mode"] if out["mode"] in ("off", "hybrid", "cloudflare_only") else "off"
    out["direct_lock"] = bool(out["direct_lock"]) and out["mode"] == "cloudflare_only"
    out["direct_allow"] = [str(x).strip() for x in out["direct_allow"] or [] if str(x).strip()]
    out["cf"] = dict(out["cf"]) if isinstance(out["cf"], dict) else {}
    out["cf_token_enc"] = str(out["cf_token_enc"] or "")
    out["editor_auto"] = dict(out["editor_auto"]) if isinstance(out["editor_auto"], dict) else {}
    out["sso_match"] = out["sso_match"] if out["sso_match"] in ("email", "username") else "email"
    for k in ("direct_url", "tunnel_url"):
        out[k] = str(out[k] or "").strip().rstrip("/")
    for k in ("sso_session_hours", "leeway_seconds"):
        try:
            out[k] = int(out[k])
        except (TypeError, ValueError):
            out[k] = DEFAULTS[k]
    out["sso_session_hours"] = max(1, min(out["sso_session_hours"], 24 * 14))
    out["leeway_seconds"] = max(0, min(out["leeway_seconds"], 300))
    return out


def validate(cfg: dict) -> list[str]:
    problems = []
    if not 1024 <= cfg["tunnel_port"] <= 65535 or cfg["tunnel_port"] in (8000, 443, 80):
        problems.append("פורט הכניסה של המנהרה חייב להיות 1024–65535 ולא פורט של הפורטל")
    for k, label in (("direct_url", "הכתובת הישירה"), ("tunnel_url", "כתובת המנהרה")):
        if cfg[k] and not URL_RE.match(cfg[k]):
            problems.append(f"{label} חייבת להיות https://שם[:פורט] בלי נתיב")
    for ip in cfg["trusted_proxies"] + cfg["direct_allow"]:
        try:
            ipaddress.ip_network(ip, strict=False)
        except ValueError:
            problems.append(f"כתובת פרוקסי לא תקינה: {ip}")
    if cfg["enabled"]:
        if not TEAM_RE.match(cfg["team_domain"]):
            problems.append("Team domain חייב להיות בצורה <team>.cloudflareaccess.com")
        if not cfg["audiences"]:
            problems.append("חסר לפחות Application Audience (AUD) אחד")
        bad = [a for a in cfg["audiences"] if not AUD_RE.match(a)]
        if bad:
            problems.append(f"AUD לא תקין: {', '.join(bad)}")
        if not cfg["tunnel_url"]:
            problems.append("חסרה כתובת המנהרה (למשל https://portal2.example.com)")
    if cfg["links_via"] == "tunnel" and not cfg["tunnel_url"]:
        problems.append("קישורים דרך המנהרה דורשים כתובת מנהרה")
    return problems


async def load(force: bool = False) -> dict:
    """The settings, cached for a few seconds (the middleware reads them on every request)."""
    if not force and _cache["value"] is not None and time.monotonic() - _cache["at"] < CACHE_SECONDS:
        return _cache["value"]
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.models.system_settings import SystemSettings
    async with AsyncSessionLocal() as db:
        raw = (await db.execute(select(SystemSettings.remote_access).order_by(SystemSettings.id).limit(1))).scalar()
    _cache.update(at=time.monotonic(), value=normalize(raw))
    return _cache["value"]


def invalidate() -> None:
    _cache.update(at=0.0, value=None)


def _trusted(peer: Optional[str], proxies: list[str]) -> bool:
    if not peer:
        return False
    try:
        addr = ipaddress.ip_address(peer)
    except ValueError:
        return False
    for p in proxies:
        try:
            if addr in ipaddress.ip_network(p, strict=False):
                return True
        except ValueError:
            continue
    return False


def peer_trusted(request: Request, cfg: Optional[dict] = None) -> bool:
    proxies = (cfg or _cache["value"] or DEFAULTS)["trusted_proxies"]
    return _trusted(request.client.host if request.client else None, proxies)


def client_ip(request: Request) -> Optional[str]:
    """
    The real client. Normally uvicorn already took it from nginx's X-Forwarded-For (request.client); when the peer is
    still a trusted proxy (no X-Forwarded-For), X-Real-IP of nginx / CF-Connecting-IP of the tunnel is used.
    """
    peer = request.client.host if request.client else None
    if peer and peer_trusted(request):
        real = (request.headers.get("x-real-ip") or "").strip()
        try:
            if real:
                ipaddress.ip_address(real)
                return real
        except ValueError:
            pass
    return peer


def ingress(request: Request, cfg: dict) -> str:
    """tunnel | direct — the nginx mark (stripped on the direct server), only while the feature is on."""
    if cfg["enabled"] and request.headers.get("x-portal-ingress") == "tunnel":
        return "tunnel"
    return "direct"


# ---------- Cloudflare Access JWT ----------

_jwks: dict = {}       # team → {"at": monotonic, "keys": {kid: jwk}, "refreshed": monotonic}
JWKS_TTL = 3600
_jwks_lock = asyncio.Lock()


async def fetch_jwks(team: str) -> dict:
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(f"https://{team}/cdn-cgi/access/certs")
    r.raise_for_status()
    keys = {k["kid"]: k for k in (r.json() or {}).get("keys") or [] if k.get("kid")}
    if not keys:
        raise ValueError("no keys in the certs document")
    return keys


async def _keys(team: str, kid: str) -> dict:
    entry = _jwks.get(team)
    now = time.monotonic()
    stale = entry is None or now - entry["at"] > JWKS_TTL
    unknown = entry is not None and kid not in entry["keys"] and now - entry.get("refreshed", 0) > 60
    if stale or unknown:
        async with _jwks_lock:
            entry = _jwks.get(team)
            if entry is None or time.monotonic() - entry["at"] > JWKS_TTL or (kid not in entry["keys"] and time.monotonic() - entry.get("refreshed", 0) > 60):
                try:
                    keys = await fetch_jwks(team)
                except Exception as e:      # fail-closed; the old keys stay usable until the TTL
                    log.warning("Cloudflare Access certs of %s: %s", team, e)
                    if entry is None:
                        raise AccessDenied("לא ניתן לטעון את מפתחות Cloudflare Access", "cf_certs")
                else:
                    entry = {"at": time.monotonic(), "refreshed": time.monotonic(), "keys": keys}
                    _jwks[team] = entry
    return entry["keys"]


_verified: dict = {}   # sha256(token) → (claims, until)


async def verify(token: Optional[str], cfg: dict) -> dict:
    """Claims of a valid Access JWT, else AccessDenied (Hebrew reason)."""
    if not token:
        raise AccessDenied("אין אסימון Cloudflare Access בבקשה (האם הבקשה עברה דרך Access?)", "cf_missing")
    digest = hashlib.sha256(token.encode()).hexdigest()
    hit = _verified.get(digest)
    if hit and hit[1] > time.time():
        return hit[0]
    try:
        header = jwt.get_unverified_header(token)
    except JWTError:
        raise AccessDenied("אסימון Cloudflare Access פגום", "cf_invalid")
    if header.get("alg") != "RS256" or not header.get("kid"):
        raise AccessDenied("אלגוריתם האסימון אינו RS256", "cf_invalid")
    team = cfg["team_domain"]
    keys = await _keys(team, header["kid"])
    key = keys.get(header["kid"])
    if not key:
        raise AccessDenied("האסימון נחתם במפתח לא מוכר", "cf_invalid")
    try:
        claims = jwt.decode(token, key, algorithms=["RS256"], issuer=f"https://{team}",
                            options={"verify_aud": False, "leeway": cfg["leeway_seconds"]})
    except JWTError as e:
        raise AccessDenied(f"אסימון Cloudflare Access לא תקין: {e}", "cf_invalid")
    aud = claims.get("aud")
    auds = aud if isinstance(aud, list) else [aud]
    if not set(auds) & set(cfg["audiences"]):
        raise AccessDenied("האסימון שייך לאפליקציית Access אחרת (AUD)", "cf_aud")
    if claims.get("type", "app") != "app":
        raise AccessDenied("סוג אסימון לא נתמך", "cf_invalid")
    if not claims.get("email"):
        raise AccessDenied("באסימון אין כתובת דוא\"ל (אסימון שירות?)", "cf_no_email")
    until = min(float(claims.get("exp") or 0), time.time() + 60)
    if len(_verified) > 5000:
        _verified.clear()
    _verified[digest] = (claims, until)
    return claims


def public(cfg: dict) -> dict:
    """The settings for the screens: without the token."""
    out = {k: v for k, v in cfg.items() if k != "cf_token_enc"}
    out["has_cf_token"] = bool(cfg.get("cf_token_enc"))
    return out


def direct_refused(request: Request, cfg: dict) -> bool:
    """«Only through Cloudflare» with the direct address locked: a direct request from outside `direct_allow` is refused
    (this server itself always passes — the emergency way back: `python -m app.remote_unlock`)."""
    if not (cfg["enabled"] and cfg["mode"] == "cloudflare_only" and cfg["direct_lock"]):
        return False
    if ingress(request, cfg) == "tunnel":
        return False
    return not _trusted(client_ip(request), LOOPBACK + cfg["direct_allow"])


def bypassed(path: str, cfg: dict) -> bool:
    return any(path.startswith(p) for p in cfg["bypass_paths"])


def public_url(cfg: dict) -> Optional[str]:
    """The address for links in e-mails (None = keep the old behaviour)."""
    if not cfg["enabled"]:
        return None
    if (cfg["links_via"] == "tunnel" or cfg["mode"] == "cloudflare_only") and cfg["tunnel_url"]:
        return cfg["tunnel_url"]
    return cfg["direct_url"] or None
