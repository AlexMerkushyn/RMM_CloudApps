from app.db.session import AsyncSessionLocal
from app.models.ticket import Ticket
from app.models.smtp import SmtpConfig
from app.services.email_service import EmailService
from sqlalchemy import select
import json

class NotificationService:
    @staticmethod
    async def send_ticket_notification(ticket_id: str):
        async with AsyncSessionLocal() as session:
            # 1. Fetch Ticket
            ticket = await session.get(Ticket, ticket_id)
            if not ticket:
                print(f"Notification Skipped: Ticket {ticket_id} not found")
                return

            # 2. Fetch SMTP Config (Company specific -> Global fallback)
            result = await session.execute(select(SmtpConfig).where(SmtpConfig.company_id == ticket.company_id))
            smtp_config = result.scalars().first()
            
            if not smtp_config:
                 result = await session.execute(select(SmtpConfig).where(SmtpConfig.company_id == None))
                 smtp_config = result.scalars().first()
            
            if not smtp_config:
                print(f"Notification Skipped: No SMTP Config found for company {ticket.company_id}")
                return

            # 3. Format Email Body
            subject = f"New Ticket: {ticket.ticket_type} - {ticket.company_id}"
            
            body_lines = [f"Ticket ID: {ticket.id}", f"Type: {ticket.ticket_type}", "", "--- Ticket Data ---"]
            
            form_data = ticket.form_data
            if isinstance(form_data, str):
                try:
                    form_data = json.loads(form_data)
                except:
                    pass
            
            if isinstance(form_data, dict):
                for key, value in form_data.items():
                    # Format key for better readability (e.g. "contact_name" -> "Contact Name")
                    readable_key = key.replace('_', ' ').title()
                    body_lines.append(f"{readable_key}: {value}")
            else:
                body_lines.append(str(form_data))
                
            body = "\n".join(body_lines)

            # 4. Send Email
            print(f"Sending email for ticket {ticket.id} via {smtp_config.host}")
            try:
                EmailService.send_email(smtp_config, subject, body)
            except Exception as e:
                print(f"Failed to send notification: {e}")
