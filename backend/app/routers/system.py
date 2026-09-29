"""Module switches (system_settings.module_settings). Moved here from /backup/settings on 2026-09-26."""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip, get_current_user
from app.models.user import User
from app.routers.backup import get_or_create_settings
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/system", tags=["system"])


class PortfolioSubmodules(BaseModel):
    employees: bool = True
    kb: bool = True
    network_map: bool = True
    diagram: bool = True


class PortfolioModules(BaseModel):
    enabled: bool = True
    submodules: PortfolioSubmodules = PortfolioSubmodules()


class ModuleSettings(BaseModel):
    open_ticket: bool = True
    domain_tracking: bool = True
    internal_kms: bool = True
    mail2priority: bool = True
    portfolio: PortfolioModules = PortfolioModules()


@router.get("/modules", response_model=ModuleSettings)
async def get_modules(db: AsyncSession = Depends(get_db), _user: User = Depends(get_current_user)):
    """Every signed-in user needs the switches to build the menu."""
    settings = await get_or_create_settings(db)
    return ModuleSettings.model_validate(settings.module_settings or {})


@router.put("/modules", response_model=ModuleSettings)
async def update_modules(
    body: ModuleSettings,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("system.modules", "write")),
):
    settings = await get_or_create_settings(db)
    before = settings.module_settings
    settings.module_settings = body.model_dump()
    await db.commit()
    await log_audit_event(
        user_id=current_user.id, user_name=current_user.username, action="MODULES_UPDATE", module="system.modules",
        status=200, ip_address=client_ip(request), details={"before": before, "after": body.model_dump()},
    )
    return body
