"""
Outgoing mail of the portal («ניהול» → «דואר יוצא», docs/PROJECT_STATE.md §5.8).

/smtp/global       the system SMTP (company_id NULL) used by every service without its own SMTP; its `recipients` are the
                   notification addresses («נמעני התראות») that «עוזר קולי» uses when no address of its own is set
/smtp/overview     system server + where mail is sent from
(The per-company rows — recipients / a server of the company's own for the «פתיחת קריאה» forms — went with that module, 2026-11-20.)
"""
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_password
from app.db.session import get_db
from app.dependencies import check_permission
from app.models.smtp import SmtpConfig
from app.models.user import User
from app.schemas.smtp import MailOverview, MailUsage, SmtpServerIn, SmtpServerOut, SmtpTestIn
from app.services import system_mail
from app.services.domain_email_service import send_html

global_router = APIRouter(prefix="/smtp", tags=["smtp"])

_EMAIL_RE = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")


def _out(cfg: Optional[SmtpConfig]) -> SmtpServerOut:
    if not cfg:
        return SmtpServerOut(configured=False)
    return SmtpServerOut(
        configured=system_mail.is_server(cfg), id=cfg.id, company_id=cfg.company_id, host=cfg.host, port=cfg.port,
        security=system_mail.security_of(cfg) if cfg.host else "starttls", username=cfg.username,
        is_password_set=bool(cfg.password_enc), verify_certs=cfg.verify_certs is not False,
        sender_email=cfg.sender_email, sender_name=cfg.sender_name, recipients=cfg.recipients)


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
    return MailOverview(system=_out(await system_mail.system_config(db)),
                        usage=[MailUsage(**u) for u in system_mail.USAGE])
