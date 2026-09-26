from app.db.session import AsyncSessionLocal
from app.models.audit_log import AuditLog
from datetime import datetime, timezone
import logging

logger = logging.getLogger(__name__)

async def log_audit_event(
    user_id=None,
    user_name=None,
    action=None,
    module=None,
    target_id=None,
    status=200,
    ip_address=None,
    details=None
):
    """
    Asynchronously log an audit event to the database.
    Creates its own session to ensure logging happens even if the main transaction fails (if applicable).
    """
    try:
        async with AsyncSessionLocal() as db:
            audit_entry = AuditLog(
                user_id=user_id,
                user_name=user_name,
                action=action,
                module=module,
                target_id=target_id,
                status=status,
                ip_address=ip_address,
                details=details
            )
            db.add(audit_entry)
            await db.commit()
    except Exception as e:
        # We don't want audit logging to crash the main request, but we should log the failure
        logger.error(f"Failed to save audit log: {str(e)}")
