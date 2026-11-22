"""
«עדכון ללקוח» and the satisfaction survey (stage 5c-3, CONCEPT.md §17 stage 5; owner 2026-11-21: options, OFF by default).
* A notice is sent BY HAND only: the technician opens the ready text, edits it and presses «שליחה». E-mail only, through the system
  outgoing mail, to the ticket's contact e-mail in «עובדים» (never a typed address — like «התקשרות דרך המרכזייה», the ticket's own
  contact only). Only the ticket's owner or the manager of the day sends. Every notice is kept (`svc_notices`), a timeline event and audited.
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
    sv = (await db.execute(select(SvcSurvey).where(SvcSurvey.ticket_id == t.id))).scalars().first()
    return {"enabled": opt["notify"]["enabled"], "to": await recipient(db, t), "subject": subject, "body": body,
            "company": co.name if co else None, "can_send": await can_send(db, t, user),
            "survey_possible": bool(opt["survey"]["enabled"] and closed and not (sv and sv.answered_at)),
            "survey_days": opt["survey"]["days"]}


def render_html(body: str, survey_url: Optional[str]) -> str:
    text = "<br>".join(html.escape(line) for line in body.splitlines())
    link = ""
    if survey_url:
        u = html.escape(survey_url, quote=True)
        link = (f'<p style="margin-top:24px">נשמח לשמוע איך היה השירות — שאלה אחת, פחות מדקה:</p>'
                f'<p><a href="{u}" style="display:inline-block;padding:10px 18px;background:#1976d2;color:#fff;border-radius:6px;text-decoration:none">דירוג השירות</a></p>')
    return f'<div dir="rtl" style="font-family:Arial,sans-serif;font-size:15px;line-height:1.6">{text}{link}</div>'


async def _deliver(db: AsyncSession, to: str, subject: str, html_body: str) -> None:
    """The system outgoing mail (tests replace this function)."""
    from app.services import system_mail
    from app.services.domain_email_service import send_html
    if not system_mail.is_server(await system_mail.system_config(db)):
        raise ActionError(503, "הדואר היוצא של המערכת לא מוגדר (ניהול ← דואר יוצא)")
    await send_html(await system_mail.system_smtp(db), [to], subject, html_body)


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
        await (deliver or _deliver)(db, to, subject, render_html(body, url))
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


async def card(db: AsyncSession, t: SvcTicket, user: User) -> dict:
    opt = await options(db)
    rows = (await db.execute(select(SvcNotice).where(SvcNotice.ticket_id == t.id).order_by(SvcNotice.id.desc()).limit(10))).scalars().all()
    sv = (await db.execute(select(SvcSurvey).where(SvcSurvey.ticket_id == t.id))).scalars().first()
    return {"enabled": opt["notify"]["enabled"], "can_send": opt["notify"]["enabled"] and await can_send(db, t, user),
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
