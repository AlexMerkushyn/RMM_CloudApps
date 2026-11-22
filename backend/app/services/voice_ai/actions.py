"""
After a call of «עוזר קולי» (Celery voice_ai_finalize → `finalize`): the ticket and the notices. Runs once per call under a Redis lock,
again only for a call still «pending» / «failed» (voice_ai_tick retries a failed one, at most MAX_ATTEMPTS times).

  1. fields — from the dialog (open_ticket) or, for a voice message / a dialog cut short, Claude reads what was said (brain.extract);
     a message needs speech-to-text first (the recording of the call).
  2. nothing asked (silence, wrong number) → «skipped»: no ticket.
  2a. ticket.target = «email» → no Priority at all: the call goes by e-mail («emailed», email_ticket) — to ticket.email_to, or, when empty,
     to the recipients of «התראות על קריאות שירות חדשות» in «ניהול» → «דואר יוצא»; through the system SMTP; the recording attached.
  3. the Priority contact — by the caller's number (PHONEBOOK, the Mail2Priority client), else by the e-mail said; several customers →
     the one whose name matches the company said. Not found → «review» (a person decides; the bell), or, by setting, the default customer,
     or the same e-mail as 2a (unknown = «email»; also when Priority is not connected).
  4. the same number opened a ticket in the last `merge_minutes` → the text is added to that ticket («merged»), no second ticket.
  5. dry_run (the default until the owner switches it off) → «dry_run»: the ticket that WOULD be opened is in the call, nothing goes to Priority.
  6. the ticket (Priority via the shared connection; on an error the ticket is looked up by subject — it may exist despite the error).
  7. e-mail to the alert addresses (urgent only, by setting); the WhatsApp confirmation to the caller (by setting, mobile numbers only).
Priority calls go only through the Mail2Priority client (its logic is not changed here).
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.mail2priority import Mail2PrioritySettings
from app.models.voice_ai import VoiceAiAudio, VoiceAiCall, VoiceAiSettings
from app.services.mail2priority.body_extractor import TZ, format_ticket_entry
from app.services.mail2priority.priority_client import (DEFAULT_TECHNICIAN, DETAILS_MAX_LEN, Contact, PriorityAPIClient, PriorityError,
                                                         TicketPayload, phone_keys)
from app.services.mail2priority.settings_store import decrypt
from app.services.voice_ai import audio, brain, config, speech, store

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
TRIM_LEVEL = 100                                         # RMS ≈ −50 dBFS: below it the edges of the message are line silence (−72 dBFS on the test calls)
ATTACH_MAX = 10 * 1024 * 1024                            # a longer recording is not attached (the link to the portal is in the mail)
ROLE_HE = {"caller": "מתקשר", "assistant": "עוזרת", "system": "מערכת"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def event(call: VoiceAiCall, kind: str, text: str, ok: bool = True) -> None:
    call.events = [*(call.events or []), {"t": None, "kind": kind, "text": text[:500], "ok": ok, "at": _now().isoformat()}][-300:]


def caller_text(call: VoiceAiCall) -> str:
    return "\n".join(f"{ROLE_HE.get(t.get('role'), '')}: {t.get('text')}" for t in (call.transcript or []) if t.get("text"))


def priority_client(m2p: Optional[Mail2PrioritySettings]) -> Optional[PriorityAPIClient]:
    if not m2p or not (m2p.priority_base_url or m2p.is_mock_mode):
        return None
    from app.services.priority_sync.port import counter
    client = PriorityAPIClient(m2p.priority_base_url or "http://mock", m2p.priority_api_user or "", decrypt(m2p.priority_api_pass_enc) or "",
                               is_mock=bool(m2p.is_mock_mode))
    client.on_call = counter("voice")   # the API is paid per call
    return client


def pick_contact(client: PriorityAPIClient, call: VoiceAiCall, fields: dict) -> tuple[Optional[Contact], str]:
    """(contact, how) — by the caller's number, then by the e-mail said. Several customers: the one whose name contains the company said."""
    found: list[Contact] = []
    how = ""
    numbers = [n for n in (call.caller, fields.get("callback_number")) if n and phone_keys(n)]
    if numbers:
        found = client.find_contacts_by_phone(numbers)
        how = "phone"
    if not found and fields.get("email"):
        found = client.find_contacts(fields["email"])
        how = "email"
    if not found:
        return None, ""
    custs = {c.custname for c in found}
    if len(custs) > 1:
        said = (fields.get("company") or "").strip()
        same = [c for c in found if said and (said in (c.custdes or "") or (c.custdes or "") in said)]
        if len({c.custname for c in same}) != 1:
            return None, "many"
        found = same
    name = (fields.get("caller_name") or "").strip()
    best = next((c for c in found if name and name in (c.name or "")), found[0])
    return best, how


