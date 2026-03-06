import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select


def get_default_template() -> str:
    """Returns the default HTML email template for domain notifications"""
    return """
    <html>
    <body style="font-family: sans-serif; line-height: 1.5; color: #333;">
        <div style="max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #e5e7eb; border-radius: 8px;">
            <h2 style="color: {{color}};">⚠️ {{expiry_type}}</h2>
            <p>Notification for domain: <strong>{{domain}}</strong></p>
            <div style="background-color: #f9fafb; padding: 15px; border-radius: 6px; margin: 20px 0;">
                <p style="margin: 5px 0;"><strong>SSL Certificate Expiry:</strong> {{ssl_expiry}}</p>
                <p style="margin: 5px 0;"><strong>Domain Registration Expiry:</strong> {{domain_expiry}}</p>
            </div>
            <p>Please review and take action if renewal is required.</p>
            <hr style="border: 0; border-top: 1px solid #e5e7eb; margin: 20px 0;">
            <p style="font-size: 12px; color: #6b7280;">This is an automated message from your Domain Monitor System.</p>
        </div>
    </body>
    </html>
    """


async def send_domain_email(
    smtp_host: str,
    smtp_port: int,
    smtp_username: Optional[str],
    smtp_password: Optional[str],
    sender_email: str,
    to_emails: List[str],
    subject: str,
    domain_url: str,
    ssl_expiry: Optional[str] = None,
    domain_expiry: Optional[str] = None,
    days_left: Optional[int] = None,
    expiry_type: Optional[str] = None,
    email_template: Optional[str] = None
) -> bool:
    """
    Sends an email for domain notifications using provided SMTP settings.
    """
    if not smtp_host or not smtp_port:
        print("SMTP settings not configured")
        return False

    # Prepare template content
    template = email_template if email_template else get_default_template()
    color = "#ef4444" if days_left is not None and days_left < 7 else "#f59e0b"
    
    # Replace placeholders
    placeholders = {
        "{{domain}}": domain_url,
        "{{expiry_type}}": expiry_type if expiry_type else "Domain Status Update",
        "{{expiry_type_lower}}": (expiry_type if expiry_type else "domain status").lower(),
        "{{expiry_date}}": ssl_expiry if ssl_expiry else (domain_expiry if domain_expiry else "N/A"),
        "{{ssl_expiry}}": ssl_expiry if ssl_expiry else "N/A",
        "{{domain_expiry}}": domain_expiry if domain_expiry else "N/A",
        "{{days_left}}": str(days_left) if days_left is not None else "N/A",
        "{{color}}": color
    }
    
    html_content = template
    for key, value in placeholders.items():
        html_content = html_content.replace(key, value)

    msg = MIMEMultipart()
    msg['From'] = sender_email
    msg['To'] = ", ".join(to_emails)
    msg['Subject'] = f"{subject}: {domain_url}"

    msg.attach(MIMEText(html_content, 'html'))

    try:
        server = smtplib.SMTP(smtp_host, smtp_port, timeout=10)
        if smtp_port == 587:
            server.starttls()
        if smtp_username and smtp_password:
            try:
                server.login(smtp_username, smtp_password)
            except Exception as login_err:
                print(f"Login failed: {login_err}")
        
        server.send_message(msg)
        server.quit()
        return True
    except Exception as e:
        print(f"Failed to send email: {e}")
        return False
