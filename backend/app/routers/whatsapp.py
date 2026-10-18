"""
WhatsApp → Priority tickets (docs/WHATSAPP_MODULE.md). The flow runs only in Celery (tasks/whatsapp_tasks.py).

Public: GET/POST /whatsapp/webhook/{token} — the provider's webhook; the random token in the path (shown in the
settings) plus, for Meta, the X-Hub-Signature-256 of the app secret. Everything else: whatsapp.journal / whatsapp.settings.
"""
import base64
import json
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import module_enabled
from app.core.security import encrypt_password
from app.db.session import get_db
from app.dependencies import check_permission, client_ip, get_module_settings
from app.models.user import User
from app.models.whatsapp import WhatsAppConversation, WhatsAppEvent, WhatsAppFile, WhatsAppInbound
from app.services.whatsapp import inbox, state
from app.services.whatsapp.flow_config import MESSAGES, PLACEHOLDERS, normalize_flow, validate_flow
from app.services.whatsapp.providers import GreenProvider, Incoming, MetaProvider, ProviderError, build_provider, digits
from app.services.whatsapp.settings_store import build_snapshot, get_or_create
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])
journal_read = check_permission("whatsapp.journal", "read")
journal_write = check_permission("whatsapp.journal", "write")
settings_read = check_permission("whatsapp.settings", "read")
settings_write = check_permission("whatsapp.settings", "write")

STATUS_LABELS = {
    "choosing": "בחירת חברה", "collecting": "איסוף פרטים", "submitting": "פותח קריאה", "done": "קריאה נפתחה",
    "cancelled": "בוטלה", "review": "לבדיקה", "rejected_unknown": "לא מזוהה", "rejected_limit": "מגבלת קריאות",
    "expired": "פג תוקף", "error": "תקלה", "resolved": "טופלה ידנית",
}
MAX_LOGO = 1024 * 1024
SIM_PREFIX = "sim"


def _queue(phones: list[str]) -> None:
    from app.tasks.whatsapp_tasks import queue_phones
    queue_phones(phones)


# ---------- webhook (public) ----------

async def _webhook_settings(db: AsyncSession, token: str):
    row = await get_or_create(db)
    if not token or not row.webhook_token or not secrets.compare_digest(token, row.webhook_token):
        raise HTTPException(status_code=404, detail="Not found")
    return row


