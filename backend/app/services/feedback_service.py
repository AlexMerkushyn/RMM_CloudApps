"""
Feedback reports (the floating red-panda button): storing screenshots and e-mailing the report.
Files live outside the web root in backend/data/feedback/<report_id>/ and are served only through
the API to Creator. The e-mail goes to system_settings.feedback_recipients, or to all active Creator
users when that is empty.
"""
import html
import io
import json
import logging
import shutil
import uuid
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.feedback import FeedbackAttachment, FeedbackReport
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.services.domain_email_service import MailAttachment, SmtpNotConfigured, resolve_any_smtp, send_html

log = logging.getLogger(__name__)

FEEDBACK_DIR = Path(__file__).resolve().parents[2] / "data" / "feedback"
MAX_FILES = 6
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 25 * 1024 * 1024
IMAGE_TYPES = {"PNG": ("image/png", "png"), "JPEG": ("image/jpeg", "jpg"), "WEBP": ("image/webp", "webp"),
               "GIF": ("image/gif", "gif")}
KIND_HE = {"bug": "באג", "suggestion": "הצעה לשיפור", "question": "שאלה"}
SEVERITY_HE = {"low": "נמוכה", "normal": "רגילה", "high": "גבוהה", "critical": "קריטית"}
SEVERITY_COLOR = {"low": "#607d8b", "normal": "#1976d2", "high": "#ef6c00", "critical": "#d32f2f"}
STATUS_HE = {"new": "חדש", "in_progress": "בטיפול", "done": "טופל", "rejected": "לא יטופל"}
STATUS_COLOR = {"new": "#ef6c00", "in_progress": "#1976d2", "done": "#2e7d32", "rejected": "#616161"}
PANDA_PNG = Path(__file__).resolve().parents[1] / "assets" / "red-panda-128.png"   # frontend/src/assets/brand


def panda_attachment() -> MailAttachment | None:
    try:
        return MailAttachment("red-panda.png", PANDA_PNG.read_bytes(), "image/png", content_id="panda")
    except OSError:
        return None


class InvalidAttachment(ValueError):
    pass


def inspect_image(content: bytes) -> tuple[str, str, int, int]:
    """(mime, ext, width, height) of a real image; raises InvalidAttachment otherwise (SVG etc. rejected)."""
    if len(content) > MAX_FILE_BYTES:
        raise InvalidAttachment("קובץ גדול מ-8MB")
    try:
        with Image.open(io.BytesIO(content)) as img:
            fmt = img.format
            img.verify()
        with Image.open(io.BytesIO(content)) as img:
            width, height = img.size
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise InvalidAttachment("הקובץ אינו תמונה תקינה (PNG, JPG, WEBP, GIF)")
    if fmt not in IMAGE_TYPES:
        raise InvalidAttachment("הקובץ אינו תמונה תקינה (PNG, JPG, WEBP, GIF)")
    mime, ext = IMAGE_TYPES[fmt]
    return mime, ext, width, height


def report_dir(report_id) -> Path:
    return FEEDBACK_DIR / str(report_id)


def save_attachment(report_id, filename: str, content: bytes) -> FeedbackAttachment:
    mime, ext, w, h = inspect_image(content)
    folder = report_dir(report_id)
    folder.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex}.{ext}"
    (folder / stored).write_bytes(content)
    safe_name = Path(filename or f"screenshot.{ext}").name[:200] or f"screenshot.{ext}"
    return FeedbackAttachment(report_id=report_id, filename=safe_name, stored_name=stored, mime_type=mime,
                              size=len(content), width=w, height=h)


def attachment_path(att: FeedbackAttachment) -> Path:
    return report_dir(att.report_id) / Path(att.stored_name).name


def remove_files(report_id):
    shutil.rmtree(report_dir(report_id), ignore_errors=True)


async def recipients(db: AsyncSession) -> list[str]:
    stored = (await db.execute(select(SystemSettings.feedback_recipients).order_by(SystemSettings.id).limit(1))).scalar()
    emails = [e.strip() for e in (stored or "").replace(";", ",").split(",") if e.strip()]
    if emails:
        return emails
    from app.services.user_groups import creator_emails
    return await creator_emails(db)


def _row(label: str, value) -> str:
    if value in (None, ""):
        return ""
    text = html.escape(str(value)).replace("\n", "<br>")
    return (f"<tr><td style='padding:6px 10px;color:#555;vertical-align:top;white-space:nowrap'>{html.escape(label)}</td>"
            f"<td style='padding:6px 10px'>{text}</td></tr>")


