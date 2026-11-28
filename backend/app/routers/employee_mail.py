"""
Mail to employees (docs/EMPLOYEE_MAIL.md, owner 2026-10-27): the employees marked on «עובדים» get a mail whose subject and
text carry THEIR OWN data ({name}, {mail}, {password}…), with files from «ספריית מסמכים» or from the computer; mail templates.

GET    /employee-mail/fields?company_id=            the fields a text may use (basic + the company's own)        portfolio.employee_mail | templates
GET    /employee-mail/templates                     the saved templates                                           idem
POST   /employee-mail/templates, PUT/DELETE …/{id}  create / change / delete a template                           portfolio.employee_mail_templates write
POST   /employee-mail/files                         a file from the computer (for a mail or a template)           employee_mail | templates write
POST   /employee-mail/companies/{cid}/preview       what each marked employee would get — nothing is sent         portfolio.employee_mail write
POST   /employee-mail/companies/{cid}/send          send it (system SMTP), one mail per employee                   idem

The sender must also have portfolio.employee_passwords:read to use {password}; every send is audited (who, how many, with a
password or not) and written to each employee's history (never the password). Mail goes out only through the system SMTP.
"""
import asyncio
import os
import re
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip, user_can
from app.models.company import Company
from app.models.employee import Employee
from app.models.employee_mail import EmployeeMailFile, EmployeeMailTemplate
from app.models.user import User
from app.services import employee_history as history
from app.services import employee_mail as em
from app.services import mail_signature
from app.services import system_mail
from app.services.domain_email_service import SmtpNotConfigured, send_html
from app.utils.audit_logger import log_audit_event
from app.utils.kb_html import prepare_article_html

router = APIRouter(prefix="/employee-mail", tags=["employee-mail"])
use = check_permission("portfolio.employee_mail", "write")
see = check_any_permission(["portfolio.employee_mail", "portfolio.employee_mail_templates"], "read")
see_write = check_any_permission(["portfolio.employee_mail", "portfolio.employee_mail_templates"], "write")
manage = check_permission("portfolio.employee_mail_templates", "write")
SEND_CONCURRENCY = 5


def _iso(v):
    return v.isoformat() if v else None


def _template(t: EmployeeMailTemplate) -> dict:
    return {"id": str(t.id), "name": t.name, "subject": t.subject, "body": t.body, "attachments": t.attachments or [],
            "created_by": t.created_by, "updated_by": t.updated_by, "updated_at": _iso(t.updated_at)}


@router.get("/fields")
async def fields(company_id: Optional[UUID] = None, db: AsyncSession = Depends(get_db), _u: User = Depends(see)):
    c = await db.get(Company, company_id) if company_id else None
    return em.fields_for(c.employee_settings if c else None)


@router.get("/templates")
async def templates(db: AsyncSession = Depends(get_db), _u: User = Depends(see)):
    rows = (await db.execute(select(EmployeeMailTemplate).order_by(EmployeeMailTemplate.name))).scalars().all()
    return [_template(t) for t in rows]


class TemplateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    subject: str = Field("", max_length=300)
    body: str = ""
    attachments: List[dict] = []


async def _fill(db: AsyncSession, t: EmployeeMailTemplate, body: TemplateIn, user: User) -> None:
    try:
        refs = await em.clean_refs(db, body.attachments)
    except em.MailError as e:
        raise HTTPException(status_code=422, detail=str(e))
    t.name, t.subject = body.name.strip(), re.sub(r"[\r\n]+", " ", body.subject).strip()
    t.body = prepare_article_html(body.body or "")
    t.attachments = refs
    t.updated_by, t.updated_at = user.username, datetime.now(timezone.utc)


@router.post("/templates")
async def template_create(body: TemplateIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage)):
    t = EmployeeMailTemplate(created_by=user.username)
    await _fill(db, t, body, user)
    db.add(t)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_MAIL_TEMPLATE_CREATE", module="portfolio.employee_mail_templates",
                          target_id=str(t.id), ip_address=client_ip(request), details={"name": t.name})
    return _template(t)


async def _tpl(db: AsyncSession, tid: UUID) -> EmployeeMailTemplate:
    t = await db.get(EmployeeMailTemplate, tid)
    if t is None:
        raise HTTPException(status_code=404, detail="התבנית לא נמצאה")
    return t


