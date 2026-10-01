"""
Ticket notifications: an RTL HTML e-mail to the company's recipients through the company's own server or the
system SMTP («ניהול» → «דואר יוצא», services/system_mail.ticket_mail). A missing SMTP / recipients is logged,
never raised — the ticket is already saved.
"""
import html
import json
import logging

from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.form_schema import FormSchema
from app.models.ticket import Ticket
from app.services import system_mail
from app.services.domain_email_service import SmtpNotConfigured, send_html

log = logging.getLogger(__name__)


def _labels(schema: dict | None) -> dict:
    props = (schema or {}).get("properties") or {}
    return {k: (v.get("title") or k) for k, v in props.items() if isinstance(v, dict)}


def _value(v) -> str:
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, bool):
        return "כן" if v else "לא"
    return "" if v is None else str(v)


def build_ticket_mail(ticket: Ticket, company_name: str, schema: dict | None) -> tuple[str, str]:
    data = ticket.form_data
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            pass
    labels = _labels(schema)
    if isinstance(data, dict):
        rows = "".join(
            f'<tr><td style="padding:6px 10px;border-bottom:1px solid #e2e8f0;color:#475569;white-space:nowrap">{html.escape(str(labels.get(k, k)))}</td>'
            f'<td style="padding:6px 10px;border-bottom:1px solid #e2e8f0">{html.escape(_value(v)).replace(chr(10), "<br>")}</td></tr>'
            for k, v in data.items())
    else:
        rows = f'<tr><td colspan="2" style="padding:6px 10px">{html.escape(_value(data))}</td></tr>'
    subject = f"קריאת שירות חדשה — {company_name} — {ticket.ticket_type}".replace("\n", " ")
    body = ('<div dir="rtl" style="font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#0f172a">'
            f'<h2 style="margin:0 0 8px">קריאת שירות חדשה</h2>'
            f'<p style="margin:0 0 12px">חברה: <b>{html.escape(company_name)}</b> · סוג: <b>{html.escape(str(ticket.ticket_type))}</b><br>'
            f'<span style="color:#64748b">מספר קריאה: <span dir="ltr">{ticket.id}</span></span></p>'
            f'<table style="border-collapse:collapse;min-width:320px">{rows}</table></div>')
    return subject, body


class NotificationService:
    @staticmethod
    async def send_ticket_notification(ticket_id: str) -> None:
        async with AsyncSessionLocal() as db:
            ticket = await db.get(Ticket, ticket_id)
            if not ticket:
                log.warning("ticket notification: ticket %s not found", ticket_id)
                return
            try:
                params, recipients = await system_mail.ticket_mail(db, ticket.company_id)
            except SmtpNotConfigured as exc:
                log.warning("ticket notification %s skipped: %s", ticket_id, exc)
                return
            if not recipients:
                log.warning("ticket notification %s skipped: no recipients for company %s", ticket_id, ticket.company_id)
                return
            company = await db.get(Company, ticket.company_id)
            schema = (await db.execute(select(FormSchema.json_schema).where(FormSchema.company_id == ticket.company_id)
                                       .where(FormSchema.schema_type == "TICKET").order_by(FormSchema.version.desc()).limit(1))).scalar()
        subject, body = build_ticket_mail(ticket, company.name if company else str(ticket.company_id), schema)
        ok, err = await send_html(params, recipients, subject, body)
        if not ok:
            log.warning("ticket notification %s failed: %s", ticket_id, err)
