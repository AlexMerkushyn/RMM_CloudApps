"""
app/services/mail2priority/imap_rewriter.py — Subject rewriting and routing of processed emails.

WHY THIS IS NEEDED:
  Technicians must see the processing result right in the email subject.
  IMAP does not allow editing an email, so a copy with a new subject is created.

ROUTING POLICY (v3, see docs/mail2priority/PLAN.md):
  ┌────────────────────────────┬─────────────────────────────────────────┐
  │ Scenario                   │ Action                                  │
  ├────────────────────────────┼─────────────────────────────────────────┤
  │ Ticket created (SC...)     │ Prefix=[SC...], APPEND → 'Priority'     │
  │ No client                  │ Prefix=[No client], APPEND → INBOX      │
  │ Several clients            │ Prefix=[Many Companies], APPEND → INBOX │
  │ Ticket not found / error   │ Prefix=[Error], APPEND → INBOX          │
  └────────────────────────────┴─────────────────────────────────────────┘
  In all cases the original is flagged Deleted (mail_worker calls EXPUNGE).

SOLUTION: rewrite_subject(mailbox, msg_uid, prefix, raw_email_bytes, target_folder):
  1. Parse the original email with email.message_from_bytes().
  2. Change Subject via replace_header(): prepend the prefix.
  3. Strictly preserve the threading headers:
     - Message-ID: unique email ID (must not change!)
     - In-Reply-To: ID of the email being replied to
     - References: chain of IDs used to build the thread.
     Losing these headers breaks threads in Outlook/Thunderbird/Gmail.
  4. APPEND: upload the new email via mailbox.append() with flag_set=[r'\\Seen'].
  5. Only if APPEND succeeded, mark the original \\Seen (no «Not read» receipt to the sender), then flag it \\Deleted.
  6. mail_worker calls mailbox.expunge() after all emails are processed.

IMPORTANT: all of this is synchronous via imap_tools.MailBox,
because imap_tools does not support async IMAP.
"""
import email
import email.utils
import logging
import re
from email.message import Message
from email.header import Header, decode_header, make_header
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# IMAP folder name for successfully processed emails
PRIORITY_FOLDER = "Priority"

# Service rejection prefixes. On reprocessing (the "retry" button in the journal)
# the old prefix is removed so the subject does not accumulate "[Error] [No client] ...".
SERVICE_PREFIX_RE = re.compile(r"^\s*(\[(No client|Many Companies|Error|Shidurit)\]\s*)+", re.IGNORECASE)


def has_service_prefix(subject: str) -> bool:
    return bool(SERVICE_PREFIX_RE.match(subject or ""))


def _decode_header_value(value: str) -> str:
    """Decodes an email header from MIME-encoded form (without extra spaces between parts)."""
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value))).strip()
    except (LookupError, UnicodeDecodeError):
        parts = []
        for part, charset in decode_header(value):
            if isinstance(part, bytes):
                part = part.decode("utf-8", errors="replace")
            parts.append(part)
        return "".join(parts).strip()


