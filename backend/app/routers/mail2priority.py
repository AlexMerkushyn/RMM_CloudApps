"""
Mail2Priority API (docs/PROJECT_STATE.md §5.15, business rules docs/mail2priority/PLAN.md).

Ported from the standalone service (its /api/settings, /api/worker, /api/emails, /api/contacts,
/api/health) under /api/mail2priority. Permissions:
  mail2priority.journal  — read: panel, status, last run log, journal; write: run now, reset
                           counters, retry / company choice
  mail2priority.settings — read: settings (passwords never returned); write: save, auto-reply file,
                           test e-mail
  mail2priority.contacts — write: customer search, file check and import of contacts into Priority

Passes run in Celery (tasks/mail2priority_tasks.py); the worker state is in Redis (state.py).
The contact import runs in this API process like in the original (one import at a time,
plans kept in memory for PREVIEW_TTL); it bumps the PHONEBOOK generation so the worker reloads.
"""
import asyncio
import json
import logging
import secrets
import time
from datetime import date, datetime, timedelta, timezone

import redis
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.security import encrypt_password
from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.mail2priority import DEFAULT_ALLOWED_EXTENSIONS, Mail2PriorityEmail, Mail2PrioritySettings
from app.schemas.mail2priority import (
    AutoReplyTestIn, CheckOut, ChooseCustomerIn, ImapTestIn, ImportIn, PriorityTestIn, ProcessedEmailOut, SettingsIn,
    SettingsOut, SmtpTestIn, WorkerStatusOut,
)
from app.core.secret_guard import same_target, secret_for_test
from app.services.mail2priority import checks
from app.services.mail2priority import state
from app.services.mail2priority.auto_reply import DEFAULT_BODY as AUTOREPLY_DEFAULT_BODY
from app.services.mail2priority.auto_reply import DEFAULT_SUBJECT as AUTOREPLY_DEFAULT_SUBJECT
from app.services.mail2priority.auto_reply import MAX_ATTACHMENT_BYTES as AUTOREPLY_MAX_ATTACHMENT
from app.services.mail2priority.auto_reply import AutoReplyConfig, build_message, smtp_error_text
from app.services.mail2priority.auto_reply import send as smtp_send
from app.services.mail2priority.contact_import import (
    ImportFileError, ImportRow, execute_row, parse_workbook, plan_rows,
)
from app.services.mail2priority.mail_worker import smtp_config_from
from app.services.mail2priority.priority_client import PriorityAPIClient, PriorityError
from app.services.mail2priority.settings_store import (
    SettingsNotSaved, build_snapshot, get_or_create_settings, get_settings, snapshot_of,
)
from app.utils.audit_logger import log_audit_event

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mail2priority", tags=["mail2priority"])

journal_read = check_permission("mail2priority.journal", "read")
journal_write = check_permission("mail2priority.journal", "write")
settings_read = check_permission("mail2priority.settings", "read")
settings_write = check_permission("mail2priority.settings", "write")
contacts_write = check_permission("mail2priority.contacts", "write")

RETRYABLE_ACTIONS = {"no_client", "error", "not_found"}
MAX_ROWS = 5000
MAX_FILE_BYTES = 5 * 1024 * 1024
PREVIEW_TTL = 3600
SEARCH_LIMIT = 30


async def _snapshot(db: AsyncSession) -> dict:
    try:
        return await build_snapshot(db)
    except SettingsNotSaved:
        raise HTTPException(status_code=400, detail="ההגדרות לא נשמרו")


