"""
The WhatsApp bot flow (docs/WHATSAPP_MODULE.md). Synchronous: runs in Celery (tasks/whatsapp_tasks.py) inside
`db.run_sync`, one phone at a time under a Redis lock, so the messages of a phone are handled in order.

Conversation states: choosing → collecting → submitting → done; or cancelled / expired / review (needs a person)
/ rejected_unknown / rejected_limit / error; review → resolved (a portal user closed it).
Everything the bot says comes from the flow messages (flow_config.MESSAGES); every step is written to wa_events.
"""
import base64
import logging
import mimetypes
import re
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.whatsapp import WhatsAppConversation, WhatsAppEvent, WhatsAppFile, WhatsAppInbound
from app.services.mail2priority.body_extractor import TZ, format_ticket_entry
from app.services.mail2priority.priority_client import Attachment, PriorityError, TicketPayload
from app.services.whatsapp import priority_ops
from app.services.whatsapp.flow_config import PLACEHOLDERS
from app.services.whatsapp.providers import Provider, ProviderError, SimulatorProvider, guess_name

log = logging.getLogger(__name__)

ACTIVE = ("choosing", "collecting", "submitting")
CLOSED_OK = ("done", "resolved")
MEDIA = ("image", "document", "video", "audio")
ARCHIVE_MAX_MB = 100           # the content of a file is kept up to this size (WhatsApp sends at most 100 MB)

# disabled messages that are routine (not a step of the flow): no "not sent" line in the log
STATUS_HE = {
    "choosing": "בחירת חברה", "collecting": "איסוף פרטים", "submitting": "פותח קריאה", "done": "קריאה נפתחה",
    "cancelled": "בוטלה", "review": "לבדיקה", "rejected_unknown": "לא מזוהה", "rejected_limit": "מגבלת קריאות",
    "expired": "פג תוקף", "error": "תקלה", "resolved": "טופלה ידנית",
}
QUIET_SKIP = {"text_received", "file_received", "file_over_limit", "submitting", "busy", "credentials_missing"}


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_ref() -> str:
    return "W" + secrets.token_hex(3).upper()


def norm_command(text: str, ignore_punct: bool = True) -> str:
    t = unicodedata.normalize("NFKC", text or "").strip().lower()
    if ignore_punct:
        t = "".join(ch for ch in t if ch.isalnum() or ch.isspace())
    return re.sub(r"\s+", " ", t).strip()


SIM_PREFIX = "sim"   # simulator conversations: "sim9725…" — answers never leave the server


def real_phone(phone: str) -> str:
    return phone[len(SIM_PREFIX):] if phone.startswith(SIM_PREFIX) else phone


def local_phone(phone: str) -> str:
    p = real_phone(phone)
    return "0" + p[3:] if p.startswith("972") else p


def render(template: str, values: dict) -> str:
    def repl(m):
        k = m.group(1)
        return str(values.get(k, "")) if k in PLACEHOLDERS else m.group(0)
    text = re.sub(r"\{(\w+)\}", repl, template or "")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in text.split("\n"))).strip()


