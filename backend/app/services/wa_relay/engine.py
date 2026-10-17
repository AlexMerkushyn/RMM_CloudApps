"""
The «בוט טכנאים» flow (docs/WA_RELAY.md). Synchronous: runs in Celery (tasks/wa_relay_tasks.py) inside `db.run_sync`
under one Redis lock for the whole bot, so a customer's and a technician's messages are handled strictly in order.

A request ("channel", wr_sessions) of a customer:
  menu → choosing → waiting_tech → collecting → open → closed
  or cancelled / declined / no_answer / expired / error.
The technician's personal number is used only to send to him / her — it never appears in anything sent to a customer.
Everything the bot says comes from the flow messages (flow_config.MESSAGES); every step is written to wr_events.
Simulator: customers "sim<phone>", technicians "simt<id>" — nothing leaves the server (`prov`).
"""
import logging
import re
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.wa_relay import WrEvent, WrFile, WrInbound, WrSession, WrTechnician
from app.services.wa_relay.flow_config import MEDIA_KINDS, PLACEHOLDERS, SERVICE_KEYS
from app.services.whatsapp.providers import Provider, ProviderError, SimulatorProvider, guess_name

log = logging.getLogger(__name__)

ACTIVE = ("menu", "choosing", "waiting_tech", "collecting", "open")
TECH_BUSY = ("waiting_tech", "collecting", "open")
CHANNEL = ("collecting", "open")
STATUS_HE = {
    "menu": "בחירת שירות", "choosing": "בחירת טכנאי", "waiting_tech": "ממתין לטכנאי", "collecting": "איסוף תמונות",
    "open": "ערוץ פתוח", "closed": "נסגר", "cancelled": "בוטל", "declined": "הטכנאי סירב", "no_answer": "הטכנאי לא ענה",
    "expired": "פג תוקף", "error": "תקלה",
}
QUIET_SKIP = {"text_received", "photo_received"}
SIM_PREFIX = "sim"
SIM_TECH = "simt"
MORE_ID = "__more"
PAGE = 9            # Meta lists have up to 10 rows: 9 technicians + «עוד»
ARCHIVE_MAX_MB = 100  # the content of a file is kept up to this size (WhatsApp sends at most 100 MB)


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_ref() -> str:
    return "T" + secrets.token_hex(3).upper()


def norm(text: Optional[str], ignore_punct: bool = True) -> str:
    t = unicodedata.normalize("NFKC", text or "").strip().lower()
    if ignore_punct:
        t = "".join(ch for ch in t if ch.isalnum() or ch.isspace() or ch == "_")
    return re.sub(r"\s+", " ", t).strip()


def real_phone(phone: str) -> str:
    return phone[len(SIM_PREFIX):] if phone.startswith(SIM_PREFIX) and not phone.startswith(SIM_TECH) else phone


def local_phone(phone: str) -> str:
    p = real_phone(phone or "")
    return "0" + p[3:] if p.startswith("972") else p


def tech_alias(t: WrTechnician) -> str:
    """The simulator address of a technician — the simulator never uses the real number."""
    return SIM_TECH + t.id.hex[:10]


def render(template: str, values: dict) -> str:
    def repl(m):
        k = m.group(1)
        return str(values.get(k, "")) if k in PLACEHOLDERS else m.group(0)
    text = re.sub(r"\{(\w+)\}", repl, template or "")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in text.split("\n"))).strip()


def _aware(t: Optional[datetime]) -> Optional[datetime]:
    return t.replace(tzinfo=timezone.utc) if t is not None and t.tzinfo is None else t


