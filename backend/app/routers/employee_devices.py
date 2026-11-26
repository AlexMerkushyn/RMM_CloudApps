"""
Employees ↔ ScreenConnect computers, ScreenConnect ↔ Acronis (owner 2026-11-26; services/employee_devices.py).

Read: portfolio.employees read + the ScreenConnect right (portfolio.screenconnect / screenconnect.view, module on); the Acronis
part also needs the Acronis right. Changes: portfolio.employees write + the same rights. Nothing is written to ScreenConnect
or Acronis — the links are the portal's own.
"""
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.company import Company
from app.models.employee import Employee
from app.models.user import User
from app.services import employee_devices as devs
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/companies/{company_id}/employees/devices", tags=["employees"])

read_perm = check_permission("portfolio.employees", "read")
write_perm = check_permission("portfolio.employees", "write")


async def _company(db: AsyncSession, company_id: UUID) -> Company:
    company = await db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    return company


async def _employee(db: AsyncSession, company_id: UUID, employee_id: UUID) -> Employee:
    e = await db.get(Employee, employee_id)
    if not e or e.company_id != company_id or e.hidden_at is not None:
        raise HTTPException(status_code=404, detail="העובד לא נמצא")
    return e


async def _rights(db: AsyncSession, user: User, acronis: bool = False) -> dict:
    can = await devs.rights(db, user)
    if not can["sc"] or (acronis and not can["acronis"]):
        raise HTTPException(status_code=403, detail="אין הרשאה לצפות במחשבי " + ("Acronis" if acronis and can["sc"] else "ScreenConnect"))
    return can


@router.get("")
async def overview(company_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(read_perm)):
    await _company(db, company_id)
    return await devs.overview(db, company_id, await devs.rights(db, user))


class LinkIn(BaseModel):
    employee_id: UUID
    session_id: str = Field(..., min_length=8, max_length=36)
    mode: Optional[str] = Field(None, pattern="^(share|move)$")      # the computer has other employees: share it / move it


@router.post("/link")
async def link(company_id: UUID, body: LinkIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
    await _company(db, company_id)
    await _rights(db, user)
    emp = await _employee(db, company_id, body.employee_id)
    try:
        out = await devs.link(db, company_id, emp, body.session_id, body.mode, user.username)
    except devs.DeviceConflict as exc:
        return JSONResponse(status_code=409, content={"detail": exc.detail})
    except devs.DeviceError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_DEVICE_LINK", module="portfolio.employees",
                          target_id=str(emp.id), status=200, ip_address=client_ip(request),
                          details={"session_id": body.session_id, "mode": body.mode, "moved_from": out["moved_from"]})
    return out


class UnlinkIn(BaseModel):
    employee_id: UUID
    session_id: str = Field(..., min_length=8, max_length=36)


@router.post("/unlink")
async def unlink(company_id: UUID, body: UnlinkIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
    await _company(db, company_id)
    await _rights(db, user)
    emp = await _employee(db, company_id, body.employee_id)
    try:
        await devs.unlink(db, company_id, emp, body.session_id, user.username)
    except devs.DeviceError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="EMPLOYEE_DEVICE_UNLINK", module="portfolio.employees",
                          target_id=str(emp.id), status=200, ip_address=client_ip(request), details={"session_id": body.session_id})
    return {"ok": True}


class PairIn(BaseModel):
    session_id: str = Field(..., min_length=8, max_length=36)
    resource_id: Optional[str] = Field(None, max_length=64)            # empty = no Acronis machine


@router.put("/acronis")
async def pair(company_id: UUID, body: PairIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write_perm)):
    await _company(db, company_id)
    await _rights(db, user, acronis=True)
    try:
        await devs.pair(db, company_id, body.session_id, body.resource_id, user.username)
    except devs.DeviceError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="DEVICE_ACRONIS_PAIR", module="portfolio.employees",
                          target_id=str(company_id), status=200, ip_address=client_ip(request),
                          details={"session_id": body.session_id, "resource_id": body.resource_id})
    return {"ok": True}
