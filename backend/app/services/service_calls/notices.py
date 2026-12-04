"""
«עדכון ללקוח» and the satisfaction survey (stage 5c-3, CONCEPT.md §17 stage 5; owner 2026-11-21: options, OFF by default).
* A notice is sent BY HAND only: the technician opens the ready text, edits it and presses «שליחה». E-mail only, through the system
  outgoing mail, to the ticket's contact e-mail in «עובדים» (never a typed address — like «התקשרות דרך המרכזייה», the ticket's own
  contact only). Only the ticket's owner or the manager of the day sends. Every notice is kept (`svc_notices`), a timeline event and audited.
* «שליחה כמייל ללקוח» (owner 2026-11-28): the reply's text by e-mail too — see `reply_mail` below (same rules: by hand, the contact's
  e-mail in «עובדים», the system mail; the subject carries the ticket number and Reply-To is the Mail2Priority mailbox).
* The one exception to «never a typed address» (owner 2026-12-01): the «אין מענה מהלקוח» e-mail of «המתנה» (`wait_mail_info`,
  the router's «/state» with `mail`) — the contact's e-mail is offered and may be replaced, or typed when there is none; the
  address is used for that one send only (never saved to «עובדים»), and the event says it was typed.
* The survey: for a closed ticket the notice may carry a link to /survey/<token> on `options.survey.public_url` — 1–5 and a comment,
  one per ticket, answered once, valid `days` days. Only the SHA-256 of the token is stored; a new link replaces an unanswered one.
"""
from __future__ import annotations

import hashlib
import html
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.employee import Employee
from app.models.service_calls import SvcEvent, SvcNotice, SvcSettings, SvcSurvey, SvcTicket
from app.models.user import User
from app.services import mail_signature
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import ActionError

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
TOKEN_RE = re.compile(r"[A-Za-z0-9_\-]{40,64}")
BODY_MAX, SUBJECT_MAX, COMMENT_MAX = 5000, 200, 1000
CLOSED = ("closed", "final")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def options(db: AsyncSession) -> dict:
    row = await db.get(SvcSettings, 1)
    return cfg.normalize_options(row.options if row else None)


async def recipient(db: AsyncSession, t: SvcTicket) -> Optional[str]:
    """The contact's e-mail from «עובדים» (the employee the ticket is tied to), or None."""
    if not t.employee_id:
        return None
    emp = await db.get(Employee, t.employee_id)
    mail = (emp.email or "").strip() if emp else ""
    return mail if EMAIL_RE.fullmatch(mail) else None


async def can_send(db: AsyncSession, t: SvcTicket, user: User) -> bool:
    from app.services.service_calls import manager
    return t.owner_id == user.id or await manager.is_manager(db, user)


async def preview(db: AsyncSession, t: SvcTicket, user: User) -> dict:
    """The ready text the technician edits (never sent from here)."""
    opt = await options(db)
    co = await db.get(Company, t.company_id) if t.company_id else None
    closed = t.state in CLOSED
    first = (t.contact_name or "").split()[0] if (t.contact_name or "").strip() else ""
    subject = f"קריאת שירות {t.docno}: {(t.details or '').strip()[:80]}".strip().rstrip(":")
    if closed:
        body = (f"שלום{(' ' + first) if first else ''},\n\nהקריאה שלך «{(t.details or '').strip()}» טופלה ונסגרה"
                f"{(' — ' + cfg.CLOSE_CODES.get(t.close_code, '')) if t.close_code else ''}.\nאם משהו עדיין לא תקין — אפשר להשיב למייל הזה או להתקשר אלינו.\n\nתודה,\nצוות התמיכה")
    else:
        body = (f"שלום{(' ' + first) if first else ''},\n\nעדכון לגבי הקריאה שלך «{(t.details or '').strip()}»: "
                f"{cfg.STATES.get(t.state, t.state)}.\n\nתודה,\nצוות התמיכה")
    sig = await mail_signature.get(db, user.id)
    if mail_signature.is_set(sig):              # owner 2026-11-28: the personal signature closes the e-mail instead of «צוות התמיכה»
        body = body.replace("\n\nתודה,\nצוות התמיכה", "\n\nתודה,")
    sv = (await db.execute(select(SvcSurvey).where(SvcSurvey.ticket_id == t.id))).scalars().first()
    return {"enabled": opt["notify"]["enabled"], "to": await recipient(db, t), "subject": subject, "body": body,
            "signature": mail_signature.out(sig)["preview"],
            "company": co.name if co else None, "can_send": await can_send(db, t, user),
            "survey_possible": bool(opt["survey"]["enabled"] and closed and not (sv and sv.answered_at)),
            "survey_days": opt["survey"]["days"]}