class RelayEngine:
    def __init__(self, s: Session, snap: dict, provider: Provider):
        self.s = s
        self.snap = snap
        self.flow = snap["flow"]
        self.provider = provider
        self.simulator = SimulatorProvider()
        self.alerts: list[tuple[str, str]] = []
        self._techs: Optional[list[WrTechnician]] = None

    # ---------- infrastructure ----------
    def prov(self, address: str) -> Provider:
        return self.simulator if (address or "").startswith(SIM_PREFIX) else self.provider

    @property
    def techs(self) -> list[WrTechnician]:
        if self._techs is None:
            self._techs = list(self.s.execute(select(WrTechnician).order_by(WrTechnician.order, WrTechnician.display_name)).scalars())
        return self._techs

    def tech_by_address(self, phone: str) -> Optional[WrTechnician]:
        if phone.startswith(SIM_TECH):
            return next((t for t in self.techs if tech_alias(t) == phone), None)
        return next((t for t in self.techs if t.phone == phone), None)

    def words(self, key: str) -> list[str]:
        ip = self.flow["match"]["ignore_punctuation"]
        return [norm(w, ip) for w in self.flow["commands"][key]]

    def is_cmd(self, text: Optional[str], key: str) -> bool:
        return bool(text) and norm(text, self.flow["match"]["ignore_punctuation"]) in self.words(key)

    def event(self, sess: Optional[WrSession], phone: Optional[str], party: Optional[str], direction: str, kind: str,
              text: Optional[str] = None, details: Optional[dict] = None, ok: bool = True, pmid: Optional[str] = None) -> WrEvent:
        ev = WrEvent(session_id=sess.id if sess else None, phone=phone, party=party, direction=direction, kind=kind[:40], text=text,
                     details=details, ok=ok, provider_message_id=pmid, delivery="sent" if pmid and direction == "out" else None)
        self.s.add(ev)
        self.s.flush()
        return ev

    def values(self, sess: Optional[WrSession], extra: Optional[dict] = None) -> dict:
        f, c = self.flow, self.flow["commands"]
        v = {
            "client_name": (sess.client_name if sess else "") or (local_phone(sess.client_phone) if sess else "") or "לקוח/ה",
            "client_phone": local_phone(sess.client_phone) if sess and f["relay"]["show_client_phone"] else "",
            "tech_name": (sess.tech_name if sess else "") or "", "ref": sess.ref if sess else "",
            "service": self.service_label(sess.service) if sess and sess.service else "",
            "max_photos": f["photos"]["max_photos"], "max_mb": f["photos"]["max_mb"], "photos_count": sess.photos if sess else 0,
            "finish_word": c["finish"][0], "cancel_word": c["cancel"][0], "close_word": c["close"][0], "yes_word": c["yes"][0],
            "no_word": c["no"][0], "available_word": c["available"][0], "unavailable_word": c["unavailable"][0],
            "minutes": f["timers"]["inactivity_minutes"], "bot_name": self.snap.get("bot_name") or "",
            "services_menu": "\n".join(f"{i}. {label}" for i, (_, label) in enumerate(self.services(), 1)),
        }
        v.update(extra or {})
        return v

    def message_text(self, key: str, values: dict) -> Optional[str]:
        m = self.flow["messages"].get(key) or {}
        if not m.get("enabled") or not (m.get("text") or "").strip():
            return None
        return render(m["text"], values)

    # ---------- sending ----------
    def say(self, sess: Optional[WrSession], to: str, party: str, key: str, extra: Optional[dict] = None,
            buttons: Optional[list] = None) -> bool:
        """A flow message (if enabled) to `to`, with buttons when the flow uses them (a provider that cannot → text)."""
        text = self.message_text(key, self.values(sess, extra))
        if text is None:
            if key not in QUIET_SKIP:
                self.event(sess, to, party, "system", f"skip:{key}", "ההודעה כבויה בהגדרות — לא נשלחה")
            return False
        return self.send_text(sess, to, party, f"message:{key}", text, buttons if self.flow["interaction"]["buttons"] else None)

    def send_text(self, sess, to, party, kind, text, buttons=None) -> bool:
        details: dict = {}
        try:
            if buttons:
                try:
                    sent = self.prov(to).send_buttons(real_phone(to), text, buttons)
                    details["buttons"] = [{"id": b, "title": t} for b, t in buttons]
                except (ProviderError, NotImplementedError) as e:
                    if isinstance(e, ProviderError) and e.transient:
                        raise
                    details["buttons_fallback"] = str(e)[:200] or "הספק לא תומך בכפתורים"
                    sent = self.prov(to).send_text(real_phone(to), text)
            else:
                sent = self.prov(to).send_text(real_phone(to), text)
        except ProviderError as e:
            self.event(sess, to, party, "error", kind, text, {"error": str(e)}, ok=False)
            return False
        self.event(sess, to, party, "out", kind, text, details or None, pmid=sent.message_id)
        return True

    def send_file(self, sess, to, party, kind, data: bytes, mime: str, filename: str, caption: str = "") -> bool:
        try:
            p = self.prov(to)
            sent = (p.send_image if (mime or "").startswith("image/") else p.send_document)(real_phone(to), data, mime, filename, caption=caption)
        except (ProviderError, NotImplementedError) as e:
            self.event(sess, to, party, "error", kind, caption or filename, {"error": str(e) or "הספק לא תומך", "file": filename}, ok=False)
            return False
        self.event(sess, to, party, "out", kind, caption or None, {"file": filename, "mime": mime}, pmid=sent.message_id)
        return True

    def yes_no(self) -> list:
        c = self.flow["commands"]
        return [(c["yes"][0], c["yes"][0]), (c["no"][0], c["no"][0])]

    def finish_cancel(self) -> list:
        c = self.flow["commands"]
        return [(c["finish"][0], c["finish"][0]), (c["cancel"][0], c["cancel"][0])]

    # ---------- services and technicians ----------
    def services(self) -> list[tuple[str, str]]:
        sv = self.flow["services"]
        return [(k, sv[k]["label"]) for k in SERVICE_KEYS if sv[k]["enabled"]]

    def service_label(self, key: str) -> str:
        return dict(self.services()).get(key) or key

    def available_techs(self, sess: WrSession) -> list[WrTechnician]:
        return [t for t in self.techs if t.active and t.available]

    def busy(self, t: WrTechnician, sess: WrSession) -> bool:
        q = select(WrSession.id).where(WrSession.technician_id == t.id, WrSession.simulated == sess.simulated,
                                       WrSession.status.in_(TECH_BUSY), WrSession.id != sess.id).limit(1)
        return self.s.execute(q).first() is not None

    def techs_page(self, sess: WrSession) -> tuple[list, str]:
        """(buttons, the numbered text) of the current page of the technicians offered to this customer."""
        ids = sess.offered or []
        by_id = {str(t.id): t for t in self.techs}
        listed = [(i, by_id[x]) for i, x in enumerate(ids, 1) if x in by_id]
        if len(listed) > 10:
            pages = (len(listed) + PAGE - 1) // PAGE
            sess.page %= pages
            chunk = listed[sess.page * PAGE:(sess.page + 1) * PAGE]
        else:
            chunk = listed
        buttons = [(str(i), t.display_name) for i, t in chunk]
        if len(listed) > 10:
            buttons.append((MORE_ID, self.flow["commands"]["more"][0]))
        return buttons, "\n".join(f"{i}. {t.display_name}" for i, t in chunk)

    def offer_techs(self, sess: WrSession, key: str = "choose_tech", extra: Optional[dict] = None) -> None:
        techs = self.available_techs(sess)
        if not techs:
            self.say(sess, sess.client_phone, "client", "no_techs")
            self.finish(sess, "closed", "no_techs")
            return
        sess.status = "choosing"
        if key == "choose_tech":
            sess.offered = [str(t.id) for t in techs]
            sess.page = 0
        buttons, text = self.techs_page(sess)
        self.say(sess, sess.client_phone, "client", key, {"techs_menu": text, **(extra or {})}, buttons)

    # ---------- the main loop ----------
    def process_all(self, limit: int = 200) -> int:
        """Pending messages in arrival order, then the timers. Commits after every message."""
        rows = list(self.s.execute(select(WrInbound).where(WrInbound.processed_at.is_(None)).order_by(WrInbound.id).limit(limit)).scalars())
        for row in rows:
            try:
                self.handle(row)
            except Exception as e:      # one bad message must not block the others
                log.exception("wa_relay: message %s failed", row.id)
                self.s.rollback()
                row = self.s.get(WrInbound, row.id)
                row.error = str(e)[:500]
                self.event(None, row.phone, None, "error", "internal", f"תקלה בטיפול בהודעה: {str(e)[:300]}", ok=False)
                self.alerts.append(("בוט טכנאים: תקלה בטיפול בהודעה", f"{row.phone}: {e}"))
            row.processed_at = now()
            self.s.commit()
        self.run_timers()
        self.s.commit()
        return len(rows)

    def handle(self, row: WrInbound) -> None:
        tech = self.tech_by_address(row.phone)
        if tech is not None and (tech.active or row.phone.startswith(SIM_TECH)):
            self.on_tech(tech, row)
        else:
            self.on_client(row)

    def log_in(self, sess, row, party) -> None:
        d = {"media": {k: v for k, v in (row.media or {}).items() if k != "data"}} if row.media else None
        self.event(sess, row.phone, party, "in", row.kind, row.text, d)
        row.session_id = sess.id if sess else None

    # ---------- the customer ----------
    def client_session(self, phone: str) -> Optional[WrSession]:
        q = select(WrSession).where(WrSession.client_phone == phone, WrSession.status.in_(ACTIVE)).order_by(WrSession.started_at.desc()).limit(1)
        return self.s.execute(q).scalars().first()

    def on_client(self, row: WrInbound) -> None:
        sess = self.client_session(row.phone)
        t = now()
        if sess is None:
            sess = WrSession(ref=new_ref(), client_phone=row.phone, client_name=(row.profile_name or "")[:255] or None,
                             simulated=row.phone.startswith(SIM_PREFIX), status="menu", last_client_at=t, last_activity_at=t)
            self.s.add(sess)
            self.s.flush()
            self.log_in(sess, row, "client")
            self.event(sess, None, None, "system", "session", f"פנייה חדשה {sess.ref}")
            self.show_services(sess)
            return
        self.log_in(sess, row, "client")
        if row.profile_name and not sess.client_name:
            sess.client_name = row.profile_name[:255]
        sess.last_client_at = t
        sess.last_activity_at = t
        text = row.text if row.kind == "text" else None
        st = sess.status
        if row.kind in MEDIA_KINDS and st in ("menu", "choosing", "waiting_tech"):
            self.keep(sess, row, "client", "archived")        # a file before the channel: kept, not passed on
        if st in ("menu", "choosing") and self.is_cmd(text, "cancel"):
            return self.cancel(sess)
        if st == "menu":
            return self.on_menu(sess, text)
        if st == "choosing":
            return self.on_choose(sess, text)
        if st == "waiting_tech":
            if self.is_cmd(text, "cancel"):
                return self.cancel(sess)
            self.say(sess, sess.client_phone, "client", "still_waiting", buttons=[(self.flow["commands"]["cancel"][0],) * 2])
            return
        if st == "collecting":
            return self.on_collect(sess, row, text)
        if st == "open":
            if (self.is_cmd(text, "cancel") or self.is_cmd(text, "close")) and self.flow["relay"]["client_can_close"]:
                return self.client_close(sess)
            return self.relay(sess, row, "client")

    def show_services(self, sess: WrSession) -> None:
        items = self.services()
        if len(items) == 1 and self.flow["services"]["skip_single"]:
            sess.service = items[0][0]
            return self.offer_techs(sess)
        sess.status = "menu"
        self.say(sess, sess.client_phone, "client", "menu", buttons=[(label, label) for _, label in items])

    def on_menu(self, sess: WrSession, text: Optional[str]) -> None:
        items = self.services()
        n = norm(text)
        pick = None
        for i, (k, label) in enumerate(items, 1):
            if n in (str(i), norm(k), norm(label)):
                pick = k
        if pick is None:
            self.say(sess, sess.client_phone, "client", "menu_invalid", buttons=[(label, label) for _, label in items])
            return
        sess.service = pick
        self.event(sess, None, None, "system", "service", f"שירות: {self.service_label(pick)}")
        self.offer_techs(sess)

    def on_choose(self, sess: WrSession, text: Optional[str]) -> None:
        n = norm(text)
        if n in (MORE_ID, *self.words("more")):
            sess.page += 1
            buttons, menu = self.techs_page(sess)
            self.say(sess, sess.client_phone, "client", "choose_tech", {"techs_menu": menu}, buttons)
            return
        by_id = {str(t.id): t for t in self.techs}
        offered = [by_id[x] for x in (sess.offered or []) if x in by_id]
        pick = None
        if n.isdigit() and 1 <= int(n) <= len(offered):
            pick = offered[int(n) - 1]
        else:
            pick = next((t for t in offered if norm(t.display_name) == n), None)
        if pick is None or not (pick.active and pick.available):
            buttons, menu = self.techs_page(sess)
            self.say(sess, sess.client_phone, "client", "choose_invalid", {"techs_menu": menu}, buttons)
            return
        if self.busy(pick, sess):
            sess.tech_name = pick.display_name
            self.event(sess, None, None, "system", "tech_busy", f"{pick.display_name} עסוק/ה עם לקוח אחר")
            buttons, menu = self.techs_page(sess)
            self.say(sess, sess.client_phone, "client", "tech_busy", {"techs_menu": menu}, buttons)
            sess.tech_name = None
            return
        sess.technician_id = pick.id
        sess.tech_name = pick.display_name
        sess.tech_address = tech_alias(pick) if sess.simulated else pick.phone
        sess.status = "waiting_tech"
        sess.consent_asked_at = now()
        sess.consent_reminded_at = None
        self.event(sess, None, None, "system", "tech_chosen", f"נבחר/ה {pick.display_name}")
        if not self.ask_consent(sess, pick, reminder=False):
            self.say(sess, sess.client_phone, "client", "tech_unreachable")
            self.finish(sess, "error", "tech_unreachable")
            self.alerts.append(("בוט טכנאים: לא ניתן לפנות לטכנאי", f"{pick.display_name}: שליחת הבקשה נכשלה (פנייה {sess.ref}). בדקו את התבנית ב-Meta."))
            return
        self.say(sess, sess.client_phone, "client", "waiting_tech", buttons=[(self.flow["commands"]["cancel"][0],) * 2])

    def ask_consent(self, sess: WrSession, t: WrTechnician, reminder: bool) -> bool:
        """«open a channel?» to the technician: buttons inside Meta's 24-hour window, the approved template outside it."""
        key = "tech_consent_reminder" if reminder else "tech_consent"
        tp = self.flow["templates"]
        last = _aware(t.last_inbound_at)
        outside = last is None or last < now() - timedelta(hours=tp["window_hours"])
        if tp["enabled"] and tp["name"] and outside and not sess.simulated and self.provider.name == "meta":
            vals = self.values(sess)
            params = [render(p, vals) for p in tp["params"]]
            try:
                sent = self.provider.send_template(sess.tech_address, tp["name"], tp["language"], params)
            except (ProviderError, NotImplementedError) as e:
                self.event(sess, sess.tech_address, "tech", "error", f"template:{key}", tp["name"], {"error": str(e), "params": params}, ok=False)
                return False
            self.event(sess, sess.tech_address, "tech", "out", f"template:{key}", f"[תבנית {tp['name']}] " + " | ".join(params),
                       {"template": tp["name"], "params": params}, pmid=sent.message_id)
            return True
        if not self.message_text(key, self.values(sess)):
            key = "tech_consent"          # the reminder is off — repeat the request itself
        return self.say(sess, sess.tech_address, "tech", key, buttons=self.yes_no())

    def on_collect(self, sess: WrSession, row: WrInbound, text: Optional[str]) -> None:
        f = self.flow
        if self.is_cmd(text, "cancel"):
            return self.client_close(sess)
        if self.is_cmd(text, "finish"):
            return self.send_collected(sess)
        self.schedule_nudge(sess)
        if row.kind == "text":
            if f["photos"]["collect_texts"]:
                sess.texts = [*(sess.texts or []), {"at": now().isoformat(), "text": row.text or ""}]
                self.say(sess, sess.client_phone, "client", "text_received")
            else:
                self.relay(sess, row, "client")
            return
        if row.kind not in f["photos"]["kinds"]:
            if row.kind in MEDIA_KINDS:
                self.keep(sess, row, "client", "rejected_type")
            self.say(sess, sess.client_phone, "client", "unsupported")
            return
        if sess.photos >= f["photos"]["max_photos"]:
            self.keep(sess, row, "client", "rejected_limit")
            self.say(sess, sess.client_phone, "client", "photo_over_limit", buttons=self.finish_cancel())
            return
        try:
            data, mime = self.prov(row.phone).download(row.media or {})
        except (ProviderError, NotImplementedError) as e:
            self.event(sess, row.phone, "client", "error", "download", str(e), ok=False)
            self.say(sess, sess.client_phone, "client", "photo_failed")
            return
        name = guess_name(row.media or {}, row.kind, mime)
        if len(data) > f["photos"]["max_mb"] * 1024 * 1024:
            self.s.add(WrFile(session_id=sess.id, filename=name, mime=mime, size=len(data), status="rejected_size", sender="client",
                              data=data if len(data) <= ARCHIVE_MAX_MB * 1024 * 1024 else None))
            self.say(sess, sess.client_phone, "client", "photo_too_big")
            return
        self.s.add(WrFile(session_id=sess.id, filename=name, mime=mime, size=len(data), caption=row.text, data=data, status="stored", sender="client"))
        sess.photos += 1
        self.say(sess, sess.client_phone, "client", "photo_received")

    def keep(self, sess: WrSession, row: WrInbound, sender: str, status: str, data: Optional[bytes] = None, mime: Optional[str] = None) -> None:
        """A file not passed on (too big, a kind not allowed, over the limit, before the channel is open) is kept with the
        channel too (owner 2026-10-17): its content is downloaded when we do not have it yet (up to ARCHIVE_MAX_MB)."""
        media = row.media or {}
        if data is None:
            try:
                data, mime = self.prov(row.phone).download(media)
            except (ProviderError, NotImplementedError):
                data = None
        mime = mime or media.get("mime")
        self.s.add(WrFile(session_id=sess.id, filename=guess_name(media, row.kind, mime or ""), mime=mime, size=len(data) if data else None,
                          caption=row.text, data=data if data and len(data) <= ARCHIVE_MAX_MB * 1024 * 1024 else None, status=status, sender=sender))

    def schedule_open_prompt(self, sess: WrSession) -> None:
        """An open channel: after the configured quiet («open_prompt_seconds», 10 by default) the bot reminds that the
        channel is open, with the «סגירה» button — so it is always at the bottom of the chat (owner 2026-10-17). Once per
        quiet moment: the next message starts the count again."""
        tm = self.flow["timers"]
        sess.nudge_due_at = (now() + timedelta(seconds=tm["open_prompt_seconds"])
                             if sess.status == "open" and tm["open_prompt"] and self.flow["interaction"]["buttons"] else None)

    def open_prompt(self, sess: WrSession) -> None:
        close = [(self.flow["commands"]["close"][0],) * 2]
        self.say(sess, sess.tech_address, "tech", "open_prompt_tech", buttons=close)
        if self.flow["relay"]["client_can_close"]:
            self.say(sess, sess.client_phone, "client", "open_prompt_client", buttons=close)

    def schedule_nudge(self, sess: WrSession) -> None:
        tm = self.flow["timers"]
        sess.nudge_due_at = now() + timedelta(seconds=tm["collect_prompt_seconds"]) if tm["collect_prompt"] and self.flow["interaction"]["buttons"] else None

    def stored_files(self, sess: WrSession) -> list[WrFile]:
        return list(self.s.execute(select(WrFile).where(WrFile.session_id == sess.id, WrFile.status == "stored").order_by(WrFile.created_at)).scalars())

    def send_collected(self, sess: WrSession, quiet: bool = False) -> bool:
        """«סיימתי»: the collected photos and texts go to the technician; the channel is open both ways from now on."""
        files, texts = self.stored_files(sess), list(sess.texts or [])
        if not files and not texts:
            if not quiet:
                self.say(sess, sess.client_phone, "client", "nothing_to_send", buttons=self.finish_cancel())
            return False
        to = sess.tech_address
        if files:
            self.say(sess, to, "tech", "tech_photos_header", {"photos_count": len(files)})
        prefix = self.prefix(sess, "client")
        for t in texts:
            if self.send_text(sess, to, "tech", "relay:text", f"{prefix} {t['text']}".strip() if prefix else t["text"]):
                sess.forwarded += 1
        sent = 0
        for fl in files:
            ok = self.send_file(sess, to, "tech", "relay:photo", bytes(fl.data or b""), fl.mime or "image/jpeg", fl.filename, fl.caption or "")
            fl.status = "sent" if ok else "failed"
            sent += ok                       # the content stays with the channel (owner 2026-10-17)
        sess.forwarded += sent
        sess.texts = []
        sess.nudge_due_at = None
        self.event(sess, None, None, "system", "photos_sent", f"הועברו {sent} מתוך {len(files)} תמונות ו-{len(texts)} הודעות")
        if sess.status == "collecting":
            sess.status = "open"
            sess.last_activity_at = now()
            if not quiet:
                self.say(sess, sess.client_phone, "client", "photos_sent")
        self.schedule_open_prompt(sess)
        return True

    def prefix(self, sess: WrSession, sender: str) -> str:
        tpl = self.flow["relay"]["client_prefix" if sender == "client" else "tech_prefix"]
        return render(tpl, self.values(sess)) if tpl.strip() else ""

    def relay(self, sess: WrSession, row: WrInbound, sender: str) -> None:
        """A message of one side passed at once to the other side (text, or a file of the kinds allowed in an open channel)."""
        to, party = (sess.tech_address, "tech") if sender == "client" else (sess.client_phone, "client")
        fail_key = "relay_failed" if sender == "client" else "tech_relay_failed"
        unsupported = "unsupported" if sender == "client" else "tech_unsupported"
        back = sess.client_phone if sender == "client" else sess.tech_address
        prefix = self.prefix(sess, sender)
        if row.kind == "text":
            ok = self.send_text(sess, to, party, "relay:text", f"{prefix} {row.text or ''}".strip() if prefix else (row.text or ""))
        elif row.kind in self.flow["photos"]["kinds_open"]:
            try:
                data, mime = self.prov(row.phone).download(row.media or {})
            except (ProviderError, NotImplementedError) as e:
                self.event(sess, row.phone, sender, "error", "download", str(e), ok=False)
                self.say(sess, back, sender, fail_key)
                return
            if len(data) > self.flow["photos"]["max_mb"] * 1024 * 1024:
                self.keep(sess, row, sender, "rejected_size", data, mime)
                self.say(sess, back, sender, "photo_too_big" if sender == "client" else fail_key)
                return
            caption = f"{prefix} {row.text}".strip() if prefix and row.text else (row.text or prefix)
            name = guess_name(row.media or {}, row.kind, mime)
            ok = self.send_file(sess, to, party, f"relay:{row.kind}", data, mime, name, caption)
            # the whole conversation is kept, its files too (owner 2026-10-17)
            self.s.add(WrFile(session_id=sess.id, filename=name, mime=mime, size=len(data), caption=row.text, data=data,
                              status="sent" if ok else "failed", sender=sender))
        else:
            if row.kind in MEDIA_KINDS:
                self.keep(sess, row, sender, "rejected_type")
            self.say(sess, back, sender, unsupported)
            return
        if ok:
            sess.forwarded += 1
            self.schedule_open_prompt(sess)
        else:
            self.say(sess, back, sender, fail_key)

    # ---------- the technician ----------
    def tech_session(self, t: WrTechnician, simulated: bool) -> Optional[WrSession]:
        q = (select(WrSession).where(WrSession.technician_id == t.id, WrSession.simulated == simulated, WrSession.status.in_(TECH_BUSY))
             .order_by(WrSession.started_at.desc()).limit(1))
        return self.s.execute(q).scalars().first()

    def on_tech(self, t: WrTechnician, row: WrInbound) -> None:
        simulated = row.phone.startswith(SIM_TECH)
        if not simulated:
            t.last_inbound_at = now()
        sess = self.tech_session(t, simulated)
        self.log_in(sess, row, "tech")
        text = row.text if row.kind == "text" else None
        tmp = WrSession(tech_name=t.display_name, client_phone="", ref="")      # values for messages without a channel
        if self.is_cmd(text, "unavailable"):
            t.available = False
            self.event(sess, None, None, "system", "tech_unavailable", f"{t.display_name}: לא זמין/ה")
            self.say(sess, row.phone, "tech", "tech_set_unavailable")
            return
        if self.is_cmd(text, "available"):
            t.available = True
            self.event(sess, None, None, "system", "tech_available", f"{t.display_name}: זמין/ה")
            self.say(sess, row.phone, "tech", "tech_set_available")
            return
        if sess is None:
            self.event(None, row.phone, "tech", "system", "no_channel", "אין ערוץ פתוח — ההודעה לא הועברה")
            self.say(tmp, row.phone, "tech", "tech_no_channel")
            return
        sess.last_tech_at = now()
        if sess.status == "waiting_tech":
            if self.is_cmd(text, "yes"):
                return self.consent_yes(sess)
            if self.is_cmd(text, "no"):
                return self.consent_no(sess)
            self.say(sess, row.phone, "tech", "tech_consent_answer", buttons=self.yes_no())
            return
        if sess.close_asked_at is not None:
            if self.is_cmd(text, "yes"):
                return self.close(sess, "tech_inactive")
            if self.is_cmd(text, "no"):
                sess.close_asked_at = None
                sess.last_activity_at = now()
                self.say(sess, row.phone, "tech", "tech_kept")
                return
            sess.close_asked_at = None
        if self.is_cmd(text, "close"):
            return self.close(sess, "tech")
        sess.last_activity_at = now()
        self.relay(sess, row, "tech")

    def consent_yes(self, sess: WrSession) -> None:
        collect = self.flow["photos"]["collect_first"]
        sess.status = "collecting" if collect else "open"
        sess.opened_at = sess.last_activity_at = now()
        self.event(sess, None, None, "system", "consent", f"{sess.tech_name} אישר/ה — הערוץ נפתח")
        self.say(sess, sess.tech_address, "tech", "tech_opened")
        if collect:
            self.say(sess, sess.client_phone, "client", "channel_open", buttons=self.finish_cancel())
            self.schedule_nudge(sess)
        else:
            self.say(sess, sess.client_phone, "client", "channel_open_live")
            self.schedule_open_prompt(sess)

    def consent_no(self, sess: WrSession) -> None:
        self.event(sess, None, None, "system", "declined", f"{sess.tech_name} סירב/ה")
        self.say(sess, sess.client_phone, "client", "tech_unavailable")
        self.say(sess, sess.tech_address, "tech", "tech_declined")
        self.finish(sess, "declined", "tech_declined")

    # ---------- closing ----------
    def finish(self, sess: WrSession, status: str, reason: str) -> None:
        old = sess.status
        sess.status = status
        sess.close_reason = reason
        sess.closed_at = now()
        sess.nudge_due_at = None
        for fl in self.stored_files(sess):
            fl.status = "discarded" if status != "open" else fl.status     # not forwarded — the content stays (owner 2026-10-17)
        self.event(sess, None, None, "system", "status", f"{STATUS_HE.get(old, old)} → {STATUS_HE.get(status, status)}", {"reason": reason})

    def cancel(self, sess: WrSession) -> None:
        """The customer cancels before the channel is open."""
        if sess.status == "waiting_tech":
            self.say(sess, sess.tech_address, "tech", "tech_request_cancelled")
        self.say(sess, sess.client_phone, "client", "cancelled")
        self.finish(sess, "cancelled", "client")

    def client_close(self, sess: WrSession) -> None:
        self.say(sess, sess.tech_address, "tech", "tech_client_closed")
        self.say(sess, sess.client_phone, "client", "client_closed")
        self.finish(sess, "closed", "client")

    def close(self, sess: WrSession, reason: str) -> None:
        """The technician (or the timer, or a portal user) closes the channel."""
        self.say(sess, sess.tech_address, "tech", "tech_closed")
        if self.flow["relay"]["notify_client_on_close"]:
            self.say(sess, sess.client_phone, "client", "channel_closed")
        self.finish(sess, "closed", reason)

    # ---------- timers (tick every 5 s) ----------
    def run_timers(self) -> int:
        tm, t = self.flow["timers"], now()
        rows = list(self.s.execute(select(WrSession).where(WrSession.status.in_(ACTIVE))).scalars())
        done = 0
        for sess in rows:
            act = _aware(sess.last_activity_at) or t
            if sess.status in ("menu", "choosing"):
                if act <= t - timedelta(minutes=tm["menu_timeout_minutes"]):
                    self.say(sess, sess.client_phone, "client", "expired")
                    self.finish(sess, "expired", "no_choice")
                    done += 1
            elif sess.status == "waiting_tech":
                asked, reminded = _aware(sess.consent_asked_at) or t, _aware(sess.consent_reminded_at)
                if reminded is None and asked <= t - timedelta(seconds=tm["consent_seconds"]):
                    sess.consent_reminded_at = t
                    tech = self.s.get(WrTechnician, sess.technician_id) if sess.technician_id else None
                    if tech is not None:
                        self.ask_consent(sess, tech, reminder=True)
                    self.say(sess, sess.client_phone, "client", "client_trying")
                    done += 1
                elif reminded is not None and reminded <= t - timedelta(seconds=tm["consent_retry_seconds"]):
                    self.say(sess, sess.client_phone, "client", "tech_no_answer")
                    self.say(sess, sess.tech_address, "tech", "tech_request_expired")
                    self.finish(sess, "no_answer", "no_answer")
                    done += 1
            else:
                nudge = _aware(sess.nudge_due_at)
                if sess.status == "collecting" and nudge is not None and nudge <= t:
                    sess.nudge_due_at = None
                    self.say(sess, sess.client_phone, "client", "collect_prompt", buttons=self.finish_cancel())
                    done += 1
                elif sess.status == "open" and nudge is not None and nudge <= t and sess.close_asked_at is None:
                    sess.nudge_due_at = None
                    self.open_prompt(sess)
                    done += 1
                asked = _aware(sess.close_asked_at)
                if asked is None and act <= t - timedelta(minutes=tm["inactivity_minutes"]):
                    if sess.status == "collecting" and self.flow["photos"]["send_on_idle"]:
                        self.send_collected(sess, quiet=True)
                    sess.close_asked_at = t
                    self.say(sess, sess.tech_address, "tech", "tech_close_question", buttons=self.yes_no())
                    done += 1
                elif asked is not None and tm["close_answer_minutes"] > 0 and act <= asked and asked <= t - timedelta(minutes=tm["close_answer_minutes"]):
                    self.close(sess, "auto")
                    done += 1
        return done
