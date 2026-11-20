"""GET /api/health — no sign-in, for an uptime check (services/health.py, docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md).

200 {"status": "ok"} | 503 {"status": "fail", "failed": ["db" | "redis" | "worker", ...]}. Nothing more is told.
"""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.core.limiter import limiter

router = APIRouter(tags=["health"])


@router.get("/health")
@limiter.limit("30/minute")
async def health(request: Request):
    from app.services import health as h
    out = await h.check()
    return JSONResponse(out, status_code=200 if out["status"] == "ok" else 503, headers={"Cache-Control": "no-store"})