async def _redis(fn, *args):
    """State calls are blocking redis-py calls (shared with the Celery worker): run off the loop."""
    try:
        return await asyncio.to_thread(fn, *args)
    except redis.RedisError as exc:
        logger.error("Mail2Priority: Redis unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="שירות התורים (Redis) אינו זמין")


async def _start_worker_if_idle(db: AsyncSession) -> bool:
    """Starts a pass immediately (without waiting for the schedule) if the worker is idle."""
    from app.tasks.mail2priority_tasks import queue_run

    row = await get_settings(db)
    if row is None or not row.scanning_enabled or await asyncio.to_thread(state.is_running):
        return False    # paused: the record waits and is processed after «חדש סריקה»
    try:
        await asyncio.to_thread(queue_run)
    except Exception as exc:
        logger.error("Mail2Priority: could not queue a pass: %s", exc)
        return False
    return True


# ─── Settings ─────────────────────────────────────────────────────────────────
def _to_out(s: Mail2PrioritySettings | None) -> SettingsOut:
    """Settings for the panel: passwords and the auto-reply file content are not returned."""
    s = s or Mail2PrioritySettings(id=1)   # no row yet: defaults (GET has no side effects)
    return SettingsOut(
        priority_base_url=s.priority_base_url or "",
        priority_api_user=s.priority_api_user or "",
        priority_api_pass_is_set=bool(s.priority_api_pass_enc),
        imap_server=s.imap_server or "",
        imap_port=s.imap_port or 993,
        imap_email=s.imap_email or "",
        imap_password_is_set=bool(s.imap_password_enc),
        imap_folder=s.imap_folder or "INBOX",
        scan_since=s.scan_since or (None if s.updated_at else date.today()),
        poll_interval_seconds=s.poll_interval_seconds or 60,
        is_mock_mode=True if s.is_mock_mode is None else s.is_mock_mode,
        attachments_restrict_enabled=bool(s.attachments_restrict_enabled),
        attachments_allowed_ext=s.attachments_allowed_ext or DEFAULT_ALLOWED_EXTENSIONS,
        attachments_max_mb=s.attachments_max_mb or 5,
        autoreply_enabled=bool(s.autoreply_enabled),
        autoreply_from_name=s.autoreply_from_name or "",
        autoreply_subject=s.autoreply_subject or AUTOREPLY_DEFAULT_SUBJECT,
        autoreply_body=s.autoreply_body or AUTOREPLY_DEFAULT_BODY,
        autoreply_daily_limit=3 if s.autoreply_daily_limit is None else s.autoreply_daily_limit,
        autoreply_attachment_name=s.autoreply_attachment_name,
        autoreply_attachment_size=len(s.autoreply_attachment_data or b""),
        smtp_server=s.smtp_server or "",
        smtp_port=s.smtp_port or 587,
        smtp_security=s.smtp_security or "starttls",
        smtp_user=s.smtp_user or "",
        smtp_password_is_set=bool(s.smtp_password_enc),
        ignored_senders=s.ignored_senders or "",
    )


@router.get("/settings", response_model=SettingsOut)
async def read_settings(db: AsyncSession = Depends(get_db), _user=Depends(settings_read)):
    return _to_out(await get_settings(db))


@router.post("/settings", response_model=SettingsOut)
async def save_settings(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db),
                        user=Depends(settings_write)):
    """Empty password = keep the stored one; passwords are encrypted with the portal key."""
    s = await get_or_create_settings(db)
    old_interval = s.poll_interval_seconds
    changed_passwords = []

    if body.priority_base_url is not None:
        s.priority_base_url = body.priority_base_url
    if body.priority_api_user is not None:
        s.priority_api_user = body.priority_api_user
    if body.priority_api_pass:
        s.priority_api_pass_enc = encrypt_password(body.priority_api_pass)
        changed_passwords.append("priority")

    s.imap_server = body.imap_server
    s.imap_port = body.imap_port
    s.imap_email = body.imap_email
    s.imap_folder = body.imap_folder
    s.scan_since = body.scan_since or s.scan_since or date.today()
    if body.imap_password:
        s.imap_password_enc = encrypt_password(body.imap_password)
        changed_passwords.append("imap")

    s.poll_interval_seconds = body.poll_interval_seconds
    if body.ignored_senders is not None:
        s.ignored_senders = body.ignored_senders
    if body.is_mock_mode is not None:
        s.is_mock_mode = body.is_mock_mode
    s.attachments_restrict_enabled = body.attachments_restrict_enabled
    s.attachments_max_mb = body.attachments_max_mb

    s.autoreply_enabled = body.autoreply_enabled
    s.autoreply_from_name = body.autoreply_from_name.strip()
    s.autoreply_daily_limit = body.autoreply_daily_limit
    if body.autoreply_subject.strip():
        s.autoreply_subject = body.autoreply_subject.strip()
    if body.autoreply_body.strip():
        s.autoreply_body = body.autoreply_body
    s.smtp_server = body.smtp_server.strip()
    s.smtp_port = body.smtp_port
    s.smtp_security = body.smtp_security
    s.smtp_user = body.smtp_user.strip()
    if body.smtp_password:
        s.smtp_password_enc = encrypt_password(body.smtp_password)
        changed_passwords.append("smtp")
    if body.attachments_allowed_ext:
        s.attachments_allowed_ext = body.attachments_allowed_ext

    s.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await db.commit()
    await db.refresh(s)
    if old_interval != s.poll_interval_seconds:
        await asyncio.to_thread(state.reschedule, s.poll_interval_seconds)
    logger.info("Mail2Priority settings saved: imap=%s, mock=%s, interval=%ds",
                s.imap_email, s.is_mock_mode, s.poll_interval_seconds)
    await log_audit_event(
        user_id=user.id, user_name=user.username, action="M2P_SETTINGS_UPDATE", module="mail2priority.settings",
        status=200, ip_address=client_ip(request),
        details={"imap_email": s.imap_email, "priority_base_url": s.priority_base_url, "mock": s.is_mock_mode,
                 "interval": s.poll_interval_seconds, "passwords_changed": changed_passwords},
    )
    return _to_out(s)


