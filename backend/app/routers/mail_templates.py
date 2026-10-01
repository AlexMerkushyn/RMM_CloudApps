"""
Editable system e-mails (services/user_mail.py): login details of a new user, password reset.
Creator only: the texts reach every new user and carry the temporary password.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import client_ip, require_superuser
from app.models.mail_template import MailTemplate
from app.models.user import User
from app.services import user_mail
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/mail-templates", tags=["mail-templates"])


def _key(key: str) -> str:
    if key not in user_mail.KEYS:
        raise HTTPException(status_code=404, detail="Unknown template")
    return key


async def _row(db: AsyncSession, key: str) -> MailTemplate:
    row = await db.get(MailTemplate, key)
    if row is None:
        row = MailTemplate(key=key)
        db.add(row)
    return row


@router.get("")
async def list_templates(request: Request, db: AsyncSession = Depends(get_db), _user: User = Depends(require_superuser)):
    return {"templates": [await user_mail.load(db, k) for k in user_mail.KEYS],
            "placeholders": list(user_mail.PLACEHOLDERS), "portal_url": await user_mail.portal_url(db, request),
            "max_attachment": user_mail.MAX_ATTACHMENT}


class TemplateIn(BaseModel):
    subject: str = Field("", max_length=300)    # empty = the default
    body: str = Field("", max_length=user_mail.MAX_BODY)


@router.put("/{key}")
async def save_template(key: str, body: TemplateIn, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_superuser)):
    key = _key(key)
    row = await _row(db, key)
    d = user_mail.DEFAULTS[key]
    # text equal to the default is stored as "default", so later improvements of the default reach it
    row.subject = None if body.subject.strip() in ("", d["subject"]) else body.subject.strip()
    row.body = None if body.body.strip() in ("", d["body"].strip()) else body.body
    row.updated_at, row.updated_by = datetime.utcnow(), user.username
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="MAIL_TEMPLATE_UPDATE", module="superuser",
                          target_id=key, status=200, ip_address=client_ip(request),
                          details={"custom_subject": row.subject is not None, "custom_body": row.body is not None})
    return await user_mail.load(db, key)


@router.post("/{key}/attachment")
async def upload_attachment(key: str, file: UploadFile = File(...), db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_superuser)):
    key = _key(key)
    data = await file.read(user_mail.MAX_ATTACHMENT + 1)
    if len(data) > user_mail.MAX_ATTACHMENT:
        raise HTTPException(status_code=400, detail="הקובץ גדול מ-10MB")
    if not data:
        raise HTTPException(status_code=400, detail="הקובץ ריק")
    row = await _row(db, key)
    row.attachment_name = (file.filename or "attachment").replace("\\", "/").split("/")[-1][:200]
    row.attachment_mime = (file.content_type or "")[:120] or None
    row.attachment_data = data
    row.updated_at, row.updated_by = datetime.utcnow(), user.username
    await db.commit()
    return await user_mail.load(db, key)


@router.delete("/{key}/attachment")
async def delete_attachment(key: str, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    key = _key(key)
    row = await _row(db, key)
    row.attachment_name = row.attachment_mime = None
    row.attachment_data = None
    row.updated_at, row.updated_by = datetime.utcnow(), user.username
    await db.commit()
    return await user_mail.load(db, key)


@router.post("/{key}/test")
async def send_test(key: str, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superuser)):
    """The SAVED template with sample values, to the Creator's own address."""
    key = _key(key)
    values = dict(user_mail.SAMPLE, portal_url=await user_mail.portal_url(db, request), admin=user.full_name or user.username)
    ok, err = await user_mail.send(db, key, user.email, values, subject_prefix="[בדיקה] ")
    if not ok:
        raise HTTPException(status_code=502, detail=err)
    return {"sent": True, "to": user.email}
