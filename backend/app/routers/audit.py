from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.db.session import get_db
from app.dependencies import check_permission
from app.models.audit_log import AuditLog
from app.schemas.audit_log import AuditLogRead
from typing import List, Optional
from uuid import UUID

router = APIRouter(prefix="/audit", tags=["audit"])

@router.get("-logs", response_model=List[AuditLogRead])
async def get_audit_logs(
    db: AsyncSession = Depends(get_db),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = 0,
    status: Optional[int] = None,
    user_name: Optional[str] = None,
    _ = Depends(check_permission("users", "write"))
):
    query = select(AuditLog).order_by(desc(AuditLog.timestamp))
    
    if status is not None:
        query = query.where(AuditLog.status == status)
    
    if user_name:
        query = query.where(AuditLog.user_name.ilike(f"%{user_name}%"))
        
    query = query.offset(offset).limit(limit)
    result = await db.execute(query)
    return result.scalars().all()

@router.post("/cleanup")
async def cleanup_audit_logs(
    days: int = Query(..., ge=0),
    db: AsyncSession = Depends(get_db),
    _ = Depends(check_permission("users", "write"))
):
    from datetime import datetime, timedelta
    cutoff = datetime.utcnow() - timedelta(days=days)
    
    from sqlalchemy import delete
    stmt = delete(AuditLog).where(AuditLog.timestamp < cutoff)
    result = await db.execute(stmt)
    await db.commit()
    
    return {"deleted_count": result.rowcount}
