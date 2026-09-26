from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import delete, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip, require_superuser
from app.models.audit_log import AuditLog
from app.models.user import User
from app.schemas.audit_log import AuditLogRead
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/audit", tags=["audit"])

# Manual cleanup can never remove the most recent entries (automatic cleanup: 180 days, tasks/audit_tasks.py)
MIN_RETENTION_DAYS = 90


@router.get("-logs", response_model=List[AuditLogRead])
async def get_audit_logs(
    db: AsyncSession = Depends(get_db),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = 0,
    status: Optional[int] = None,
    user_name: Optional[str] = None,
    _user: User = Depends(check_permission("users.audit", "read")),
):
    query = select(AuditLog).order_by(desc(AuditLog.timestamp))
    if status is not None:
        query = query.where(AuditLog.status == status)
    if user_name:
        query = query.where(AuditLog.user_name.ilike(f"%{user_name}%"))
    result = await db.execute(query.offset(offset).limit(limit))
    return result.scalars().all()


@router.post("/cleanup")
async def cleanup_audit_logs(
    request: Request,
    days: int = Query(..., ge=MIN_RETENTION_DAYS),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_superuser),
):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    result = await db.execute(delete(AuditLog).where(AuditLog.timestamp < cutoff))
    await db.commit()
    await log_audit_event(
        user_id=current_user.id, user_name=current_user.username, action="AUDIT_CLEANUP", module="users.audit",
        status=200, ip_address=client_ip(request), details={"older_than_days": days, "deleted": result.rowcount},
    )
    return {"deleted_count": result.rowcount}
