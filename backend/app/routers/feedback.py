"""
Feedback reports from the floating red-panda button (docs/PROJECT_STATE.md §5.13).
Any signed-in user can send one; reading, handling and settings are Creator only.
"""
import json
import re
from datetime import datetime
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.limiter import limiter
from app.db.session import get_db
from app.dependencies import get_current_user, require_superuser
from app.models.feedback import FeedbackAttachment, FeedbackReport
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.services import feedback_service as svc

router = APIRouter(prefix="/feedback", tags=["feedback"])
ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?$")

async def _report_link(db: AsyncSession, number: int) -> Optional[str]:
    """The link in the e-mail to the owner: only the configured portal address — never the request's Origin/Host, which the
    sender controls (security audit 2026-11-06, M4: a forged Origin made a phishing link in a mail from the portal)."""
    from app.services import user_mail
    base = await user_mail.portal_url(db, None)
    return f"{base}/feedback?open={number}" if base and ORIGIN_RE.match(base) else None

EMAIL_RE = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")
MAX_DIAGNOSTICS = 200_000


class FeedbackCreate(BaseModel):
    kind: str = Field(pattern="^(bug|suggestion|question)$")
    severity: str = Field(default="normal", pattern="^(low|normal|high|critical)$")
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=20_000)
    steps: Optional[str] = Field(default=None, max_length=20_000)
    expected: Optional[str] = Field(default=None, max_length=10_000)
    actual: Optional[str] = Field(default=None, max_length=10_000)
    page_url: Optional[str] = Field(default=None, max_length=2000)
    page_title: Optional[str] = Field(default=None, max_length=300)
    app_version: Optional[str] = Field(default=None, max_length=30)
    diagnostics: Optional[dict] = None


class AttachmentOut(BaseModel):
    id: UUID
    filename: str
    mime_type: str
    size: int
    width: Optional[int] = None
    height: Optional[int] = None

    class Config:
        from_attributes = True


class ReportOut(BaseModel):
    id: UUID
    number: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    user_name: Optional[str] = None
    user_email: Optional[str] = None
    kind: str
    severity: str
    title: str
    description: str
    steps: Optional[str] = None
    expected: Optional[str] = None
    actual: Optional[str] = None
    page_url: Optional[str] = None
    page_title: Optional[str] = None
    user_agent: Optional[str] = None
    app_version: Optional[str] = None
    diagnostics: Optional[dict] = None
    status: str
    admin_note: Optional[str] = None
    email_status: Optional[str] = None
    email_error: Optional[str] = None
    reporter_notified_at: Optional[datetime] = None
    reporter_notified_by: Optional[str] = None
    reporter_message: Optional[str] = None
    attachments: List[AttachmentOut] = []
    attachment_count: int = 0

    class Config:
        from_attributes = True


class ReportUpdate(BaseModel):
    status: Optional[str] = Field(default=None, pattern="^(new|in_progress|done|rejected)$")
    admin_note: Optional[str] = Field(default=None, max_length=10_000)


class ReporterNotice(BaseModel):
    message: str = Field(min_length=3, max_length=10_000)
    status: Optional[str] = Field(default=None, pattern="^(new|in_progress|done|rejected)$")


class FeedbackSettings(BaseModel):
    recipients: str = Field(default="", max_length=2000)


class FeedbackSettingsOut(FeedbackSettings):
    effective: List[str] = []


async def _out(db: AsyncSession, report: FeedbackReport, full: bool = True) -> ReportOut:
    atts = (await db.execute(select(FeedbackAttachment).where(FeedbackAttachment.report_id == report.id)
                             .order_by(FeedbackAttachment.created_at))).scalars().all()
    out = ReportOut.model_validate(report)
    out.attachments = [AttachmentOut.model_validate(a) for a in atts]
    out.attachment_count = len(atts)
    if not full:
        out.diagnostics = None
    return out


