from app.celery_app import celery_app
import asyncio
from sqlalchemy import select
celery = celery_app

async def _get_ticket_and_send_email(ticket_id: str):
    # Need to create a new session here manually since we are outside of FastAPI request scope
    # BUT, we are in a synchronous Celery worker.
    # To use async SQLAlchemy code here we need a sync wrapper or run in a loop.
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
        
        EmailService.send_email(smtp_config, subject, body)


@celery.task(name="send_new_ticket_notification")
def send_new_ticket_notification(ticket_id: str):
    import asyncio
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    
    loop.run_until_complete(_get_ticket_and_send_email(ticket_id))


@celery.task(name="check_all_domains_periodic")
def check_all_domains_task():
    """Periodic task to check all domains for SSL and registration expiry"""
    from app.tasks.domain_tasks import check_all_domains_periodic
    check_all_domains_periodic()

# Tasks from backup_tasks are auto-discovered by celery_app.autodiscover_tasks(['app.tasks'])

# Configure Celery Beat schedule
from celery.schedules import crontab

celery.conf.beat_schedule = {
    'check-domains-every-5-hours': {
        'task': 'check_all_domains_periodic',
        'schedule': crontab(minute=0, hour='*/5'),  # Every 5 hours
    },
}
celery.conf.timezone = 'UTC'