def render_html(body: str, survey_url: Optional[str], signature: str = "") -> str:
    text = "<br>".join(html.escape(line) for line in body.splitlines())
    link = ""
    if survey_url:
        u = html.escape(survey_url, quote=True)
        link = (f'<p style="margin-top:24px">נשמח לשמוע איך היה השירות — שאלה אחת, פחות מדקה:</p>'
                f'<p><a href="{u}" style="display:inline-block;padding:10px 18px;background:#1976d2;color:#fff;border-radius:6px;text-decoration:none">דירוג השירות</a></p>')
    return f'<div dir="rtl" style="font-family:Arial,sans-serif;font-size:15px;line-height:1.6">{text}{signature}{link}</div>'


async def _deliver(db: AsyncSession, to: str, subject: str, html_body: str, attachments: Optional[list] = None) -> None:
    """The system outgoing mail (tests replace this function)."""
    from app.services import system_mail
    from app.services.domain_email_service import send_html
    if not system_mail.is_server(await system_mail.system_config(db)):
        raise ActionError(503, "הדואר היוצא של המערכת לא מוגדר (ניהול ← דואר יוצא)")
    ok, err = await send_html(await system_mail.system_smtp(db), [to], subject, html_body, attachments=attachments or None)
    if not ok:                                 # send_html reports a failure instead of raising (found 2026-11-28)
        raise RuntimeError(err or "השליחה נכשלה")


async def send(db: AsyncSession, t: SvcTicket, user: User, subject: str, body: str, survey: bool = False,
               deliver: Optional[Callable[..., Awaitable[Any]]] = None) -> SvcNotice:
    opt = await options(db)
    if not opt["notify"]["enabled"]:
        raise ActionError(409, "«עדכון ללקוח» כבוי בהגדרות המודול («אפשרויות»)")
    if not await can_send(db, t, user):
        raise ActionError(403, "רק מי שהקריאה אצלו או המנהל התורן שולחים עדכון ללקוח")
    to = await recipient(db, t)
    if not to:
        raise ActionError(422, "לאיש הקשר אין מייל ב«עובדים» — מוסיפים אותו שם")
    subject = re.sub(r"[\r\n]+", " ", (subject or "")).strip()[:SUBJECT_MAX]
    body = (body or "").strip()
    if not subject or not body:
        raise ActionError(422, "נושא וטקסט — חובה")
    if len(body) > BODY_MAX:
        raise ActionError(422, f"הטקסט ארוך מדי (עד {BODY_MAX} תווים)")
    sv, url = None, None
    if survey:
        if not opt["survey"]["enabled"] or not opt["survey"]["public_url"]:
            raise ActionError(409, "הסקר כבוי בהגדרות המודול")
        if t.state not in CLOSED:
            raise ActionError(422, "סקר נשלח רק לקריאה סגורה")
        sv = (await db.execute(select(SvcSurvey).where(SvcSurvey.ticket_id == t.id))).scalars().first()
        if sv and sv.answered_at:
            raise ActionError(409, "הלקוח כבר ענה על הסקר של הקריאה הזו")
        token = secrets.token_urlsafe(32)
        if sv is None:
            sv = SvcSurvey(ticket_id=t.id, token_hash=token_hash(token), created_by=user.id, expires_at=_now() + timedelta(days=opt["survey"]["days"]))
            db.add(sv)
        else:                      # a new link replaces the unanswered one
            sv.token_hash, sv.created_by, sv.expires_at = token_hash(token), user.id, _now() + timedelta(days=opt["survey"]["days"])
        await db.flush()
        url = f"{opt['survey']['public_url']}/survey/{token}"
    n = SvcNotice(ticket_id=t.id, to_email=to, subject=subject, body=body, survey_id=sv.id if sv else None, state="sent", sent_by=user.id)
    try:
        sig = await mail_signature.for_mail(db, user)          # «חתימה למיילים» of who sends (owner 2026-11-28)
        await (deliver or _deliver)(db, to, subject, render_html(body, url, sig.html if sig else ""),
                                    **({"attachments": sig.attachments} if sig and sig.attachments else {}))
    except ActionError:
        await db.rollback()
        raise
    except Exception as e:                    # an SMTP failure is recorded, never retried by itself
        n.state, n.error = "failed", f"{type(e).__name__}: {str(e)[:300]}"
    db.add(n)
    db.add(SvcEvent(ticket_id=t.id, kind="notice", source="portal", user_id=user.id, at=_now(),
                    data={"to": to, "survey": bool(sv), "state": n.state, **({"error": n.error} if n.error else {})}))
    await db.commit()
    await db.refresh(n)
    return n


