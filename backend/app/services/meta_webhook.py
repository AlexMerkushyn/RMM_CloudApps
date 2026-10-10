"""
Where Meta sends the WhatsApp webhooks — read and, on a person's click in the remote-access wizard, moved to the new
portal address (docs/REMOTE_ACCESS.md «העברת השירותים»). Nothing here runs by itself.

The modules keep the System User access token and the app secret (whatsapp_settings / wr_settings, Fernet). The app id
comes from Graph `debug_token`; the app token is `<app id>|<app secret>`. The app-level subscription
(`/{app}/subscriptions`, object whatsapp_business_account) holds the callback URL — one per app, so a Meta app shared by
both bots has one URL (the webhooks split by phone_number_id). A WABA can also override it (`/{waba}/subscribed_apps`,
override_callback_uri); both are shown and both are moved. Only the scheme + host of the URL change — the path (with its
random token) stays. Meta checks the new URL at once (GET with hub.verify_token), so the new address must already
reach the portal.
"""
from typing import Optional
from urllib.parse import urlsplit, urlunsplit

import httpx

GRAPH = "https://graph.facebook.com"


class MetaError(Exception):
    pass


def swap_origin(url: str, new_origin: str) -> str:
    u, n = urlsplit(url), urlsplit(new_origin)
    return urlunsplit((n.scheme or "https", n.netloc, u.path, u.query, ""))


async def _modules(db) -> list[dict]:
    from app.core.security import decrypt_password
    from app.models.wa_relay import WrSettings
    from app.models.whatsapp import WhatsAppSettings
    out = []
    wa = await db.get(WhatsAppSettings, 1)
    wr = await db.get(WrSettings, 1)

    def dec(b):
        try:
            return decrypt_password(b) if b else None
        except Exception:
            return None
    if wa and wa.provider == "meta":
        out.append({"key": "whatsapp", "label": "WhatsApp → Priority", "path": "/api/whatsapp/webhook/", "token": dec(wa.meta_access_token_enc),
                    "secret": dec(wa.meta_app_secret_enc), "verify": wa.meta_verify_token, "waba": wa.meta_waba_id, "ver": wa.meta_api_version or "v21.0"})
    if wr and wr.provider == "meta":
        reuse = bool(wr.meta_reuse_ticket_bot and wa)
        out.append({"key": "wa_relay", "label": "בוט טכנאים", "path": "/api/wa-relay/webhook/",
                    "token": dec(wa.meta_access_token_enc) if reuse else dec(wr.meta_access_token_enc),
                    "secret": dec(wa.meta_app_secret_enc) if reuse else dec(wr.meta_app_secret_enc),
                    "verify": wr.meta_verify_token, "waba": wr.meta_waba_id, "ver": wr.meta_api_version or "v21.0"})
    return out


async def _get(c, url: str, params: dict) -> dict:
    r = await c.get(url, params=params)
    d = r.json() if r.content else {}
    if r.status_code >= 300:
        raise MetaError(((d.get("error") or {}).get("message")) or f"HTTP {r.status_code}")
    return d


async def _post(c, url: str, data: dict) -> dict:
    r = await c.post(url, data=data)
    d = r.json() if r.content else {}
    if r.status_code >= 300 or d.get("success") is False:
        raise MetaError(((d.get("error") or {}).get("message")) or f"HTTP {r.status_code}")
    return d


async def status(db, client: Optional[httpx.AsyncClient] = None) -> list[dict]:
    """Per bot: its Meta app and the URL(s) Meta sends to now."""
    own = client is None
    c = client or httpx.AsyncClient(timeout=20)
    out = []
    try:
        for m in await _modules(db):
            row = {"key": m["key"], "label": m["label"], "path": m["path"], "app_id": None, "callback": None, "override": None, "error": None}
            out.append(row)
            if not m["token"] or not m["secret"]:
                row["error"] = "חסרים Access token או App secret בהגדרות הבוט — אי אפשר לשנות אוטומטית"
                continue
            try:
                dbg = await _get(c, f"{GRAPH}/{m['ver']}/debug_token", {"input_token": m["token"], "access_token": m["token"]})
                app_id = (dbg.get("data") or {}).get("app_id")
                if not app_id:
                    raise MetaError("לא נמצא מזהה האפליקציה של הטוקן")
                row["app_id"] = app_id
                subs = await _get(c, f"{GRAPH}/{m['ver']}/{app_id}/subscriptions", {"access_token": f"{app_id}|{m['secret']}"})
                wb = next((s for s in subs.get("data") or [] if s.get("object") == "whatsapp_business_account"), None)
                if wb:
                    row["callback"] = wb.get("callback_url")
                    row["fields"] = [f.get("name") for f in wb.get("fields") or [] if isinstance(f, dict)]
                if m["waba"]:
                    sa = await _get(c, f"{GRAPH}/{m['ver']}/{m['waba']}/subscribed_apps", {"access_token": m["token"]})
                    for a in sa.get("data") or []:
                        if (a.get("whatsapp_business_api_data") or {}).get("id") == app_id and a.get("override_callback_uri"):
                            row["override"] = a["override_callback_uri"]
            except (MetaError, httpx.HTTPError, ValueError) as e:
                row["error"] = str(e)[:300]
    finally:
        if own:
            await c.aclose()
    return out


async def move(db, new_origin: str, client: Optional[httpx.AsyncClient] = None) -> list[dict]:
    """Every Meta webhook URL of the bots → the same path on `new_origin` (each app once)."""
    own = client is None
    c = client or httpx.AsyncClient(timeout=30)
    mods = {m["key"]: m for m in await _modules(db)}
    done, out = set(), []
    try:
        for row in await status(db, c):
            m = mods[row["key"]]
            if row["error"] or not row["app_id"]:
                out.append({"label": row["label"], "ok": False, "message": row["error"] or "לא נמצאה אפליקציית Meta"})
                continue
            try:
                if row["callback"] and row["app_id"] not in done:
                    new = swap_origin(row["callback"], new_origin)
                    owner = next((x for x in mods.values() if urlsplit(row["callback"]).path.startswith(x["path"])), m)
                    if new != row["callback"]:
                        await _post(c, f"{GRAPH}/{m['ver']}/{row['app_id']}/subscriptions",
                                    {"object": "whatsapp_business_account", "callback_url": new, "verify_token": owner["verify"] or "",
                                     "fields": ",".join(row.get("fields") or ["messages"]), "include_values": "true",
                                     "access_token": f"{row['app_id']}|{m['secret']}"})
                    done.add(row["app_id"])
                    out.append({"label": f"{row['label']} — כתובת האפליקציה", "ok": True, "message": new})
                if row["override"]:
                    new = swap_origin(row["override"], new_origin)
                    if new != row["override"]:
                        await _post(c, f"{GRAPH}/{m['ver']}/{m['waba']}/subscribed_apps",
                                    {"override_callback_uri": new, "verify_token": m["verify"] or "", "access_token": m["token"]})
                    out.append({"label": f"{row['label']} — כתובת ה-WABA", "ok": True, "message": new})
                if not row["callback"] and not row["override"]:
                    out.append({"label": row["label"], "ok": False, "message": "ב-Meta לא מוגדרת כתובת Webhook לאפליקציה"})
            except (MetaError, httpx.HTTPError) as e:
                out.append({"label": row["label"], "ok": False, "message": f"Meta סירבה: {e} (האם הכתובת החדשה כבר עונה? בדיקת «מבחוץ» בשלב הקודם)"})
    finally:
        if own:
            await c.aclose()
    return out
