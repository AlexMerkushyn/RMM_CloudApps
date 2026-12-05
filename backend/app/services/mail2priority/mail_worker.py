"""
app/services/mail2priority/mail_worker.py — worker that processes incoming emails.

Business rules: docs/PLAN.md. In short:

  ┌──────────────────────────────────────┬──────────────────────────────────────────┐
  │ Situation                            │ Action                                   │
  ├──────────────────────────────────────┼──────────────────────────────────────────┤
  │ Message-ID already processed         │ skip                                     │
  │ SCxxxxxxxx in subject, ticket found  │ APPEND text + attachments, → 'Priority'  │
  │ SCxxxxxxxx in subject, no ticket     │ [Error], INBOX                           │
  │ Form (Wix / שידורית)                 │ client by form email, otherwise by phone │
  │ שידורית form rejected                │ [Shidurit], INBOX                        │
  │ Sender not found in PHONEBOOK        │ [No client], INBOX                       │
  │ Email belongs to several clients     │ [Many Companies], INBOX → tech chooses   │
  │ Pending email vanished from folder   │ not_found (in the journal)               │
  │ Single client                        │ ticket + files, [SC...], → 'Priority'    │
  │ Transient Priority error             │ retry next cycle (up to 5 times)         │
  │ Priority business error (4xx)        │ [Error], INBOX                           │
  └──────────────────────────────────────┴──────────────────────────────────────────┘

ALL emails in the folder (read ones too) received since the scan_since date are scanned.
To avoid walking the whole mailbox every cycle, UIDs of already processed emails are kept in processed_emails:
only headers of new UIDs are downloaded, and bodies only for emails that actually need processing.

imap_tools is synchronous, so the whole cycle is synchronous. It runs in a Celery task
(app/tasks/mail2priority_tasks.py) on a sync view of the portal's async session
(AsyncSession.run_sync); one pass at a time is guaranteed by a Redis lock (state.py).
EXPUNGE is called once at the end of the session.
"""
import base64
import hashlib
import json
import logging
import mimetypes
import re
from datetime import date, datetime, timedelta, timezone

from imap_tools import AND, MailBox, MailBoxStartTls, MailMessage
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.mail2priority import Mail2PriorityEmail as ProcessedEmail
from app.models.mail2priority import Mail2PrioritySettings as IntegrationSettings
from app.services.mail2priority.form_parser import SOURCE_SHIDURIT, FormSubmission, form_subject, form_ticket_body, parse_form
from app.services.mail2priority.imap_rewriter import PRIORITY_FOLDER, has_service_prefix, mark_as_seen, rewrite_subject
from app.services.mail2priority.priority_client import (
    Attachment,
    Contact,
    PriorityAPIClient,
    PriorityError,
    TicketPayload,
)
from app.services.mail2priority.auto_reply import AutoReplyConfig, SmtpConfig, build_message, skip_reason, smtp_error_text, take_reply_slot, DEFAULT_DAILY_LIMIT
from app.services.mail2priority.auto_reply import send as smtp_send
from app.services.mail2priority.body_extractor import (
    TZ, extract_body_text, extract_thread_text, format_ticket_entry, received_at, with_thread,
)
from app.services.mail2priority.ignore import is_ignored, thread_ids

logger = logging.getLogger(__name__)

TICKET_PATTERN = re.compile(r"SC\d{8}", re.IGNORECASE)

PREFIX_NO_CLIENT = "[No client]"
PREFIX_MANY_COMPANIES = "[Many Companies]"
PREFIX_ERROR = "[Error]"
FOUND_BY_HE = {"email": 'דוא"ל', "phone": "טלפון", "email + phone": 'דוא"ל + טלפון'}
FORM_SOURCE_HE = {"wix": "אתר (Wix)", "shidurit": "שידורית"}
PREFIX_SHIDURIT = "[Shidurit]"   # any rejection of a שידורית call-center form

MAX_ATTEMPTS = 5
DEFAULT_MAX_ATTACHMENT_MB = 5          # default; configurable in settings (attachments_max_mb)
MAX_ATTACHMENT_BYTES = DEFAULT_MAX_ATTACHMENT_MB * 1024 * 1024
# Inline images smaller than this are logos and signature icons; they are not attached
MIN_INLINE_IMAGE_BYTES = 15 * 1024

# Statuses where the Priority step is already done (ticket_created comes from version 3)
PRIORITY_DONE_STATUSES = ("priority_done", "ticket_created")

HEADER_CHUNK = 200
BODY_CHUNK = 10        # full messages (with attachments) held in memory at once — security audit 2026-11-06, 2-L5

# Outcomes of processing a single email
OK, RETRY, FAILED, SKIPPED = "ok", "retry", "failed", "skipped"


# ─── Email parsing ────────────────────────────────────────────────────────────
def extract_ticket_number(subject: str) -> str | None:
    match = TICKET_PATTERN.search(subject or "")
    return match.group(0).upper() if match else None