@router.post("/settings/autoreply/attachment", response_model=SettingsOut)
async def upload_autoreply_attachment(file: UploadFile = File(...), db: AsyncSession = Depends(get_db),
                                      _user=Depends(settings_write)):
    """File attached to every auto-reply (only one; a new one replaces the old)."""
    data = await file.read(AUTOREPLY_MAX_ATTACHMENT + 1)
    if len(data) > AUTOREPLY_MAX_ATTACHMENT:
        raise HTTPException(400, "הקובץ גדול מ-5MB")
    if not data:
        raise HTTPException(400, "הקובץ ריק")
    s = await get_or_create_settings(db)
    s.autoreply_attachment_name = (file.filename or "attachment").replace("\\", "/").split("/")[-1][:200]
    s.autoreply_attachment_data = data
    await db.commit()
    await db.refresh(s)
    logger.info("Mail2Priority auto-reply file uploaded: %s (%d bytes)", s.autoreply_attachment_name, len(data))
    return _to_out(s)


@router.delete("/settings/autoreply/attachment", response_model=SettingsOut)
async def delete_autoreply_attachment(db: AsyncSession = Depends(get_db), _user=Depends(settings_write)):
    s = await get_or_create_settings(db)
    s.autoreply_attachment_name = None
    s.autoreply_attachment_data = None
    await db.commit()
    await db.refresh(s)
    return _to_out(s)


@router.post("/settings/autoreply/test")
async def send_autoreply_test(body: AutoReplyTestIn, db: AsyncSession = Depends(get_db),
                              _user=Depends(settings_write)):
    """Sends a sample auto-reply (SAVED settings) to the given address; works in MOCK mode too."""
    to = body.to.strip()
    if "@" not in to:
        raise HTTPException(400, "כתובת דוא\"ל לא תקינה")
    snapshot = await _snapshot(db)
    if not snapshot["imap_email"] or not (snapshot.get("smtp_server") or snapshot["imap_server"]):
        raise HTTPException(400, "יש לשמור קודם את הגדרות תיבת הדואר / SMTP")
    cfg = AutoReplyConfig(
        subject=snapshot["autoreply_subject"] or AUTOREPLY_DEFAULT_SUBJECT,
        body=snapshot["autoreply_body"] or AUTOREPLY_DEFAULT_BODY,
        smtp=smtp_config_from(snapshot),
        attachment_name=snapshot["autoreply_attachment_name"],
        attachment_data=snapshot["autoreply_attachment_data"],
    )
    values = {"ticket": "SC00000000", "name": "ישראל ישראלי", "subject": "בדיקת מענה אוטומטי",
              "customer": "לקוח לדוגמה", "email": to}
    msg = build_message(cfg, to, values, None, None)
    msg.replace_header("Subject", "[בדיקה] " + msg["Subject"])
    try:
        await run_in_threadpool(smtp_send, cfg.smtp, msg)
    except Exception as exc:
        logger.warning("Mail2Priority test auto-reply not sent: %s", exc)
        raise HTTPException(502, smtp_error_text(exc))
    logger.info("Mail2Priority test auto-reply sent to %s", to)
    return {"status": "sent", "to": to}


