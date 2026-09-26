from app.tasks.async_runner import run_async
from datetime import datetime, timedelta
from sqlalchemy import delete
from app.celery_app import celery_app
from app.db.session import AsyncSessionLocal
from app.models.audit_log import AuditLog
import logging

logger = logging.getLogger(__name__)

async def _cleanup_logs(days: int):
    cutoff = datetime.utcnow() - timedelta(days=days)
    async with AsyncSessionLocal() as session:
        stmt = delete(AuditLog).where(AuditLog.timestamp < cutoff)
        result = await session.execute(stmt)
        await session.commit()
        return result.rowcount

@celery_app.task(name="auto_cleanup_audit_logs")
def auto_cleanup_audit_logs():
    """
    Task to automatically cleanup audit logs older than 6 months.
    """
    logger.info("Starting automatic audit log cleanup (older than 6 months)...")
    try:
        # 6 months is approximately 180 days
        deleted_count = run_async(_cleanup_logs(180))
        logger.info(f"Automatic cleanup completed. Deleted {deleted_count} logs.")
        return deleted_count
    except Exception as e:
        logger.error(f"Failed to perform automatic audit log cleanup: {str(e)}")
        raise
