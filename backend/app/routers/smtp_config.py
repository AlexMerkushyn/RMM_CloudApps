"""
Outgoing mail of the portal («ניהול» → «דואר יוצא», docs/PROJECT_STATE.md §5.8).

/smtp/global       the system SMTP (company_id NULL) used by every service without its own SMTP
/smtp/overview     system server + per-company ticket mail + where mail is sent from
/companies/{id}/smtp  recipients of the company's ticket notifications, optionally its own server
"""
import re
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_password
from app.db.session import get_db
from app.dependencies import check_permission
from app.models.company import Company
from app.models.smtp import SmtpConfig
from app.models.user import User
from app.schemas.smtp import (CompanyMailIn, CompanyMailRow, MailOverview, MailUsage, SmtpServerIn, SmtpServerOut,
                              SmtpTestIn)
from app.services import system_mail
from app.services.domain_email_service import send_html

router = APIRouter(prefix="/companies", tags=["smtp"])
global_router = APIRouter(prefix="/smtp", tags=["smtp"])

_EMAIL_RE = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")


def _out(cfg: Optional[SmtpConfig]) -> SmtpServerOut:
    if not cfg:
        return SmtpServerOut(configured=False)
    return SmtpServerOut(
        configured=system_mail.is_server(cfg), id=cfg.id, company_id=cfg.company_id, host=cfg.host, port=cfg.port,
        security=system_mail.security_of(cfg) if cfg.host else "starttls", username=cfg.username,
        is_password_set=bool(cfg.password_enc), verify_certs=cfg.verify_certs is not False,
        sender_email=cfg.sender_email, sender_name=cfg.sender_name, recipients=cfg.recipients,
        own_server=bool(cfg.company_id and system_mail.is_server(cfg)))


def _recipients(text: Optional[str]) -> Optional[str]:
    items = system_mail.split_recipients(text)
    bad = [r for r in items if not _EMAIL_RE.match(r)]
    if bad:
        raise HTTPException(status_code=422, detail=f"כתובת נמען לא תקינה: {', '.join(bad)}")
    return ", ".join(items) or None


def _apply_server(cfg: SmtpConfig, s: SmtpServerIn) -> None:
    cfg.host = s.host.strip()
    cfg.port = s.port
    cfg.security = s.security
    cfg.use_tls = s.security == "starttls"
    cfg.username = (s.username or "").strip() or None
    if s.clear_password or not cfg.username:
        cfg.password_enc = None
    elif s.password:
        cfg.password_enc = encrypt_password(s.password)
    cfg.verify_certs = s.verify_certs
    cfg.sender_email = str(s.sender_email)
    cfg.sender_name = (s.sender_name or "").strip() or None


def _clear_server(cfg: SmtpConfig) -> None:
    for f in ("host", "port", "username", "password_enc", "sender_email", "sender_name", "security"):
        setattr(cfg, f, None)


def _test_params(stored: Optional[SmtpConfig], s: Optional[SmtpServerIn]):
    if s is None:
        if not system_mail.is_server(stored):
            raise HTTPException(status_code=400, detail="אין שרת שמור לבדיקה — מלאו את הפרטים")
        return system_mail.params_from(stored)
    tmp = SmtpConfig()
    tmp.password_enc = stored.password_enc if stored else None
    if not s.password and tmp.password_enc and not s.clear_password:
        from app.core.secret_guard import CHANGED_MSG, same_target
        if not same_target([s.host, s.port, s.username or ""], [stored.host, stored.port, stored.username or ""]):
            raise HTTPException(status_code=400, detail=CHANGED_MSG)
    _apply_server(tmp, s)
    password = s.password or None
    if password is None and tmp.password_enc:
        return system_mail.params_from(tmp)
    return system_mail.params_from(tmp, password=password or "")


async def _send_test(params, to: str, title: str) -> dict:
    html = ('<div dir="rtl" style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.7">'
            f"<p>זהו מייל בדיקה מפורטל השירות ({title}).</p>"
            f"<p>שרת: <span dir=\"ltr\">{params.host}:{params.port}</span>, אבטחה: {params.security or ''}</p>"
            "<p>אם הוא הגיע — ההגדרות תקינות.</p></div>")
    ok, err = await send_html(params, [to], f"בדיקת דואר יוצא — {title}", html)
    if not ok:
        raise HTTPException(status_code=400, detail=f"השליחה נכשלה: {err}")
    return {"ok": True, "to": to, "message": f"מייל בדיקה נשלח אל {to}"}