# ---------- «שליחה כמייל ללקוח» with a reply (owner 2026-11-28) ----------
# The reply's text also goes by e-mail — by hand (the box under the reply + a confirm with the address), only by the ticket's owner
# (who alone replies), only to the contact's e-mail in «עובדים», through the system outgoing mail. The subject carries «[SCxxxxxxxx]»
# and Reply-To is the mailbox Mail2Priority reads: the customer's answer comes back there, Mail2Priority finds the ticket by the
# number in the subject and appends it to the ticket in Priority (as with every customer reply), and the portal reads it into the
# conversation (Mail2Priority marks the ticket «hot» — `sync.mark_hot`).

async def m2p_mailbox(db: AsyncSession) -> Optional[str]:
    """The address Mail2Priority reads (its IMAP mailbox), when the module is set up."""
    from app.models.mail2priority import Mail2PrioritySettings
    row = (await db.execute(select(Mail2PrioritySettings).limit(1))).scalars().first()
    mail = ((row.imap_email or "") if row else "").strip()
    return mail if EMAIL_RE.fullmatch(mail) and row.imap_server else None


async def reply_mail_info(db: AsyncSession, t: SvcTicket, to: Optional[str] = None) -> dict:
    """For the box: to whom, where the answer comes back, and why it cannot be sent (None = it can). `to`: an address typed for this
    one send (only the «אין מענה מהלקוח» e-mail of «המתנה», owner 2026-12-01) instead of the contact's."""
    typed = (to or "").strip()
    if typed and not EMAIL_RE.fullmatch(typed):
        return {"to": None, "reply_to": None, "why": "כתובת המייל לא תקינה"}
    to = typed or await recipient(db, t)
    back, why = await _mail_ready(db)
    if not to:
        why = "לאיש הקשר אין מייל ב«עובדים» — מוסיפים אותו שם"
    return {"to": to, "reply_to": back, "why": why}


async def _mail_ready(db: AsyncSession) -> tuple[Optional[str], Optional[str]]:
    """(the Mail2Priority mailbox for Reply-To, why a reply e-mail cannot go whatever the address — None = it can)."""
    from app.services import system_mail
    back = await m2p_mailbox(db)
    if not system_mail.is_server(await system_mail.system_config(db)):
        return back, "הדואר היוצא של המערכת לא מוגדר (ניהול ← דואר יוצא)"
    if not back:
        return back, "תיבת הדואר של Mail2Priority לא מוגדרת — תשובת הלקוח לא תגיע לקריאה"
    return back, None


def reply_subject(t: SvcTicket) -> str:
    details = re.sub(r"\s+", " ", (t.details or "")).strip()[:80]
    return f"[{t.docno}] {details or 'קריאת שירות'}"[:SUBJECT_MAX]


