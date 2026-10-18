"""
«בוט טכנאים» — WhatsApp relay between customers and technicians (docs/WA_RELAY.md). The flow runs only in Celery
(tasks/wa_relay_tasks.py).

Public: GET/POST /wa-relay/webhook/{token} — Meta's webhook for the bot's own number; the random token in the path plus
the X-Hub-Signature-256 of the app secret. When one Meta app serves both bots, the other bot's number is routed to it
(and the ticket bot's webhook routes this number here) by `metadata.phone_number_id`.
Everything else: wa_relay.journal / wa_relay.settings.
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
from app.models.wa_relay import WrEvent, WrFile, WrInbound, WrSession, WrSettings, WrTechnician
from app.models.whatsapp import WhatsAppSettings
from app.services.wa_relay import inbox, state
from app.services.wa_relay.engine import ACTIVE, SIM_PREFIX, SIM_TECH, STATUS_HE, tech_alias
from app.services.wa_relay.flow_config import MESSAGES, PLACEHOLDERS, normalize_flow, validate_flow
from app.services.wa_relay.settings_store import build_snapshot, get_or_create
from app.services.whatsapp.providers import Incoming, MetaProvider, ProviderError, build_provider, digits
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/wa-relay", tags=["wa-relay"])
journal_read = check_permission("wa_relay.journal", "read")
journal_write = check_permission("wa_relay.journal", "write")
settings_read = check_permission("wa_relay.settings", "read")
settings_write = check_permission("wa_relay.settings", "write")


def _queue() -> None:
    from app.tasks.wa_relay_tasks import queue
    queue()


def intl(phone: str) -> str:
    d = digits(phone)
    return "972" + d[1:] if d.startswith("0") else d


# ---------- webhook (public) ----------

async def _webhook_row(db: AsyncSession, token: str) -> WrSettings:
    row = await get_or_create(db)
    if not token or not row.webhook_token or not secrets.compare_digest(token, row.webhook_token):
        raise HTTPException(status_code=404, detail="Not found")
    return row


async def store_meta(db: AsyncSession, payload: dict) -> bool:
    """This bot's part of a Meta payload (also called from the ticket bot's webhook); True when something new arrived."""
    incoming, deliveries = MetaProvider.parse(payload)
    new = await inbox.store(db, "meta", incoming, deliveries)
    state.mark(last_webhook_at=state.now_ts(), last_webhook_note=f"{len(incoming)} הודעות, {len(deliveries)} סטטוסים")
    if new:
        _queue()
    return bool(new)


async def relay_number(db: AsyncSession) -> str:
    """The Meta phone number id of «בוט טכנאים» when it is switched on (module and bot) — for routing a shared webhook."""
    row = await db.get(WrSettings, 1)
    if row is None or row.provider != "meta" or not row.meta_phone_number_id or not row.enabled:
        return ""
    return row.meta_phone_number_id.strip() if module_enabled(await get_module_settings(db), "wa_relay") else ""


@router.get("/webhook/{token}")
async def webhook_verify(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    row = await _webhook_row(db, token)
    q = request.query_params
    if q.get("hub.mode") == "subscribe":
        if row.meta_verify_token and secrets.compare_digest(q.get("hub.verify_token") or "", row.meta_verify_token):
            state.mark(last_verify_at=state.now_ts())
            return PlainTextResponse(q.get("hub.challenge") or "")
        raise HTTPException(status_code=403, detail="verify token mismatch")
    return {"ok": True}


@router.post("/webhook/{token}")
async def webhook_receive(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    row = await _webhook_row(db, token)
    raw = await request.body()
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="too large")
    if not module_enabled(await get_module_settings(db), "wa_relay") or not row.enabled or row.provider != "meta":
        state.mark(last_webhook_at=state.now_ts(), last_webhook_note="הבוט כבוי — ההודעה לא טופלה")
        return {"ok": True, "ignored": "disabled"}
    snap = await build_snapshot(db)
    if not MetaProvider.signature_ok(snap["meta_app_secret"], raw, request.headers.get("x-hub-signature-256")):
        state.mark(last_webhook_at=state.now_ts(), last_error="חתימת webhook שגויה (App secret)")
        raise HTTPException(status_code=403, detail="bad signature")
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="bad json")
    mine = (row.meta_phone_number_id or "").strip()
    ticket = await db.get(WhatsAppSettings, 1)
    ticket_id = (ticket.meta_phone_number_id or "").strip() if ticket and ticket.provider == "meta" else ""
    for pnid, part in MetaProvider.split_by_number(payload).items():
        if ticket_id and pnid == ticket_id and pnid != mine:
            from app.routers.whatsapp import store_meta as ticket_store
            await ticket_store(db, part)
        elif not pnid or pnid == mine:
            await store_meta(db, part)
    return {"ok": True}


# ---------- settings ----------

class SettingsIn(BaseModel):
    enabled: bool = False
    provider: str = Field("simulator", pattern="^(meta|simulator)$")
    meta_phone_number_id: Optional[str] = Field(None, max_length=64)
    meta_waba_id: Optional[str] = Field(None, max_length=64)
    meta_access_token: Optional[str] = Field(None, max_length=2000)
    meta_app_secret: Optional[str] = Field(None, max_length=200)
    meta_verify_token: Optional[str] = Field(None, max_length=128)
    meta_api_version: Optional[str] = Field("v21.0", max_length=10)
    meta_reuse_ticket_bot: bool = False
    display_phone: Optional[str] = Field(None, max_length=32)
    bot_name: Optional[str] = Field(None, max_length=120)
    alert_emails: Optional[str] = Field(None, max_length=1000)
    flow: dict = {}


def _settings_out(row: WrSettings, request: Request, ticket: Optional[WhatsAppSettings], direct: Optional[str] = None) -> dict:
    base = str(request.base_url).rstrip("/")
    origin = request.headers.get("origin")
    return {
        "enabled": row.enabled, "provider": row.provider,
        "webhook_path": f"/api/wa-relay/webhook/{row.webhook_token}", "webhook_url_hint": f"{direct or origin or base}/api/wa-relay/webhook/{row.webhook_token}",
        "meta_phone_number_id": row.meta_phone_number_id, "meta_waba_id": row.meta_waba_id,
        "meta_access_token_is_set": bool(row.meta_access_token_enc), "meta_app_secret_is_set": bool(row.meta_app_secret_enc),
        "meta_verify_token": row.meta_verify_token, "meta_api_version": row.meta_api_version or "v21.0",
        "meta_reuse_ticket_bot": row.meta_reuse_ticket_bot,
        "ticket_bot": {"provider": ticket.provider if ticket else None,
                       "phone_number_id": ticket.meta_phone_number_id if ticket else None,
                       "token_set": bool(ticket and ticket.meta_access_token_enc)},
        "display_phone": row.display_phone, "bot_name": row.bot_name, "alert_emails": row.alert_emails,
        "flow": normalize_flow(row.flow),
        "catalog": {"messages": [{"key": k, "label": v[0], "description": v[1], "audience": v[2], "default_enabled": v[3], "default_text": v[4]}
                                 for k, v in MESSAGES.items()],
                    "placeholders": PLACEHOLDERS, "statuses": STATUS_HE},
        "updated_at": row.updated_at.isoformat() if row.updated_at else None, "updated_by": row.updated_by,
    }


async def _out(db: AsyncSession, request: Request) -> dict:
    from app.services.portal_address import direct_base
    return _settings_out(await get_or_create(db), request, await db.get(WhatsAppSettings, 1), await direct_base(db, request))


@router.get("/settings")
async def get_settings(request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    return await _out(db, request)


@router.put("/settings")
async def save_settings(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    flow = normalize_flow(body.flow)
    problems = validate_flow(flow)
    if body.provider == "meta" and not (body.meta_phone_number_id or "").strip():
        problems.append("חסר Phone number ID של המספר של הבוט")
    ticket = await db.get(WhatsAppSettings, 1)
    if (body.provider == "meta" and ticket and ticket.provider == "meta" and ticket.meta_phone_number_id
            and (body.meta_phone_number_id or "").strip() == ticket.meta_phone_number_id.strip()):
        problems.append("זה המספר של בוט הקריאות — לבוט הטכנאים צריך מספר נפרד")
    if problems:
        raise HTTPException(status_code=422, detail=" • ".join(problems))
    row = await get_or_create(db)
    for f in ("enabled", "provider", "meta_reuse_ticket_bot"):
        setattr(row, f, getattr(body, f))
    for f in ("meta_phone_number_id", "meta_waba_id", "meta_verify_token", "meta_api_version", "display_phone", "bot_name", "alert_emails"):
        v = getattr(body, f)
        setattr(row, f, v.strip() if isinstance(v, str) and v.strip() else None)
    for f in ("meta_access_token", "meta_app_secret"):
        v = getattr(body, f)
        if v and v.strip():
            setattr(row, f"{f}_enc", encrypt_password(v.strip()))
    row.flow = flow
    row.updated_by = user.username
    await db.commit()
    await db.refresh(row)
    await log_audit_event(user_id=user.id, user_name=user.username, action="WR_SETTINGS_UPDATE", module="wa_relay",
                          ip_address=client_ip(request), details={"enabled": row.enabled, "provider": row.provider})
    return await _out(db, request)


class ClearSecretIn(BaseModel):
    name: str = Field(..., pattern="^(meta_access_token|meta_app_secret)$")


@router.post("/settings/clear-secret")
async def clear_secret(body: ClearSecretIn, request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_write)):
    row = await get_or_create(db)
    setattr(row, f"{body.name}_enc", None)
    await db.commit()
    return await _out(db, request)


@router.post("/settings/webhook-token")
async def rotate_webhook(request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_write)):
    row = await get_or_create(db)
    row.webhook_token = secrets.token_urlsafe(24)
    await db.commit()
    return await _out(db, request)


# ---------- technicians ----------

def _tech_out(t: WrTechnician, u: Optional[User]) -> dict:
    last = t.last_inbound_at
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    return {"id": str(t.id), "user_id": str(t.user_id), "username": u.username if u else None, "full_name": u.full_name if u else None,
            "display_name": t.display_name, "phone": t.phone, "active": t.active, "available": t.available, "order": t.order,
            "last_inbound_at": last.isoformat() if last else None,
            "in_window": bool(last and last > datetime.now(timezone.utc) - timedelta(hours=24))}


@router.get("/technicians")
async def technicians(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    rows = (await db.execute(select(WrTechnician, User).join(User, User.id == WrTechnician.user_id, isouter=True)
                             .order_by(WrTechnician.order, WrTechnician.display_name))).all()
    return [_tech_out(t, u) for t, u in rows]


@router.get("/users")
async def portal_users(db: AsyncSession = Depends(get_db), _u: User = Depends(settings_read)):
    """Portal users that can be technicians (active ones)."""
    rows = (await db.execute(select(User).where(User.is_active.is_(True)).order_by(User.full_name, User.username))).scalars().all()
    return [{"id": str(u.id), "username": u.username, "full_name": u.full_name, "email": u.email} for u in rows]


class TechIn(BaseModel):
    user_id: uuid.UUID
    display_name: str = Field(..., min_length=1, max_length=24)     # a WhatsApp list row title is up to 24
    phone: str = Field(..., min_length=9, max_length=20)
    active: bool = True
    available: bool = True
    order: int = 0


@router.put("/technicians")
async def save_technicians(body: List[TechIn], request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    """The whole list: existing technicians (by user) are updated, missing ones removed, new ones added."""
    seen_users, seen_phones, problems = set(), set(), []
    bot = await db.get(WrSettings, 1)
    bot_phone = intl(bot.display_phone or "") if bot else ""
    for t in body:
        p = intl(t.phone)
        if not 10 <= len(p) <= 15:
            problems.append(f"מספר לא תקין: {t.phone}")
        if t.user_id in seen_users:
            problems.append(f"המשתמש מופיע פעמיים: {t.display_name}")
        if p in seen_phones:
            problems.append(f"המספר מופיע פעמיים: {t.phone}")
        if bot_phone and p == bot_phone:
            problems.append("מספר של טכנאי לא יכול להיות המספר של הבוט")
        seen_users.add(t.user_id)
        seen_phones.add(p)
    users = {u.id for u in (await db.execute(select(User).where(User.id.in_(seen_users or {uuid.uuid4()})))).scalars()}
    if seen_users - users:
        problems.append("משתמש לא קיים")
    if problems:
        raise HTTPException(status_code=422, detail=" • ".join(dict.fromkeys(problems)))
    existing = {t.user_id: t for t in (await db.execute(select(WrTechnician))).scalars()}
    for uid, t in existing.items():
        if uid not in seen_users:
            await db.delete(t)
    await db.flush()
    for i, t in enumerate(body):
        row = existing.get(t.user_id)
        if row is None:
            row = WrTechnician(user_id=t.user_id)
            db.add(row)
        row.display_name, row.phone, row.active, row.available = t.display_name.strip(), intl(t.phone), t.active, t.available
        row.order = t.order if t.order else i
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="WR_TECHNICIANS_UPDATE", module="wa_relay",
                          ip_address=client_ip(request), details={"count": len(body)})
    return await technicians(db, user)


# ---------- tests ----------

class ProviderTestIn(BaseModel):
    settings: Optional[SettingsIn] = None


def _merged(snap: dict, s: Optional[SettingsIn], ticket: Optional[WhatsAppSettings]) -> dict:
    if s is None:
        return snap
    from app.services.mail2priority.settings_store import decrypt
    out = dict(snap)
    for f in ("provider", "meta_phone_number_id", "meta_waba_id", "meta_api_version"):
        v = getattr(s, f)
        if v is not None:
            out[f] = v.strip()
    if s.meta_reuse_ticket_bot and ticket:
        out["meta_access_token"], out["meta_app_secret"] = decrypt(ticket.meta_access_token_enc), decrypt(ticket.meta_app_secret_enc)
    for f in ("meta_access_token", "meta_app_secret"):
        if getattr(s, f):
            out[f] = getattr(s, f).strip()
    return out


@router.post("/test/provider")
async def test_provider(body: ProviderTestIn, db: AsyncSession = Depends(get_db), _u: User = Depends(settings_write)):
    snap = _merged(await build_snapshot(db), body.settings, await db.get(WhatsAppSettings, 1))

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
    snap = _merged(await build_snapshot(db), body.settings, await db.get(WhatsAppSettings, 1))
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
    await log_audit_event(user_id=user.id, user_name=user.username, action="WR_META_SUBSCRIBE", module="wa_relay",
                          ip_address=client_ip(request), details={"apps": sub.get("apps")})
    return {"ok": bool(sub.get("subscribed")), "message": "האפליקציה נרשמה לאירועי החשבון" if sub.get("subscribed") else "הרישום לא אושר",
            "details": [f"אפליקציות רשומות: {', '.join(a for a in sub.get('apps') or [] if a)}"]}


class SendTestIn(BaseModel):
    to: str = Field(..., min_length=8, max_length=20)
    text: str = Field("הודעת בדיקה מבוט הטכנאים ✔", max_length=1000)
    template: bool = False      # send the configured template instead (to check it is approved)


@router.post("/test/send")
async def test_send(body: SendTestIn, db: AsyncSession = Depends(get_db), user: User = Depends(settings_write)):
    snap = await build_snapshot(db)
    to = intl(body.to)
    tp = snap["flow"]["templates"]
    if body.template and not tp["name"]:
        raise HTTPException(status_code=422, detail="לא הוגדר שם תבנית")

    def run():
        p = build_provider(snap)
        try:
            if body.template:
                return p.send_template(to, tp["name"], tp["language"], ["בדיקה" for _ in tp["params"]])
            return p.send_text(to, body.text)
        finally:
            p.close()
    kind = "test_template" if body.template else "test_send"
    try:
        sent = await run_in_threadpool(run)
    except ProviderError as e:
        db.add(WrEvent(phone=to, direction="error", kind=kind, text=str(e), ok=False))
        await db.commit()
        return {"ok": False, "message": str(e), "details": []}
    db.add(WrEvent(phone=to, direction="out", kind=kind, text=tp["name"] if body.template else body.text, provider_message_id=sent.message_id,
                   delivery="sent", details={"by": user.username}))
    await db.commit()
    return {"ok": True, "message": f"נשלחה {'תבנית' if body.template else 'הודעה'} אל {to}" + (" (סימולטור — לא יצאה)" if snap["provider"] == "simulator" else ""),
            "details": [f"מזהה: {sent.message_id}"] if sent.message_id else []}


# ---------- dashboard / sessions ----------

def _since(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


@router.get("/status")
async def status(db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    row = await get_or_create(db)
    by_status = dict((await db.execute(select(WrSession.status, func.count()).where(WrSession.started_at >= _since(7), WrSession.simulated.is_(False))
                                       .group_by(WrSession.status))).all())
    pending = (await db.execute(select(func.count()).select_from(WrInbound).where(WrInbound.processed_at.is_(None)))).scalar()
    errors24 = (await db.execute(select(func.count()).select_from(WrEvent).where(WrEvent.ok.is_(False), WrEvent.created_at >= _since(1)))).scalar()
    techs = (await db.execute(select(func.count()).select_from(WrTechnician).where(WrTechnician.active.is_(True)))).scalar()
    return {"enabled": row.enabled, "provider": row.provider, "display_phone": row.display_phone, "bot_name": row.bot_name,
            "module_enabled": module_enabled(await get_module_settings(db), "wa_relay"), "state": state.get_state(),
            "week": by_status, "pending_inbound": pending, "errors_24h": errors24, "technicians": techs, "statuses": STATUS_HE}


def _session_out(c: WrSession) -> dict:
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return {"id": str(c.id), "ref": c.ref, "client_phone": c.client_phone, "client_name": c.client_name, "simulated": c.simulated,
            "service": c.service, "status": c.status, "status_label": STATUS_HE.get(c.status, c.status), "technician_id": str(c.technician_id) if c.technician_id else None,
            "tech_name": c.tech_name, "photos": c.photos, "forwarded": c.forwarded, "close_reason": c.close_reason,
            "started_at": iso(c.started_at), "opened_at": iso(c.opened_at), "last_activity_at": iso(c.last_activity_at), "closed_at": iso(c.closed_at)}


def _event_out(e: WrEvent) -> dict:
    return {"id": e.id, "session_id": str(e.session_id) if e.session_id else None, "phone": e.phone, "party": e.party,
            "direction": e.direction, "kind": e.kind, "text": e.text, "details": e.details, "ok": e.ok, "delivery": e.delivery,
            "created_at": e.created_at.isoformat() if e.created_at else None}


@router.get("/sessions")
async def sessions(status: Optional[str] = None, q: Optional[str] = None, technician_id: Optional[uuid.UUID] = None,
                   days: int = Query(7, ge=1, le=365), limit: int = Query(300, ge=1, le=2000), simulated: Optional[bool] = None,
                   db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    stmt = select(WrSession).where(WrSession.started_at >= _since(days))
    if status == "active":
        stmt = stmt.where(WrSession.status.in_(ACTIVE))
    elif status:
        stmt = stmt.where(WrSession.status == status)
    if technician_id:
        stmt = stmt.where(WrSession.technician_id == technician_id)
    if simulated is not None:
        stmt = stmt.where(WrSession.simulated.is_(simulated))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(WrSession.client_phone.ilike(like), WrSession.ref.ilike(like), WrSession.client_name.ilike(like),
                              WrSession.tech_name.ilike(like)))
    rows = (await db.execute(stmt.order_by(WrSession.last_activity_at.desc()).limit(limit))).scalars().all()
    return [_session_out(c) for c in rows]


async def _session(db: AsyncSession, sid: uuid.UUID) -> WrSession:
    c = await db.get(WrSession, sid)
    if not c:
        raise HTTPException(status_code=404, detail="הפנייה לא נמצאה")
    return c


@router.get("/sessions/{sid}")
async def session(sid: uuid.UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    c = await _session(db, sid)
    events = (await db.execute(select(WrEvent).where(WrEvent.session_id == sid).order_by(WrEvent.id))).scalars().all()
    files = (await db.execute(select(WrFile.id, WrFile.filename, WrFile.mime, WrFile.size, WrFile.status, WrFile.caption,
                                     WrFile.data.isnot(None), WrFile.created_at, WrFile.sender).where(WrFile.session_id == sid).order_by(WrFile.created_at))).all()
    return {**_session_out(c), "texts": c.texts or [], "events": [_event_out(e) for e in events],
            "files": [{"id": str(f[0]), "filename": f[1], "mime": f[2], "size": f[3], "status": f[4], "caption": f[5], "has_data": f[6],
                       "created_at": f[7].isoformat() if f[7] else None, "sender": f[8]} for f in files]}


@router.get("/sessions/{sid}/files/{fid}")
async def session_file(sid: uuid.UUID, fid: uuid.UUID, db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    f = await db.get(WrFile, fid)
    if not f or f.session_id != sid or not f.data:
        raise HTTPException(status_code=404, detail="הקובץ לא נמצא או נמחק אחרי ההעברה")
    return Response(content=bytes(f.data), media_type=f.mime or "application/octet-stream",
                    headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff"})


@router.post("/sessions/{sid}/close")
async def close_session(sid: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(journal_write)):
    """A portal user closes a channel (both sides get the closing messages) — done by Celery under the bot's lock."""
    c = await _session(db, sid)
    if c.status not in ACTIVE:
        raise HTTPException(status_code=409, detail="הפנייה כבר סגורה")
    from app.tasks.wa_relay_tasks import wa_relay_close
    wa_relay_close.delay(str(sid), user.username)
    await log_audit_event(user_id=user.id, user_name=user.username, action="WR_SESSION_CLOSE", module="wa_relay",
                          ip_address=client_ip(request), details={"ref": c.ref})
    return {"ok": True}


