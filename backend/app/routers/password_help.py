"""«ניהול» → «דואר יוצא» → «שכחתי סיסמה»: who gets the login page's «שכחתי סיסמה» (services/password_help.py).
Reading — system.smtp:read; changing — system.smtp:write."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.services import password_help as ph
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/system/password-help", tags=["password-help"])


class RecipientsIn(BaseModel):
    recipients: list[str] = []


async def _out(db: AsyncSession) -> dict:
    stored = (await db.execute(select(SystemSettings.password_help_recipients).order_by(SystemSettings.id).limit(1))).scalar()
    return {"recipients": ph.split(stored), "effective": await ph.recipients(db)}


@router.get("")
async def get(db: AsyncSession = Depends(get_db), _u: User = Depends(check_permission("system.smtp", "read"))):
    return await _out(db)


@router.put("")
async def put(body: RecipientsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(check_permission("system.smtp", "write"))):
    import re
    emails = list(dict.fromkeys(e.strip().lower() for e in body.recipients if e.strip()))
    bad = [e for e in emails if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", e)]
    if bad:
        raise HTTPException(status_code=422, detail=f"כתובות לא תקינות: {', '.join(bad)}")
    row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
    if row is None:
        row = SystemSettings(id=1)
        db.add(row)
    row.password_help_recipients = ", ".join(emails) or None
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PASSWORD_HELP_SETTINGS", module="system", status=200,
                          ip_address=client_ip(request), details={"recipients": emails})
    return await _out(db)
