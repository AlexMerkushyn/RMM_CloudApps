"""
The shared connection to Priority (docs/MODULES_HUB.md § Общие подключения, 2026-10-09) — «ניהול» → «מודולים ואינטגרציות»
→ «חיבור ל-Priority». One OData address / API user / password and one MOCK switch used by Mail2Priority, WhatsApp
(priority_source = m2p) and the employees ↔ Priority sync. Stored where it always was (m2p_settings, id=1 — the
Mail2Priority client and the sync read it there); this page is its only editor, the Mail2Priority form no longer has it.
Permission `system.priority` (no module switch: the connection stays editable while any of its modules is off).
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.user import User
from app.schemas.mail2priority import CheckOut
from app.services.mail2priority import checks
from app.core.security import encrypt_password
from app.core.secret_guard import same_target, secret_for_test
from app.services.mail2priority.settings_store import get_or_create_settings, get_settings, snapshot_of
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/priority-connection", tags=["priority-connection"])
read = check_permission("system.priority", "read")
write = check_permission("system.priority", "write")


async def users_of(db: AsyncSession) -> list[dict]:
    """Who uses the connection now (for the page and the hub card)."""
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    from app.models.whatsapp import WhatsAppSettings
    from app.models.service_calls import SvcSettings
    from app.models.voice_ai import VoiceAiSettings
    ms = await get_module_settings(db)
    wa = await db.get(WhatsAppSettings, 1)
    svc = await db.get(SvcSettings, 1)
    voice = await db.get(VoiceAiSettings, 1)
    return [
        {"key": "mail2priority", "label": "Mail2Priority", "on": module_enabled(ms, "mail2priority"), "note": "פתיחת קריאות ממיילים"},
        {"key": "whatsapp", "label": "WhatsApp", "on": module_enabled(ms, "whatsapp") and (wa is None or wa.priority_source == "m2p"),
         "note": "פתיחת קריאות מ-WhatsApp" if wa is None or wa.priority_source == "m2p" else "משתמש בחיבור משלו"},
        {"key": "priority_sync", "label": "סנכרון עובדים ↔ Priority", "on": module_enabled(ms, "priority_sync"), "note": "אנשי קשר ולקוחות"},
        {"key": "service_calls", "label": "קריאות שירות", "on": module_enabled(ms, "service_calls"),
         "note": "קריאת הקריאות ותשובות" + ("; כתיבת סטטוס, טכנאי ותשובות ללקוח" if svc is not None and svc.writes_enabled
                                             else " — «כתיבה ל-Priority» כבויה, רק קריאה")},
        {"key": "voice_ai", "label": "עוזר קולי", "on": module_enabled(ms, "voice_ai") and bool(voice is not None and voice.enabled),
         "note": "זיהוי המתקשר ופתיחת קריאה בסוף השיחה"},
    ]


def _out(row, used: list) -> dict:
    return {"base_url": (row.priority_base_url if row else "") or "", "api_user": (row.priority_api_user if row else "") or "",
            "api_pass_set": bool(row and row.priority_api_pass_enc), "is_mock_mode": bool(row.is_mock_mode) if row else True,
            "configured": bool(row and row.priority_base_url and row.priority_api_user and row.priority_api_pass_enc),
            "updated_at": row.updated_at.replace(tzinfo=timezone.utc).isoformat() if row and row.updated_at else None, "used_by": used}


# which module made a counted call (`priority_sync.port.count` op → the module's key in `users_of`)
OP_MODULE = {"m2p": "mail2priority", "wa": "whatsapp", "voice": "voice_ai", "check": "check"}


def module_of(op: str) -> str:
    return "service_calls" if op.startswith("svc_") else OP_MODULE.get(op, "priority_sync")


@router.get("/usage")
async def usage(_u: User = Depends(read)):
    """Paid Priority calls per day and module, 14 days (Redis `prio:api:<UTC day>`; the client is counted per HTTP request)."""
    from app.services.priority_sync.port import usage as days
    out = []
    for d in await run_in_threadpool(days, 14):
        mods: dict[str, int] = {}
        for op, n in d["calls"].items():
            mods[module_of(op)] = mods.get(module_of(op), 0) + n
        out.append({"day": d["day"], "total": d["total"], "modules": mods})
    return {"days": out}


@router.get("")
async def get_connection(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    return _out(await get_settings(db), await users_of(db))


class ConnectionIn(BaseModel):
    base_url: str = Field("", max_length=500)
    api_user: str = Field("", max_length=200)
    api_pass: str = Field("", max_length=500)          # empty = keep
    is_mock_mode: bool = True


def _url(v: str) -> str:
    v = v.strip()
    if v and not v.startswith(("https://", "http://")):
        raise HTTPException(status_code=422, detail="הכתובת צריכה להתחיל ב-https://")
    return v + ("/" if v and not v.endswith("/") else "")


@router.put("")
async def save_connection(body: ConnectionIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    row = await get_or_create_settings(db)
    before = (row.priority_base_url, row.priority_api_user, row.is_mock_mode)
    row.priority_base_url, row.priority_api_user = _url(body.base_url), body.api_user.strip()
    if body.api_pass:
        row.priority_api_pass_enc = encrypt_password(body.api_pass)
    if not body.is_mock_mode and not (row.priority_base_url and row.priority_api_user and row.priority_api_pass_enc):
        raise HTTPException(status_code=422, detail="מעבר ל-LIVE רק עם כתובת, משתמש וסיסמה")
    row.is_mock_mode = body.is_mock_mode
    row.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await db.commit()
    await db.refresh(row)
    try:                                   # the Priority caches of Mail2Priority / WhatsApp start fresh with the new account
        from app.services.mail2priority import state
        state.bump_phonebook()
    except Exception:
        pass
    await log_audit_event(user_id=user.id, user_name=user.username, action="PRIORITY_CONNECTION_UPDATE", module="system.priority",
                          status=200, ip_address=client_ip(request),
                          details={"before": {"url": before[0], "user": before[1], "mock": before[2]},
                                   "after": {"url": row.priority_base_url, "user": row.priority_api_user, "mock": row.is_mock_mode},
                                   "password_changed": bool(body.api_pass)})
    return _out(row, await users_of(db))


class TestIn(BaseModel):
    base_url: str = Field("", max_length=500)
    api_user: str = Field("", max_length=200)
    api_pass: str = Field("", max_length=500)          # empty = the stored one


@router.post("/test", response_model=CheckOut)
async def test_connection(body: TestIn, db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    """Read-only requests to PHONEBOOK / CUSTOMERS / DOCUMENTS_Q with the typed values (also in MOCK mode)."""
    row = await get_settings(db)
    snap = snapshot_of(row) if row else {}
    url, user = _url(body.base_url), body.api_user.strip()
    pw = secret_for_test(body.api_pass, snap.get("priority_api_pass"), same_target([url, user], [snap.get("priority_base_url"), snap.get("priority_api_user")]))
    return await run_in_threadpool(checks.check_priority, url, user, pw)