@router.get("/webhook/{token}")
async def webhook_verify(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Meta subscription check: hub.mode=subscribe&hub.verify_token=…&hub.challenge=…"""
    row = await _webhook_settings(db, token)
    q = request.query_params
    if q.get("hub.mode") == "subscribe":
        if row.meta_verify_token and secrets.compare_digest(q.get("hub.verify_token") or "", row.meta_verify_token):
            state.mark(last_verify_at=state.now_ts())
            return PlainTextResponse(q.get("hub.challenge") or "")
        raise HTTPException(status_code=403, detail="verify token mismatch")
    return {"ok": True}


@router.post("/webhook/{token}")
async def webhook_receive(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    row = await _webhook_settings(db, token)
    raw = await request.body()
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="too large")
    if not module_enabled(await get_module_settings(db), "whatsapp") or not row.enabled:
        state.mark(last_webhook_at=state.now_ts(), last_webhook_note="המודול כבוי — ההודעה לא טופלה")
        return {"ok": True, "ignored": "disabled"}
    snap = await build_snapshot(db)
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="bad json")
    if snap["provider"] == "meta":
        if not MetaProvider.signature_ok(snap["meta_app_secret"], raw, request.headers.get("x-hub-signature-256")):
            state.mark(last_webhook_at=state.now_ts(), last_error="חתימת webhook שגויה (App secret)")
            raise HTTPException(status_code=403, detail="bad signature")
        # one Meta app may also serve «בוט טכנאים» (its own number): that number's part goes there (docs/WA_RELAY.md)
        from app.routers.wa_relay import relay_number, store_meta as relay_store
        other = await relay_number(db)
        mine = (snap.get("meta_phone_number_id") or "").strip()
        if other and other != mine:
            parts = MetaProvider.split_by_number(payload)
            if other in parts:
                await relay_store(db, parts.pop(other))
                payload = {"object": payload.get("object"), "entry": [e for p in parts.values() for e in p["entry"]]}
        return await store_meta(db, payload)
    elif snap["provider"] == "green":
        incoming, deliveries = GreenProvider.parse(payload)
    else:
        return {"ok": True, "ignored": "simulator"}
    phones = await inbox.store(db, snap["provider"], incoming, deliveries)
    state.mark(last_webhook_at=state.now_ts(), last_webhook_note=f"{len(incoming)} הודעות, {len(deliveries)} סטטוסים")
    _queue(phones)
    return {"ok": True}


async def store_meta(db: AsyncSession, payload: dict) -> dict:
    """The ticket bot's part of a Meta payload (also called from the «בוט טכנאים» webhook when one app serves both)."""
    incoming, deliveries = MetaProvider.parse(payload)
    phones = await inbox.store(db, "meta", incoming, deliveries)
    state.mark(last_webhook_at=state.now_ts(), last_webhook_note=f"{len(incoming)} הודעות, {len(deliveries)} סטטוסים")
    _queue(phones)
    return {"ok": True}


# ---------- settings ----------

class SettingsIn(BaseModel):
    enabled: bool = False
    provider: str = Field("simulator", pattern="^(meta|green|simulator)$")
    receive_mode: str = Field("webhook", pattern="^(webhook|polling)$")
    meta_phone_number_id: Optional[str] = Field(None, max_length=64)
    meta_waba_id: Optional[str] = Field(None, max_length=64)
    meta_access_token: Optional[str] = Field(None, max_length=2000)
    meta_app_secret: Optional[str] = Field(None, max_length=200)
    meta_verify_token: Optional[str] = Field(None, max_length=128)
    meta_api_version: Optional[str] = Field("v21.0", max_length=10)
    green_api_url: Optional[str] = Field(None, max_length=255)
    green_id_instance: Optional[str] = Field(None, max_length=64)
    green_api_token: Optional[str] = Field(None, max_length=255)
    display_phone: Optional[str] = Field(None, max_length=32)
    bot_name: Optional[str] = Field(None, max_length=120)
    signature: Optional[str] = Field(None, max_length=1000)
    signature_enabled: bool = False
    priority_source: str = Field("m2p", pattern="^(m2p|own)$")
    priority_base_url: Optional[str] = Field(None, max_length=500)
    priority_api_user: Optional[str] = Field(None, max_length=255)
    priority_api_pass: Optional[str] = Field(None, max_length=255)
    is_mock_mode: bool = True
    alert_emails: Optional[str] = Field(None, max_length=1000)
    flow: dict = {}


async def _settings_resp(row, request: Request, db: AsyncSession) -> dict:
    """The webhook hint is the portal's DIRECT address (Meta sends there), never the tunnel's (owner 2026-10-18)."""
    from app.services.portal_address import direct_base
    return _settings_out(row, request, await direct_base(db, request))


def _settings_out(row, request: Request, direct: Optional[str] = None) -> dict:
    base = str(request.base_url).rstrip("/")
    origin = request.headers.get("origin")
    return {
        "enabled": row.enabled, "provider": row.provider, "receive_mode": row.receive_mode,
        "webhook_path": f"/api/whatsapp/webhook/{row.webhook_token}", "webhook_url_hint": f"{direct or origin or base}/api/whatsapp/webhook/{row.webhook_token}",
        "meta_phone_number_id": row.meta_phone_number_id, "meta_waba_id": row.meta_waba_id,
        "meta_access_token_is_set": bool(row.meta_access_token_enc), "meta_app_secret_is_set": bool(row.meta_app_secret_enc),
        "meta_verify_token": row.meta_verify_token, "meta_api_version": row.meta_api_version or "v21.0",
        "green_api_url": row.green_api_url, "green_id_instance": row.green_id_instance,
        "green_api_token_is_set": bool(row.green_api_token_enc),
        "display_phone": row.display_phone, "bot_name": row.bot_name, "signature": row.signature,
        "signature_enabled": row.signature_enabled, "logo_name": row.logo_name, "logo_set": bool(row.logo_data),
        "priority_source": row.priority_source, "priority_base_url": row.priority_base_url,
        "priority_api_user": row.priority_api_user, "priority_api_pass_is_set": bool(row.priority_api_pass_enc),
        "is_mock_mode": row.is_mock_mode, "alert_emails": row.alert_emails,
        "flow": normalize_flow(row.flow),
        "catalog": {"messages": [{"key": k, "label": v[0], "description": v[1], "default_enabled": v[2], "default_text": v[3]}
                                 for k, v in MESSAGES.items()],
                    "placeholders": PLACEHOLDERS, "statuses": STATUS_LABELS},
        "updated_at": row.updated_at.isoformat() if row.updated_at else None, "updated_by": row.updated_by,
    }


@router.get("/settings")
async def get_settings(request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    return await _settings_resp(await get_or_create(db), request, db)


@router.put("/settings")
async def save_settings(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    row = await get_or_create(db)
    flow = normalize_flow(body.flow)
    problems = validate_flow(flow)
    if problems:
        raise HTTPException(status_code=422, detail=" · ".join(problems))
    if body.enabled and body.provider == "green" and body.receive_mode not in ("webhook", "polling"):
        raise HTTPException(status_code=422, detail="מצב קבלה לא תקין")
    if body.receive_mode == "polling" and body.provider != "green":
        body.receive_mode = "webhook"     # only Green-API can be polled
    for f in ("enabled", "provider", "receive_mode", "meta_phone_number_id", "meta_waba_id", "meta_verify_token", "meta_api_version",
              "green_api_url", "green_id_instance", "display_phone", "bot_name", "signature", "signature_enabled", "priority_source",
              "priority_base_url", "priority_api_user", "is_mock_mode", "alert_emails"):
        v = getattr(body, f)
        setattr(row, f, v.strip() if isinstance(v, str) else v)
    for f in ("meta_access_token", "meta_app_secret", "green_api_token", "priority_api_pass"):
        v = getattr(body, f)
        if v:
            setattr(row, f"{f}_enc", encrypt_password(v.strip()))
    if row.priority_base_url and not row.priority_base_url.endswith("/"):
        row.priority_base_url += "/"
    row.flow = flow
    row.updated_by = user.username
    await db.commit()
    await db.refresh(row)
    await log_audit_event(user_id=user.id, user_name=user.username, action="WA_SETTINGS_UPDATE", module="whatsapp",
                          ip_address=client_ip(request), details={"enabled": row.enabled, "provider": row.provider})
    return await _settings_resp(row, request, db)


class ClearSecretIn(BaseModel):
    field: str = Field(..., pattern="^(meta_access_token|meta_app_secret|green_api_token|priority_api_pass)$")


@router.post("/settings/clear-secret")
async def clear_secret(body: ClearSecretIn, request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_write)):
    row = await get_or_create(db)
    setattr(row, f"{body.field}_enc", None)
    await db.commit()
    return await _settings_resp(row, request, db)


@router.post("/settings/webhook-token")
async def rotate_webhook(request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_write)):
    row = await get_or_create(db)
    row.webhook_token = secrets.token_urlsafe(24)
    await db.commit()
    return await _settings_resp(row, request, db)


@router.post("/settings/logo")
async def upload_logo(request: Request, file: UploadFile = File(...), db: AsyncSession = Depends(get_db), _u: User = Depends(settings_write)):
    data = await file.read()
    if len(data) > MAX_LOGO:
        raise HTTPException(status_code=413, detail="הלוגו גדול מ-1MB")
    from PIL import Image
    import io
    try:
        img = Image.open(io.BytesIO(data))
        fmt = (img.format or "").upper()
    except Exception:
        raise HTTPException(status_code=422, detail="הקובץ אינו תמונה")
    if fmt not in ("PNG", "JPEG"):
        raise HTTPException(status_code=422, detail="הלוגו חייב להיות PNG או JPEG (וואטסאפ לא מציג פורמטים אחרים)")
    row = await get_or_create(db)
    row.logo_data, row.logo_mime = data, f"image/{fmt.lower()}"
    row.logo_name = (file.filename or f"logo.{fmt.lower()}")[:255]
    await db.commit()
    return await _settings_resp(row, request, db)


@router.delete("/settings/logo")
async def delete_logo(request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_write)):
    row = await get_or_create(db)
    row.logo_data = row.logo_mime = row.logo_name = None
    await db.commit()
    return await _settings_resp(row, request, db)