@router.post("", response_model=ReportOut, status_code=201)
@limiter.limit("20/hour")
async def create_report(
    request: Request,
    background: BackgroundTasks,
    data: str = Form(...),
    files: List[UploadFile] = File(default=[]),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Any signed-in user. `data` is the JSON of FeedbackCreate; `files` are screenshots (images only)."""
    try:
        payload = FeedbackCreate.model_validate_json(data)
    except ValidationError as e:
        raise HTTPException(status_code=422, detail=e.errors(include_url=False, include_context=False))
    if payload.diagnostics and len(json.dumps(payload.diagnostics)) > MAX_DIAGNOSTICS:
        payload.diagnostics = {"truncated": True, "screen": payload.diagnostics.get("screen")}
    if len(files) > svc.MAX_FILES:
        raise HTTPException(status_code=400, detail=f"אפשר לצרף עד {svc.MAX_FILES} תמונות")

    contents, total = [], 0
    for f in files:
        content = await f.read(svc.MAX_FILE_BYTES + 1)
        total += len(content)
        if total > svc.MAX_TOTAL_BYTES:
            raise HTTPException(status_code=400, detail="סך הקבצים גדול מ-25MB")
        try:
            svc.inspect_image(content)
        except svc.InvalidAttachment as e:
            raise HTTPException(status_code=400, detail=f"{f.filename}: {e}")
        contents.append((f.filename or "screenshot.png", content))

    report = FeedbackReport(
        **payload.model_dump(), user_id=user.id, user_name=user.full_name or user.username, user_email=user.email,
        user_agent=(request.headers.get("user-agent") or "")[:1000], status="new",
    )
    db.add(report)
    await db.flush()
    try:
        for name, content in contents:
            db.add(svc.save_attachment(report.id, name, content))
        await db.commit()
    except Exception:
        await db.rollback()
        svc.remove_files(report.id)
        raise
    await db.refresh(report)

    background.add_task(svc.send_report_email, report.id, await _report_link(db, report.number))
    return await _out(db, report)


@router.get("/settings", response_model=FeedbackSettingsOut)
async def get_settings(db: AsyncSession = Depends(get_db), _user=Depends(require_superuser)):
    stored = (await db.execute(select(SystemSettings.feedback_recipients).order_by(SystemSettings.id).limit(1))).scalar()
    return FeedbackSettingsOut(recipients=stored or "", effective=await svc.recipients(db))


@router.put("/settings", response_model=FeedbackSettingsOut)
async def update_settings(data: FeedbackSettings, db: AsyncSession = Depends(get_db), _user=Depends(require_superuser)):
    emails = [e.strip() for e in data.recipients.replace(";", ",").split(",") if e.strip()]
    bad = [e for e in emails if not EMAIL_RE.match(e)]
    if bad:
        raise HTTPException(status_code=422, detail=f"כתובות לא תקינות: {', '.join(bad)}")
    row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
    if row is None:
        row = SystemSettings(id=1)
        db.add(row)
    row.feedback_recipients = ", ".join(emails) or None
    await db.commit()
    return FeedbackSettingsOut(recipients=row.feedback_recipients or "", effective=await svc.recipients(db))


@router.get("", response_model=List[ReportOut])
async def list_reports(status: Optional[str] = Query(None), db: AsyncSession = Depends(get_db),
                       _user=Depends(require_superuser)):
    q = select(FeedbackReport).order_by(FeedbackReport.created_at.desc()).limit(1000)
    if status:
        q = q.where(FeedbackReport.status == status)
    reports = (await db.execute(q)).scalars().all()
    counts = dict((await db.execute(
        select(FeedbackAttachment.report_id, func.count()).group_by(FeedbackAttachment.report_id))).all())
    out = []
    for r in reports:
        item = ReportOut.model_validate(r)
        item.diagnostics = None
        item.attachment_count = counts.get(r.id, 0)
        out.append(item)
    return out


@router.get("/{number}", response_model=ReportOut)
async def get_report(number: int, db: AsyncSession = Depends(get_db), _user=Depends(require_superuser)):
    report = (await db.execute(select(FeedbackReport).where(FeedbackReport.number == number))).scalars().first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return await _out(db, report)


@router.patch("/{number}", response_model=ReportOut)
async def update_report(number: int, data: ReportUpdate, db: AsyncSession = Depends(get_db), _user=Depends(require_superuser)):
    report = (await db.execute(select(FeedbackReport).where(FeedbackReport.number == number))).scalars().first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(report, k, v)
    await db.commit()
    await db.refresh(report)
    return await _out(db, report)


@router.post("/{number}/resend", response_model=ReportOut)
async def resend_email(number: int, request: Request, background: BackgroundTasks, db: AsyncSession = Depends(get_db),
                       _user=Depends(require_superuser)):
    report = (await db.execute(select(FeedbackReport).where(FeedbackReport.number == number))).scalars().first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    report.email_status, report.email_error = None, None   # shown as "sending" until the background task finishes
    await db.commit()
    await db.refresh(report)
    background.add_task(svc.send_report_email, report.id, await _report_link(db, number))
    return await _out(db, report)


@router.post("/{number}/notify-reporter", response_model=ReportOut)
async def notify_reporter(number: int, data: ReporterNotice, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_superuser)):
    """Closing e-mail to the technician ("fixed" / "implemented" / "won't do"); optionally sets the status first."""
    return await _notify(db, number, data, user, [])


@router.post("/{number}/notify-reporter-files", response_model=ReportOut)
async def notify_reporter_files(number: int, message: str = Form(..., max_length=10_000), status: Optional[str] = Form(None),
                                files: List[UploadFile] = File(...), db: AsyncSession = Depends(get_db),
                                user: User = Depends(require_superuser)):
    """The same e-mail with files attached (owner 2026-12-04) — checked first (`svc.reporter_files`), never stored."""
    try:
        data = ReporterNotice(message=message, status=status or None)
    except ValueError:
        raise HTTPException(status_code=422, detail="ההודעה קצרה מדי או סטטוס לא מוכר")
    if len(files) > svc.REPORTER_MAX_FILES:
        raise HTTPException(status_code=422, detail=f"עד {svc.REPORTER_MAX_FILES} קבצים")
    uploads = []
    for f in files:
        try:
            uploads.append((f.filename or "file", await f.read(svc.REPORTER_MAX_TOTAL + 1)))
        finally:
            await f.close()
    try:
        atts = svc.reporter_files(uploads)
    except svc.InvalidAttachment as e:
        raise HTTPException(status_code=422, detail=str(e))
    return await _notify(db, number, data, user, atts)


async def _notify(db: AsyncSession, number: int, data: ReporterNotice, user: User, atts: list) -> ReportOut:
    report = (await db.execute(select(FeedbackReport).where(FeedbackReport.number == number))).scalars().first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    if data.status:
        report.status = data.status
    ok, err = await svc.send_reporter_email(db, report, data.message.strip(), user, atts)
    if not ok:
        await db.rollback()
        raise HTTPException(status_code=502, detail=f"שליחת המייל למדווח נכשלה: {err}")
    report.reporter_notified_at = datetime.utcnow()
    report.reporter_notified_by = (user.full_name or user.username)[:100]
    # the names of the attached files are kept with the message (the files themselves are not)
    report.reporter_message = data.message.strip() + (f"\n\nקבצים מצורפים: {', '.join(a.filename for a in atts)}" if atts else "")
    await db.commit()
    await db.refresh(report)
    return await _out(db, report)


@router.delete("/{number}")
async def delete_report(number: int, db: AsyncSession = Depends(get_db), _user=Depends(require_superuser)):
    report = (await db.execute(select(FeedbackReport).where(FeedbackReport.number == number))).scalars().first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    rid = report.id
    await db.execute(delete(FeedbackReport).where(FeedbackReport.id == rid))
    await db.commit()
    svc.remove_files(rid)
    return {"message": "Report deleted"}


@router.get("/attachments/{attachment_id}")
async def get_attachment(attachment_id: UUID, db: AsyncSession = Depends(get_db), _user=Depends(require_superuser)):
    att = await db.get(FeedbackAttachment, attachment_id)
    path = svc.attachment_path(att) if att else None
    if not att or not path.is_file():
        raise HTTPException(status_code=404, detail="Attachment not found")
    return FileResponse(path, media_type=att.mime_type, filename=att.filename,
                        headers={"Content-Security-Policy": "default-src 'none'", "X-Content-Type-Options": "nosniff"})