@router.put("/templates/{tid}")
async def template_update(tid: UUID, body: TemplateIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage)):
    t = await _tpl(db, tid)
    await _fill(db, t, body, user)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_MAIL_TEMPLATE_UPDATE", module="portfolio.employee_mail_templates",
                          target_id=str(t.id), ip_address=client_ip(request), details={"name": t.name})
    return _template(t)


@router.delete("/templates/{tid}")
async def template_delete(tid: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage)):
    t = await _tpl(db, tid)
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_MAIL_TEMPLATE_DELETE", module="portfolio.employee_mail_templates",
                          target_id=str(t.id), ip_address=client_ip(request), details={"name": t.name})
    await db.delete(t)
    await db.commit()
    return {"ok": True}


@router.post("/files")
async def upload_file(file: UploadFile = File(...), db: AsyncSession = Depends(get_db), user: User = Depends(see_write)):
    """A file from the computer. Kept while a template uses it; one nobody uses is removed after three days."""
    data = await file.read(em.MAX_FILE_BYTES + 1)
    if not data:
        raise HTTPException(status_code=422, detail="הקובץ ריק")
    if len(data) > em.MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="הקובץ גדול מדי (מקסימום 15MB)")
    from app.services.documents import guess_mime
    name = os.path.basename(file.filename or "קובץ")[:255]
    f = EmployeeMailFile(name=name, mime=guess_mime(name, file.content_type), size=len(data), data=data, created_by=user.username)
    db.add(f)
    await db.flush()
    used = {str(r.get("id")) for t in (await db.execute(select(EmployeeMailTemplate.attachments))).scalars().all() for r in (t or []) if r.get("type") == "file"}
    old = (await db.execute(select(EmployeeMailFile.id).where(EmployeeMailFile.created_at < datetime.now(timezone.utc) - timedelta(days=3)))).scalars().all()
    drop = [i for i in old if str(i) not in used]
    if drop:
        await db.execute(delete(EmployeeMailFile).where(EmployeeMailFile.id.in_(drop)))
    await db.commit()
    return {"type": "file", "id": str(f.id), "name": f.name, "size": f.size}


class MailIn(BaseModel):
    employee_ids: List[UUID] = Field(..., min_length=1)
    subject: str = Field(..., min_length=1, max_length=300)
    body: str = Field(..., min_length=1)
    attachments: List[dict] = []
    template_id: Optional[UUID] = None
    signature: bool = True              # «חתימה למיילים» of the sender (owner 2026-11-28), on by default


def _with_signature(wrapped: str, signature: str) -> str:
    """The signature after the cleaned text (`em.wrap` cleans HTML and would drop its `cid:` picture) — it is our own markup."""
    if not signature:
        return wrapped
    return wrapped[:-len("</div>")] + signature + "</div>" if wrapped.endswith("</div>") else wrapped + signature


