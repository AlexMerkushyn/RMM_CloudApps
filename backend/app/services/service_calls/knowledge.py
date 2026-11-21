"""
A «מאגר מידע פנימי» article from a ticket (CONCEPT.md §17 stage 4, stage 4c): the problem, what was done and the solution —
without the customer's data and without secrets, checked by a person before it is saved.
* `draft` builds the text from the ticket (details, the customer's first message, the technicians' replies and internal notes,
  the close code) and scrubs it (`scrub`): the company's / customer's names, the contact and the company's employees' names,
  the ticket number, phone numbers, e-mail addresses, IP addresses, URLs, passwords after «סיסמה / password / pass / pwd / קוד»,
  long token-like strings. It returns what was removed (counts) so the person sees it. Nothing is saved.
* `save` scrubs the person's edited text once more and creates a PERSONAL KMS article of that person (zone «personal» — it
  reaches the general zone only through the KMS approval request, never directly), with the event «נוצר מאמר במאגר» on the ticket.
"""
from __future__ import annotations

import html
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.employee import Employee
from app.models.service_calls import SvcEvent, SvcMessage, SvcTicket
from app.models.user import User
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import ActionError

PART_MAX = 3000
TITLE_MAX = 200
LABELS = {"names": "שמות", "phones": "טלפונים", "emails": "כתובות מייל", "ips": "כתובות IP", "urls": "קישורים", "secrets": "סיסמאות וקודים",
          "tokens": "מחרוזות ארוכות", "docno": "מספר הקריאה"}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"\b(?:https?|ftp)://\S+|\bwww\.\S+", re.I)
_IP = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_PHONE = re.compile(r"(?<![\w])(?:\+?\d[\d\s\-().]{7,}\d)(?![\w])")
_SECRET = re.compile(r"((?:סיסמ[הא]|סיסמת\s+\S+|password|passwd|pass|pwd|pin|קוד(?:\s+גישה)?)\s*[:=\-]?\s*)(\S+)", re.I)
_TOKEN = re.compile(r"\b[A-Za-z0-9+/_\-]{24,}={0,2}\b")


def _names(t: SvcTicket, company: Optional[str], employees: list[str]) -> list[str]:
    parts = [w for w in re.split(r"\s+", t.contact_name or "") if len(w) >= 3]       # «דנה» alone too, not only «דנה לוי»
    out = {x.strip() for x in (company, t.cust_des, t.custname, t.contact_name, *employees, *parts) if x and len(x.strip()) >= 3}
    return sorted(out, key=len, reverse=True)           # longest first: «דנה כהן» before «דנה»


def scrub(text: str, names: list[str], docno: Optional[str] = None) -> tuple[str, dict]:
    counts = {k: 0 for k in LABELS}

    def sub(rx, repl, key, s):
        new, n = rx.subn(repl, s)
        counts[key] += n
        return new
    s = text or ""
    s = sub(_SECRET, lambda m: m.group(1) + "[הוסר]", "secrets", s)
    s = sub(_EMAIL, "[מייל]", "emails", s)
    s = sub(_URL, "[קישור]", "urls", s)
    s = sub(_IP, "[IP]", "ips", s)
    s = sub(_PHONE, "[טלפון]", "phones", s)
    s = sub(_TOKEN, "[מחרוזת]", "tokens", s)
    if docno:
        s = sub(re.compile(re.escape(docno), re.I), "[קריאה]", "docno", s)
    for n in names:      # also with Hebrew prefix letters glued on («שדנה», «לדנה», «וכשדנה») — the prefix stays
        s = sub(re.compile(r"(?<!\w)([ובכלמשה]{0,3})" + re.escape(n) + r"(?!\w)", re.I), lambda m: m.group(1) + "[לקוח]", "names", s)
    return s, {k: v for k, v in counts.items() if v}


async def _context(db: AsyncSession, t: SvcTicket) -> tuple[Optional[str], list[str]]:
    co = await db.get(Company, t.company_id) if t.company_id else None
    company = co.name if co else None
    employees = [n for (n,) in (await db.execute(select(Employee.full_name).where(Employee.company_id == t.company_id))).all()] if t.company_id else []
    return company, employees


async def draft(db: AsyncSession, t: SvcTicket) -> dict:
    company, employees = await _context(db, t)
    msgs = (await db.execute(select(SvcMessage).where(SvcMessage.ticket_id == t.id).order_by(SvcMessage.at))).scalars().all()
    first = next((m.text for m in msgs if m.kind == "customer"), "")
    work = [m for m in msgs if m.kind in ("reply", "internal")]
    lines = ["הבעיה", (t.details or "").strip(), first.strip()[:PART_MAX], "", "מה נעשה"]
    lines += [f"- {m.text.strip()[:800]}" for m in work][-15:] or ["-"]
    if t.close_code:
        lines += ["", "הפתרון", cfg.CLOSE_CODES.get(t.close_code, t.close_code)]
    text, counts = scrub("\n".join(lines), _names(t, company, employees), t.docno)
    title, tcounts = scrub((t.details or "פתרון מקריאת שירות").strip()[:TITLE_MAX], _names(t, company, employees), t.docno)
    for k, v in tcounts.items():
        counts[k] = counts.get(k, 0) + v
    return {"title": title, "text": text, "removed": [{"key": k, "label": LABELS[k], "count": v} for k, v in counts.items()]}


def _html(text: str) -> str:
    """Plain text → simple article HTML (headings for the three parts, paragraphs, list items)."""
    out, items = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("- "):
            items.append(f"<li>{html.escape(line[2:])}</li>")
            continue
        if items:
            out.append("<ul>" + "".join(items) + "</ul>")
            items = []
        if not line:
            continue
        out.append(f"<h2>{html.escape(line)}</h2>" if line in ("הבעיה", "מה נעשה", "הפתרון") else f"<p>{html.escape(line)}</p>")
    if items:
        out.append("<ul>" + "".join(items) + "</ul>")
    return "".join(out)


async def save(db: AsyncSession, t: SvcTicket, user: User, title: str, text: str, checked: bool) -> tuple[uuid.UUID, dict]:
    from app.models.kms_article import KmsArticle
    from app.utils.kb_html import prepare_article_html
    if not checked:
        raise ActionError(422, "קודם מסמנים שבדקת שאין במאמר פרטי לקוח או סיסמאות")
    title, text = (title or "").strip(), (text or "").strip()
    if not title or not text:
        raise ActionError(422, "כותרת וטקסט — חובה")
    company, employees = await _context(db, t)
    names = _names(t, company, employees)
    clean_title, c1 = scrub(title[:TITLE_MAX], names, t.docno)
    clean_text, c2 = scrub(text[:20000], names, t.docno)
    row = KmsArticle(id=uuid.uuid4(), zone="personal", owner_id=user.id, created_by=user.id, updated_by=user.id, title=clean_title,
                     content=prepare_article_html(_html(clean_text)), tags=["קריאות שירות"], kind="article")
    db.add(row)
    db.add(SvcEvent(ticket_id=t.id, kind="kms_created", source="portal", user_id=user.id, at=datetime.now(timezone.utc),
                    data={"title": clean_title[:120], "article_id": str(row.id)}))
    await db.commit()
    removed = {k: c1.get(k, 0) + c2.get(k, 0) for k in set(c1) | set(c2)}
    return row.id, removed