@router.get("/settings/logo")
async def get_logo(db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    row = await get_or_create(db)
    if not row.logo_data:
        raise HTTPException(status_code=404, detail="אין לוגו")
    return Response(bytes(row.logo_data), media_type=row.logo_mime or "image/png", headers={"Cache-Control": "private, max-age=60"})


# ---------- checks ----------

class ProviderTestIn(BaseModel):
    settings: Optional[SettingsIn] = None    # the typed values; empty secrets = the stored ones


def _merged_snapshot(snap: dict, s: Optional[SettingsIn]) -> dict:
    if s is None:
        return snap
    out = dict(snap)
    for f in ("provider", "receive_mode", "meta_phone_number_id", "meta_waba_id", "meta_api_version", "green_api_url", "green_id_instance",
              "priority_source", "priority_base_url", "priority_api_user", "is_mock_mode"):
        v = getattr(s, f)
        if v is not None:
            out["is_mock" if f == "is_mock_mode" else f] = v.strip() if isinstance(v, str) else v
    for f in ("meta_access_token", "meta_app_secret", "green_api_token", "priority_api_pass"):
        if getattr(s, f):
            out[f] = getattr(s, f).strip()
    return out


@router.post("/test/provider")
async def test_provider(body: ProviderTestIn, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_write)):
    snap = _merged_snapshot(await build_snapshot(db), body.settings)

    def run():
        try:
            p = build_provider(snap)
        except ProviderError as e:
            return {"ok": False, "message": str(e), "details": []}
        try:
            return p.check()
        finally:
            p.close()
    return await run_in_threadpool(run)