def _block(title: str, value) -> str:
    if not value:
        return ""
    return (f"<h3 style='margin:18px 0 6px;font-size:15px'>{html.escape(title)}</h3>"
            f"<div style='background:#f7f7f9;border-radius:6px;padding:10px;white-space:pre-wrap'>{html.escape(value)}</div>")


def render_email(report: FeedbackReport, atts: list[FeedbackAttachment], link: str | None) -> str:
    diag = report.diagnostics or {}
    color = SEVERITY_COLOR.get(report.severity, "#1976d2")
    errors = diag.get("errors") or []
    api_errors = diag.get("api_errors") or []
    diag_html = ""
    if errors or api_errors:
        items = "".join(f"<li><code dir='ltr'>{html.escape(str(e.get('message', e))[:300])}</code></li>" for e in errors[-10:])
        items += "".join(
            f"<li><code dir='ltr'>{html.escape(str(e.get('method', '')))} {html.escape(str(e.get('url', '')))} → "
            f"{html.escape(str(e.get('status', '')))} {html.escape(str(e.get('detail', ''))[:200])}</code></li>"
            for e in api_errors[-10:])
        diag_html = f"<h3 style='margin:18px 0 6px;font-size:15px'>שגיאות אחרונות בדפדפן</h3><ul dir='ltr' style='text-align:left'>{items}</ul>"
    images = "".join(
        f"<div style='margin:10px 0'><div style='color:#555;font-size:12px'>{html.escape(a.filename)}</div>"
        f"<img src='cid:att{i}' style='max-width:100%;border:1px solid #ddd;border-radius:6px'></div>"
        for i, a in enumerate(atts))
    return f"""<html><body dir="rtl" style="font-family:Arial,sans-serif;color:#222;line-height:1.5">
<div style="max-width:760px;margin:0 auto;border:1px solid #e5e7eb;border-radius:10px;overflow:hidden">
  <div style="background:{color};color:#fff;padding:14px 18px">
    <img src="cid:panda" width="44" height="44" alt="" style="float:left;background:#fff;border-radius:50%;padding:3px">
    <div style="font-size:13px;opacity:.9">{html.escape(KIND_HE.get(report.kind, report.kind))} #{report.number} · חומרה: {html.escape(SEVERITY_HE.get(report.severity, report.severity))}</div>
    <div style="font-size:19px;font-weight:bold">{html.escape(report.title)}</div>
  </div>
  <div style="padding:16px 18px">
    <table style="border-collapse:collapse;font-size:14px">
      {_row('מדווח', f"{report.user_name or ''} <{report.user_email or ''}>")}
      {_row('עמוד', report.page_url)}
      {_row('כותרת העמוד', report.page_title)}
      {_row('גרסה', report.app_version)}
      {_row('דפדפן', report.user_agent)}
      {_row('מסך', diag.get('screen'))}
      {_row('זמן', report.created_at.strftime('%d/%m/%Y %H:%M UTC') if report.created_at else None)}
    </table>
    {_block('תיאור', report.description)}
    {_block('שלבים לשחזור', report.steps)}
    {_block('מה היה צפוי', report.expected)}
    {_block('מה קרה בפועל', report.actual)}
    {diag_html}
    {images}
    {f"<p style='margin-top:20px'><a href='{html.escape(link)}'>פתח את הדיווח בפורטל</a></p>" if link else ""}
  </div>
</div></body></html>"""


async def send_report_email(report_id, link: str | None):
    """Runs after the response (BackgroundTasks) with its own session; result goes to email_status."""
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        report = await db.get(FeedbackReport, report_id)
        if not report:
            return
        atts = (await db.execute(select(FeedbackAttachment).where(FeedbackAttachment.report_id == report_id)
                                 .order_by(FeedbackAttachment.created_at))).scalars().all()
        to = await recipients(db)
        if not to:
            report.email_status, report.email_error = "skipped", "אין נמענים (הגדרות דיווחים)"
            await db.commit()
            return
        try:
            smtp = await resolve_any_smtp(db)
        except SmtpNotConfigured as e:
            report.email_status, report.email_error = "skipped", str(e)
            await db.commit()
            return
        mail_atts = []
        for i, a in enumerate(atts):
            try:
                mail_atts.append(MailAttachment(a.filename, attachment_path(a).read_bytes(), a.mime_type, content_id=f"att{i}"))
            except OSError:
                log.warning("feedback %s: attachment %s missing on disk", report.number, a.id)
        if report.diagnostics:
            mail_atts.append(MailAttachment(f"diagnostics-{report.number}.json",
                                            json.dumps(report.diagnostics, ensure_ascii=False, indent=2).encode(), "application/json"))
        panda = panda_attachment()
        if panda:
            mail_atts.append(panda)
        subject = f"[{KIND_HE.get(report.kind, report.kind)} #{report.number}] {report.title}"
        ok, err = await send_html(smtp, to, subject, render_email(report, atts, link), mail_atts, reply_to=report.user_email)
        report.email_status = "sent" if ok else "failed"
        report.email_error = None if ok else err
        await db.commit()