class Engine:
    def __init__(self, s: Session, snap: dict, provider: Provider, priority_factory: Callable = priority_ops.client_from):
        self.s = s
        self.snap = snap
        self.flow = snap["flow"]
        self.provider = provider
        self.simulator = SimulatorProvider()
        self._priority_factory = priority_factory
        self._priority = None
        self.alerts: list[tuple[str, str]] = []      # (subject, text) — sent by the task through the system SMTP

    # ---------- infrastructure ----------
    def prov(self, phone: str) -> Provider:
        return self.simulator if (phone or "").startswith(SIM_PREFIX) else self.provider

    @property
    def priority(self):
        if self._priority is None:
            self._priority = self._priority_factory(self.snap)
        return self._priority

    def close(self):
        if self._priority is not None:
            self._priority.close()

    def event(self, conv: Optional[WhatsAppConversation], phone: Optional[str], direction: str, kind: str,
              text: Optional[str] = None, details: Optional[dict] = None, ok: bool = True, pmid: Optional[str] = None):
        ev = WhatsAppEvent(conversation_id=conv.id if conv else None, phone=phone or (conv.phone if conv else None),
                           direction=direction, kind=kind[:40], text=text, details=details, ok=ok, provider_message_id=pmid,
                           delivery="sent" if pmid and direction == "out" else None)
        self.s.add(ev)
        self.s.flush()
        return ev

    def values(self, conv: Optional[WhatsAppConversation], extra: Optional[dict] = None) -> dict:
        f = self.flow
        c = (conv.contact if conv and conv.contact else {}) or {}
        name = c.get("name") or (conv.profile_name if conv else "") or ""
        v = {
            "name": name, "first_name": name.split(" ")[0] if name else "", "email": c.get("email") or "—",
            "phone": c.get("phone") or (local_phone(conv.phone) if conv else ""),
            "company": c.get("custdes") or c.get("custname") or "", "ref": conv.ref if conv else "",
            "ticket_no": (conv.ticket_no if conv else "") or "", "max_files": f["files"]["max_files"],
            "max_file_mb": f["files"]["max_mb"], "finish_word": f["commands"]["finish"][0],
            "cancel_word": f["commands"]["cancel"][0], "new_word": f["start"]["keywords"][0],
            "files_count": conv.files_accepted if conv else 0, "open_count": (conv.open_count if conv else 0) or 0,
            "limit": f["limit"]["max_open"], "portal_url": f["ticket"]["portal_url"],
            "timeout": f["session"]["timeout_minutes"], "bot_name": self.snap.get("bot_name") or "",
            "yes_word": f["interaction"]["presence_yes"][0], "no_word": f["interaction"]["presence_no"][0],
            "presence_seconds": f["interaction"]["presence_seconds"],
        }
        if conv and conv.candidates:
            v["companies_menu"] = "\n".join(f"{i}. {x.get('custdes') or x.get('custname')}" for i, x in enumerate(conv.candidates, 1))
        v.update(extra or {})
        return v

    def message_text(self, key: str, values: dict) -> Optional[str]:
        m = self.flow["messages"].get(key) or {}
        if not m.get("enabled") or not (m.get("text") or "").strip():
            return None
        return render(m["text"], values)

    # ---------- buttons (owner's request 2026-10-09: every choice is a button; typed answers still work) ----------
    def _finish_cancel(self) -> list:
        f, c = self.flow["commands"]["finish"][0], self.flow["commands"]["cancel"][0]
        return [(f, f), (c, c)]

    def _menu(self, conv: Optional[WhatsAppConversation]) -> list:
        items = [(str(i), (x.get("custdes") or x.get("custname") or str(i))) for i, x in enumerate((conv.candidates if conv else None) or [], 1)]
        c = self.flow["commands"]["cancel"][0]
        return items + [(c, c)] if len(items) < 10 else items

    def buttons_for(self, key: str, conv: Optional[WhatsAppConversation]) -> Optional[list]:
        """The choices that go with a message as buttons; the ids are the answers themselves (a command word / a number)."""
        it = self.flow["interaction"]
        if key in ("welcome", "collect_prompt", "resume_collect", "no_description"):
            return self._finish_cancel()
        if key in ("choose_company", "choose_invalid", "resume_choose"):
            return self._menu(conv)
        if key == "still_there":
            y, n = it["presence_yes"][0], it["presence_no"][0]
            return [(y, y), (n, n)]
        if key in ("idle_help", "cancelled", "expired") and self.flow["start"]["mode"] == "keywords":
            w = self.flow["start"]["keywords"][0]
            return [(w, w)]
        return None

    def say(self, conv: Optional[WhatsAppConversation], phone: str, key: str, extra: Optional[dict] = None,
            secret: Optional[str] = None, image: Optional[tuple] = None) -> bool:
        """Sends a flow message (if enabled), with its buttons when the flow uses buttons (`buttons_for`; a provider that
        cannot send buttons gets the plain text — the texts name the words to type). `secret` is masked in the log;
        `image` = (name, mime, bytes) with caption."""
        text = self.message_text(key, self.values(conv, extra))
        if text is None:
            if key not in QUIET_SKIP:
                self.event(conv, phone, "system", f"skip:{key}", "ההודעה כבויה בהגדרות — לא נשלחה")
            return False
        if self.snap.get("signature_enabled") and self.snap.get("signature"):
            text = f"{text}\n\n{self.snap['signature']}"
        logged = text.replace(secret, "••••••") if secret else text
        buttons = self.buttons_for(key, conv) if self.flow["interaction"]["buttons"] and not image else None
        details: dict = {"image": image[0]} if image else {}
        try:
            if image:
                sent = self.prov(phone).send_image(real_phone(phone), image[2], image[1], image[0], caption=text)
            elif buttons:
                try:
                    sent = self.prov(phone).send_buttons(real_phone(phone), text, buttons)
                    details["buttons"] = [{"id": b, "title": t} for b, t in buttons]
                except (ProviderError, NotImplementedError) as e:
                    if isinstance(e, ProviderError) and e.transient:
                        raise
                    details["buttons_fallback"] = str(e)[:200] or "הספק לא תומך בכפתורים"
                    sent = self.prov(phone).send_text(real_phone(phone), text)
            else:
                sent = self.prov(phone).send_text(real_phone(phone), text)
        except ProviderError as e:
            self.event(conv, phone, "error", f"message:{key}", logged, {"error": str(e)}, ok=False)
            return False
        self.event(conv, phone, "out", f"message:{key}", logged, details or None, pmid=sent.message_id)
        return True

    def _recent(self, phone: str, kind: str, minutes: int) -> bool:
        if minutes <= 0:
            return False
        q = select(WhatsAppEvent.id).where(WhatsAppEvent.phone == phone, WhatsAppEvent.kind == kind,
                                           WhatsAppEvent.created_at >= now() - timedelta(minutes=minutes)).limit(1)
        return self.s.execute(q).first() is not None

    def active_conversation(self, phone: str) -> Optional[WhatsAppConversation]:
        q = (select(WhatsAppConversation).where(WhatsAppConversation.phone == phone, WhatsAppConversation.status.in_(ACTIVE))
             .order_by(WhatsAppConversation.started_at.desc()).limit(1))
        return self.s.execute(q).scalars().first()

    def close_conv(self, conv: WhatsAppConversation, status: str, error: Optional[str] = None):
        old = conv.status
        conv.status = status
        conv.closed_at = now()
        if error:
            conv.error = error
        self.event(conv, conv.phone, "system", "status", f"{STATUS_HE.get(old, old)} ← {STATUS_HE.get(status, status)}",
                   {"from": old, "to": status, "error": error}, ok=status not in ("error", "review"))

    def keep_content(self, rec: WhatsAppFile, media: dict, phone: str) -> None:
        """Every attachment is kept with its content (owner 2026-10-17), also the ones not attached to the ticket —
        «ניקוי קבצים» on the bot page removes the content of old ones. Up to ARCHIVE_MAX_MB; a failed download is noted."""
        try:
            data, mime = self.prov(phone).download(media)
        except (ProviderError, NotImplementedError) as e:
            rec.error = (rec.error or f"התוכן לא נשמר: {e}")[:500]
            return
        rec.mime, rec.size = mime or rec.mime, len(data)
        if len(data) <= ARCHIVE_MAX_MB * 1024 * 1024:
            rec.data = data

    def archive(self, conv: WhatsAppConversation, row: WhatsAppInbound) -> None:
        """A file sent outside the collecting step: kept with the conversation (not attached to a ticket)."""
        media = row.media or {}
        rec = WhatsAppFile(conversation_id=conv.id, filename=guess_name(media, row.kind, media.get("mime") or ""), mime=media.get("mime"),
                           status="archived")
        self.s.add(rec)
        self.keep_content(rec, media, conv.phone)

    # ---------- inbound ----------
    def process_phone(self, phone: str) -> int:
        rows = self.s.execute(select(WhatsAppInbound).where(WhatsAppInbound.phone == phone, WhatsAppInbound.processed_at.is_(None))
                              .order_by(WhatsAppInbound.id)).scalars().all()
        if not rows:                     # the tick queued the phone for a timer (buttons / «are you there?»)
            if self.run_timers(phone):
                self.s.commit()
            return 0
        for row in rows:
            try:
                self.handle(row)
            except Exception as e:      # one bad message never blocks the phone's queue
                log.exception("whatsapp: message %s failed", row.message_id)
                self.s.rollback()
                row = self.s.get(WhatsAppInbound, row.id)
                row.error = f"{type(e).__name__}: {e}"[:1000]
                conv = self.active_conversation(phone)
                self.event(conv, phone, "error", "internal", row.error, ok=False)
                if conv:
                    self.close_conv(conv, "error", row.error)
                    self.say(conv, phone, "error")
                    self.alerts.append((f"WhatsApp: תקלה בפנייה {conv.ref}", row.error))
            row.processed_at = now()
            self.s.commit()
        return len(rows)

    def handle(self, row: WhatsAppInbound):
        phone = row.phone
        conv = self.active_conversation(phone)
        desc = row.text if row.kind == "text" else f"[{row.kind}] {row.media.get('filename') if row.media else ''} {row.text or ''}".strip()
        ev = self.event(conv, phone, "in", row.kind, desc, {"message_id": row.message_id, "profile": row.profile_name})
        if conv is None:
            conv = self.start(row)
            if conv:
                ev.conversation_id = conv.id
                self.schedule(conv)          # waiting for the description / the company from now on
            row.conversation_id = conv.id if conv else None
            return
        row.conversation_id = conv.id
        conv.last_activity_at = now()
        if row.profile_name and not conv.profile_name:
            conv.profile_name = row.profile_name
        if conv.presence_asked_at is not None and conv.status in ("choosing", "collecting"):
            conv.presence_asked_at = None
            if self.on_presence_answer(conv, row):
                self.schedule(conv, row, nudge=False)
                return
        was = conv.status
        if row.kind in MEDIA and conv.status != "collecting":
            self.archive(conv, row)          # the whole conversation is kept, files too (owner 2026-10-17)
        if conv.status == "choosing":
            self.on_choice(conv, row)
        elif conv.status == "collecting":
            self.on_collect(conv, row)
        elif conv.status == "submitting":
            self.say(conv, phone, "busy")
        self.schedule(conv, row, nudge=was == "collecting")     # a chosen company gets the welcome (with buttons), not a nudge

    # ---------- waiting for the customer (flow «interaction») ----------
    def schedule(self, conv: WhatsAppConversation, row: Optional[WhatsAppInbound] = None, nudge: bool = True):
        """After every step: «are you there?» after the configured silence; in «collecting», the «finish / cancel»
        buttons again after a short pause of the customer (so they are always at the bottom of the chat)."""
        it = self.flow["interaction"]
        if conv.status not in ("choosing", "collecting"):
            conv.nudge_due_at = conv.presence_due_at = conv.presence_asked_at = None
            return
        conv.presence_due_at = now() + timedelta(seconds=it["presence_seconds"]) if it["presence_check"] else None
        content = row is not None and (row.kind in MEDIA or (row.kind == "text" and not self._is_command(row.text or "")))
        conv.nudge_due_at = (now() + timedelta(seconds=it["collect_prompt_seconds"])
                             if nudge and it["collect_prompt"] and it["buttons"] and conv.status == "collecting" and content else None)

    def _is_command(self, text: str) -> bool:
        ip = self.flow["match"]["ignore_punctuation"]
        words = self.flow["commands"]["finish"] + self.flow["commands"]["cancel"] + self.flow["start"]["keywords"]
        return norm_command(text, ip) in {norm_command(w, ip) for w in words}

    def on_presence_answer(self, conv: WhatsAppConversation, row: WhatsAppInbound) -> bool:
        """The answer to «are you still there?»: yes → what the bot waits for at this step; no → cancel. Anything else is
        a normal message (the customer is here) — returns False and it is handled as usual."""
        if row.kind != "text":
            return False
        ip = self.flow["match"]["ignore_punctuation"]
        t = norm_command(row.text or "", ip)
        it = self.flow["interaction"]
        if t in {norm_command(w, ip) for w in it["presence_no"]}:
            self.event(conv, conv.phone, "system", "presence:no", row.text)
            self.cancel(conv)
            return True
        if t in {norm_command(w, ip) for w in it["presence_yes"]}:
            self.event(conv, conv.phone, "system", "presence:yes", row.text)
            self.say(conv, conv.phone, "resume_choose" if conv.status == "choosing" else "resume_collect")
            return True
        return False

    def cancel(self, conv: WhatsAppConversation, text: Optional[str] = None):
        if text is not None:
            self.event(conv, conv.phone, "system", "command:cancel", text)
        for f in self.s.execute(select(WhatsAppFile).where(WhatsAppFile.conversation_id == conv.id)).scalars():
            self.s.delete(f)
        conv.texts = []
        self.close_conv(conv, "cancelled")
        conv.nudge_due_at = conv.presence_due_at = conv.presence_asked_at = None
        self.say(conv, conv.phone, "cancelled")

    def run_timers(self, phone: str) -> bool:
        """Sends what is due for the phone's active request (called by whatsapp_process under the phone lock, only
        when no message of the customer waits). «Are you there?» wins over the buttons when both are due."""
        conv = self.active_conversation(phone)
        if conv is None or conv.status not in ("choosing", "collecting"):
            return False
        t = now()
        if conv.presence_due_at and conv.presence_due_at <= t and conv.presence_asked_at is None:
            conv.presence_due_at = conv.nudge_due_at = None
            conv.presence_asked_at = t
            self.say(conv, phone, "still_there")
            return True
        if conv.nudge_due_at and conv.nudge_due_at <= t and conv.status == "collecting":
            conv.nudge_due_at = None
            self.say(conv, phone, "collect_prompt")
            return True
        return False

    def is_start(self, row: WhatsAppInbound) -> bool:
        if self.flow["start"]["mode"] == "any":
            return True
        if row.kind != "text":
            return False
        ip = self.flow["match"]["ignore_punctuation"]
        return norm_command(row.text or "", ip) in {norm_command(k, ip) for k in self.flow["start"]["keywords"]}

    def start(self, row: WhatsAppInbound) -> Optional[WhatsAppConversation]:
        phone = row.phone
        cooldown = self.flow["session"]["idle_help_cooldown_minutes"]
        if not self.is_start(row):
            if self._recent(phone, "message:idle_help", cooldown):
                self.event(None, phone, "system", "skip:idle_help", f"הודעת העזרה כבר נשלחה ב-{cooldown} הדקות האחרונות")
            else:
                self.say(None, phone, "idle_help")
            return None
        conv = WhatsAppConversation(ref=new_ref(), phone=phone, profile_name=row.profile_name, status="collecting",
                                    texts=[], started_at=now(), last_activity_at=now())
        self.s.add(conv)
        self.s.flush()
        self.event(conv, phone, "system", "start", f"פנייה חדשה {conv.ref}")
        # identification
        try:
            contacts = priority_ops.find_by_phone(self.priority, real_phone(phone))
        except PriorityError as e:
            self.event(conv, phone, "priority", "contact_lookup", str(e), ok=False)
            self.close_conv(conv, "error", f"חיפוש איש קשר ב-Priority נכשל: {e}")
            self.say(conv, phone, "error")
            self.alerts.append((f"WhatsApp: Priority לא זמין ({conv.ref})", str(e)))
            return conv
        excluded = list(getattr(self.priority, "last_excluded", []) or [])
        customers = priority_ops.by_customer(contacts)
        self.event(conv, phone, "priority", "contact_lookup",
                   f"נמצאו {len(contacts)} אנשי קשר ב-{len(customers)} לקוחות" if contacts else "לא נמצא איש קשר",
                   {"contacts": [priority_ops.contact_dict(c) for c in contacts][:10], "excluded": excluded}, ok=bool(contacts))
        if not customers:
            self.close_conv(conv, "rejected_unknown", "המספר לא נמצא באנשי הקשר הפעילים" + (f" (לקוח חסום: {excluded})" if excluded else ""))
            if self._recent(phone, "message:unknown", cooldown):
                self.event(conv, phone, "system", "skip:unknown", "הודעת «לא מזוהה» כבר נשלחה לאחרונה")
            else:
                self.say(conv, phone, "unknown")
            return conv
        if len(customers) > 1:
            mode = self.flow["identify"]["multi_customer"]
            if mode == "reject":
                self.close_conv(conv, "rejected_unknown", "המספר משויך לכמה לקוחות (לפי ההגדרות — לא פותחים)")
                self.say(conv, phone, "unknown")
                return conv
            if mode == "ask":
                conv.candidates = [priority_ops.contact_dict(c) for c in customers][:9]
                conv.status = "choosing"
                self.event(conv, phone, "system", "status", "איסוף פרטים ← בחירת חברה", {"candidates": len(conv.candidates)})
                self.say(conv, phone, "choose_company")
                return conv
        conv.contact = priority_ops.contact_dict(customers[0])
        if self.flow["start"]["mode"] == "any" and row.kind == "text" and self.flow["start"]["include_first_message"] \
                and not self._is_keyword(row.text):
            conv.texts = [{"at": now().isoformat(), "text": row.text}]
        self.after_identified(conv)
        return conv

    def _is_keyword(self, text: str) -> bool:
        ip = self.flow["match"]["ignore_punctuation"]
        return norm_command(text, ip) in {norm_command(k, ip) for k in self.flow["start"]["keywords"]}

    def after_identified(self, conv: WhatsAppConversation):
        lim = self.flow["limit"]
        if lim["enabled"]:
            try:
                count, rows = priority_ops.open_tickets_today(self.priority, priority_ops.to_contact(conv.contact), lim["statuses"], lim["scope"])
            except PriorityError as e:
                self.event(conv, conv.phone, "priority", "open_tickets", f"בדיקת הקריאות הפתוחות נכשלה — ממשיכים: {e}", ok=False)
                count, rows = 0, []
            else:
                self.event(conv, conv.phone, "priority", "open_tickets",
                           f"קריאות פתוחות היום ({', '.join(lim['statuses'])}): {count} מתוך {lim['max_open']}", {"tickets": rows[:20]})
            conv.open_count = count
            if count >= lim["max_open"]:
                self.close_conv(conv, "rejected_limit", f"{count} קריאות פתוחות היום")
                self.say(conv, conv.phone, "limit_reached")
                return
        conv.status = "collecting"
        logo = self.snap.get("logo") if self.flow["session"]["send_logo_with_welcome"] else None
        self.say(conv, conv.phone, "welcome", image=logo)

    def on_choice(self, conv: WhatsAppConversation, row: WhatsAppInbound):
        text = norm_command(row.text or "", True) if row.kind == "text" else ""
        if text in {norm_command(w) for w in self.flow["commands"]["cancel"]}:
            self.cancel(conv, row.text)
            return
        if text.isdigit() and 1 <= int(text) <= len(conv.candidates or []):
            chosen = conv.candidates[int(text) - 1]
            conv.contact = chosen
            self.event(conv, conv.phone, "system", "choice", f"נבחרה חברה: {chosen.get('custdes') or chosen.get('custname')}")
            self.after_identified(conv)
        else:
            self.say(conv, conv.phone, "choose_invalid")

    def on_collect(self, conv: WhatsAppConversation, row: WhatsAppInbound):
        ip = self.flow["match"]["ignore_punctuation"]
        if row.kind == "text":
            cmd = norm_command(row.text or "", ip)
            if cmd in {norm_command(w, ip) for w in self.flow["commands"]["cancel"]}:
                self.cancel(conv, row.text)
                return
            if cmd in {norm_command(w, ip) for w in self.flow["commands"]["finish"]}:
                self.event(conv, conv.phone, "system", "command:finish", row.text)
                if not any((t.get("text") or "").strip() for t in conv.texts or []):
                    self.say(conv, conv.phone, "no_description")
                    return
                self.submit(conv)
                return
            if (row.text or "").strip():
                conv.texts = list(conv.texts or []) + [{"at": now().isoformat(), "text": row.text}]
                self.say(conv, conv.phone, "text_received")
            return
        if row.kind in MEDIA:
            self.on_media(conv, row)
            return
        self.say(conv, conv.phone, "unsupported")

    def on_media(self, conv: WhatsAppConversation, row: WhatsAppInbound):
        f = self.flow["files"]
        media = row.media or {}
        if row.text and row.text.strip():   # a caption is part of the description
            conv.texts = list(conv.texts or []) + [{"at": now().isoformat(), "text": row.text}]
        name = guess_name(media, row.kind, media.get("mime") or "")
        rec = WhatsAppFile(conversation_id=conv.id, filename=name, mime=media.get("mime"), status="stored")
        self.s.add(rec)
        if row.kind not in f["kinds"]:
            rec.status = "rejected_type"
            conv.files_rejected += 1
            self.keep_content(rec, media, conv.phone)
            self.event(conv, conv.phone, "system", "file_rejected", f"{name}: סוג {row.kind} לא מותר", ok=False)
            self.say(conv, conv.phone, "file_type", {"filename": name})
            return
        if conv.files_accepted >= f["max_files"]:
            rec.status = "rejected_limit"
            conv.files_over_limit += 1
            self.keep_content(rec, media, conv.phone)
            self.event(conv, conv.phone, "system", "file_rejected", f"{name}: מעבר ל-{f['max_files']} קבצים", ok=False)
            self.say(conv, conv.phone, "file_over_limit", {"filename": name})
            return
        allowed = {e.strip().lower().lstrip(".") for e in (f.get("allowed_ext") or "").replace(";", ",").split(",") if e.strip()}
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if allowed and ext not in allowed:
            rec.status = "rejected_type"
            conv.files_rejected += 1
            self.keep_content(rec, media, conv.phone)
            self.event(conv, conv.phone, "system", "file_rejected", f"{name}: סיומת .{ext} לא ברשימה", ok=False)
            self.say(conv, conv.phone, "file_type", {"filename": name})
            return
        try:
            data, mime = self.prov(conv.phone).download(media)
        except ProviderError as e:
            rec.status, rec.error = "download_failed", str(e)
            conv.files_rejected += 1
            self.event(conv, conv.phone, "error", "file_download", f"{name}: {e}", ok=False)
            return
        rec.mime = mime or rec.mime
        rec.size = len(data)
        if rec.filename == guess_name({}, row.kind, "") and mime:
            rec.filename = guess_name({}, row.kind, mime)
        if len(data) > f["max_mb"] * 1024 * 1024:
            rec.status = "rejected_size"
            conv.files_rejected += 1
            if len(data) <= ARCHIVE_MAX_MB * 1024 * 1024:
                rec.data = data             # kept in the conversation, not attached to the ticket
            self.event(conv, conv.phone, "system", "file_rejected", f"{rec.filename}: {len(data) // 1024} KB — מעל {f['max_mb']}MB", ok=False)
            self.say(conv, conv.phone, "file_too_big", {"filename": rec.filename})
            return
        rec.data = data
        conv.files_accepted += 1
        self.event(conv, conv.phone, "system", "file_stored", f"{rec.filename} ({max(1, len(data) // 1024)} KB)",
                   {"mime": rec.mime, "size": len(data)})
        self.say(conv, conv.phone, "file_received", {"filename": rec.filename})

    # ---------- ticket ----------
    def ticket_html(self, conv: WhatsAppConversation) -> str:
        t = self.flow["ticket"]
        header = render(t["header"], self.values(conv))
        parts = []
        for item in conv.texts or []:
            txt = (item.get("text") or "").strip()
            if not txt:
                continue
            if t["message_times"]:
                try:
                    at = datetime.fromisoformat(item["at"]).astimezone(TZ).strftime("%H:%M")
                    txt = f"[{at}] {txt}"
                except (KeyError, ValueError):
                    pass
            parts.append(txt)
        rejected = self.s.execute(select(WhatsAppFile.filename, WhatsAppFile.status).where(
            WhatsAppFile.conversation_id == conv.id, WhatsAppFile.status.like("rejected%"))).all()
        body = "\n\n".join(([header] if header else []) + parts)
        if rejected:
            body += "\n\nקבצים שלא צורפו: " + ", ".join(f"{n}" for n, _ in rejected)
        name = (conv.contact or {}).get("name") or conv.profile_name or conv.phone
        return format_ticket_entry(name, conv.started_at.astimezone(TZ) if conv.started_at else datetime.now(TZ), body)

    def submit(self, conv: WhatsAppConversation):
        """Creates the ticket (or finds the one created despite an error), attaches files, sends the result."""
        contact = priority_ops.to_contact(conv.contact or {})
        conv.status = "submitting"
        conv.attempts = (conv.attempts or 0) + 1
        conv.subject = render(self.flow["ticket"]["subject"], self.values(conv))[:24]
        if not conv.ticket_no:
            self.say(conv, conv.phone, "submitting")
            if conv.create_attempted_at:          # an earlier attempt may have created it
                found = self._find_existing(conv, contact)
                if found:
                    conv.ticket_no = found
                    self.event(conv, conv.phone, "priority", "ticket_found", f"קריאה {found} נמצאה מניסיון קודם")
            if not conv.ticket_no:
                conv.create_attempted_at = now()
                self.s.commit()                   # the attempt is on record before the POST
                payload = TicketPayload(contact=contact, subject=conv.subject, html_text=self.ticket_html(conv),
                                        technician=self.flow["ticket"]["technician"])
                try:
                    conv.ticket_no = self.priority.create_ticket(payload)
                except PriorityError as e:
                    self.event(conv, conv.phone, "priority", "ticket_create", str(e), {"subject": conv.subject}, ok=False)
                    found = self._find_existing(conv, contact)
                    if found:
                        conv.ticket_no = found
                        self.close_conv(conv, "review", f"Priority החזיר שגיאה אבל הקריאה {found} קיימת: {e}")
                        self.say(conv, conv.phone, "exists_after_error")
                        self.alerts.append((f"WhatsApp: קריאה {found} נפתחה עם שגיאה ({conv.ref})", str(e)))
                    else:
                        self.close_conv(conv, "review", f"פתיחת הקריאה לא אושרה: {e}")
                        self.say(conv, conv.phone, "unconfirmed")
                        self.alerts.append((f"WhatsApp: פתיחת קריאה לא אושרה ({conv.ref})", str(e)))
                    return
                self.event(conv, conv.phone, "priority", "ticket_create", f"נפתחה קריאה {conv.ticket_no}",
                           {"subject": conv.subject, "custname": contact.custname, "name": contact.name})
        self.s.commit()
        self.upload_files(conv)
        self.finish_success(conv, contact)

    def _find_existing(self, conv: WhatsAppConversation, contact) -> Optional[str]:
        since = (conv.create_attempted_at or conv.started_at or now()) - timedelta(minutes=5)
        try:
            found = self.priority.find_recent_ticket(contact.custname, conv.subject, since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        except PriorityError as e:
            self.event(conv, conv.phone, "priority", "ticket_lookup", f"בדיקת קריאה קיימת נכשלה: {e}", ok=False)
            return None
        self.event(conv, conv.phone, "priority", "ticket_lookup",
                   f"נמצאה קריאה {found} לפי הנושא «{conv.subject}»" if found else f"לא נמצאה קריאה עם הנושא «{conv.subject}»")
        return found

    def upload_files(self, conv: WhatsAppConversation):
        files = self.s.execute(select(WhatsAppFile).where(WhatsAppFile.conversation_id == conv.id, WhatsAppFile.status == "stored")
                               .order_by(WhatsAppFile.created_at)).scalars().all()
        for f in files:
            if not f.data:
                f.status, f.error = "upload_failed", "התוכן לא נשמר"
                continue
            mime = f.mime or "application/octet-stream"
            if mime == "application/octet-stream":
                mime = mimetypes.guess_type(f.filename)[0] or mime
            att = Attachment(filename=f.filename, content_type=mime, size=len(f.data),
                             data_uri=f"data:{mime};base64,{base64.b64encode(bytes(f.data)).decode()}")
            errors = self.priority.add_attachments(conv.ticket_no, [att])
            if errors:
                f.status, f.error = "upload_failed", errors[0]
                self.event(conv, conv.phone, "priority", "attachment", errors[0], {"file": f.filename}, ok=False)
            else:
                f.status = "uploaded"
                self.event(conv, conv.phone, "priority", "attachment", f"{f.filename} צורף לקריאה {conv.ticket_no}")
        self.s.commit()

    def finish_success(self, conv: WhatsAppConversation, contact):
        t = self.flow["ticket"]
        lim = self.flow["limit"]
        extra: dict = {}
        secret = None
        # may another ticket be opened today?
        can_more = True
        if lim["enabled"]:
            try:
                count, _ = priority_ops.open_tickets_today(self.priority, contact, lim["statuses"], lim["scope"])
                conv.open_count = count
                can_more = count < lim["max_open"]
            except PriorityError:
                pass
        vals = self.values(conv)
        extra["new_ticket_hint"] = self.message_text("new_ticket_hint" if can_more else "new_ticket_limit_hint", vals) or ""
        extra["over_limit_note"] = (self.message_text("over_limit_note", vals) or "") if conv.files_over_limit else ""
        extra["credentials"] = ""
        if t["send_credentials"]:
            try:
                user, password = priority_ops.portal_credentials(self.priority, contact, t["user_field"], t["password_field"])
            except PriorityError as e:
                user, password = "", ""
                self.event(conv, conv.phone, "priority", "credentials", f"קריאת פרטי הכניסה נכשלה: {e}", ok=False)
            if user and password:
                secret = None if t["log_password"] else password
                extra["credentials"] = self.message_text("credentials", {**vals, "portal_user": user, "portal_password": password}) or ""
                self.event(conv, conv.phone, "priority", "credentials",
                           f"פרטי הכניסה נמצאו (משתמש {user}{'' if t['log_password'] else ', הסיסמה מוסתרת ביומן'})")
            else:
                extra["credentials"] = self.message_text("credentials_missing", vals) or ""
                self.event(conv, conv.phone, "priority", "credentials", "אין פרטי כניסה לאיש הקשר ב-Priority", ok=False)
        self.say(conv, conv.phone, "created", extra, secret=secret)
        self.close_conv(conv, "done")
        self.s.commit()             # the files stay with the conversation (owner 2026-10-17) — «ניקוי קבצים» removes old content

    # ---------- housekeeping ----------
    def expire_idle(self) -> int:
        minutes = self.flow["session"]["timeout_minutes"]
        q = select(WhatsAppConversation).where(WhatsAppConversation.status.in_(("choosing", "collecting")),
                                               WhatsAppConversation.last_activity_at < now() - timedelta(minutes=minutes))
        convs = self.s.execute(q).scalars().all()
        for conv in convs:
            self.close_conv(conv, "expired", f"אין פעילות {minutes} דקות")
            self.say(conv, conv.phone, "expired")
            self.s.commit()
        return len(convs)

    def stuck_submits(self) -> int:
        """A submit interrupted (worker restart) stays "submitting": after 10 minutes it goes to review."""
        q = select(WhatsAppConversation).where(WhatsAppConversation.status == "submitting",
                                               WhatsAppConversation.last_activity_at < now() - timedelta(minutes=10))
        convs = self.s.execute(q).scalars().all()
        for conv in convs:
            self.close_conv(conv, "review", "פתיחת הקריאה נקטעה (העובד הופעל מחדש?) — יש לבדוק ב-Priority ולנסות שוב")
            self.alerts.append((f"WhatsApp: פתיחת קריאה נקטעה ({conv.ref})", conv.error))
            self.s.commit()
        return len(convs)
