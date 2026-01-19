import smtplib
from email.message import EmailMessage
from app.models.smtp import SmtpConfig
from app.core.security import decrypt_password
import ssl

class EmailService:
    @staticmethod
    def send_email(smtp_config: SmtpConfig, subject: str, body: str, plain_password: str = None):
        msg = EmailMessage()
        msg.set_content(body)
        msg['Subject'] = subject
        msg['From'] = smtp_config.sender_email
        msg['To'] = smtp_config.recipients

        if plain_password:
            password = plain_password
        else:
            password = decrypt_password(smtp_config.password_enc)

        try:
            # Context for SSL/TLS
            if not getattr(smtp_config, 'verify_certs', True):
                context = ssl._create_unverified_context()
            else:
                context = ssl.create_default_context()
            
            with smtplib.SMTP(smtp_config.host, smtp_config.port, timeout=10) as server:
                if smtp_config.use_tls:
                    server.starttls(context=context)
                
                server.login(smtp_config.username, password)
                server.send_message(msg)
                
            print(f"Email sent successfully to {smtp_config.recipients}")
            return True
        except Exception as e:
            print(f"Failed to send email: {e}")
            raise e