def render_reporter_email(report: FeedbackReport, message: str, sender_name: str) -> str:
    """Closing e-mail to the technician who sent the report."""
    color = STATUS_COLOR.get(report.status, "#1976d2")
    quote = (report.description or "")[:600] + ("…" if len(report.description or "") > 600 else "")
    return f"""<html><body dir="rtl" style="font-family:Arial,sans-serif;color:#222;line-height:1.6">
<div style="max-width:640px;margin:0 auto;border:1px solid #e5e7eb;border-radius:10px;overflow:hidden">
  <div style="background:#fff4ee;padding:16px 18px;border-bottom:3px solid #D65A2A">
    <img src="cid:panda" width="56" height="56" alt="" style="float:left">
    <div style="font-size:13px;color:#8a4a2f">עדכון על {html.escape(KIND_HE.get(report.kind, report.kind))} #{report.number}</div>
    <div style="font-size:19px;font-weight:bold">{html.escape(report.title)}</div>
    <span style="display:inline-block;margin-top:6px;padding:2px 10px;border-radius:12px;background:{color};color:#fff;font-size:13px">
      {html.escape(STATUS_HE.get(report.status, report.status))}</span>
  </div>
  <div style="padding:16px 18px">
    <p>שלום {html.escape(report.user_name or '')},</p>
    <div style="white-space:pre-wrap">{html.escape(message)}</div>
    <p style="margin-top:18px">תודה על הדיווח!<br>{html.escape(sender_name)}</p>
    <div style="margin-top:22px;border-top:1px solid #eee;padding-top:10px;color:#666;font-size:13px">
      <div>הדיווח המקורי מ-{report.created_at.strftime('%d/%m/%Y') if report.created_at else ''}:</div>
      <div style="background:#f7f7f9;border-radius:6px;padding:8px;margin-top:4px;white-space:pre-wrap">{html.escape(quote)}</div>
    </div>
  </div>
</div></body></html>"""


REPORTER_MAX_FILES = 5            # «עדכון למדווח» with files (owner 2026-12-04)
REPORTER_MAX_TOTAL = 20 * 1024 * 1024


def reporter_files(uploads: list[tuple[str, bytes]]) -> list[MailAttachment]:
    """The files attached to «עדכון למדווח»: ≤ REPORTER_MAX_FILES, each checked like a file of a reply to a customer (the type by
    extension AND first bytes, never HTML / SVG / scripts, ≤ 10MB — `service_calls.files.check("reply")`), ≤ 20MB together.
    Never stored — they only go in the e-mail. Raises InvalidAttachment with the reason."""
    from app.services.service_calls import files as fl
    from app.services.service_calls.actions import ActionError
    if len(uploads) > REPORTER_MAX_FILES:
        raise InvalidAttachment(f"עד {REPORTER_MAX_FILES} קבצים")
    if sum(len(d) for _, d in uploads) > REPORTER_MAX_TOTAL:
        raise InvalidAttachment(f"הקבצים יחד גדולים מדי (עד {REPORTER_MAX_TOTAL // (1024 * 1024)}MB)")
    out = []
    for name, data in uploads:
        name = fl.clean_name(name)
        try:
            mime = fl.check("reply", name, data)
        except ActionError as e:
            raise InvalidAttachment(f"{name}: {e.message}")
        out.append(MailAttachment(name, data, mime.split(";")[0]))
    return out


async def send_reporter_email(db: AsyncSession, report: FeedbackReport, message: str, sender: User,
                              files: list[MailAttachment] | None = None) -> tuple[bool, str | None]:
    if not report.user_email:
        return False, "למדווח אין כתובת מייל"
    try:
        smtp = await resolve_any_smtp(db)
    except SmtpNotConfigured as e:
        return False, str(e)
    subject = f"עדכון: {KIND_HE.get(report.kind, report.kind)} #{report.number} — {STATUS_HE.get(report.status, report.status)}"
    panda = panda_attachment()
    return await send_html(smtp, [report.user_email], subject, render_reporter_email(report, message, sender.full_name or sender.username),
                           ([panda] if panda else []) + list(files or []), reply_to=sender.email)