# ─── Connection tests (a button next to each settings section) ───────────────
async def _stored(db: AsyncSession) -> dict:
    row = await get_settings(db)
    return snapshot_of(row) if row else {}


@router.post("/settings/test/priority", response_model=CheckOut)
async def test_priority(body: PriorityTestIn, db: AsyncSession = Depends(get_db), _user=Depends(settings_write)):
    """Read-only requests to PHONEBOOK / CUSTOMERS / DOCUMENTS_Q with the typed values (also in MOCK mode)."""
    stored = await _stored(db)
    url = body.priority_base_url.strip()
    if url and not url.endswith("/"):
        url += "/"
    user = body.priority_api_user.strip()
    pw = secret_for_test(body.priority_api_pass, stored.get("priority_api_pass"),
                         same_target([url, user], [stored.get("priority_base_url"), stored.get("priority_api_user")]))
    return await run_in_threadpool(checks.check_priority, url, user, pw)


@router.post("/settings/test/imap", response_model=CheckOut)
async def test_imap(body: ImapTestIn, db: AsyncSession = Depends(get_db), _user=Depends(settings_write)):
    """Login, the scanned folder, how many emails the scan date covers; nothing is changed in the mailbox."""
    stored = await _stored(db)
    pw = secret_for_test(body.imap_password, stored.get("imap_password"),
                         same_target([body.imap_server, body.imap_port, body.imap_email],
                                     [stored.get("imap_server"), stored.get("imap_port"), stored.get("imap_email")]))
    return await run_in_threadpool(
        checks.check_imap, body.imap_server.strip(), body.imap_port, body.imap_email.strip(),
        pw, body.imap_folder.strip() or "INBOX", body.scan_since)


@router.post("/settings/test/smtp", response_model=CheckOut)
async def test_smtp(body: SmtpTestIn, db: AsyncSession = Depends(get_db), _user=Depends(settings_write)):
    """Connect + STARTTLS + login of the auto-reply server (empty = IMAP values); no email is sent."""
    stored = await _stored(db)
    imap_pw = secret_for_test(body.imap_password, stored.get("imap_password"),
                              same_target([body.imap_server, body.imap_port, body.imap_email],
                                          [stored.get("imap_server"), stored.get("imap_port"), stored.get("imap_email")]))
    smtp_same = same_target([body.smtp_server, body.smtp_port, body.smtp_user],
                            [stored.get("smtp_server"), stored.get("smtp_port"), stored.get("smtp_user")])
    snapshot = {
        "imap_server": body.imap_server.strip(), "imap_email": body.imap_email.strip(),
        "imap_password": imap_pw,
        "smtp_server": body.smtp_server.strip(), "smtp_port": body.smtp_port, "smtp_security": body.smtp_security,
        "smtp_user": body.smtp_user.strip(), "smtp_password": secret_for_test(body.smtp_password, stored.get("smtp_password"), smtp_same),
        "autoreply_from_name": body.autoreply_from_name,
    }
    return await run_in_threadpool(checks.check_smtp, smtp_config_from(snapshot))


# ─── Worker ───────────────────────────────────────────────────────────────────
@router.get("/worker/status", response_model=WorkerStatusOut)
async def worker_status(db: AsyncSession = Depends(get_db), _user=Depends(journal_read)):
    data = await asyncio.to_thread(state.get_state)
    s = await get_settings(db)
    if s is None:
        return WorkerStatusOut(**data)
    return WorkerStatusOut(**data, is_mock_mode=s.is_mock_mode, scanning_enabled=s.scanning_enabled,
                           scanning_paused_at=s.scanning_paused_at, scanning_paused_by=s.scanning_paused_by)


@router.post("/worker/run")
async def run_worker_now(db: AsyncSession = Depends(get_db), _user=Depends(journal_write)):
    """Runs a pass without waiting for the schedule; progress via /worker/status."""
    from app.tasks.mail2priority_tasks import queue_run

    if await _redis(state.is_running):
        return {"message": "הסוכן כבר פועל", "status": "already_running"}
    await _snapshot(db)   # 400 when the settings were never saved
    if not (await get_settings(db)).scanning_enabled:
        raise HTTPException(status_code=409, detail="הסריקה מושהית — יש לחדש את הסריקה קודם")
    try:
        await asyncio.to_thread(queue_run)
    except Exception as exc:
        logger.error("Mail2Priority: could not queue a pass: %s", exc)
        raise HTTPException(status_code=503, detail="שירות התורים (Redis) אינו זמין")
    logger.info("Mail2Priority worker started manually via API")
    return {"message": "הסוכן הופעל", "status": "started"}