async def _plan(db: AsyncSession, company_id: UUID, body: MailIn, user: User, *, masked: bool, signature: str = "") -> tuple[Company, list[dict], bool]:
    """Per employee: the address, whether it can go, why not, and the rendered subject / text (+ the sender's signature)."""
    company = await db.get(Company, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    if len(body.employee_ids) > em.MAX_RECIPIENTS:
        raise HTTPException(status_code=422, detail=f"אפשר לשלוח עד {em.MAX_RECIPIENTS} נמענים בבת אחת")
    uses = em.tokens_in(body.subject, body.body)
    can_pw = user_can(user, "portfolio.employee_passwords", "read")
    if "password" in uses and not can_pw:
        raise HTTPException(status_code=403, detail="השדה «סיסמה לאתר» במייל דורש את ההרשאה «סיסמאות לאתר של העובדים»")
    rows = {e.id: e for e in (await db.execute(select(Employee).where(Employee.company_id == company_id, Employee.id.in_(body.employee_ids)))).scalars().all()}
    plan, seen = [], set()
    for eid in dict.fromkeys(body.employee_ids):
        e = rows.get(eid)
        if e is None:
            plan.append({"id": str(eid), "name": "", "email": "", "ok": False, "reason": "העובד לא נמצא בחברה"})
            continue
        vals = em.values_of(e, company, password="password" in uses and can_pw)
        email = vals["mail"]
        missing: set = set()
        subject = em.render(body.subject, vals, as_html=False, missing=missing, masked=masked)
        html_body = em.render(body.body, vals, as_html=True, missing=missing, masked=masked)
        row = {"id": str(e.id), "name": e.full_name, "email": email, "ok": True, "reason": None, "subject": subject, "html": _with_signature(em.wrap(html_body), signature),
               "missing": sorted(missing)}
        if not email or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            row.update(ok=False, reason="אין כתובת מייל תקינה")
        elif email.lower() in seen:
            row.update(ok=False, reason="כתובת כפולה — כבר נבחר עובד עם אותה כתובת")
        elif "password" in missing:
            row.update(ok=False, reason="אין סיסמה לאתר לעובד — ליצור לו סיסמה קודם")
        if row["ok"]:
            seen.add(email.lower())
        plan.append(row)
    return company, plan, "password" in uses


@router.post("/companies/{company_id}/preview")
async def preview(company_id: UUID, body: MailIn, db: AsyncSession = Depends(get_db), user: User = Depends(use)):
    """What each marked employee would get. The password is shown only to who may read it, and then masked anyway."""
    try:
        await em.clean_refs(db, body.attachments)
    except em.MailError as e:
        raise HTTPException(status_code=422, detail=str(e))
    sig = mail_signature.out(await mail_signature.get(db, user.id))["preview"] if body.signature else ""
    _c, plan, uses_pw = await _plan(db, company_id, body, user, masked=True, signature=sig)
    return {"recipients": plan, "uses_password": uses_pw, "can_send": sum(1 for r in plan if r["ok"])}


@router.post("/companies/{company_id}/send")
async def send(company_id: UUID, body: MailIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(use)):
    try:
        smtp = await system_mail.system_smtp(db)
        attachments = await em.attachments_of(db, body.attachments)
    except SmtpNotConfigured as e:
        raise HTTPException(status_code=409, detail=str(e))
    except em.MailError as e:
        raise HTTPException(status_code=422, detail=str(e))
    sig = await mail_signature.for_mail(db, user) if body.signature else None
    if sig:
        attachments = [*attachments, *sig.attachments]
    company, plan, uses_pw = await _plan(db, company_id, body, user, masked=False, signature=sig.html if sig else "")
    todo = [r for r in plan if r["ok"]]
    if not todo:
        raise HTTPException(status_code=422, detail="אין למי לשלוח — לאף אחד מהנבחרים אין כתובת מייל תקינה" + (" וסיסמה לאתר" if uses_pw else ""))
    sem = asyncio.Semaphore(SEND_CONCURRENCY)

    async def one(r: dict) -> None:
        async with sem:
            ok, err = await send_html(smtp, [r["email"]], r["subject"], r["html"], attachments)
        r["sent"], r["error"] = ok, err

    await asyncio.gather(*(one(r) for r in todo))
    names = [a.filename for a in attachments if not a.content_id]
    emps = {e.id: e for e in (await db.execute(select(Employee).where(Employee.id.in_([UUID(r["id"]) for r in plan if r.get("sent") is not None])))).scalars().all()}
    for r in todo:
        e = emps.get(UUID(r["id"]))
        if e is not None:
            history.record(db, e, "mail", "manual", user.username,
                           note=(f"נשלח מייל «{r['subject']}»" + (f" עם {len(names)} קבצים" if names else "") if r["sent"] else f"שליחת מייל נכשלה: {r['error']}")[:500])
    await db.commit()
    sent = sum(1 for r in todo if r["sent"])
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_MAIL_SEND", module="portfolio.employee_mail", target_id=str(company_id),
                          ip_address=client_ip(request), details={"company": company.name, "recipients": len(plan), "sent": sent, "failed": len(todo) - sent,
                                                                  "skipped": len(plan) - len(todo), "with_password": uses_pw, "attachments": names,
                                                                  "template": str(body.template_id) if body.template_id else None})
    return {"sent": sent, "failed": len(todo) - sent, "skipped": len(plan) - len(todo),
            "results": [{"id": r["id"], "name": r["name"], "email": r["email"], "ok": bool(r.get("sent")), "skipped": not r["ok"],
                         "reason": r["reason"] if not r["ok"] else r.get("error")} for r in plan]}