@router.post("/test/meta-subscribe")
async def meta_subscribe(body: ProviderTestIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """Subscribes the token's app to the WABA's webhooks — without it Meta delivers no incoming messages."""
    snap = _merged_snapshot(await build_snapshot(db), body.settings)
    if snap["provider"] != "meta":
        raise HTTPException(status_code=400, detail="רלוונטי רק ל-Meta Cloud API")

    def run():
        p = build_provider(snap)
        try:
            return p.subscribe()
        finally:
            p.close()
    try:
        sub = await run_in_threadpool(run)
    except ProviderError as e:
        return {"ok": False, "message": f"הרישום נכשל: {e}", "details": []}
    await log_audit_event(user_id=user.id, user_name=user.username, action="WA_META_SUBSCRIBE", module="whatsapp",
                          ip_address=client_ip(request), details={"apps": sub.get("apps")})
    return {"ok": bool(sub.get("subscribed")), "message": "האפליקציה נרשמה לאירועי החשבון — הודעות נכנסות יגיעו ל-webhook"
            if sub.get("subscribed") else "הרישום לא אושר", "details": [f"אפליקציות רשומות: {', '.join(a for a in sub.get('apps') or [] if a)}"]}


class SendTestIn(BaseModel):
    to: str = Field(..., min_length=8, max_length=20)
    text: str = Field("הודעת בדיקה מפורטל השירות ✔", max_length=1000)


@router.post("/test/send")
async def test_send(body: SendTestIn, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    snap = await build_snapshot(db)
    to = digits(body.to)
    if to.startswith("0"):
        to = "972" + to[1:]

    def run():
        p = build_provider(snap)
        try:
            return p.send_text(to, body.text)
        finally:
            p.close()
    try:
        sent = await run_in_threadpool(run)
    except ProviderError as e:
        db.add(WhatsAppEvent(phone=to, direction="error", kind="test_send", text=str(e), ok=False))
        await db.commit()
        return {"ok": False, "message": str(e), "details": []}
    db.add(WhatsAppEvent(phone=to, direction="out", kind="test_send", text=body.text, provider_message_id=sent.message_id,
                         delivery="sent", details={"by": user.username}))
    await db.commit()
    return {"ok": True, "message": f"נשלחה הודעה אל {to}" + (" (סימולטור — לא יצאה)" if snap["provider"] == "simulator" else ""),
            "details": [f"מזהה: {sent.message_id}"] if sent.message_id else []}


@router.post("/test/priority")
async def test_priority(body: ProviderTestIn, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_write)):
    snap = _merged_snapshot(await build_snapshot(db), body.settings)
    if snap.get("is_mock"):
        return {"ok": True, "message": "מצב MOCK — Priority לא נקרא; כבו את MOCK כדי לעבוד מול Priority", "details": []}
    from app.services.mail2priority.checks import check_priority
    return await run_in_threadpool(check_priority, snap["priority_base_url"], snap["priority_api_user"], snap["priority_api_pass"])


class ContactTestIn(BaseModel):
    phone: str = Field(..., min_length=8, max_length=20)


@router.post("/test/contact")
async def test_contact(body: ContactTestIn, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_write)):
    """What the bot would do for this number: contacts, open tickets today, portal login details (masked)."""
    snap = await build_snapshot(db)
    flow = snap["flow"]
    phone = digits(body.phone)
    if phone.startswith("0"):
        phone = "972" + phone[1:]
    from app.services.mail2priority.priority_client import PriorityError
    from app.services.whatsapp import priority_ops

    def run():
        client = priority_ops.client_from(snap)
        try:
            contacts = priority_ops.by_customer(priority_ops.find_by_phone(client, phone))
            if not contacts:
                return {"ok": False, "message": "המספר לא נמצא באנשי הקשר הפעילים — הבוט ישלח «לא מזוהה»",
                        "details": [f"לקוח חסום: {c} ({s})" for c, s in getattr(client, "last_excluded", [])]}
            details = []
            for c in contacts[:5]:
                line = f"{c.name} · {c.custdes or c.custname} · {c.email or 'אין דוא\"ל'}"
                lim = flow["limit"]
                if lim["enabled"]:
                    n, _ = priority_ops.open_tickets_today(client, c, lim["statuses"], lim["scope"])
                    line += f" · פתוחות היום: {n}/{lim['max_open']}" + (" — חסום" if n >= lim["max_open"] else "")
                if flow["ticket"]["send_credentials"]:
                    u, pw = priority_ops.portal_credentials(client, c, flow["ticket"]["user_field"], flow["ticket"]["password_field"])
                    line += f" · פורטל: {u or '—'} / {'••••••' if pw else 'אין סיסמה'}"
                details.append(line)
            msg = f"נמצאו {len(contacts)} לקוחות" + (" — הבוט יבקש לבחור חברה" if len(contacts) > 1 and flow["identify"]["multi_customer"] == "ask" else "")
            return {"ok": True, "message": msg, "details": details}
        except PriorityError as e:
            return {"ok": False, "message": f"Priority: {e}", "details": []}
        finally:
            client.close()
    return await run_in_threadpool(run)


