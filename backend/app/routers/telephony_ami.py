"""Telephony: the AMI listener's settings (stage 6; docs/asterisc/PBX_REPORT_2026-11-09.md). Included into `routers/telephony.py` (same prefix).
The listener itself is a separate service (`services/pbx/ami_service.py`, unit `servicedesk-pbx`); here only what it needs is stored: its own tunnel key
(never shown), the AMI user and its secret (encrypted, never returned), and a switch. The status comes from the service through Redis."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_password
from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.pbx import PbxSettings
from app.models.user import User
from app.services.pbx import ami, keys, store
from app.utils.audit_logger import log_audit_event

router = APIRouter()
ami_read = check_permission("telephony.settings", "read")
ami_write = check_permission("telephony.settings", "write")


def _iso(v):
    return v.isoformat() if v else None


async def _out(row: PbxSettings) -> dict:
    pub = row.ami_public_key or ""
    return {"enabled": row.ami_enabled, "ssh_user": row.ami_ssh_user, "ami_user": row.ami_user, "has_secret": bool(row.ami_secret_enc), "has_key": bool(row.ami_private_key_enc),
            "public_key": pub, "authorized_line": ami.authorized_line(pub) if pub else "", "fingerprint": keys.fingerprint(pub), "key_created_at": _iso(row.ami_key_created_at),
            "pbx_ready": bool(row.host and row.host_key), "demo": row.simulate, "status": await ami.get_status()}


class AmiIn(BaseModel):
    enabled: bool = False
    ssh_user: str = Field("portalami", min_length=1, max_length=64, pattern=r"^[a-z_][a-z0-9_-]*$")
    ami_user: str = Field("portal_ro", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    secret: str = Field("", max_length=200)            # empty = keep the saved one


@router.get("/ami")
async def get_ami(db: AsyncSession = Depends(get_db), _u: User = Depends(ami_read)):
    return await _out(await store.get_or_create(db))


@router.put("/ami")
async def save_ami(body: AmiIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(ami_write)):
    row = await store.get_or_create(db)
    secret = body.secret.replace("\r", "").replace("\n", "")
    if body.secret and secret != body.secret:
        raise HTTPException(status_code=422, detail="הסיסמה לא תקינה")
    if body.ami_user != row.ami_user and not secret:
        raise HTTPException(status_code=422, detail="שינית את משתמש ה-AMI — צריך להזין גם את הסיסמה שלו")
    if body.enabled and not (row.host and row.host_key and row.ami_private_key_enc and (row.ami_secret_enc or secret)):
        raise HTTPException(status_code=422, detail="להפעלה צריך כתובת ומפתח שרת (בהגדרות החיבור), מפתח למנהרה (כפתור «יצירת מפתח») וסיסמת AMI")
    row.ami_enabled, row.ami_ssh_user, row.ami_user, row.updated_by = body.enabled, body.ssh_user, body.ami_user, user.username
    if secret:
        row.ami_secret_enc = encrypt_password(secret)
    await db.commit()
    await db.refresh(row)
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_AMI_SAVE", module="telephony", status=200, ip_address=client_ip(request),
                          details={"enabled": body.enabled, "ami_user": body.ami_user, "secret_changed": bool(secret)})     # never the secret
    return await _out(row)


@router.post("/ami/keypair")
async def new_ami_keypair(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(ami_write)):
    """A new key of the tunnel (the old one stops working on the PBX). The listener is switched off until the PBX has the new line."""
    row = await store.get_or_create(db)
    private, public = keys.generate(keys.COMMENT_AMI)
    row.ami_private_key_enc, row.ami_public_key, row.ami_key_created_at, row.ami_enabled, row.updated_by = encrypt_password(private), public, keys.now(), False, user.username
    await db.commit()
    await db.refresh(row)
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_AMI_KEYPAIR", module="telephony", status=200, ip_address=client_ip(request),
                          details={"fingerprint": keys.fingerprint(public)})
    return await _out(row)
