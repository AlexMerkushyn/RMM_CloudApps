from celery import Celery
from app.core.config import settings
import asyncio
from sqlalchemy import select

celery = Celery(__name__)
celery.conf.broker_url = settings.REDIS_URL
celery.conf.result_backend = settings.REDIS_URL

async def _get_ticket_and_send_email(ticket_id: str):
    # Need to create a new session here manually since we are outside of FastAPI request scop
    # BUT, we are in a synchronous Celery worker.
    # To use async SQLAlchemy code here we need a sync wrapper or run in a loop.
    # Simpler approach for Celery: Use a separate Sync Session or a wrapper.
    # Given we set up AsyncSession, we'll run a mini event loop.
    
    from app.db.session import AsyncSessionLocal
    from app.models.ticket import Ticket
    from app.models.company import Company
    from app.models.smtp import SmtpConfig
    from app.services.email_service import EmailService

    async with AsyncSessionLocal() as session:
        ticket = await session.get(Ticket, ticket_id)
        if not ticket:
            print(f"Ticket {ticket_id} not found in worker")
            return
            
        # 1. Try Company specific SMTP
        result = await session.execute(select(SmtpConfig).where(SmtpConfig.company_id == ticket.company_id))
        smtp_config = result.scalars().first()
        
        # 2. If not, try Global SMTP (company_id is NULL)
        if not smtp_config:
             result = await session.execute(select(SmtpConfig).where(SmtpConfig.company_id == None))
             smtp_config = result.scalars().first()
             
        if not smtp_config:
            print(f"No SMTP Config found for company {ticket.company_id} or global. Cannot send email.")
            return

        subject = f"New Ticket: {ticket.ticket_type}"
        body = f"A new ticket has been created.\n\nData:\n{ticket.form_data}"
        
        # Send Email (Synchronous operation wrapped in async def? No, send_email is sync mostly)
        # Actually our EmailService uses smtplib which IS blocking/sync.
        # So we can just call it.
        EmailService.send_email(smtp_config, subject, body)


@celery.task(name="send_new_ticket_notification")
def send_new_ticket_notification(ticket_id: str):
    import asyncio
    loop = asyncio.get_event_loop()
    if loop.is_closed():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    
    loop.run_until_complete(_get_ticket_and_send_email(ticket_id))
