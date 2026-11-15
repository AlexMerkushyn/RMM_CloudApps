"""
The portal's outgoing mail server (docs/PROJECT_STATE.md §5.8, «ניהול» → «דואר יוצא»).

Every service that sends mail and has no SMTP of its own uses the system SMTP (smtp_configs, company_id NULL):
login details and password resets, 2FA e-mail codes, feedback reports, portal SSL alerts, ticket notifications
and the domain module when its source is "system". Modules with their own SMTP setting keep it: the domain
module (smtp_source = module) and Mail2Priority (its auto-reply SMTP).

A company row carries the recipients of the company's ticket notifications and, when `host` is set, a server
of its own for those notifications.
"""
from dataclasses import dataclass
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_password
from app.models.smtp import SmtpConfig
from app.services.domain_email_service import SmtpNotConfigured, SmtpParams

MISSING = "שרת הדואר היוצא של המערכת לא הוגדר (ניהול ← דואר יוצא)"
SECURITY = ("starttls", "ssl", "none")

# Where mail goes out from (the «דואר יוצא» page lists it)
USAGE = [
    {"key": "user_mail", "label": "פרטי כניסה למשתמש חדש ואיפוס סיסמה", "source": "system"},
    {"key": "mfa_code", "label": "קוד כניסה במייל (כש-Duo לא זמין)", "source": "system"},
    {"key": "password_help", "label": "«שכחתי סיסמה» במסך הכניסה — הודעה לנמענים (או לקבוצת Creator)", "source": "system"},
    {"key": "tickets", "label": "התראות על קריאות שירות חדשות", "source": "system_or_company"},
    {"key": "feedback", "label": "דיווחים והצעות (הפנדה)", "source": "system"},
    {"key": "tls", "label": "התראה על תעודת SSL של הפורטל שעומדת לפוג", "source": "system"},
    {"key": "domains", "label": "מעקב דומיינים — התראות", "source": "domain_module"},
    {"key": "mail2priority", "label": "Mail2Priority — מענה אוטומטי", "source": "own"},
    {"key": "firewall_alerts", "label": "פיירוולים — התראות (לא מדווח, רישיון, VPN, קושחה פגיעה, גיבוי)", "source": "system"},
    {"key": "m365_alerts", "label": "Microsoft 365 — התראות (רישיונות, אבטחה, כניסות חשודות)", "source": "system"},
    {"key": "pbx_security", "label": "טלפוניה — התראות אבטחה על שיחות חשודות ורישום ממקום חדש", "source": "system"},
    {"key": "voice_ai", "label": "עוזר קולי — התראה על שיחה דחופה / שיחה לטיפול ידני", "source": "system"},
    {"key": "pbx_restrictions", "label": "טלפוניה — הודעה ל-Creator על כל שינוי הגבלה במרכזייה", "source": "system"},
    {"key": "release_mail", "label": "דוח גרסה — מה חדש בכל גרסה של הפורטל (פעם אחת לכל גרסה)", "source": "system"},
    {"key": "employee_mail", "label": "מייל לעובדים — מיילים שנשלחים מדף «עובדים» (פרטי כניסה, הודעות) עם הקבצים המצורפים", "source": "system"},
    {"key": "priority_sync", "label": "סנכרון עובדים ↔ Priority — מחיקות ממתינות (לקבוצת Creator)", "source": "system"},
]


def security_of(cfg: SmtpConfig) -> str:
    if cfg.security in SECURITY:
        return cfg.security
    return "ssl" if cfg.port == 465 else ("starttls" if cfg.use_tls else "none")


def params_from(cfg: SmtpConfig, password: Optional[str] = None) -> SmtpParams:
    """SmtpParams for sending; `password` overrides the stored one (a test with typed values)."""
    if password is None and cfg.password_enc:
        password = decrypt_password(bytes(cfg.password_enc))
    return SmtpParams(host=cfg.host, port=cfg.port or 587, username=cfg.username or None, password=password or None,
                      sender=cfg.sender_email, verify=cfg.verify_certs is not False,
                      security=security_of(cfg), sender_name=cfg.sender_name or None)


def is_server(cfg: Optional[SmtpConfig]) -> bool:
    return bool(cfg and cfg.host and cfg.port and cfg.sender_email)


async def system_config(db: AsyncSession) -> Optional[SmtpConfig]:
    return (await db.execute(select(SmtpConfig).where(SmtpConfig.company_id.is_(None)).limit(1))).scalars().first()


async def company_config(db: AsyncSession, company_id) -> Optional[SmtpConfig]:
    return (await db.execute(select(SmtpConfig).where(SmtpConfig.company_id == company_id).limit(1))).scalars().first()


async def system_smtp(db: AsyncSession) -> SmtpParams:
    cfg = await system_config(db)
    if not is_server(cfg):
        raise SmtpNotConfigured(MISSING)
    return params_from(cfg)


def split_recipients(text: Optional[str]) -> List[str]:
    return [r.strip() for r in (text or "").replace(";", ",").split(",") if r.strip()]


async def ticket_mail(db: AsyncSession, company_id) -> tuple[SmtpParams, List[str]]:
    """Server and recipients of a company's ticket notifications: the company's own, else the system's."""
    company = await company_config(db, company_id)
    system = await system_config(db)
    recipients = split_recipients(company.recipients if company and company.recipients else (system.recipients if system else None))
    if is_server(company):
        return params_from(company), recipients
    if not is_server(system):
        raise SmtpNotConfigured(MISSING)
    return params_from(system), recipients
