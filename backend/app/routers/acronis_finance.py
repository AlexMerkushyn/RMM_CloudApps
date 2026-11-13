"""
Acronis finance (docs/acronis/FINANCE.md; services/acronis/finance.py) — permission `acronis.finance` (owner 2026-11-13: a permission
of its own, everyone who has it sees). Reads only the local copy and uploaded files; nothing goes to Acronis.

GET  /acronis/finance/prices                  every SKU with Acronis's price per tier, our sale price, versions      read
POST /acronis/finance/prices/preview          what an uploaded price list would change (kind cost | sale)          write
POST /acronis/finance/prices/import           store it as the version of its month                                 write
PUT  /acronis/finance/prices/{sku}            our sale price of one SKU (typed)                                     write
DELETE /acronis/finance/prices/versions/{id}  remove a version                                                     write
GET/PUT /acronis/finance/settings             our commitment tier, «no backup» days                                read / write
GET  /acronis/finance/months                  months with data                                                     read
GET  /acronis/finance/overview?month=         every customer / partner: cost, revenue, profit, indicators           read
GET  /acronis/finance/customer?month=&name=   one of them: SKU lines, both billing models, history, forecast        read
"""
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.user import User
from app.services.acronis import finance
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/acronis/finance", tags=["acronis-finance"])
read = check_permission("acronis.finance", "read")
write = check_permission("acronis.finance", "write")
MAX_FILE = 20 * 1024 * 1024


def _month(m: Optional[str]) -> Optional[date]:
    if not m:
        return None
    try:
        return finance.month_bounds(m)[0]
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


async def _file(file: UploadFile) -> bytes:
    name = (file.filename or "").lower()
    if not name.endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="צריך קובץ Excel (.xlsx)")
    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(status_code=413, detail="קובץ גדול מ-20MB")
    return data


@router.get("/prices")
async def prices(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    return await finance.price_table(db)


@router.post("/prices/preview")
async def prices_preview(kind: Literal["cost", "sale"] = Form(...), month: Optional[str] = Form(None), file: UploadFile = File(...),
                         db: AsyncSession = Depends(get_db), _u: User = Depends(write)):
    data = await _file(file)
    try:
        return await finance.preview(db, kind, file.filename or "", data, _month(month))
    except finance.FinanceFileError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/prices/import")
async def prices_import(request: Request, kind: Literal["cost", "sale"] = Form(...), month: Optional[str] = Form(None), file: UploadFile = File(...),
                        db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    data = await _file(file)
    try:
        res = await finance.apply(db, kind, file.filename or "", data, _month(month), user.username)
    except finance.FinanceFileError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await log_audit_event(user_id=user.id, user_name=user.username, action="ACRONIS_PRICE_LIST_IMPORT", module="acronis",
                          ip_address=client_ip(request), details={"file": file.filename, **res})
    return res


class SalePriceIn(BaseModel):
    sale_price: Optional[float] = Field(None, ge=0, le=100000)


@router.put("/prices/{sku}")
async def sale_price(sku: str, body: SalePriceIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    try:
        await finance.set_sale_price(db, sku, body.sale_price, user.username)
    except finance.FinanceFileError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await log_audit_event(user_id=user.id, user_name=user.username, action="ACRONIS_SALE_PRICE", module="acronis",
                          ip_address=client_ip(request), details={"sku": sku.upper(), "sale_price": body.sale_price})
    return {"ok": True}


@router.delete("/prices/versions/{vid}")
async def version_delete(vid: int, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    kind = await finance.delete_version(db, vid)
    if kind is None:
        raise HTTPException(status_code=404, detail="לא נמצא")
    await log_audit_event(user_id=user.id, user_name=user.username, action="ACRONIS_PRICE_LIST_DELETE", module="acronis",
                          ip_address=client_ip(request), details={"id": vid, "kind": kind})
    return {"ok": True}


class SettingsIn(BaseModel):
    tier: Optional[str] = Field(None, max_length=10, pattern=r"^C\d{1,2}$")
    no_backup_days: Optional[int] = Field(None, ge=1, le=365)


@router.get("/settings")
async def settings_get(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    return await finance.get_settings(db)


@router.put("/settings")
async def settings_put(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(write)):
    res = await finance.save_settings(db, body.model_dump(exclude_none=True), user.username)
    await log_audit_event(user_id=user.id, user_name=user.username, action="ACRONIS_FINANCE_SETTINGS", module="acronis",
                          ip_address=client_ip(request), details=body.model_dump(exclude_none=True))
    return res


@router.get("/months")
async def months(db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    return await finance.months(db)


@router.get("/overview")
async def overview(month: str = Query(..., pattern=r"^\d{4}-\d{2}$"), db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    _month(month)
    return await finance.overview(db, month)


@router.get("/customer")
async def customer(month: str = Query(..., pattern=r"^\d{4}-\d{2}$"), name: str = Query(..., min_length=1, max_length=255),
                   db: AsyncSession = Depends(get_db), _u: User = Depends(read)):
    _month(month)
    d = await finance.detail(db, month, name)
    if d is None:
        raise HTTPException(status_code=404, detail="לא נמצא לקוח או שותף בחודש הזה")
    return d