def _target(body: SmtpTestIn, user: User) -> str:
    to = str(body.to) if body.to else (user.email or "")
    if not to:
        raise HTTPException(status_code=400, detail="אין כתובת לשליחת הבדיקה")
    return to


# ---------- system server ----------

@global_router.get("/global", response_model=SmtpServerOut)
async def get_global_smtp(db: AsyncSession = Depends(get_db), _user: User = Depends(check_permission("system.smtp", "read"))):
    return _out(await system_mail.system_config(db))


@global_router.put("/global", response_model=SmtpServerOut)
async def upsert_global_smtp(body: SmtpServerIn, db: AsyncSession = Depends(get_db),
                             _user: User = Depends(check_permission("system.smtp", "write"))):
    cfg = await system_mail.system_config(db)
    if not cfg:
        cfg = SmtpConfig(company_id=None)
        db.add(cfg)
    _apply_server(cfg, body)
    cfg.recipients = _recipients(body.recipients)
    await db.commit()
    await db.refresh(cfg)
    return _out(cfg)


@global_router.post("/global/test")
async def test_global_smtp(body: SmtpTestIn, db: AsyncSession = Depends(get_db),
                           user: User = Depends(check_permission("system.smtp", "write"))):
    params = _test_params(await system_mail.system_config(db), body.server)
    return await _send_test(params, _target(body, user), "שרת המערכת")


@global_router.get("/overview", response_model=MailOverview)
async def mail_overview(db: AsyncSession = Depends(get_db), _user: User = Depends(check_permission("system.smtp", "read"))):
    rows = (await db.execute(select(SmtpConfig, Company.name).join(Company, Company.id == SmtpConfig.company_id)
                             .order_by(Company.name))).all()
    companies = [CompanyMailRow(company_id=c.company_id, company_name=name, recipients=c.recipients,
                                own_server=system_mail.is_server(c), host=c.host) for c, name in rows]
    return MailOverview(system=_out(await system_mail.system_config(db)), companies=companies,
                        usage=[MailUsage(**u) for u in system_mail.USAGE])


# ---------- per company: ticket notifications ----------

async def _company(db: AsyncSession, company_id: UUID) -> Company:
    company = await db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    return company


@router.get("/{company_id}/smtp", response_model=SmtpServerOut)
async def get_company_smtp(company_id: UUID, db: AsyncSession = Depends(get_db),
                           _user: User = Depends(check_permission("system.smtp", "read"))):
    await _company(db, company_id)
    out = _out(await system_mail.company_config(db, company_id))
    out.company_id = company_id
    return out


@router.put("/{company_id}/smtp", response_model=SmtpServerOut)
async def upsert_company_smtp(company_id: UUID, body: CompanyMailIn, db: AsyncSession = Depends(get_db),
                              _user: User = Depends(check_permission("system.smtp", "write"))):
    await _company(db, company_id)
    if body.own_server and not body.server:
        raise HTTPException(status_code=422, detail="חסרים פרטי השרת של החברה")
    cfg = await system_mail.company_config(db, company_id)
    if not cfg:
        cfg = SmtpConfig(company_id=company_id)
        db.add(cfg)
    cfg.recipients = _recipients(body.recipients)
    if body.own_server:
        _apply_server(cfg, body.server)
    else:
        _clear_server(cfg)
    await db.commit()
    await db.refresh(cfg)
    return _out(cfg)


@router.delete("/{company_id}/smtp")
async def delete_company_smtp(company_id: UUID, db: AsyncSession = Depends(get_db),
                              _user: User = Depends(check_permission("system.smtp", "write"))):
    cfg = await system_mail.company_config(db, company_id)
    if cfg:
        await db.delete(cfg)
        await db.commit()
    return {"ok": True}


@router.post("/{company_id}/smtp/test")
async def test_company_smtp(company_id: UUID, body: SmtpTestIn, db: AsyncSession = Depends(get_db),
                            user: User = Depends(check_permission("system.smtp", "write"))):
    company = await _company(db, company_id)
    stored = await system_mail.company_config(db, company_id)
    if body.server is None and not system_mail.is_server(stored):
        params = _test_params(await system_mail.system_config(db), None)
    else:
        params = _test_params(stored, body.server)
    return await _send_test(params, _target(body, user), company.name)
