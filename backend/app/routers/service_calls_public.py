"""
The public satisfaction-survey endpoints of «קריאות שירות» (stage 5c-3) — NO sign-in: the link's token is the only key.
GET  /api/public/survey/{token}  → the ticket's number and subject, whether it was answered
POST /api/public/survey/{token}  → {rating 1–5, comment} once, before the link expires
404 for an unknown / malformed token or when the module / the survey option is off; 410 once expired. Nothing else is exposed.
Through Cloudflare Access these paths need a Bypass (remote access «bypass_paths» + the Cloudflare policy) — the owner's setting.
"""
from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.services.service_calls import notices
from app.services.service_calls.actions import ActionError

router = APIRouter(prefix="/public/survey", tags=["service-calls-public"])


async def _module_on(db: AsyncSession) -> None:
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    if not module_enabled(await get_module_settings(db), "service_calls"):
        raise HTTPException(status_code=404, detail="הקישור לא תקין")


class AnswerIn(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    comment: str = Field("", max_length=notices.COMMENT_MAX)


@router.get("/{token}")
async def survey_get(token: str, db: AsyncSession = Depends(get_db)):
    await _module_on(db)
    try:
        return await notices.survey_public(db, token)
    except ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)


@router.post("/{token}")
async def survey_post(token: str, body: AnswerIn = Body(...), db: AsyncSession = Depends(get_db)):
    await _module_on(db)
    try:
        return await notices.survey_answer(db, token, body.rating, body.comment)
    except ActionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