def reply_html(t: SvcTicket, text: str, name: str, signature: str = "") -> str:
    """With the sender's own signature (owner 2026-11-28) it replaces «בברכה, <name>»."""
    body = f"{text.strip()}\n\nבברכה,\n{name}" if name and not signature else text.strip()
    foot = (f'<p style="margin-top:24px;color:#64748b;font-size:13px">להמשך הטיפול אפשר להשיב למייל הזה — התשובה תצורף לקריאה '
            f'<bdi dir="ltr">{html.escape(t.docno)}</bdi>. נא לא לשנות את מספר הקריאה בנושא.</p>')
    return render_html(body, None, signature)[:-len("</div>")] + foot + "</div>"


async def _deliver_reply(db: AsyncSession, to: str, subject: str, html_body: str, reply_to: str, files: list, inline: Optional[list] = None) -> None:
    """The system outgoing mail with Reply-To and the reply's files (tests replace this function). A failure raises."""
    import mimetypes
    from app.services import system_mail
    from app.services.domain_email_service import MailAttachment, send_html
    atts = [MailAttachment(filename=n or "file", content=d, mime_type=mimetypes.guess_type(n or "")[0] or "application/octet-stream")
            for n, d in files] + list(inline or [])
    ok, err = await send_html(await system_mail.system_smtp(db), [to], subject, html_body, attachments=atts or None, reply_to=reply_to)
    if not ok:
        raise RuntimeError(err or "השליחה נכשלה")


async def reply_mail(db: AsyncSession, t: SvcTicket, user: User, text: str, files: Optional[list] = None, to: Optional[str] = None,
                     message_id: Optional[int] = None) -> SvcNotice:
    """Send the reply that was just saved by e-mail too. Checked again here (`reply_mail_check` before the reply is saved); an SMTP
    failure is recorded (`svc_notices.state = failed`, a timeline event) — the reply itself stays. `to`: see `reply_mail_info`.
    `message_id` — the reply's message: the conversation marks it «נשלח גם במייל» (owner 2026-12-04, `mail_marks`)."""
    from app.services.service_calls.actions import display_name
    info = await reply_mail_check(db, t, user, to)
    typed = info["to"] != await recipient(db, t)
    subject = reply_subject(t)
    n = SvcNotice(ticket_id=t.id, to_email=info["to"], subject=subject, body=(text or "").strip()[:BODY_MAX] or "(קבצים)", state="sent", sent_by=user.id)
    try:
        sig = await mail_signature.for_mail(db, user)          # «חתימה למיילים» (owner 2026-11-28)
        await _deliver_reply(db, info["to"], subject, reply_html(t, text or "", display_name(user), sig.html if sig else ""), info["reply_to"],
                             files or [], **({"inline": sig.attachments} if sig and sig.attachments else {}))
    except Exception as e:                    # recorded, never retried by itself
        n.state, n.error = "failed", f"{type(e).__name__}: {str(e)[:300]}"
    db.add(n)
    db.add(SvcEvent(ticket_id=t.id, kind="reply_mail", source="portal", user_id=user.id, at=_now(),
                    data={"to": info["to"], "state": n.state, **({"typed": True} if typed else {}), **({"error": n.error} if n.error else {}),
                          **({"message_id": message_id} if message_id else {})}))
    await db.commit()
    await db.refresh(n)
    return n


async def reply_mail_check(db: AsyncSession, t: SvcTicket, user: User, to: Optional[str] = None) -> dict:
    if t.owner_id != user.id:
        raise ActionError(403, "רק מי שהקריאה אצלו שולח ללקוח")
    info = await reply_mail_info(db, t, to)
    if info["why"]:
        raise ActionError(422, info["why"])
    return info


async def wait_mail_info(db: AsyncSession, t: SvcTicket) -> dict:
    """«שליחת מייל ללקוח» in the «המתנה» window (owner 2026-12-01): the options, the contact's e-mail to offer (may be replaced or
    typed) and why it cannot go at all (the system mail / the Mail2Priority mailbox — a missing contact e-mail is not a reason)."""
    opts = (await options(db))["wait"]
    return {"enabled": opts["mail"], "reasons": opts["mail_reasons"], "checked": opts["mail_checked"], "template_id": opts["template_id"],
            "to": await recipient(db, t), "why": (await _mail_ready(db))[1]}