@router.post("/worker/pause", response_model=WorkerStatusOut)
async def pause_scanning(request: Request, db: AsyncSession = Depends(get_db), user=Depends(journal_write)):
    """Stops scanning: no scheduled or manual passes; a running pass stops before its next email."""
    s = await get_or_create_settings(db)
    if s.scanning_enabled:
        s.scanning_enabled = False
        s.scanning_paused_at = datetime.now(timezone.utc).replace(tzinfo=None)
        s.scanning_paused_by = user.username
        await db.commit()
        await log_audit_event(user_id=user.id, user_name=user.username, action="M2P_SCANNING_PAUSE",
                              module="mail2priority.journal", status=200, ip_address=client_ip(request))
        logger.info("Mail2Priority scanning paused by %s", user.username)
    await _redis(state.request_stop)
    return await worker_status(db)


@router.post("/worker/resume", response_model=WorkerStatusOut)
async def resume_scanning(request: Request, db: AsyncSession = Depends(get_db), user=Depends(journal_write)):
    """Resumes scanning; the next scheduled pass runs one interval from now."""
    s = await get_or_create_settings(db)
    await _redis(state.clear_stop)
    if not s.scanning_enabled:
        s.scanning_enabled = True
        s.scanning_paused_at = None
        s.scanning_paused_by = None
        await db.commit()
        await asyncio.to_thread(state.reschedule, s.poll_interval_seconds)
        await log_audit_event(user_id=user.id, user_name=user.username, action="M2P_SCANNING_RESUME",
                              module="mail2priority.journal", status=200, ip_address=client_ip(request))
        logger.info("Mail2Priority scanning resumed by %s", user.username)
    return await worker_status(db)


@router.post("/worker/reset-stats")
async def reset_stats(_user=Depends(journal_write)):
    await _redis(state.reset_stats)
    return {"message": "הסטטיסטיקה אופסה"}


@router.get("/worker/schedule")
async def worker_schedule(db: AsyncSession = Depends(get_db), _user=Depends(journal_read)):
    next_run, interval = await asyncio.to_thread(state.get_schedule)
    s = await get_settings(db)
    # paused scanning: beat does not advance the plan — no «next run» (a stale time made the panel re-ask
    # endlessly, 2026-10-07); `paused` lets the panel say so
    paused = bool(s and not s.scanning_enabled)
    return {"interval_seconds": (s.poll_interval_seconds if s else None) or interval,
            "next_run_at": next_run.isoformat() if next_run and s and not paused else None, "paused": paused}


@router.get("/health")
async def health(_user=Depends(journal_read)):
    next_run, _ = await asyncio.to_thread(state.get_schedule)
    now = datetime.now(timezone.utc)
    return {
        "status": "ok",
        "worker_running": await asyncio.to_thread(state.is_running),
        # beat advances the plan on every due tick: a plan far in the past means beat is not running
        "scheduler_running": bool(next_run and now - next_run < timedelta(seconds=60)),
    }


# ─── Journal of processed emails ──────────────────────────────────────────────
@router.get("/emails", response_model=list[ProcessedEmailOut])
async def list_emails(days: int = Query(7, ge=1, le=365), db: AsyncSession = Depends(get_db),
                      _user=Depends(journal_read)):
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
    result = await db.execute(
        select(Mail2PriorityEmail)
        .where(Mail2PriorityEmail.action.is_distinct_from("skipped"), Mail2PriorityEmail.updated_at >= since)
        .order_by(Mail2PriorityEmail.updated_at.desc())
        .limit(MAX_ROWS)
    )
    return list(result.scalars())


async def _get_done_record(db: AsyncSession, email_id: int) -> Mail2PriorityEmail:
    rec = await db.get(Mail2PriorityEmail, email_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="הרשומה לא נמצאה")
    if rec.status != "done":
        raise HTTPException(status_code=400, detail="המייל כבר בטיפול")
    return rec