def ticket_html(call: VoiceAiCall, fields: dict, cfg: dict, contact_name: str) -> str:
    lines = ["נפתח ע\"י העוזר הקולי" + (" — דחוף" if fields.get("urgent") else ""), ""]
    for label, key in (("שם", "caller_name"), ("חברה", "company"), ("טלפון לחזרה", "callback_number"), ("מייל", "email")):
        if fields.get(key):
            lines.append(f"{label}: {fields[key]}")
    if call.caller:
        lines.append(f"התקשר מ: {call.caller}")
    lines += ["", f"הבעיה: {fields.get('details') or fields.get('subject') or ''}", ""]
    if call.transcript:
        lines += ["תמליל השיחה:", caller_text(call)]
    lines.append(f"\nמזהה שיחה בפורטל: {call.id}")
    when = (call.started_at or _now()).astimezone(TZ)
    return format_ticket_entry(contact_name or "העוזר הקולי", when, "\n".join(lines))


def message_audio(pcm: bytes, metrics: Optional[dict]) -> bytes:
    """What goes to speech-to-text after the call: only the message (`metrics.message` = [start_s, end_s] inside the caller-side
    recording, set by the session), its quiet edges cut. The recording starts at the answer, so ~20 s of the greeting time are silence:
    on it Whisper dropped or invented text (the owner's test calls 2026-11-19, STT_D_REPORT). A call without the mark (older calls) —
    the whole recording, edges cut."""
    span = (metrics or {}).get("message")
    if isinstance(span, (list, tuple)) and len(span) == 2:
        try:
            a, b = int(float(span[0]) * audio.RATE) * 2, int(float(span[1]) * audio.RATE) * 2
        except (TypeError, ValueError):
            a = b = -1
        if 0 <= a < b and a < len(pcm):
            pcm = pcm[a:b]
    cut = audio.trim(pcm, threshold=TRIM_LEVEL, keep_ms=300)
    return cut if audio.seconds(cut) >= 0.5 else pcm


