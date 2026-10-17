"""
Shared routes of the two WhatsApp bots (services/whatsapp/bot_stats.py, owner 2026-10-17) — added to /whatsapp and
/wa-relay by `add_routes`:

GET  …/stats              messages the bot sent, the limits (Meta / typed) and their use, the files kept      journal read
PUT  …/limits             the limits typed by hand                                                            settings write
POST …/limits/meta        read the phone number's limits from Meta (one GET; Meta only)                       settings write
POST …/files/purge        the content of the files received before a date goes; the conversations stay       settings write (audited)
"""
from typing import Optional

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.db.session import get_db
from app.dependencies import client_ip
from app.models.user import User
from app.services.whatsapp import bot_stats as bs
from app.utils.audit_logger import log_audit_event


class LimitsIn(BaseModel):
    daily_people: Optional[int] = Field(None, ge=0, le=10_000_000)
    daily_messages: Optional[int] = Field(None, ge=0, le=10_000_000)
    monthly_messages: Optional[int] = Field(None, ge=0, le=10_000_000)
    note: Optional[str] = Field(None, max_length=300)


class PurgeIn(BaseModel):
    before: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")


def add_routes(router, *, module: str, event_model, file_model, get_or_create, build_snapshot, read_perm, write_perm):
    E = event_model

    def not_sim():
        return or_(E.phone.is_(None), ~E.phone.like("sim%"))       # the simulator never counts

    @router.get("/stats")
    async def bot_stats(db: AsyncSession = Depends(get_db), _u: User = Depends(read_perm)):
        row = await get_or_create(db)
        c = await bs.counts(db, E, not_sim())
        return {"counts": c, "limits": bs.limits_view(row.provider, row.meta_info or {}, row.limits or {}, c),
                "files": await bs.files_usage(db, file_model)}

    @router.put("/limits")
    async def bot_limits(body: LimitsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
        row = await get_or_create(db)
        row.limits = bs.normalize_limits(body.model_dump())
        flag_modified(row, "limits")
        await db.commit()
        await log_audit_event(user_id=user.id, user_name=user.username, action=f"{module.upper()}_LIMITS", module=module,
                              ip_address=client_ip(request), details=row.limits)
        return {"limits": row.limits}

    @router.post("/limits/meta")
    async def bot_limits_meta(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
        from app.services.whatsapp.providers import ProviderError
        row = await get_or_create(db)
        if row.provider != "meta":
            raise HTTPException(status_code=409, detail="רק בחיבור Meta (WhatsApp Cloud API) אפשר לקרוא את המגבלות מהחשבון — הגדירו אותן ידנית")
        snap = await build_snapshot(db)
        try:
            info = await bs.refresh_meta(snap)
        except ProviderError as e:
            raise HTTPException(status_code=502, detail=f"Meta: {e}")
        row.meta_info = info
        flag_modified(row, "meta_info")
        await db.commit()
        await log_audit_event(user_id=user.id, user_name=user.username, action=f"{module.upper()}_LIMITS_META", module=module,
                              ip_address=client_ip(request), details={"tier": info.get("messaging_limit_tier"), "quality": info.get("quality_rating")})
        return {"meta_info": info}

    @router.post("/files/purge")
    async def bot_files_purge(body: PurgeIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
        before = bs.parse_before(body.before)
        if before is None:
            raise HTTPException(status_code=422, detail="תאריך לא תקין")
        res = await bs.purge_before(db, file_model, before)
        await db.commit()
        await log_audit_event(user_id=user.id, user_name=user.username, action=f"{module.upper()}_FILES_PURGE", module=module,
                              ip_address=client_ip(request), details={"before": body.before, **res})
        return res