def _requeue(rec: Mail2PriorityEmail, note: str) -> None:
    rec.status, rec.action, rec.attempts, rec.error = "pending", None, 0, note


@router.post("/emails/{email_id}/retry", response_model=ProcessedEmailOut)
async def retry_email(email_id: int, db: AsyncSession = Depends(get_db), _user=Depends(journal_write)):
    rec = await _get_done_record(db, email_id)
    # Many Companies without a company list (records before v8) — retry so the list gets saved
    legacy_many = rec.action == "many_companies" and not rec.candidates
    if rec.action not in RETRYABLE_ACTIONS and not legacy_many:
        raise HTTPException(status_code=400, detail="אפשר לנסות שוב רק מייל שנדחה")
    _requeue(rec, "נשלח לעיבוד חוזר")
    rec.chosen_custname = None
    await db.commit()
    await db.refresh(rec)
    await _start_worker_if_idle(db)
    return rec


@router.post("/emails/{email_id}/choose", response_model=ProcessedEmailOut)
async def choose_customer(email_id: int, body: ChooseCustomerIn, db: AsyncSession = Depends(get_db),
                          _user=Depends(journal_write)):
    rec = await _get_done_record(db, email_id)
    if rec.action != "many_companies":
        raise HTTPException(status_code=400, detail="בחירת לקוח אפשרית רק למייל Many Companies")
    candidates = json.loads(rec.candidates) if rec.candidates else []
    chosen = next((c for c in candidates if c.get("custname") == body.custname), None)
    if chosen is None:
        raise HTTPException(status_code=400, detail="הלקוח שנבחר אינו ברשימת ההתאמות")
    _requeue(rec, f"נבחר לקוח {chosen['custname']} {chosen.get('custdes') or ''} — ממתין לפתיחת קריאה".strip())
    rec.chosen_custname = chosen["custname"]
    await db.commit()
    await db.refresh(rec)
    await _start_worker_if_idle(db)
    return rec


# ─── Contact import from Excel ────────────────────────────────────────────────
_previews: dict[str, dict] = {}
_tasks: set[asyncio.Task] = set()
import_state: dict = {
    "running": False, "custname": None, "custdes": None, "filename": None,
    "total": 0, "done": 0, "started_at": None, "finished_at": None, "rows": [], "mock": False,
}


def _client(snapshot: dict) -> PriorityAPIClient:
    from app.services.priority_sync.port import counter
    client = PriorityAPIClient(
        base_url=snapshot["priority_base_url"],
        username=snapshot["priority_api_user"],
        password=snapshot["priority_api_pass"],
        is_mock=snapshot["is_mock_mode"],
    )
    client.on_call = counter("m2p")
    return client


def _counts(rows: list[ImportRow], attr: str) -> dict:
    counts: dict[str, int] = {}
    for row in rows:
        key = getattr(row, attr) or "pending"
        counts[key] = counts.get(key, 0) + 1
    counts["other_companies"] = sum(1 for r in rows if r.other_companies)
    return counts


@router.get("/contacts/customers")
async def search_customers(q: str = Query("", max_length=60), db: AsyncSession = Depends(get_db),
                           _user=Depends(contacts_write)) -> list[dict]:
    q = q.strip().lower()
    if not q:
        return []
    client = _client(await _snapshot(db))
    try:
        customers = await run_in_threadpool(client.list_customers)
    except PriorityError as exc:
        raise HTTPException(502, f"Priority: {exc}")
    finally:
        client.close()
    exact = [c for c in customers if c["custname"].lower() == q]
    rest = [c for c in customers if c not in exact and (q in c["custname"].lower() or q in c["custdes"].lower())]
    return (exact + rest)[:SEARCH_LIMIT]