async def finalize(db: AsyncSession, call_id, client: Optional[PriorityAPIClient] = None, extract_fn=None, stt=None, send_mail=None, send_wa=None) -> str:
    """The ticket of one call; returns the ticket_status. The callables are the seams of the tests (no network there)."""
    call = await db.get(VoiceAiCall, call_id)
    if call is None or call.status != "done" or call.ticket_status not in ("pending", "failed"):
        return call.ticket_status if call else "missing"
    row = await db.get(VoiceAiSettings, 1)
    cfg = config.normalize(row.config if row else None)
    secrets = store.read_secrets(row)
    call.ticket_attempts = (call.ticket_attempts or 0) + 1
    fields = dict(call.fields or {})
    try:
        # 1. the fields (a Vapi call brings them from Vapi's own structured output — no Claude of ours, no credit needed)
        if not fields.get("has_request") and fields.get("from") != "vapi" and extract_fn is None and not secrets.get("anthropic") \
                and (call.metrics or {}).get("engine") == "vapi":
            call.ticket_status = "review"                                 # Vapi gave no fields and we have no Claude key: a person reads the transcript
            event(call, "ticket", "Vapi לא החזיר את שדות הקריאה ואין מפתח Claude בפורטל — לטיפול ידני (התמליל המלא בשיחה)", ok=False)
            await db.commit()
            await notify(db, call, cfg, send_mail)
            return call.ticket_status
        if not fields.get("has_request") and fields.get("from") != "vapi":
            switched = bool((call.metrics or {}).get("switched"))         # C fell back to a message: the message is only in the recording
            # D: the message is only in the recording (a known caller's «כן» is already a caller line of the transcript)
            if switched or call.mode == "D" or not any(t.get("role") == "caller" for t in call.transcript or []):
                rec = await db.get(VoiceAiAudio, call.id)
                if rec is not None:
                    pcm = message_audio(audio.from_wav(bytes(rec.wav))[0], call.metrics)
                    engine = stt or speech.make_stt_long(cfg, secrets)        # stt.provider_long (e.g. our Whisper)
                    text = await engine.transcribe(pcm, long=True)
                    if text:
                        call.transcript = [*(call.transcript or []), {"role": "caller", "text": ("[ההקלטה] " if switched else "") + text, "t": None}]
                    event(call, "stt", f"תמלול ההודעה: {len(text)} תווים")
            ex = extract_fn or (lambda t: brain.extract(secrets.get("anthropic", ""), cfg["llm"]["model_extract"], t, call.caller, call.known or {},
                                                            rules=config.extract_rules(cfg)))
            got = await ex(caller_text(call))
            fields = {**got, "from": "extract"}
            event(call, "extract", "Claude מילא את שדות הקריאה" if got.get("has_request") else "לא נמצאה בקשה בשיחה")
        call.fields = fields
        call.urgent = bool(fields.get("urgent"))
        call.summary = (fields.get("details") or fields.get("subject") or "")[:2000] or None
        # 2. nothing asked
        if not fields.get("has_request"):
            call.ticket_status = "skipped"
            await db.commit()
            return call.ticket_status
        if not cfg["ticket"]["create"]:
            call.ticket_status = "review"
            event(call, "ticket", "פתיחת קריאות כבויה בהגדרות — לטיפול ידני")
            await db.commit()
            await notify(db, call, cfg, send_mail)
            return call.ticket_status
        # 2a. e-mail instead of Priority
        if cfg["ticket"]["target"] == "email":
            await email_ticket(db, call, cfg, fields, "target", send_mail)
            await notify(db, call, cfg, send_mail)
            return call.ticket_status
        # 3. the contact
        m2p = await db.get(Mail2PrioritySettings, 1)
        pc = client or priority_client(m2p)
        if pc is None and cfg["ticket"]["unknown"] == "email":
            await email_ticket(db, call, cfg, fields, "no_priority", send_mail)
            await notify(db, call, cfg, send_mail)
            return call.ticket_status
        if pc is None:
            call.ticket_status = "review"
            event(call, "ticket", "אין חיבור ל-Priority — לטיפול ידני", ok=False)
            await db.commit()
            await notify(db, call, cfg, send_mail)
            return call.ticket_status
        contact, how = await asyncio.to_thread(pick_contact, pc, call, fields)
        if contact is None and cfg["ticket"]["unknown"] == "customer" and cfg["ticket"]["default_custname"]:
            contact = Contact(phone_id=0, name=(fields.get("caller_name") or "")[:40], email=fields.get("email") or "", custname=cfg["ticket"]["default_custname"],
                              phone=fields.get("callback_number") or call.caller or "")
            how = "default"
        if contact is None and cfg["ticket"]["unknown"] == "email":
            call.contact = {}
            await email_ticket(db, call, cfg, fields, "many" if how == "many" else "unknown", send_mail)
            await notify(db, call, cfg, send_mail)
            return call.ticket_status
        if contact is None:
            call.ticket_status = "review"
            call.contact = {}
            event(call, "ticket", "לא נמצא לקוח ב-Priority" + (" (כמה לקוחות לאותו מספר)" if how == "many" else "") + " — לטיפול ידני")
            await db.commit()
            await notify(db, call, cfg, send_mail)
            return call.ticket_status
        contact.phone = fields.get("callback_number") or contact.phone or call.caller or ""
        call.contact = {"custname": contact.custname, "custdes": contact.custdes, "name": contact.name, "email": contact.email, "phone": contact.phone, "how": how}
        # 4. merge with a ticket of the same number opened a moment ago
        html = ticket_html(call, fields, cfg, contact.name)
        if cfg["ticket"]["merge_minutes"] and call.number_key:
            prev = (await db.execute(select(VoiceAiCall).where(
                VoiceAiCall.number_key == call.number_key, VoiceAiCall.id != call.id, VoiceAiCall.ticket_status.in_(("created", "merged")),
                VoiceAiCall.ticket_no.isnot(None), VoiceAiCall.started_at >= _now() - timedelta(minutes=cfg["ticket"]["merge_minutes"]))
                .order_by(VoiceAiCall.started_at.desc()))).scalars().first()
            if prev is not None:
                if cfg["ticket"]["dry_run"]:
                    call.ticket_status, call.ticket_no = "dry_run", prev.ticket_no
                    event(call, "ticket", f"מצב בדיקה: היה מתווסף לקריאה {prev.ticket_no}")
                else:
                    await asyncio.to_thread(pc.append_text, prev.ticket_no, html)
                    call.ticket_status, call.ticket_no = "merged", prev.ticket_no
                    event(call, "ticket", f"נוסף לקריאה {prev.ticket_no} (אותו מספר לפני פחות מ-{cfg['ticket']['merge_minutes']} דקות)")
                await db.commit()
                await notify(db, call, cfg, send_mail)
                return call.ticket_status
        subject = config.render(cfg["ticket"]["subject"], {"problem": fields.get("subject") or "", "name": fields.get("caller_name") or ""})[:DETAILS_MAX_LEN]
        payload = TicketPayload(contact=contact, subject=subject, html_text=html, technician=cfg["ticket"]["technician"] or DEFAULT_TECHNICIAN)
        # 5. dry run
        if cfg["ticket"]["dry_run"]:
            call.ticket_status = "dry_run"
            event(call, "ticket", f"מצב בדיקה: הייתה נפתחת קריאה ללקוח {contact.custname} בנושא «{subject}»")
            await db.commit()
            await notify(db, call, cfg, send_mail)
            return call.ticket_status
        # 6. the ticket
        since = (call.started_at or _now()) - timedelta(minutes=2)
        try:
            call.ticket_no = await asyncio.to_thread(pc.create_ticket, payload)
        except PriorityError as e:
            found = await asyncio.to_thread(pc.find_recent_ticket, contact.custname, subject, since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
            if not found:
                raise
            call.ticket_no = found
            event(call, "ticket", f"Priority החזיר שגיאה אבל הקריאה {found} קיימת: {e}", ok=False)
        call.ticket_status, call.ticket_error = "created", None
        event(call, "ticket", f"נפתחה קריאה {call.ticket_no} ללקוח {contact.custname}")
        await db.commit()
    except Exception as e:                                       # Priority / Claude / speech down: try again later
        call.ticket_status = "failed"
        call.ticket_error = str(e)[:500]
        event(call, "ticket", f"נכשל (ניסיון {call.ticket_attempts}): {str(e)[:300]}", ok=False)
        await db.commit()
        if call.ticket_attempts >= MAX_ATTEMPTS:
            await notify(db, call, cfg, send_mail)
        return call.ticket_status
    await notify(db, call, cfg, send_mail)
    await confirm(db, call, cfg, send_wa)
    return call.ticket_status


WHY = {"target": "הפורטל מוגדר לשלוח שיחות במייל במקום לפתוח קריאות ב-Priority",
       "unknown": "המתקשר לא נמצא ב-Priority (לא לפי המספר ולא לפי המייל)",
       "many": "המספר שייך לכמה לקוחות ב-Priority, ולא ברור לאיזה",
       "no_priority": "אין חיבור ל-Priority"}


async def mail_recipients(db: AsyncSession, cfg: dict) -> list[str]:
    """ticket.email_to, else the recipients of the portal's ticket notifications («ניהול» → «דואר יוצא»)."""
    if cfg["ticket"]["email_to"]:
        return list(cfg["ticket"]["email_to"])
    from app.services.system_mail import split_recipients, system_config
    sysc = await system_config(db)
    return split_recipients(sysc.recipients if sysc else None)[:10]


def ticket_mail(call: VoiceAiCall, fields: dict, why: str, base: str) -> tuple[str, str]:
    """(subject, html) of a call sent by e-mail: who, what, the reason it is a mail, the whole conversation and the link to the portal."""
    known = call.known or {}
    name = fields.get("caller_name") or known.get("name")
    company = fields.get("company") or known.get("company")
    who = " / ".join(x for x in (name, company, fields.get("callback_number") or call.caller) if x)
    subject = ("דחוף — " if fields.get("urgent") else "") + f"קריאה מהעוזר הקולי: {fields.get('subject') or 'ללא נושא'}" + (f" — {who}" if who else "")
    when = (call.started_at or _now()).astimezone(TZ).strftime("%d/%m/%Y %H:%M")
    rows = "".join(f"<tr><td style='padding:2px 8px;color:#555;vertical-align:top'>{escape(lbl)}</td><td>{escape(str(v))}</td></tr>" for lbl, v in (
        ("שם", name), ("חברה", company), ("טלפון לחזרה", fields.get("callback_number")), ("התקשר מ", call.caller), ("מייל", fields.get("email")),
        ("מתי", when), ("דחוף", "כן" if fields.get("urgent") else None), ("הבעיה", fields.get("details") or fields.get("subject"))) if v)
    talk = "".join(f"<p style='margin:2px 0'><b>{escape(ROLE_HE.get(t.get('role'), ''))}:</b> {escape(str(t.get('text')))}</p>"
                   for t in (call.transcript or []) if t.get("text"))
    link = f"<p><a href='{escape(base)}/telephony?tab=voice&amp;call={call.id}'>פתיחת השיחה בפורטל</a></p>" if base else ""
    html = (f"<div dir='rtl' style='font-family:Arial'><h3>{escape(subject)}</h3>"
            f"<p style='color:#555'>למה זה מייל ולא קריאה: {escape(WHY.get(why, why))}.</p><table>{rows}</table>"
            + (f"<h4>השיחה</h4>{talk}" if talk else "") + link + "</div>")
    return subject[:250], html


async def email_ticket(db: AsyncSession, call: VoiceAiCall, cfg: dict, fields: dict, why: str, send_mail=None) -> None:
    """The call by e-mail instead of a Priority ticket → «emailed» (dry_run: «dry_run»; no address: «review»). A send error raises (the retry)."""
    to = await mail_recipients(db, cfg)
    if not to:
        call.ticket_status = "review"
        event(call, "ticket", f"{WHY.get(why, why)} — אבל אין כתובת למייל (הגדרות ← «קריאות והתראות», או נמעני ההתראות ב«דואר יוצא»)", ok=False)
        await db.commit()
        return
    if cfg["ticket"]["dry_run"]:
        call.ticket_status = "dry_run"
        event(call, "ticket", f"מצב בדיקה: היה נשלח מייל אל {', '.join(to)} ({WHY.get(why, why)})")
        await db.commit()
        return
    from app.services import portal_address
    base = ((await portal_address.direct_base(db)) or "").rstrip("/")
    subject, html = ticket_mail(call, fields, why, base)
    files = []
    rec = await db.get(VoiceAiAudio, call.id)
    if rec is not None and rec.wav and len(rec.wav) <= ATTACH_MAX:
        from app.services.domain_email_service import MailAttachment
        files.append(MailAttachment(filename=f"call-{(call.started_at or _now()).astimezone(TZ):%Y%m%d-%H%M}.wav", content=bytes(rec.wav), mime_type="audio/wav"))
    said = (fields.get("email") or "").strip()
    reply_to = said if config.EMAIL_RE.match(said) else None
    if send_mail is not None:
        ok, err = await send_mail(to, subject, html, attachments=files, reply_to=reply_to)
    else:
        from app.services.domain_email_service import resolve_any_smtp, send_html
        ok, err = await send_html(await resolve_any_smtp(db), to, subject, html, attachments=files, reply_to=reply_to)
    if not ok:
        raise RuntimeError(f"המייל לא נשלח: {err or ''}")
    call.ticket_status, call.ticket_error = "emailed", None
    event(call, "ticket", f"נשלח במייל אל {', '.join(to)}" + (" עם ההקלטה" if files else "") + f" — {WHY.get(why, why)}")
    await db.commit()


async def notify(db: AsyncSession, call: VoiceAiCall, cfg: dict, send_mail=None) -> None:
    """One e-mail per call to the alert addresses: urgent calls (or every call that needs a person, by setting). The bell needs nothing here."""
    al = cfg["alerts"]
    needs_person = call.ticket_status in ("review", "failed")
    if call.alerted_at or not al["emails"] or not (call.urgent or (needs_person and not al["urgent_only"])):
        return
    f = call.fields or {}
    title = ("דחוף — " if call.urgent else "") + f"שיחה לעוזר הקולי: {f.get('subject') or 'ללא נושא'}"
    status = {"created": f"נפתחה קריאה {call.ticket_no}", "merged": f"נוסף לקריאה {call.ticket_no}", "dry_run": "מצב בדיקה — לא נפתחה קריאה",
              "emailed": "נשלח במייל במקום קריאה",
              "review": "לא נפתחה קריאה — לטיפול ידני", "failed": f"פתיחת הקריאה נכשלה: {call.ticket_error or ''}"}.get(call.ticket_status, call.ticket_status)
    from app.services import portal_address
    base = ((await portal_address.direct_base(db)) or "").rstrip("/")
    rows = "".join(f"<tr><td style='padding:2px 8px;color:#555'>{escape(lbl)}</td><td>{escape(str(v))}</td></tr>" for lbl, v in (
        ("שם", f.get("caller_name")), ("חברה", f.get("company")), ("טלפון", f.get("callback_number") or call.caller), ("מייל", f.get("email")),
        ("הבעיה", f.get("details") or f.get("subject")), ("מצב", status)) if v)
    body = (f"<div dir='rtl' style='font-family:Arial'><h3>{escape(title)}</h3><table>{rows}</table>"
            f"<p><a href='{escape(base)}/telephony?tab=voice&amp;call={call.id}'>פתיחת השיחה בפורטל</a></p></div>")
    try:
        if send_mail is not None:
            ok, err = await send_mail(al["emails"], title, body)
        else:
            from app.services.domain_email_service import resolve_any_smtp, send_html
            ok, err = await send_html(await resolve_any_smtp(db), al["emails"], title, body)
    except Exception as e:
        ok, err = False, str(e)
    if ok:
        call.alerted_at = _now()
        event(call, "alert", "נשלח מייל התראה")
    else:
        event(call, "alert", f"מייל ההתראה לא נשלח: {str(err)[:200]}", ok=False)
    await db.commit()


def is_mobile(raw: Optional[str]) -> Optional[str]:
    """972-5x… for an Israeli mobile number, else None (a landline gets no WhatsApp)."""
    import re
    d = re.sub(r"\D", "", raw or "")
    if d.startswith("972"):
        d = "0" + d[3:]
    return "972" + d[1:] if re.fullmatch(r"05\d{8}", d) else None


async def confirm(db: AsyncSession, call: VoiceAiCall, cfg: dict, send_wa=None) -> None:
    """The WhatsApp «ticket N is open» to the caller — only a real ticket, a mobile number, the WhatsApp module on and a real provider."""
    cf = cfg["confirm"]
    if not cf["whatsapp"] or call.ticket_status not in ("created", "merged") or call.confirm_status:
        return
    to = is_mobile((call.fields or {}).get("callback_number")) or is_mobile(call.caller)
    if not to:
        call.confirm_status = "skipped"
        await db.commit()
        return
    text = config.render(cfg["texts"]["confirm_whatsapp"], {"ticket": call.ticket_no})
    try:
        if send_wa is not None:
            await send_wa(to, text, call.ticket_no)
        else:
            await send_whatsapp(db, to, text, call.ticket_no, cf)
        call.confirm_status = "sent"
        event(call, "whatsapp", "נשלח אישור ב-WhatsApp")
    except Exception as e:
        call.confirm_status = "failed"
        event(call, "whatsapp", f"אישור ב-WhatsApp לא נשלח: {str(e)[:200]}", ok=False)
    await db.commit()


async def send_whatsapp(db: AsyncSession, to: str, text: str, ticket_no: str, cf: dict) -> None:
    from app.dependencies import get_module_settings
    from app.core.permissions import module_enabled
    from app.services.whatsapp.providers import build_provider
    from app.services.whatsapp.settings_store import build_snapshot
    if not module_enabled(await get_module_settings(db), "whatsapp"):
        raise RuntimeError("מודול WhatsApp כבוי")
    snap = await build_snapshot(db)
    if snap.get("provider") not in ("meta", "green") or snap.get("is_mock"):
        raise RuntimeError("אין ספק WhatsApp פעיל")
    prov = build_provider(snap)
    try:
        if snap["provider"] == "meta":
            if not cf["template"]:
                raise RuntimeError("ב-Meta צריך תבנית מאושרת (שם התבנית בהגדרות)")
            await asyncio.to_thread(prov.send_template, to, cf["template"], cf["language"], [ticket_no])
        else:
            await asyncio.to_thread(prov.send_text, to, text)
    finally:
        prov.close()