def message_key(msg: MailMessage) -> str:
    """Message-ID, or if missing, a stable hash of From+Date+Subject."""
    mid = (msg.obj.get("Message-ID") or "").strip()
    if mid:
        return mid[:512]
    raw = f"{msg.from_}|{msg.date_str}|{msg.subject}".encode("utf-8", "replace")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _norm_cid(value: str | None) -> str:
    return (value or "").strip().strip("<>").lower()


def is_body_part(att, body_cids: set[str]) -> bool:
    """
    Part of the email body rather than an attached file: signature image, image pasted into the text,
    HTML body with a Content-ID. Such parts are not attached to the ticket.
    """
    mime = (att.content_type or "").lower()
    cid = _norm_cid(att.content_id)
    if cid and cid in body_cids:
        return True                     # <img src="cid:..."> in HTML: shown inside the email
    if att.content_disposition == "inline" and cid:
        return True                     # inline part (Outlook: signature image001.jpg)
    if not att.filename and mime.startswith("text/"):
        return True                     # email body that Exchange tagged with a Content-ID
    if (mime.startswith("image/") and att.content_disposition != "attachment"
            and len(att.payload) < MIN_INLINE_IMAGE_BYTES):
        return True                     # logos and icons without an explicit "attachment" mark
    return False


def file_extension(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def parse_allowed_extensions(value: str | None) -> list[str]:
    """'pdf, .DOCX; *.jpg' → ['pdf', 'docx', 'jpg'] (no duplicates, order preserved)."""
    result: list[str] = []
    for token in re.split(r"[\s,;]+", value or ""):
        token = token.strip().lower().lstrip("*").lstrip(".")
        if re.fullmatch(r"[a-z0-9]{1,10}", token) and token not in result:
            result.append(token)
    return result


_CID_RE = re.compile(r"""cid:([^"'\s>)]+)""", re.I)


def collect_attachments(
    msg: MailMessage, log: list[str], allowed_ext: set[str] | None = None, notes: list[str] | None = None,
    max_bytes: int = MAX_ATTACHMENT_BYTES,
) -> list[Attachment]:
    """
    Files attached to the email. Body parts (signature, inline images) are skipped silently.
    allowed_ext: if set, only files with these extensions are attached;
    max_bytes: maximum size of a single file.
    Skipped files go into log and notes (the journal note).
    """
    notes = notes if notes is not None else []
    body_cids = {_norm_cid(c) for c in _CID_RE.findall(msg.html or "")}
    result = []
    for att in msg.attachments:
        if not att.payload or is_body_part(att, body_cids):
            continue
        name = att.filename or "attachment"
        ext = file_extension(name)
        if allowed_ext is not None and ext not in allowed_ext:
            shown = f".{ext}" if ext else "(ללא סיומת)"
            log.append(f"  🚫 הקובץ {name} לא צורף: הסיומת {shown} אינה ברשימת המותרות")
            notes.append(f"הקובץ {name} לא צורף — סיומת לא מותרת")
            continue
        if len(att.payload) > max_bytes:
            limit = f"{max_bytes / 1024 / 1024:g} MB"
            size = f"{len(att.payload) / 1024 / 1024:.1f} MB"
            log.append(f"  ⚠️ הקובץ {name} לא צורף: גודלו {size} — מעל המותר ({limit})")
            notes.append(f"הקובץ {name} לא צורף — {size}, מעל {limit}")
            continue
        mime = (att.content_type or "application/octet-stream").lower()
        if mime == "application/octet-stream":
            # Priority detects the file type by MIME: substitute the type by extension when known
            mime = mimetypes.guess_type(name)[0] or mime
        b64 = base64.b64encode(att.payload).decode("ascii")
        result.append(Attachment(name, mime, f"data:{mime};base64,{b64}", len(att.payload)))
    return result


def build_ticket_text(msg: MailMessage, subject: str, contact_name: str, thread: bool = False) -> str:
    """
    Ticket log entry in the portal format:
    ---- Contact name DD/MM/YYYY HH:MM:SS ---- / email body without quotes and signature / ____
    `thread` (a new ticket, owner 2026-12-04): the quoted earlier correspondence goes under the new text — a reply to an existing
    ticket stays the new text only (the earlier messages are in the ticket already).
    """
    body = extract_body_text(msg.html, msg.text, subject)
    if thread:
        body = with_thread(body, extract_thread_text(msg.html, msg.text, subject))
    return format_ticket_entry(contact_name, received_at(msg.obj, msg.date), body)


def pick_contact(contacts: list[Contact], name_hint: str = "") -> Contact:
    """Among one client's contacts, picks the one whose name matches the name from the form."""
    hint = (name_hint or "").strip()
    if hint:
        for c in contacts:
            if hint in c.name or (c.name and c.name in hint):
                return c
    return contacts[0]


def company_candidates(contacts: list[Contact], name_hint: str = "") -> list[dict]:
    """List of matched companies for manual selection: one entry per CUSTNAME."""
    by_cust: dict[str, list[Contact]] = {}
    for c in contacts:
        by_cust.setdefault(c.custname, []).append(c)
    return [
        {"custname": cust, "custdes": group[0].custdes, "contact": pick_contact(group, name_hint).name}
        for cust, group in sorted(by_cust.items())
    ]


def sender_display_name(msg: MailMessage) -> str:
    v = msg.from_values
    return (v.name or v.email) if v else (msg.from_ or "")


# ─── Processing a single email ───────────────────────────────────────────────
class MessageProcessor:
    def __init__(
        self, mailbox, client: PriorityAPIClient, db: Session, imap_folder: str, log: list[str],
        uidvalidity: int | None = None, allowed_ext: set[str] | None = None,
        max_attachment_bytes: int = MAX_ATTACHMENT_BYTES,
        auto_reply: AutoReplyConfig | None = None, own_email: str = "", ignored: list[str] | None = None,
    ):
        self.mailbox = mailbox
        self.client = client
        self.db = db
        self.imap_folder = imap_folder
        self.uidvalidity = uidvalidity
        self.log = log
        self.allowed_ext = allowed_ext              # None: no extension restrictions
        self.max_attachment_bytes = max_attachment_bytes
        self.auto_reply = auto_reply                # None: auto-reply disabled
        self.own_email = own_email
        self.ignored = ignored or []                # «שולחים שהמערכת מתעלמת מהם» (owner 2026-11-28, ignore.py)
        self._prefix_override: str | None = None   # [Shidurit] for שידורית form rejections

    def _record(self, key: str, msg: MailMessage, subject: str) -> ProcessedEmail:
        rec = self.db.scalar(select(ProcessedEmail).where(ProcessedEmail.message_id == key))
        if rec is None:
            rec = ProcessedEmail(message_id=key, sender=msg.from_ or "", subject=subject, attempts=0)
            self.db.add(rec)
        rec.folder, rec.uidvalidity = self.imap_folder, self.uidvalidity
        rec.uid = int(msg.uid) if str(msg.uid).isdigit() else None
        self.db.commit()
        return rec

    def _save(self, rec: ProcessedEmail, **fields) -> None:
        for k, v in fields.items():
            setattr(rec, k, v)
        self.db.commit()

    def _reject(
        self, rec: ProcessedEmail, uid: str, raw: bytes, prefix: str, action: str, reason: str,
        candidates: list[dict] | None = None,
    ) -> str:
        """The email stays in INBOX with a prefix in the subject."""
        self._save(rec, candidates=json.dumps(candidates, ensure_ascii=False) if candidates else None)
        prefix = self._prefix_override or prefix
        self.log.append(f"  🚫 {prefix} {reason}")
        ok, info = rewrite_subject(self.mailbox, uid, prefix, raw, self.imap_folder)
        if not ok:
            self.log.append(f"  ⚠️ {info}")
            return self._fail_attempt(rec, uid, f"IMAP: {info}", final_action=action)
        self._save(rec, status="done", action=action, error=reason)
        return OK

    def _fail_attempt(self, rec: ProcessedEmail, uid: str, error: str, final_action: str = "error") -> str:
        """Transient error: the email stays UNSEEN for up to MAX_ATTEMPTS attempts."""
        attempts = (rec.attempts or 0) + 1
        if attempts < MAX_ATTEMPTS:
            self._save(rec, status=rec.status, attempts=attempts, error=error)
            self.log.append(f"  🔁 ניסיון {attempts}/{MAX_ATTEMPTS} נכשל, ינוסה שוב בסריקה הבאה: {error}")
            return RETRY
        self.log.append(f"  ❌ מוצו כל הניסיונות ({MAX_ATTEMPTS}): {error}")
        self._save(rec, attempts=attempts, error=error)
        if rec.status in PRIORITY_DONE_STATUSES:
            # Priority step is done but IMAP failed: just mark as read
            mark_as_seen(self.mailbox, uid)
            self._save(rec, status="done")
            return FAILED
        raw = self._raw
        ok, _ = rewrite_subject(self.mailbox, uid, self._prefix_override or PREFIX_ERROR, raw, self.imap_folder)
        if not ok:
            mark_as_seen(self.mailbox, uid)
        self._save(rec, status="done", action=final_action if ok else "error")
        return FAILED

    def process(self, msg: MailMessage) -> str:
        uid = str(msg.uid)
        subject = msg.subject or ""
        sender = (msg.from_ or "").strip()
        self._raw = raw = msg.obj.as_bytes()
        self._prefix_override = None
        key = message_key(msg)

        self.log.append(f"  📧 מאת: {sender} | נושא: {subject[:80]}")
        rec = self._record(key, msg, subject)

        # Auto-reply from the system itself (e.g. a test email to its own mailbox): not a request
        if (self.own_email and sender.lower() == self.own_email.strip().lower()
                and (msg.obj.get("Auto-Submitted") or "").lower().startswith("auto-replied")):
            self._save(rec, status="done", action="skipped", error="מענה אוטומטי של המערכת")
            self.log.append("  ⏭️ מענה אוטומטי של המערכת עצמה — דולג")
            return SKIPPED

        # ─── Step 1: duplicates ──────────────────────────────────────────────
        if rec.status == "done":
            self.log.append("  ⏭️ המייל כבר עובד בעבר (נמצא ביומן)")
            return SKIPPED
        if rec.status in PRIORITY_DONE_STATUSES and rec.ticket_no:
            self.log.append(f"  ↪️ קריאה {rec.ticket_no} כבר עודכנה ב-Priority — משלים העברת המייל")
            return self._move_to_priority(rec, uid, raw)

        try:
            # ─── Step 2: reply to an existing ticket ─────────────────────────
            ticket_no = extract_ticket_number(subject)
            if not ticket_no and is_ignored(sender, self.ignored):
                # an ignored sender (owner 2026-11-28): never a new ticket; a reply in a ticket's thread still goes into it
                ticket_no = self._thread_ticket(msg)
                if not ticket_no:
                    self._save(rec, status="done", action="ignored", error="השולח ברשימת «שולחים שהמערכת מתעלמת מהם»")
                    self.log.append("  🚫 השולח ברשימת ההתעלמות — לא נפתחה קריאה (המייל נשאר בתיקייה)")
                    return SKIPPED
            if ticket_no:
                return self._handle_reply(rec, msg, uid, raw, subject, ticket_no)

            # ─── Step 3: new email ──────────────────────────────────────────
            return self._handle_new(rec, msg, uid, raw, subject, sender)

        except PriorityError as exc:
            logger.error("Priority error (UID=%s): %s", uid, exc)
            if exc.transient:
                return self._fail_attempt(rec, uid, str(exc))
            if rec.status in PRIORITY_DONE_STATUSES:
                return self._fail_attempt(rec, uid, str(exc))
            return self._reject(rec, uid, raw, PREFIX_ERROR, "error", f"שגיאת Priority: {exc}")

    def _handle_reply(self, rec, msg, uid, raw, subject, ticket_no) -> str:
        if not self.client.ticket_exists(ticket_no):
            return self._reject(rec, uid, raw, PREFIX_ERROR, "error", f"קריאה {ticket_no} לא נמצאה ב-Priority")

        contacts = self.client.find_contacts(msg.from_ or "")
        name = contacts[0].name if contacts else sender_display_name(msg)

        self.client.append_text(ticket_no, build_ticket_text(msg, subject, name))
        notes: list[str] = []
        attachments = collect_attachments(msg, self.log, self.allowed_ext, notes, self.max_attachment_bytes)
        att_errors = notes + self.client.add_attachments(ticket_no, attachments)
        self._save(
            rec, status="priority_done", action="reply_added", ticket_no=ticket_no,
            error="; ".join(att_errors) or None,
        )
        self.log.append(f"  ✅ התגובה נוספה לקריאה {ticket_no}")
        self._ticket_due(ticket_no)
        return self._move_to_priority(rec, uid, raw)

    def _thread_ticket(self, msg: MailMessage) -> str | None:
        """The ticket of the thread this e-mail answers: an e-mail already logged with a ticket whose Message-ID is in
        In-Reply-To / References (only for ignored senders — everyone else is matched by the subject, as before)."""
        ids = thread_ids(msg.obj.get("In-Reply-To"), msg.obj.get("References"))
        if not ids:
            return None
        rows = self.db.execute(select(ProcessedEmail.message_id, ProcessedEmail.ticket_no)
                               .where(ProcessedEmail.message_id.in_(ids), ProcessedEmail.ticket_no.isnot(None))).all()
        found = {m: t for m, t in rows if t and extract_ticket_number(t)}
        return next((found[i] for i in ids if i in found), None)

    @staticmethod
    def _ticket_due(ticket_no: str) -> None:
        """«קריאות שירות» reads this ticket's text on its next runs, so the customer's reply shows in the portal conversation within
        minutes (owner 2026-11-28) — a Redis mark only, never a Priority call from here."""
        try:
            from app.services.service_calls.sync import mark_due
            mark_due(ticket_no)
        except Exception:
            pass

    def _handle_new(self, rec, msg, uid, raw, subject, sender) -> str:
        # Form (Wix / שידורית): the email comes from the form, not the client; the client is taken from form fields
        form = parse_form(msg.html, msg.text, msg.reply_to, msg.from_)
        if form:
            if form.source == SOURCE_SHIDURIT:
                self._prefix_override = PREFIX_SHIDURIT
            who = " / ".join(x for x in [form.email, *form.phones] if x) or "—"
            self._save(rec, is_form=True, form_source=form.source, sender=form.email or form.phone or sender)
            self.log.append(f"  📝 טופס {FORM_SOURCE_HE.get(form.source, form.source)}: דוא\"ל/טלפונים מהטופס: {who}")
            contacts, found_by = self._find_form_contacts(form)
            sender = who
        else:
            contacts, found_by = self.client.find_contacts(sender), "email"

        if not contacts:
            excluded = getattr(self.client, "last_excluded", [])
            reason = (
                f"{sender} משויך רק ללקוח שלא ניתן לפתוח לו קריאה: "
                + ", ".join(f"{cust} ({status})" for cust, status in excluded)
                if excluded else f"{sender} לא נמצא ב-Priority"
            )
            return self._reject(rec, uid, raw, PREFIX_NO_CLIENT, "no_client", reason)

        name_hint = form.name if form else ""
        customers = sorted({c.custname for c in contacts})

        # The technician chose a company for this email in the panel
        if len(customers) > 1 and rec.chosen_custname:
            chosen = [c for c in contacts if c.custname == rec.chosen_custname]
            if chosen:
                self.log.append(f"  👆 הלקוח נבחר על ידי טכנאי: {rec.chosen_custname}")
                contacts, customers, found_by = chosen, [rec.chosen_custname], "בחירה ידנית"
            else:
                self.log.append(f"  ⚠️ הלקוח שנבחר ({rec.chosen_custname}) כבר לא מתאים")

        if len(customers) > 1:
            return self._reject(
                rec, uid, raw, PREFIX_MANY_COMPANIES, "many_companies",
                f"{sender} ({FOUND_BY_HE.get(found_by, found_by)}) משויך לכמה לקוחות: {', '.join(customers)}",
                candidates=company_candidates(contacts, name_hint),
            )

        contact = pick_contact(contacts, name_hint)
        if form:
            self.log.append(f"  🔗 הלקוח זוהה לפי: {FOUND_BY_HE.get(found_by, found_by)}")
        ticket_subject = form_subject(form) if form else subject
        docno = None
        if rec.create_attempted_at:
            # The previous POST was cut off: check whether the ticket was created
            since = (rec.create_attempted_at - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
            docno = self.client.find_recent_ticket(contact.custname, ticket_subject, since)
            if docno:
                self.log.append(f"  ↪️ נמצאה קריאה {docno} שנפתחה בניסיון הקודם")

        notes: list[str] = []
        attachments = collect_attachments(msg, self.log, self.allowed_ext, notes, self.max_attachment_bytes)
        if not docno:
            if not rec.create_attempted_at:
                self._save(rec, create_attempted_at=datetime.now(timezone.utc).replace(tzinfo=None))
            html_text = (
                format_ticket_entry(contact.name, received_at(msg.obj, msg.date), form_ticket_body(form))
                if form else build_ticket_text(msg, subject, contact.name, thread=True)
            )
            docno = self.client.create_ticket(TicketPayload(
                contact=contact, subject=ticket_subject, html_text=html_text,
            ))
        self._save(rec, status="priority_done", action="ticket_created",
                   ticket_no=docno, custname=contact.custname, error=None)
        self.log.append(f"  ✅ נפתחה קריאה {docno} (לקוח {contact.custname}, איש קשר {contact.name})")

        att_errors = self.client.add_attachments(docno, attachments)
        if notes or att_errors:
            self._save(rec, error="; ".join(notes + att_errors))
        if att_errors:
            self.log.append(f"  ⚠️ קבצים מצורפים שלא צורפו: {len(att_errors)}")
        if len(attachments) > len(att_errors):
            self.log.append(f"  📎 צורפו קבצים: {len(attachments) - len(att_errors)}")

        self._send_auto_reply(rec, msg, form, contact, docno, ticket_subject)
        return self._move_to_priority(rec, uid, raw)

    def _send_auto_reply(self, rec, msg, form, contact, docno: str, subject: str) -> None:
        """Auto-reply to the client about the opened ticket. A failure does not affect the ticket or the email move."""
        if self.auto_reply is None or rec.autoreply_at:
            return
        to = (contact.email or "").strip()          # only the matched contact's own address — never Reply-To / the form's e-mail
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        reason = skip_reason(msg.obj, to, self.own_email, bool(form))
        if not reason and not take_reply_slot(to, self.auto_reply.daily_limit):
            reason = f"הגעת למגבלת מענים אוטומטיים ליום לכתובת זו ({self.auto_reply.daily_limit})"
        if reason:
            self._save(rec, autoreply_status="skipped", autoreply_to=to or None, autoreply_at=now,
                       autoreply_note=reason)
            self.log.append(f"  ✉️ מענה אוטומטי לא נשלח: {reason}")
            return
        values = {
            "ticket": docno, "subject": subject, "email": to,
            "name": (form.name if form and form.name else "") or contact.name or to,
            "customer": contact.custdes or contact.custname,
        }
        reply = build_message(self.auto_reply, to, values, msg.headers.get("message-id", [None])[0],
                              " ".join(msg.headers.get("references", [])) or None)
        if self.auto_reply.is_mock:
            self._save(rec, autoreply_status="mock", autoreply_to=to, autoreply_at=now, autoreply_note=None)
            self.log.append(f"  ✉️ [MOCK] מענה אוטומטי היה נשלח אל {to}: {reply['Subject']}")
            return
        try:
            smtp_send(self.auto_reply.smtp, reply)
        except Exception as exc:
            logger.error("Auto-reply to %s was not sent: %s", to, exc)
            self._save(rec, autoreply_status="error", autoreply_to=to, autoreply_at=now,
                       autoreply_note=smtp_error_text(exc))
            self.log.append(f"  ⚠️ מענה אוטומטי לא נשלח אל {to}: {smtp_error_text(exc)}")
            return
        self._save(rec, autoreply_status="sent", autoreply_to=to, autoreply_at=now, autoreply_note=None)
        self.log.append(f"  ✉️ נשלח מענה אוטומטי אל {to}")

    def _find_form_contacts(self, form: FormSubmission) -> tuple[list[Contact], str]:
        """
        Client lookup for a form:
          1. by the form email, if it yields exactly one client;
          2. otherwise by the form phone numbers (normalized digits);
             if the email yielded several clients, the phone is used to narrow them down.
        """
        by_email = self.client.find_contacts(form.email) if form.email else []
        if len({c.custname for c in by_email}) == 1:
            return by_email, "email"

        by_phone = self.client.find_contacts_by_phone(form.phones)
        if by_email and by_phone:
            phone_customers = {c.custname for c in by_phone}
            narrowed = [c for c in by_email if c.custname in phone_customers]
            if len({c.custname for c in narrowed}) == 1:
                return narrowed, "email + phone"
        if by_phone:
            return by_phone, "phone"
        return by_email, "email"

    def _move_to_priority(self, rec, uid, raw) -> str:
        ok, info = rewrite_subject(self.mailbox, uid, f"[{rec.ticket_no}]", raw, PRIORITY_FOLDER)
        if not ok:
            self.log.append(f"  ⚠️ {info}")
            return self._fail_attempt(rec, uid, f"IMAP: {info}")
        self._save(rec, status="done")
        self.log.append(f"  📬 המייל הועבר לתיקייה {PRIORITY_FOLDER}")
        return OK


# ─── Worker cycle ─────────────────────────────────────────────────────────────
IMAP_TIMEOUT = 30   # seconds; without it an unreachable server hangs the pass for minutes (OS connect timeout)


def open_mailbox(server: str, port: int, timeout: float = IMAP_TIMEOUT):
    """Port 143 = STARTTLS (as the settings hint says), any other port = IMAP over SSL."""
    if int(port) == 143:
        return MailBoxStartTls(server, port, timeout=timeout)
    return MailBox(server, port, timeout=timeout)


def imap_error_text(exc: Exception, server: str, port: int) -> str:
    """Readable IMAP error (Hebrew) for the log and the settings test."""
    import socket
    import ssl as _ssl
    from imap_tools import MailboxLoginError
    if isinstance(exc, MailboxLoginError):
        return "שגיאת התחברות לתיבת הדואר (שם משתמש / סיסמה)"
    if isinstance(exc, socket.gaierror):
        return f"שם השרת {server} לא נמצא ב-DNS"
    if isinstance(exc, (TimeoutError, socket.timeout)) or getattr(exc, "errno", None) == 110:
        return (f"אין תגובה מהשרת {server}:{port} (תם הזמן). הפורט חסום בדרך או שהשרת מאפשר IMAP "
                f"רק מכתובות מורשות — יש לבדוק מול ספק הדואר")
    if isinstance(exc, ConnectionRefusedError):
        return f"השרת {server} דחה חיבור בפורט {port} — שירות IMAP לא פעיל בפורט זה"
    if isinstance(exc, _ssl.SSLError):
        return f"שגיאת SSL מול {server}:{port} — ייתכן שהפורט דורש STARTTLS (143) או SSL (993): {exc}"
    return f"{type(exc).__name__}: {exc}"


def smtp_config_from(snapshot: dict) -> SmtpConfig:
    """SMTP from settings; empty server/login/password are taken from IMAP (same mailbox)."""
    return SmtpConfig(
        server=snapshot.get("smtp_server") or snapshot["imap_server"],
        port=snapshot.get("smtp_port") or 587,
        security=snapshot.get("smtp_security") or "starttls",
        user=snapshot.get("smtp_user") or snapshot["imap_email"],
        password=snapshot.get("smtp_password") or snapshot["imap_password"],
        from_email=snapshot["imap_email"],
        from_name=snapshot.get("autoreply_from_name") or "",
    )


def build_auto_reply_config(snapshot: dict) -> AutoReplyConfig | None:
    if not snapshot.get("autoreply_enabled"):
        return None
    return AutoReplyConfig(
        subject=snapshot.get("autoreply_subject") or "",
        body=snapshot.get("autoreply_body") or "",
        smtp=smtp_config_from(snapshot),
        attachment_name=snapshot.get("autoreply_attachment_name"),
        attachment_data=snapshot.get("autoreply_attachment_data"),
        is_mock=bool(snapshot.get("is_mock_mode")),
        daily_limit=int(snapshot.get("autoreply_daily_limit") if snapshot.get("autoreply_daily_limit") is not None else DEFAULT_DAILY_LIMIT),
    )


def _ensure_folder(mailbox, name: str) -> None:
    if not mailbox.folder.exists(name):
        mailbox.folder.create(name)
        logger.info("Created IMAP folder %r", name)


def _resolve_scan_since(db: Session, value: date | None) -> date:
    """Cutoff date; if not set, today's date is saved (otherwise it would "creep" forward every day)."""
    if value:
        return value
    today = date.today()
    settings = db.get(IntegrationSettings, 1)
    if settings is not None and settings.scan_since is None:
        settings.scan_since = today
        db.commit()
    return today


def select_candidates(mailbox, db: Session, folder: str, uidvalidity: int | None, since: date, log: list[str]) -> list[str]:
    """
    UIDs of emails that need processing.

    1. Server-side SEARCH: all emails in the folder since the given date, except those flagged \\Deleted (read ones too).
    2. UIDs already fully processed (status=done) are dropped without contacting the server.
    3. For new UIDs only headers are downloaded:
       - Message-ID already in the journal with status=done (e.g. our copy with the [No client] prefix)
         → remember its UID and skip;
       - service prefix in the subject but no journal record → record as skipped and skip.
    """
    uids = mailbox.uids(AND(date_gte=since, deleted=False))
    known = set(db.scalars(
        select(ProcessedEmail.uid).where(
            ProcessedEmail.folder == folder,
            ProcessedEmail.uidvalidity == uidvalidity,
            ProcessedEmail.status == "done",
            ProcessedEmail.uid.is_not(None),
        )
    ))
    new_uids = [u for u in uids if int(u) not in known]

    candidates: list[str] = []
    seen_keys: set[str] = set()
    for i in range(0, len(new_uids), HEADER_CHUNK):
        chunk = new_uids[i:i + HEADER_CHUNK]
        for msg in mailbox.fetch(AND(uid=chunk), headers_only=True, mark_seen=False, bulk=True):
            key = message_key(msg)
            seen_keys.add(key)
            rec = db.scalar(select(ProcessedEmail).where(ProcessedEmail.message_id == key))
            if rec is not None and rec.status == "done":
                rec.folder, rec.uidvalidity, rec.uid = folder, uidvalidity, int(msg.uid)
                continue
            if rec is None and has_service_prefix(msg.subject):
                db.add(ProcessedEmail(
                    message_id=key, sender=msg.from_ or "", subject=msg.subject or "",
                    status="done", action="skipped", attempts=0,
                    error="תחילית שירות בנושא — המייל כבר עובד בעבר",
                    folder=folder, uidvalidity=uidvalidity, uid=int(msg.uid),
                ))
                continue
            candidates.append(msg.uid)

    missing = mark_missing(db, folder, seen_keys, log)
    db.commit()

    log.append(
        f"🔎 מיילים בתיקייה מ-{since:%d/%m/%Y}: {len(uids)}, חדשים לבדיקה: {len(new_uids)}, לעיבוד: {len(candidates)}"
        + (f", נעלמו מהתיקייה: {missing}" if missing else "")
    )
    return candidates


def mark_missing(db: Session, folder: str, seen_keys: set[str], log: list[str]) -> int:
    """
    Unfinished journal records (awaiting processing / retry / move) whose email
    is no longer in the folder: it was moved or deleted, e.g. after «נסה שוב».
    Unfinished emails never get into the "known UIDs", so their headers
    are read every cycle: if the Message-ID was not seen, the email is not in the folder.
    """
    waiting = db.scalars(select(ProcessedEmail).where(
        ProcessedEmail.status.in_(("pending",) + PRIORITY_DONE_STATUSES),
        or_(ProcessedEmail.folder == folder, ProcessedEmail.folder.is_(None)),
    ))
    count = 0
    for rec in waiting:
        if rec.message_id in seen_keys:
            continue
        count += 1
        note = f"המייל לא נמצא בתיקייה {folder} — הועבר או נמחק"
        if rec.status == "pending":
            rec.status, rec.action, rec.error = "done", "not_found", note
        else:
            # Ticket already created / reply already added: only the email move is missing
            rec.status, rec.error = "done", f"{note} (הקריאה ב-Priority כבר עודכנה)"
        log.append(f"  🔍 המייל «{(rec.subject or '')[:60]}» לא נמצא בתיקייה {folder}")
    return count


def run_worker_sync(settings_snapshot: dict, db: Session, heartbeat=None) -> dict:
    """
    One pass over the mailbox. db is a sync Session (the Celery task passes the sync view of an
    AsyncSession); heartbeat() is called before every email to keep the pass lock alive; when it
    returns False (scanning was paused from the panel) the pass stops before the next email.
    """
    log: list[str] = []
    processed = errors = 0

    imap_server = settings_snapshot["imap_server"]
    imap_port = settings_snapshot["imap_port"]
    imap_email = settings_snapshot["imap_email"]
    imap_password = settings_snapshot["imap_password"]
    imap_folder = settings_snapshot.get("imap_folder") or "INBOX"

    if not all([imap_server, imap_email, imap_password]):
        msg = "הגדרות IMAP לא מולאו — הסריקה דולגה"
        logger.warning(msg)
        return {"processed": 0, "errors": 0, "log": msg}

    client = PriorityAPIClient(
        base_url=settings_snapshot["priority_base_url"],
        username=settings_snapshot["priority_api_user"],
        password=settings_snapshot["priority_api_pass"],
        is_mock=settings_snapshot["is_mock_mode"],
    )
    from app.services.priority_sync.port import counter   # portal addition: the paid calls are counted
    client.on_call = counter("m2p")

    log.append(f"🚀 הסריקה התחילה: {datetime.now(TZ):%d/%m/%Y %H:%M:%S}")
    log.append(f"   תיבת דואר: {imap_email} ({imap_server}:{imap_port}), תיקייה: {imap_folder}")
    log.append(f"   מצב: {'🔧 MOCK (הדמיה)' if settings_snapshot['is_mock_mode'] else '🌐 LIVE'}")

    try:
        with open_mailbox(imap_server, imap_port).login(imap_email, imap_password, imap_folder) as mailbox:
            _ensure_folder(mailbox, PRIORITY_FOLDER)
            uidvalidity = mailbox.folder.status(imap_folder, ["UIDVALIDITY"]).get("UIDVALIDITY")
            mailbox.folder.set(imap_folder)

            since = _resolve_scan_since(db, settings_snapshot.get("scan_since"))
            candidates = select_candidates(mailbox, db, imap_folder, uidvalidity, since, log)
            total = len(candidates)
            if not total:
                log.append("📭 אין מיילים לעיבוד")

            def iter_messages():
                """Full messages a few at a time: a big batch with attachments is never held in memory whole."""
                for j in range(0, total, BODY_CHUNK):
                    yield from mailbox.fetch(AND(uid=candidates[j:j + BODY_CHUNK]), mark_seen=False, bulk=True)

            allowed_ext = None
            if settings_snapshot.get("attachments_restrict_enabled"):
                allowed_ext = set(parse_allowed_extensions(settings_snapshot.get("attachments_allowed_ext")))
                log.append(f"   קבצים מותרים לצירוף: {', '.join(sorted(allowed_ext)) or '(אין)'}")
            max_mb = settings_snapshot.get("attachments_max_mb") or DEFAULT_MAX_ATTACHMENT_MB
            log.append(f"   גודל מרבי לקובץ מצורף: {max_mb} MB")
            auto_reply = build_auto_reply_config(settings_snapshot)
            if auto_reply:
                log.append(f"   מענה אוטומטי: פעיל (SMTP {auto_reply.smtp.server}:{auto_reply.smtp.port})")
            processor = MessageProcessor(
                mailbox, client, db, imap_folder, log, uidvalidity, allowed_ext, max_mb * 1024 * 1024,
                auto_reply=auto_reply, own_email=imap_email, ignored=settings_snapshot.get("ignored_senders") or [],
            )
            for i, msg in enumerate(iter_messages(), 1):
                if heartbeat and heartbeat() is False:
                    log.append(f"\n⏹️ הסריקה נעצרה על ידי משתמש — {total - i + 1} מיילים יעובדו לאחר חידוש הסריקה")
                    break
                log.append(f"\n📌 מייל #{i}:")
                try:
                    outcome = processor.process(msg)
                except Exception as exc:
                    db.rollback()
                    logger.error("Error processing UID=%s: %s", msg.uid, exc, exc_info=True)
                    log.append(f"  💥 שגיאה לא צפויה: {exc}")
                    outcome = FAILED
                if outcome == OK:
                    processed += 1
                elif outcome == FAILED:
                    errors += 1

            if total:
                try:
                    mailbox.expunge()
                except Exception as exc:
                    logger.warning("EXPUNGE failed: %s", exc)
                    log.append(f"⚠️ מחיקת המיילים המקוריים (EXPUNGE) נכשלה: {exc}")

    except Exception as exc:
        log.append(f"💥 שגיאה כללית בסריקה: {imap_error_text(exc, imap_server, imap_port)}")
        logger.error("Unexpected worker error: %s", exc, exc_info=True)
        errors += 1
    finally:
        client.close()

    log.append(f"\n📊 סיכום: עובדו {processed}, שגיאות {errors}")
    logger.info("Worker finished: processed=%d, errors=%d", processed, errors)
    return {"processed": processed, "errors": errors, "log": "\n".join(log)}
