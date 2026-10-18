"""
The portal's addresses (owner 2026-10-18, hybrid remote access: some admins work through Cloudflare, some directly).

- direct_base: where EXTERNAL SYSTEMS send — the FortiGate block (webhook + SFTP host), the AD PowerShell script, the
  WhatsApp / «בוט טכנאים» webhook hints. Always the direct address, never the Cloudflare tunnel, even when the person who
  generates the block / script works through the tunnel. Order: the direct address of «גישה מרחוק» (direct_url) → the
  portal address of the login settings (system_settings.portal_url) → the address of this request, but only when it
  came directly (through the tunnel it would be the tunnel's — then None, and the caller asks to fill the direct address).
  Exception: «הכול דרך Cloudflare» (mode cloudflare_only) — the direct address is closed there and the systems' paths
  are Access Bypass on the tunnel, so systems get the tunnel's address.
- browser_base: where a BROWSER returns (Microsoft 365 admin consent): the address the person is using now — the tunnel's
  for a request that came through the tunnel, the direct one otherwise (same rule as Duo, routers/auth.py:redirect_base).
"""
import re
from typing import Optional

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?$")
NO_DIRECT = ("הכתובת הישירה של הפורטל לא ידועה: מילאו אותה ב«ניהול» ← «אבטחה וגישה» ← «גישה מרחוק» (הכתובת הישירה), "
             "או היכנסו לפורטל בכתובת הישירה. מערכות חיצוניות שולחות תמיד לכתובת הישירה, לא דרך Cloudflare")


async def _remote() -> dict:
    from app.services import remote_access
    try:
        return await remote_access.load()
    except Exception:
        return {}


def came_through_tunnel(request: Optional[Request]) -> bool:
    return bool(request is not None and getattr(getattr(request, "state", None), "ingress", "direct") == "tunnel")


def _request_base(request: Request) -> str:
    origin = (request.headers.get("origin") or "").rstrip("/")
    return origin if ORIGIN_RE.match(origin) else str(request.base_url).rstrip("/")


async def direct_base(db: AsyncSession, request: Optional[Request] = None) -> Optional[str]:
    from app.models.system_settings import SystemSettings
    cfg = await _remote()
    tunnel = (cfg.get("tunnel_url") or "").strip().rstrip("/")
    if cfg.get("enabled") and cfg.get("mode") == "cloudflare_only" and tunnel:
        return tunnel
    if (cfg.get("direct_url") or "").strip():
        return cfg["direct_url"].strip().rstrip("/")
    url = (await db.execute(select(SystemSettings.portal_url).order_by(SystemSettings.id).limit(1))).scalar()
    if url and url.strip().rstrip("/") != tunnel:
        return url.strip().rstrip("/")
    if request is not None and not came_through_tunnel(request):
        base = _request_base(request)
        if not tunnel or base != tunnel:
            return base
    return None


async def browser_base(db: AsyncSession, request: Optional[Request], configured: str = "") -> str:
    """configured: a module's own fixed address (e.g. M365 «redirect_base») — used for direct requests only."""
    cfg = await _remote()
    tunnel = (cfg.get("tunnel_url") or "").strip().rstrip("/")
    if came_through_tunnel(request) and tunnel:
        return tunnel
    if configured.strip():
        return configured.strip().rstrip("/")
    return await direct_base(db, request) or (_request_base(request) if request is not None else "")


async def both_bases(db: AsyncSession, request: Optional[Request] = None) -> list[str]:
    """The direct address and the tunnel's (when remote access is on) — e.g. both Redirect URIs to register at Microsoft."""
    cfg = await _remote()
    out = [b for b in (await direct_base(db, request), (cfg.get("tunnel_url") or "").strip().rstrip("/") if cfg.get("enabled") else "") if b]
    return list(dict.fromkeys(out))