@router.post("/contacts/preview")
async def preview_contacts(custname: str = Form(...), file: UploadFile = File(...),
                           db: AsyncSession = Depends(get_db), _user=Depends(contacts_write)) -> dict:
    """File + customer → parsing and a per-row plan (writes nothing to Priority)."""
    custname = custname.strip()
    data = await file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(400, "הקובץ גדול מ-5MB")
    try:
        rows, ignored = await run_in_threadpool(parse_workbook, data)
    except ImportFileError as exc:
        raise HTTPException(400, str(exc))
    if not rows:
        raise HTTPException(400, "לא נמצאו אנשי קשר בקובץ")

    client = _client(await _snapshot(db))

    def build() -> dict | None:
        customer = client.get_customer(custname)
        if customer is None:
            return None
        plan_rows(rows, custname, client.company_contacts(custname), client.contacts_by_email())
        return customer

    try:
        customer = await run_in_threadpool(build)
    except PriorityError as exc:
        raise HTTPException(502, f"Priority: {exc}")
    finally:
        client.close()
    if customer is None:
        raise HTTPException(404, f"הלקוח {custname} לא נמצא ב-Priority")

    now = time.monotonic()
    for token in [t for t, p in _previews.items() if now - p["created"] > PREVIEW_TTL]:
        _previews.pop(token, None)
    token = secrets.token_urlsafe(16)
    _previews[token] = {"created": now, "customer": customer, "rows": rows, "filename": file.filename}
    logger.info("Mail2Priority contact import: checked file %s for customer %s, %d rows",
                file.filename, custname, len(rows))
    return {
        "token": token,
        "customer": customer,
        "filename": file.filename,
        "ignored_columns": ignored,
        "counts": _counts(rows, "action"),
        "rows": [r.summary() for r in rows],
    }


def _run_import(snapshot: dict, custname: str, rows: list[ImportRow]) -> None:
    client = _client(snapshot)
    try:
        for row in rows:
            try:
                execute_row(client, custname, row)
            except Exception as exc:     # a single row must not abort the whole import
                logger.error("Mail2Priority contact import, row %d: %s", row.row_no, exc, exc_info=True)
                row.status, row.message = "error", f"שגיאה לא צפויה: {exc}"
            import_state["done"] += 1
        client.invalidate_contacts_cache()
        state.bump_phonebook()           # the Celery worker has its own PHONEBOOK cache
    finally:
        client.close()


async def _import_task(snapshot: dict, custname: str, rows: list[ImportRow]) -> None:
    try:
        await asyncio.get_running_loop().run_in_executor(None, _run_import, snapshot, custname, rows)
    finally:
        import_state["running"] = False
        import_state["finished_at"] = datetime.now(timezone.utc).isoformat()
        logger.info("Mail2Priority contact import for customer %s finished: %s", custname, _counts(rows, "status"))


@router.post("/contacts/import")
async def start_import(body: ImportIn, request: Request, db: AsyncSession = Depends(get_db),
                       user=Depends(contacts_write)) -> dict:
    """Executes the reviewed plan in the background."""
    if import_state["running"]:
        raise HTTPException(409, "ייבוא אחר כבר מתבצע")
    plan = _previews.pop(body.token, None)
    if plan is None:
        raise HTTPException(410, "הבדיקה פגה — יש לטעון את הקובץ מחדש")
    snapshot = await _snapshot(db)
    customer, rows = plan["customer"], plan["rows"]
    import_state.update(
        running=True, custname=customer["custname"], custdes=customer["custdes"], filename=plan["filename"],
        total=len(rows), done=0, started_at=datetime.now(timezone.utc).isoformat(), finished_at=None, rows=rows,
        mock=snapshot["is_mock_mode"],
    )
    _tasks.add(task := asyncio.create_task(_import_task(snapshot, customer["custname"], rows)))
    task.add_done_callback(_tasks.discard)
    await log_audit_event(
        user_id=user.id, user_name=user.username, action="M2P_CONTACTS_IMPORT", module="mail2priority.contacts",
        status=200, ip_address=client_ip(request),
        details={"custname": customer["custname"], "filename": plan["filename"], "rows": len(rows),
                 "mock": snapshot["is_mock_mode"]},
    )
    return {"status": "started", "total": len(rows)}


@router.get("/contacts/import/status")
async def import_status(_user=Depends(contacts_write)) -> dict:
    rows: list[ImportRow] = import_state["rows"]
    return {
        **{k: v for k, v in import_state.items() if k != "rows"},
        "counts": _counts(rows, "status") if rows else {},
        "rows": [r.summary() for r in rows] if not import_state["running"] else [],
    }
