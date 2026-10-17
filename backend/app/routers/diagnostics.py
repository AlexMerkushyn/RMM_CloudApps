"""«ניהול» → «אבחון מערכת» (services/diagnostics.py): the portal server's own state.

GET  /system/diagnostics        the summary (cheap, cached 15 s)              system.diagnostics read
POST /system/diagnostics/full   «בדיקה מלאה» — real round trips, ~30 s     system.diagnostics write (one at a time)
"""
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.user import User
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/system/diagnostics", tags=["diagnostics"])
LOCK = "diag:full"


@router.get("")
async def summary(refresh: bool = False, db: AsyncSession = Depends(get_db), _u: User = Depends(check_permission("system.diagnostics", "read"))):
    from app.services import diagnostics
    return await diagnostics.quick(db, force=refresh)


@router.post("/full")
async def full_check(request: Request, user: User = Depends(check_permission("system.diagnostics", "write"))):
    import redis
    from app.core.config import settings
    from app.db.session import AsyncSessionLocal
    from app.services import diagnostics
    r = None
    try:
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2)
        if not r.set(LOCK, user.username, nx=True, ex=120):
            raise HTTPException(status_code=409, detail="בדיקה מלאה כבר רצה — נסו שוב בעוד דקה")
    except HTTPException:
        raise
    except Exception:                                # Redis down: the check itself reports it
        r = None
    t0 = time.perf_counter()
    try:
        checks = await diagnostics.full(AsyncSessionLocal)
    finally:
        if r is not None:
            try:
                r.delete(LOCK)
            except Exception:                        # noqa: BLE001
                pass
    counts = {s: sum(1 for c in checks if c["status"] == s) for s in ("ok", "warn", "error")}
    await log_audit_event(user_id=user.id, user_name=user.username, action="DIAGNOSTICS_FULL", module="system",
                          ip_address=client_ip(request), details=counts)
    return {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "duration_ms": round((time.perf_counter() - t0) * 1000),
            "counts": counts, "checks": checks}
