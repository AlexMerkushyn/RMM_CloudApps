"""
The diagram editor through Cloudflare (owner 2026-10-22, docs/REMOTE_ACCESS.md «Редактор диаграмм»): the sandboxed draw.io
loads its files without the Access cookie, so behind Access «דיאגרמה» opened white. The fix is one Access application
«<host>/drawio» with the Bypass policy (cloudflare_setup.editor_path) — static draw.io files only, no portal data.

status()   the live check from outside (GET https://<host>/drawio/index.html: 200 = fine, a redirect = blocked)
fix()      creates the application: the stored Cloudflare token or one given now (then stored, Fernet), the account from
           the wizard's state, the one given, or found by the token (the account of the zone of the host / the only one)
auto()     Celery (remote_access_editor_check, hourly — and right away when someone's editor did not load): blocked +
           a token stored → fix(); the result in remote_access.editor_auto
Works for a wizard setup and a hand-made one alike; nothing else in Cloudflare is touched.
"""
import logging
from datetime import datetime, timezone
from typing import Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_password, encrypt_password
from app.models.system_settings import SystemSettings
from app.services import cloudflare_setup as cfs, remote_access as ra

log = logging.getLogger(__name__)


class FixError(Exception):
    def __init__(self, message: str, need: Optional[str] = None, accounts: Optional[list] = None):
        super().__init__(message)
        self.need, self.accounts = need, accounts or []


def host_of(cfg: dict) -> str:
    return ((cfg.get("cf") or {}).get("host") or (cfg.get("tunnel_url") or "").split("://", 1)[-1]).split("/", 1)[0].split(":")[0].lower()


def applies(cfg: dict) -> bool:
    return bool(cfg.get("enabled") and host_of(cfg))


async def probe(host: str, client: Optional[httpx.AsyncClient] = None) -> dict:
    own = client is None
    c = client or httpx.AsyncClient(timeout=12, follow_redirects=False)
    try:
        r = await c.get(f"https://{host}{cfs.EDITOR_PATH}/index.html")
        if r.status_code == 200 and "text/html" in r.headers.get("content-type", ""):
            return {"ok": True, "message": "העורך נטען דרך Cloudflare בלי כניסה"}
        loc = r.headers.get("location", "")
        if r.status_code in (301, 302, 303) and ("cloudflareaccess.com" in loc or "/cdn-cgi/access" in loc):
            return {"ok": False, "blocked": True, "message": "Cloudflare Access מפנה את קבצי העורך לכניסה — העורך נפתח לבן דרך המנהרה"}
        return {"ok": False, "message": f"תשובה לא צפויה מ-{host}: {r.status_code}"}
    except httpx.HTTPError as e:
        return {"ok": False, "message": f"אין תשובה מ-{host}: {type(e).__name__}"}
    finally:
        if own:
            await c.aclose()


async def _row(db: AsyncSession) -> SystemSettings:
    return (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()


async def status(db: AsyncSession) -> dict:
    row = await _row(db)
    cfg = ra.normalize(row.remote_access if row else {})
    out = {"applies": applies(cfg), "host": host_of(cfg) or None, "has_token": bool(cfg["cf_token_enc"]),
           "account_id": (cfg["cf"] or {}).get("account_id"), "made": bool((cfg["cf"] or {}).get("editor_bypass_id")),
           "auto": cfg.get("editor_auto") or {}}
    out["check"] = await probe(out["host"]) if out["applies"] else None
    return out


async def _account(cf: cfs.CF, host: str, given: Optional[str], saved: Optional[str]) -> str:
    if given or saved:
        return (given or saved).strip()
    try:
        found = await cfs.connect(cf)
    except cfs.CFError as e:
        raise FixError(str(e), need="account")
    zone = next((z for z in found["zones"] if host == z["name"] or host.endswith("." + z["name"])), None)
    if zone and zone.get("account_id"):
        return zone["account_id"]
    if len(found["accounts"]) == 1:
        return found["accounts"][0]["id"]
    raise FixError("הטוקן רואה כמה חשבונות — בחרו את החשבון של הדומיין", need="account", accounts=found["accounts"])


async def fix(db: AsyncSession, token: Optional[str] = None, account_id: Optional[str] = None, actor: str = "auto") -> dict:
    """Creates (or updates) «<host>/drawio» with Bypass; saves what it learned (account, host, the app id, a new token)."""
    row = await _row(db)
    cfg = ra.normalize(row.remote_access if row else {})
    host = host_of(cfg)
    if not (cfg["enabled"] and host):
        raise FixError("הגישה מרחוק כבויה או שאין כתובת Cloudflare")
    token = (token or "").strip()
    if not token:
        if not cfg["cf_token_enc"]:
            raise FixError("אין טוקן Cloudflare שמור — הדביקו טוקן API עם ההרשאה Access: Apps and Policies · Edit", need="token")
        try:
            token = decrypt_password(cfg["cf_token_enc"].encode())
        except Exception:
            raise FixError("הטוקן השמור לא נפתח — הדביקו אותו שוב", need="token")
    cf = cfs.CF(token)
    st = dict(cfg["cf"] or {})
    acc = await _account(cf, host, account_id, st.get("account_id"))
    try:
        app = await cfs.editor_path(cf, acc, host)
    except cfs.CFError as e:
        raise FixError(f"Cloudflare סירב: {e} — לטוקן צריך Access: Apps and Policies · Edit בחשבון הזה", need="token")
    st.setdefault("account_id", acc)
    st.setdefault("host", host)
    st["editor_bypass_id"] = app["id"]
    cfg["cf"] = st
    if token and not cfg["cf_token_enc"]:
        cfg["cf_token_enc"] = encrypt_password(token).decode()       # from now on the portal can fix it by itself
    check = await probe(host)
    cfg["editor_auto"] = {"at": datetime.now(timezone.utc).isoformat(), "ok": check["ok"], "by": actor, "message": check["message"]}
    row.remote_access = ra.normalize(cfg)
    await db.commit()
    ra.invalidate()
    return {"ok": True, "app_id": app["id"], "account_id": acc, "host": host, "check": check}


async def auto(db: AsyncSession) -> dict:
    """The hourly check: fixes only when the files are really blocked and a token is stored."""
    row = await _row(db)
    cfg = ra.normalize(row.remote_access if row else {})
    if not applies(cfg):
        return {"skipped": "remote access off"}
    check = await probe(host_of(cfg))
    if check["ok"] or not check.get("blocked"):
        return {"ok": check["ok"], "message": check["message"]}
    if not cfg["cf_token_enc"]:
        return {"ok": False, "message": "blocked, no Cloudflare token stored — the settings page asks for one"}
    try:
        res = await fix(db, actor="auto")
    except FixError as e:
        row = await _row(db)
        cfg = ra.normalize(row.remote_access)
        cfg["editor_auto"] = {"at": datetime.now(timezone.utc).isoformat(), "ok": False, "by": "auto", "message": str(e)}
        row.remote_access = cfg
        await db.commit()
        return {"ok": False, "message": str(e)}
    from app.utils.audit_logger import log_audit_event
    await log_audit_event(user_id=None, user_name="system", action="REMOTE_ACCESS_EDITOR_PATH", module="system",
                          details={"host": res["host"], "path": cfs.EDITOR_PATH, "auto": True, "ok": res["check"]["ok"]})
    return {"fixed": True, **res}
