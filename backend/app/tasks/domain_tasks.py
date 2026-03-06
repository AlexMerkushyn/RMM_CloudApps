from celery import Celery
from sqlalchemy import select
from datetime import datetime, timedelta
from app.core.config import settings
from app.models.domain import Domain
from app.models.domain_settings import DomainSettings
from app.models.domain_recipient import DomainRecipient
from app.models.domain_notification_log import DomainNotificationLog
from app.services.ssl_checker import get_ssl_expiry_date
from app.services.whois_checker import get_domain_info
from app.services.domain_email_service import send_domain_email
import asyncio


async def _check_and_notify_domains():
    """Check all domains and send notifications if needed"""
    from app.db.session import AsyncSessionLocal
    
    async with AsyncSessionLocal() as db:
        # Get all domains
        result = await db.execute(select(Domain))
        domains = result.scalars().all()
        
        if not domains:
            print("No domains to check")
            return
        
        # Get settings
        result = await db.execute(select(DomainSettings))
        settings_obj = result.scalars().first()
        
        if not settings_obj or not settings_obj.smtp_host:
            print("SMTP not configured, skipping notifications")
        
        # Get active recipients
        result = await db.execute(select(DomainRecipient).where(DomainRecipient.is_active == True))
        recipients = result.scalars().all()
        
        if not recipients:
            print("No active recipients")
        
        recipient_emails = [r.email for r in recipients] if recipients else []
        
        # Check each domain
        for domain in domains:
            print(f"Checking domain: {domain.url}")
            
            # Check SSL
            ssl_expiry, ssl_error = get_ssl_expiry_date(domain.url)
            if ssl_expiry:
                domain.ssl_expiry_date = ssl_expiry
            
            # Check WHOIS
            domain_expiry, registrar, whois_error = get_domain_info(domain.url)
            if domain_expiry:
                domain.domain_expiry_date = domain_expiry
            if registrar:
                domain.registrar_name = registrar
            
            # Update status
            domain.last_check_at = datetime.utcnow()
            if ssl_error or whois_error:
                domain.last_check_status = 'error'
                domain.error_message = f"SSL: {ssl_error or 'OK'}, WHOIS: {whois_error or 'OK'}"
            else:
                domain.last_check_status = 'success'
                domain.error_message = None
            
            # Check if notification needed
            if settings_obj and recipient_emails:
                notify_days = settings_obj.notify_days_before or [1, 2, 7]
                today = datetime.utcnow().date()
                
                should_notify = False
                notification_type = None
                days_left = None
                
                # Check SSL expiry
                if ssl_expiry:
                    days_until_ssl = (ssl_expiry.date() - today).days
                    if days_until_ssl in notify_days:
                        should_notify = True
                        notification_type = 'ssl_expiry'
                        days_left = days_until_ssl
                
                # Check domain expiry
                if domain_expiry:
                    days_until_domain = (domain_expiry.date() - today).days
                    if days_until_domain in notify_days:
                        should_notify = True
                        notification_type = 'domain_expiry'
                        days_left = days_until_domain
                
                if should_notify:
                    # Check if we already sent notification today
                    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
                    result = await db.execute(
                        select(DomainNotificationLog).where(
                            DomainNotificationLog.domain_id == domain.id,
                            DomainNotificationLog.sent_at >= today_start,
                            DomainNotificationLog.notification_type == notification_type
                        )
                    )
                    existing_log = result.scalars().first()
                    
                    if not existing_log:
                        # Send notification
                        ssl_expiry_str = ssl_expiry.strftime('%Y-%m-%d') if ssl_expiry else 'N/A'
                        domain_expiry_str = domain_expiry.strftime('%Y-%m-%d') if domain_expiry else 'N/A'
                        
                        success = await send_domain_email(
                            smtp_host=settings_obj.smtp_host,
                            smtp_port=settings_obj.smtp_port,
                            smtp_username=settings_obj.smtp_username,
                            smtp_password=settings_obj.smtp_password,
                            sender_email=settings_obj.sender_email,
                            to_emails=recipient_emails,
                            subject=f"Domain Expiry Alert - {days_left} days left",
                            domain_url=domain.url,
                            ssl_expiry=ssl_expiry_str,
                            domain_expiry=domain_expiry_str,
                            days_left=days_left,
                            expiry_type="SSL Certificate Expiring Soon" if notification_type == 'ssl_expiry' else "Domain Registration Expiring Soon",
                            email_template=settings_obj.email_template
                        )
                        
                        # Log notification
                        for email in recipient_emails:
                            log = DomainNotificationLog(
                                domain_id=domain.id,
                                recipient_email=email,
                                notification_type=notification_type,
                                status='sent' if success else 'failed'
                            )
                            db.add(log)
        
        await db.commit()
        print("Domain check completed")


def check_all_domains_periodic():
    """Celery task wrapper for domain checking"""
    loop = asyncio.get_event_loop()
    if loop.is_closed():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    
    loop.run_until_complete(_check_and_notify_domains())