# ---------- dashboard / journal ----------

def _since(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


@router.get("/status")
async def status(db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    row = await get_or_create(db)
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=3)
    by_status = dict((await db.execute(select(WhatsAppConversation.status, func.count())
                                       .where(WhatsAppConversation.started_at >= _since(7)).group_by(WhatsAppConversation.status))).all())
    today_status = dict((await db.execute(select(WhatsAppConversation.status, func.count())
                                          .where(WhatsAppConversation.started_at >= today).group_by(WhatsAppConversation.status))).all())
    pending = (await db.execute(select(func.count()).select_from(WhatsAppInbound).where(WhatsAppInbound.processed_at.is_(None)))).scalar()
    errors24 = (await db.execute(select(func.count()).select_from(WhatsAppEvent).where(
        WhatsAppEvent.ok.is_(False), WhatsAppEvent.created_at >= _since(1)))).scalar()
    active = (await db.execute(select(func.count()).select_from(WhatsAppConversation).where(
        WhatsAppConversation.status.in_(("choosing", "collecting", "submitting"))))).scalar()
    return {"enabled": row.enabled, "provider": row.provider, "receive_mode": row.receive_mode, "is_mock": row.is_mock_mode,
            "display_phone": row.display_phone, "bot_name": row.bot_name, "logo_set": bool(row.logo_data),
            "module_enabled": module_enabled(await get_module_settings(db), "whatsapp"),
            "state": state.get_state(), "week": by_status, "today": today_status, "pending_inbound": pending,
            "errors_24h": errors24, "active": active, "statuses": STATUS_LABELS}


def _conv_out(c: WhatsAppConversation) -> dict:
    contact = c.contact or {}
    return {"id": str(c.id), "ref": c.ref, "phone": c.phone, "profile_name": c.profile_name, "status": c.status,
            "status_label": STATUS_LABELS.get(c.status, c.status), "contact_name": contact.get("name"),
            "company": contact.get("custdes") or contact.get("custname"), "custname": contact.get("custname"),
            "email": contact.get("email"), "ticket_no": c.ticket_no, "subject": c.subject,
            "texts_count": len(c.texts or []), "files_accepted": c.files_accepted, "files_rejected": c.files_rejected,
            "files_over_limit": c.files_over_limit, "open_count": c.open_count, "attempts": c.attempts, "error": c.error,
            "note": c.note, "simulated": c.phone.startswith(SIM_PREFIX),
            "started_at": c.started_at.isoformat() if c.started_at else None,
            "last_activity_at": c.last_activity_at.isoformat() if c.last_activity_at else None,
            "closed_at": c.closed_at.isoformat() if c.closed_at else None}


def _event_out(e: WhatsAppEvent) -> dict:
    return {"id": e.id, "conversation_id": str(e.conversation_id) if e.conversation_id else None, "phone": e.phone,
            "direction": e.direction, "kind": e.kind, "text": e.text, "details": e.details, "ok": e.ok,
            "delivery": e.delivery, "created_at": e.created_at.isoformat() if e.created_at else None}


@router.get("/conversations")
async def conversations(status: Optional[str] = None, q: Optional[str] = None, days: int = Query(7, ge=1, le=365),
                        limit: int = Query(300, ge=1, le=2000), simulated: Optional[bool] = None,
                        db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    stmt = select(WhatsAppConversation).where(WhatsAppConversation.started_at >= _since(days))
    if status == "attention":
        stmt = stmt.where(WhatsAppConversation.status.in_(("review", "error")))
    elif status == "active":
        stmt = stmt.where(WhatsAppConversation.status.in_(("choosing", "collecting", "submitting")))
    elif status:
        stmt = stmt.where(WhatsAppConversation.status == status)
    if simulated is not None:
        cond = WhatsAppConversation.phone.like(SIM_PREFIX + "%")
        stmt = stmt.where(cond if simulated else ~cond)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(WhatsAppConversation.phone.ilike(like), WhatsAppConversation.ref.ilike(like),
                              WhatsAppConversation.ticket_no.ilike(like), WhatsAppConversation.profile_name.ilike(like),
                              WhatsAppConversation.contact["name"].astext.ilike(like),
                              WhatsAppConversation.contact["custdes"].astext.ilike(like)))
    rows = (await db.execute(stmt.order_by(WhatsAppConversation.last_activity_at.desc()).limit(limit))).scalars().all()
    return [_conv_out(c) for c in rows]


async def _conv(db: AsyncSession, conv_id: uuid.UUID) -> WhatsAppConversation:
    c = await db.get(WhatsAppConversation, conv_id)
    if not c:
        raise HTTPException(status_code=404, detail="הפנייה לא נמצאה")
    return c


@router.get("/conversations/{conv_id}")
async def conversation(conv_id: uuid.UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    c = await _conv(db, conv_id)
    events = (await db.execute(select(WhatsAppEvent).where(WhatsAppEvent.conversation_id == c.id).order_by(WhatsAppEvent.id))).scalars().all()
    files = (await db.execute(select(WhatsAppFile.id, WhatsAppFile.filename, WhatsAppFile.mime, WhatsAppFile.size, WhatsAppFile.status,
                                     WhatsAppFile.error, WhatsAppFile.created_at, WhatsAppFile.data.isnot(None).label("has_data"))
                              .where(WhatsAppFile.conversation_id == c.id).order_by(WhatsAppFile.created_at))).all()
    return {**_conv_out(c), "contact": c.contact, "candidates": c.candidates, "texts": c.texts or [],
            "events": [_event_out(e) for e in events],
            "files": [{"id": str(f.id), "filename": f.filename, "mime": f.mime, "size": f.size, "status": f.status, "error": f.error,
                       "has_data": f.has_data, "created_at": f.created_at.isoformat() if f.created_at else None} for f in files]}


@router.get("/conversations/{conv_id}/files/{file_id}")
async def conversation_file(conv_id: uuid.UUID, file_id: uuid.UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    f = await db.get(WhatsAppFile, file_id)
    if not f or f.conversation_id != conv_id or not f.data:
        raise HTTPException(status_code=404, detail="הקובץ לא נשמר (נמחק אחרי פתיחת הקריאה)")
    from urllib.parse import quote
    return Response(bytes(f.data), media_type=f.mime or "application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f.filename)}"})


@router.post("/conversations/{conv_id}/retry")
async def retry(conv_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(journal_write)):
    c = await _conv(db, conv_id)
    if c.status not in ("review", "error"):
        raise HTTPException(status_code=409, detail="אפשר לנסות שוב רק פנייה בסטטוס «לבדיקה» או «תקלה»")
    if not c.contact or not any((t.get("text") or "").strip() for t in c.texts or []):
        raise HTTPException(status_code=409, detail="לפנייה אין איש קשר או תיאור — אין מה לשלוח ל-Priority")
    db.add(WhatsAppEvent(conversation_id=c.id, phone=c.phone, direction="system", kind="retry_requested", text=f"ניסיון חוזר ע\"י {user.username}"))
    await db.commit()
    from app.tasks.whatsapp_tasks import whatsapp_retry
    whatsapp_retry.delay(str(c.id))
    return {"ok": True}


class ResolveIn(BaseModel):
    note: str = Field("", max_length=2000)
    ticket_no: Optional[str] = Field(None, max_length=32)


@router.post("/conversations/{conv_id}/resolve")
async def resolve(conv_id: uuid.UUID, body: ResolveIn, db: AsyncSession = Depends(get_db), user: User = Depends(journal_write)):
    c = await _conv(db, conv_id)
    if c.status in ("choosing", "collecting", "submitting"):
        raise HTTPException(status_code=409, detail="הפנייה עדיין פעילה")
    old = c.status
    c.status, c.note = "resolved", body.note.strip() or None
    if body.ticket_no:
        c.ticket_no = body.ticket_no.strip()
    c.closed_at = c.closed_at or datetime.now(timezone.utc)
    db.add(WhatsAppEvent(conversation_id=c.id, phone=c.phone, direction="system", kind="status",
                         text=f"{STATUS_LABELS.get(old, old)} ← טופלה ידנית ({user.username}){': ' + body.note if body.note else ''}"))
    await db.commit()
    return _conv_out(c)


class ManualMessageIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)


@router.post("/conversations/{conv_id}/message")
async def manual_message(conv_id: uuid.UUID, body: ManualMessageIn, db: AsyncSession = Depends(get_db), user: User = Depends(journal_write)):
    """A message from a person to the customer (WhatsApp allows free text only within 24 h of the customer's last message)."""
    c = await _conv(db, conv_id)
    snap = await build_snapshot(db)
    if c.phone.startswith(SIM_PREFIX):
        snap = {**snap, "provider": "simulator"}

    def run():
        p = build_provider(snap)
        try:
            return p.send_text(c.phone, body.text)
        finally:
            p.close()
    try:
        sent = await run_in_threadpool(run)
    except ProviderError as e:
        db.add(WhatsAppEvent(conversation_id=c.id, phone=c.phone, direction="error", kind="manual", text=body.text,
                             details={"error": str(e), "by": user.username}, ok=False))
        await db.commit()
        raise HTTPException(status_code=400, detail=f"ההודעה לא נשלחה: {e}")
    db.add(WhatsAppEvent(conversation_id=c.id, phone=c.phone, direction="out", kind="manual", text=body.text,
                         details={"by": user.username}, provider_message_id=sent.message_id, delivery="sent"))
    await db.commit()
    return {"ok": True}


@router.get("/events")
async def events(phone: Optional[str] = None, errors: bool = False, limit: int = Query(200, ge=1, le=1000),
                 db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    stmt = select(WhatsAppEvent)
    if phone:
        stmt = stmt.where(WhatsAppEvent.phone == phone)
    if errors:
        stmt = stmt.where(WhatsAppEvent.ok.is_(False))
    rows = (await db.execute(stmt.order_by(WhatsAppEvent.id.desc()).limit(limit))).scalars().all()
    return [_event_out(e) for e in rows]


# ---------- simulator ----------

@router.post("/simulator/send")
async def simulator_send(phone: str = Form(...), text: Optional[str] = Form(None), file: Optional[UploadFile] = File(None),
                         db: AsyncSession = Depends(get_db), _u: User = Depends(journal_write)):
    """A message "from" a phone through the real flow and Priority; the bot's answers are only written to the log."""
    d = digits(phone)
    if d.startswith("0"):
        d = "972" + d[1:]
    if len(d) < 9:
        raise HTTPException(status_code=422, detail="מספר טלפון לא תקין")
    sim_phone = SIM_PREFIX + d
    media, kind = None, "text"
    if file is not None and file.filename:
        data = await file.read()
        if len(data) > 20 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="הקובץ גדול מ-20MB")
        mime = file.content_type or "application/octet-stream"
        kind = "image" if mime.startswith("image/") else "video" if mime.startswith("video/") else "audio" if mime.startswith("audio/") else "document"
        media = {"data": base64.b64encode(data).decode(), "mime": mime, "filename": file.filename}
    elif not (text or "").strip():
        raise HTTPException(status_code=422, detail="אין טקסט או קובץ")
    inc = Incoming(message_id=f"sim-{uuid.uuid4().hex}", phone=sim_phone, kind=kind, text=text, media=media, profile_name="סימולטור")
    phones = await inbox.store(db, "simulator", [inc], [])
    _queue(phones)
    return {"ok": True, "phone": sim_phone}


@router.get("/simulator/thread")
async def simulator_thread(phone: str, after: int = 0, db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    d = digits(phone)
    if d.startswith("0"):
        d = "972" + d[1:]
    rows = (await db.execute(select(WhatsAppEvent).where(WhatsAppEvent.phone == SIM_PREFIX + d, WhatsAppEvent.id > after,
                                                         WhatsAppEvent.created_at >= _since(1)).order_by(WhatsAppEvent.id).limit(500))).scalars().all()
    pending = (await db.execute(select(func.count()).select_from(WhatsAppInbound).where(
        WhatsAppInbound.phone == SIM_PREFIX + d, WhatsAppInbound.processed_at.is_(None)))).scalar()
    return {"events": [_event_out(e) for e in rows], "pending": pending}


# ---------- counters, limits, files (routers/bot_admin.py, 2026-10-17) ----------
from app.routers import bot_admin as _ba  # noqa: E402
from app.services.whatsapp.settings_store import build_snapshot as _wa_snap, get_or_create as _wa_row  # noqa: E402

_ba.add_routes(router, module="whatsapp", event_model=WhatsAppEvent, file_model=WhatsAppFile, get_or_create=_wa_row,
               build_snapshot=_wa_snap, read_perm=journal_read, write_perm=settings_write)