async def card(db: AsyncSession, t: SvcTicket, user: User) -> dict:
    opt = await options(db)
    rows = (await db.execute(select(SvcNotice).where(SvcNotice.ticket_id == t.id).order_by(SvcNotice.id.desc()).limit(10))).scalars().all()
    sv = (await db.execute(select(SvcSurvey).where(SvcSurvey.ticket_id == t.id))).scalars().first()
    return {"enabled": opt["notify"]["enabled"], "can_send": opt["notify"]["enabled"] and await can_send(db, t, user),
            "reply_mail": await reply_mail_info(db, t),
            "notices": [{"id": n.id, "to": n.to_email, "subject": n.subject, "state": n.state, "error": n.error, "survey": bool(n.survey_id),
                         "at": n.sent_at.isoformat() if n.sent_at else None} for n in rows],
            "survey": ({"rating": sv.rating, "comment": sv.comment, "answered_at": sv.answered_at.isoformat() if sv.answered_at else None,
                        "expires_at": sv.expires_at.isoformat(), "expired": sv.expires_at < _now() and not sv.answered_at} if sv else None)}


# ---------- the public survey page (no sign-in; the token is the only key) ----------

async def survey_by_token(db: AsyncSession, token: str) -> tuple[SvcSurvey, SvcTicket]:
    """404 for an unknown token, a bad format or the option off; 410 once it expired (unless already answered)."""
    if not TOKEN_RE.fullmatch(token or ""):
        raise ActionError(404, "הקישור לא תקין")
    opt = await options(db)
    if not opt["survey"]["enabled"]:
        raise ActionError(404, "הקישור לא תקין")
    sv = (await db.execute(select(SvcSurvey).where(SvcSurvey.token_hash == token_hash(token)))).scalars().first()
    if sv is None:
        raise ActionError(404, "הקישור לא תקין")
    t = await db.get(SvcTicket, sv.ticket_id)
    if not sv.answered_at and sv.expires_at < _now():
        raise ActionError(410, "תוקף הקישור פג")
    return sv, t


async def survey_public(db: AsyncSession, token: str) -> dict:
    sv, t = await survey_by_token(db, token)
    return {"docno": t.docno, "details": t.details, "answered": bool(sv.answered_at), "rating": sv.rating}


async def survey_answer(db: AsyncSession, token: str, rating: int, comment: str) -> dict:
    sv, t = await survey_by_token(db, token)
    if sv.answered_at:
        raise ActionError(409, "כבר ענית על הסקר — תודה!")
    if not isinstance(rating, int) or not 1 <= rating <= 5:
        raise ActionError(422, "דירוג בין 1 ל-5")
    sv.rating, sv.comment, sv.answered_at = rating, (comment or "").strip()[:COMMENT_MAX] or None, _now()
    db.add(SvcEvent(ticket_id=t.id, kind="survey", source="customer", at=_now(), data={"rating": rating}))
    await db.commit()
    return {"ok": True}


MARK_WINDOW_S = 300      # an older `reply_mail` event without `message_id` — the same person's reply up to 5 minutes before it


async def mail_marks(db: AsyncSession, ticket_id: int, msgs: list) -> dict:
    """The replies of the conversation that also went by e-mail (owner 2026-12-04): message id → {to, state, error}. An event carries
    its `message_id` since 2026-12-04; an older one is tied to the same person's last reply before it (≤ MARK_WINDOW_S)."""
    evs = (await db.execute(select(SvcEvent).where(SvcEvent.ticket_id == ticket_id, SvcEvent.kind == "reply_mail").order_by(SvcEvent.at))).scalars().all()
    if not evs:
        return {}
    replies = sorted((m for m in msgs if m.kind == "reply"), key=lambda m: (m.at, m.id))
    out: dict = {}
    for e in evs:
        d = e.data or {}
        mid = d.get("message_id")
        if not mid:
            before = [m for m in replies if m.user_id == e.user_id and m.at <= e.at and (e.at - m.at).total_seconds() <= MARK_WINDOW_S and m.id not in out]
            mid = before[-1].id if before else None
        if mid:
            out[mid] = {"to": d.get("to"), "state": d.get("state"), "error": d.get("error")}
    return out