@router.get("/events")
async def events(phone: Optional[str] = None, errors: bool = False, limit: int = Query(200, ge=1, le=1000),
                 db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    stmt = select(WrEvent)
    if phone:
        stmt = stmt.where(WrEvent.phone == phone)
    if errors:
        stmt = stmt.where(WrEvent.ok.is_(False))
    rows = (await db.execute(stmt.order_by(WrEvent.id.desc()).limit(limit))).scalars().all()
    return [_event_out(e) for e in rows]


# ---------- simulator: a customer "sim<phone>" and the technicians "simt<id>" — nothing leaves the server ----------

async def _sim_address(db: AsyncSession, phone: Optional[str], technician_id: Optional[str]) -> str:
    if technician_id:
        t = await db.get(WrTechnician, uuid.UUID(technician_id))
        if t is None:
            raise HTTPException(status_code=404, detail="הטכנאי לא נמצא")
        return tech_alias(t)
    d = intl(phone or "")
    if len(d) < 9:
        raise HTTPException(status_code=422, detail="מספר טלפון לא תקין")
    return SIM_PREFIX + d


@router.post("/simulator/send")
async def simulator_send(phone: Optional[str] = Form(None), technician_id: Optional[str] = Form(None), text: Optional[str] = Form(None),
                         file: Optional[UploadFile] = File(None), db: AsyncSession = Depends(get_db), _u: User = Depends(journal_write)):
    """A message "from" a customer (phone) or "from" a technician (technician_id) through the real flow."""
    address = await _sim_address(db, phone, technician_id)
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
    inc = Incoming(message_id=f"sim-{uuid.uuid4().hex}", phone=address, kind=kind, text=text, media=media,
                   profile_name=None if technician_id else "לקוח סימולטור")
    await inbox.store(db, "simulator", [inc], [])
    _queue()
    return {"ok": True, "address": address}


@router.get("/simulator/thread")
async def simulator_thread(phone: Optional[str] = None, technician_id: Optional[str] = None, after: int = 0,
                           db: AsyncSession = Depends(get_db), _u: User = Depends(journal_read)):
    address = await _sim_address(db, phone, technician_id)
    rows = (await db.execute(select(WrEvent).where(WrEvent.phone == address, WrEvent.id > after, WrEvent.created_at >= _since(1))
                             .order_by(WrEvent.id).limit(500))).scalars().all()
    pending = (await db.execute(select(func.count()).select_from(WrInbound).where(WrInbound.processed_at.is_(None)))).scalar()
    return {"events": [_event_out(e) for e in rows], "pending": pending, "address": address}


@router.post("/simulator/reset")
async def simulator_reset(db: AsyncSession = Depends(get_db), user: User = Depends(journal_write)):
    """Closes every simulated request (without messages) — a clean start for the simulator."""
    rows = (await db.execute(select(WrSession).where(WrSession.simulated.is_(True), WrSession.status.in_(ACTIVE)))).scalars().all()
    for c in rows:
        c.status, c.close_reason, c.closed_at = "closed", "simulator_reset", datetime.now(timezone.utc)
    await db.commit()
    return {"ok": True, "closed": len(rows)}


# ---------- counters, limits, files (routers/bot_admin.py, 2026-10-17) ----------
from app.routers import bot_admin as _ba  # noqa: E402

_ba.add_routes(router, module="wa_relay", event_model=WrEvent, file_model=WrFile, get_or_create=get_or_create,
               build_snapshot=build_snapshot, read_perm=journal_read, write_perm=settings_write)