def rewrite_subject(
    mailbox,
    msg_uid: str,
    prefix: str,
    raw_email_bytes: bytes,
    target_folder: str = "INBOX",
) -> tuple[bool, str]:
    """
    Rewrites the email Subject and moves the email to the target folder.

    Algorithm:
      1. Parse raw bytes via email.message_from_bytes().
      2. Protection against adding the prefix twice.
      3. Change Subject via replace_header() preserving the threading headers.
      4. APPEND the new email to target_folder with flag_set=[r'\\Seen'].
      5. Mark the original \\Seen, then flag it \\Deleted (mail_worker calls EXPUNGE).

    Args:
        mailbox:         Active imap_tools MailBox (inside the context manager).
        msg_uid:         UID of the original email (string).
        prefix:          Prefix to add to Subject (e.g. '[SC26000315]'
                         or '[No client]').
        raw_email_bytes: Raw bytes of the original email from IMAP FETCH.
        target_folder:   Target IMAP folder:
                           - 'Priority': for successfully created tickets
                           - 'INBOX':    for rejected emails

    Returns:
        Tuple (success: bool, message: str).
    """
    try:
        # Step 1: parse the original email
        msg: Message = email.message_from_bytes(raw_email_bytes)

        # Preserve the threading headers: CRITICAL, must not be lost
        threading_headers = {
            "Message-ID":  msg.get("Message-ID", ""),
            "In-Reply-To": msg.get("In-Reply-To", ""),
            "References":  msg.get("References", ""),
        }

        # Step 2: decode Subject and check the duplicate protection
        original_subject = SERVICE_PREFIX_RE.sub("", _decode_header_value(msg.get("Subject", "")))

        # Double-prefix protection: the email is still moved
        if prefix in original_subject:
            new_subject = original_subject
        else:
            new_subject = f"{prefix} {original_subject}".strip()

        # Step 3: change Subject via replace_header()
        if "Subject" in msg:
            msg.replace_header("Subject", Header(new_subject, charset="utf-8"))
        else:
            msg["Subject"] = Header(new_subject, charset="utf-8")

        # Restore the threading headers
        for header_name, header_value in threading_headers.items():
            if header_value:
                while header_name in msg:
                    del msg[header_name]
                msg[header_name] = header_value

        # Trace headers
        if "X-MailToPriority-Prefix" in msg:
            del msg["X-MailToPriority-Prefix"]
        msg["X-MailToPriority-Prefix"] = prefix

        if "X-MailToPriority-Processed" in msg:
            del msg["X-MailToPriority-Processed"]
        msg["X-MailToPriority-Processed"] = datetime.now(timezone.utc).isoformat()

        modified_bytes = msg.as_bytes()

        logger.info(
            "Subject rewritten: %r -> %r (prefix=%s, UID=%s, target_folder=%r)",
            original_subject, new_subject, prefix, msg_uid, target_folder,
        )

        # Step 4: APPEND the new email to the target folder
        # imap_tools 1.15.0: append(message, folder, dt=None, flag_set=None)
        logger.debug(
            "imap_tools APPEND: uploading modified message (UID=%s) to folder %r",
            msg_uid, target_folder,
        )
        mailbox.append(modified_bytes, target_folder, flag_set=[r"\Seen"])
        logger.debug("APPEND succeeded for UID=%s in folder %r", msg_uid, target_folder)

        # Step 5: the original is marked READ first, in its own STORE, and only then \Deleted (mail_worker will call EXPUNGE).
        # Owner 2026-11-26: an unread email whose sender asked for a read receipt, deleted unread, made Exchange send the
        # customer «Not read: … was deleted without being read» from support@. Read before deleted — no such notice.
        # imap_tools 1.15.0: flag(uid_list, flag_set, value)
        logger.debug("imap_tools FLAG \\Seen then \\Deleted: marking original UID=%s", msg_uid)
        mailbox.flag([msg_uid], [r"\Seen"], True)
        mailbox.flag([msg_uid], [r"\Deleted"], True)

        logger.info(
            "APPEND -> \\Deleted completed for UID=%s (prefix=%s, folder=%r)",
            msg_uid, prefix, target_folder,
        )
        return True, f"הנושא עודכן והמייל הועבר לתיקייה {target_folder}"

    except Exception as e:
        logger.error("IMAP Rewrite Error: %s - %s", type(e).__name__, str(e), exc_info=True)
        return False, f"שגיאת IMAP בעדכון המייל: {type(e).__name__} - {str(e)}"


def mark_as_seen(mailbox, uid: str) -> bool:
    """
    Helper: marks the email as read without rewriting Subject.
    Used as a fallback on error so the worker does not reprocess the email.

    Args:
        mailbox: Active imap_tools MailBox.
        uid:     Email UID.
    """
    try:
        # imap_tools 1.15.0: flag(uid_list, flag_set, value)
        mailbox.flag([uid], [r"\Seen"], True)
        return True
    except Exception as e:
        logger.error("mark_as_seen error: %s", e)
        return False
