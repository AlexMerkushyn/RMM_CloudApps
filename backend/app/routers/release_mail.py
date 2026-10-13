"""
«ניהול» → «דואר יוצא» → «דוח גרסה» (services/release_mail.py): the e-mail sent once per deployed version.
Reading / preview — system.smtp:read; settings and sending — system.smtp:write.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.user import User
from app.services import release_mail as rm
from app.utils.audit_logger import log_audit_event
from app.version import VERSION

router = APIRouter(prefix="/system/release-mail", tags=["release-mail"])
read = check_permission("system.smtp", "read")
write = check_permission("system.smtp", "write")


async def _out(db: AsyncSession) -> dict:
    row = await rm._row(db)
    cfg = rm.normalize(row.release_mail if row else {})
    return {"settings": {k: cfg[k] for k in ("enabled", "recipients")}, "last_version": cfg["last_version"], "last_at": cfg["last_at"],
            "history": list(reversed(cfg["history"])), "current": VERSION, "has_notes": bool(rm.load(VERSION)),
            "versions": [{"version": v, **{k: (rm.load(v) or {}).get(k) for k in ("date", "title")}, "counts": rm.counts(rm.load(v) or {})}
                         for v in rm.versions()],
            "default_recipients": await rm.recipients(db, {**cfg, "recipients": ""})}


@router.get("")
async def get(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    return await _out(db)


class SettingsIn(BaseModel):
    enabled: bool = True
    recipients: str = Field("", max_length=2000)


@router.put("")
async def save(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    from app.services.system_mail import split_recipients
    bad = [r for r in split_recipients(body.recipients) if "@" not in r or " " in r]
    if bad:
        raise HTTPException(status_code=422, detail=f"כתובת לא תקינה: {bad[0]}")
    row = await rm._row(db)
    cfg = rm.normalize(row.release_mail)
    cfg.update(enabled=body.enabled, recipients=body.recipients.strip())
    row.release_mail = cfg
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="RELEASE_MAIL_SETTINGS", module="system",
                          ip_address=client_ip(request), details={"enabled": body.enabled})
    return await _out(db)


@router.get("/preview/{version}", response_class=HTMLResponse)
async def preview(version: str, db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    """The e-mail exactly as it is sent (for the preview frame)."""
    from app.services.user_mail import portal_url
    n = rm.load(version)
    if not n:
        raise HTTPException(status_code=404, detail="אין דוח לגרסה הזו")
    return HTMLResponse(rm.render(n, await portal_url(db, None))[1])


class SendIn(BaseModel):
    version: str = Field(..., max_length=20)
    to: Optional[List[str]] = None     # a test to these addresses (not recorded as the release mail)


@router.post("/send")
async def send_now(body: SendIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    test = bool(body.to)
    res = await rm.send(db, body.version, to=[t.strip() for t in body.to or [] if "@" in t] or None, record=not test)
    await log_audit_event(user_id=user.id, user_name=user.username, action="RELEASE_MAIL_SEND", module="system",
                          ip_address=client_ip(request), details={"version": body.version, "test": test, "ok": res["ok"]})
    if not res["ok"]:
        raise HTTPException(status_code=502, detail=res.get("error") or "השליחה נכשלה")
    return {**res, **await _out(db)}
