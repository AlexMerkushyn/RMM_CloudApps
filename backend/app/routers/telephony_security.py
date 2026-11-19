"""Telephony: security monitoring (stage B; docs/asterisc/SECURITY_PLAN.md §4, services/pbx/security.py). Included into `routers/telephony.py` (same prefix).
Settings (thresholds, working hours, recipients) and the list of events; the events themselves are written only by the portal's own scans."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.pbx import PbxCall, PbxSecurityEvent
from app.models.user import User
from app.services.pbx import security, store
from app.utils.audit_logger import log_audit_event

router = APIRouter()
sec_read = check_permission("telephony.settings", "read")
sec_write = check_permission("telephony.settings", "write")


def _iso(v):
    return v.isoformat() if v else None


def _event(e: PbxSecurityEvent) -> dict:
    return {"id": str(e.id), "kind": e.kind, "severity": e.severity, "ext": e.ext, "title": e.title, "detail": e.detail or {}, "at": _iso(e.created_at),
            "mailed": e.mailed_at is not None, "ack_at": _iso(e.ack_at), "ack_by": e.ack_by}


async def _out(db: AsyncSession) -> dict:
    row = await store.get_or_create(db)
    events = (await db.execute(select(PbxSecurityEvent).order_by(PbxSecurityEvent.created_at.desc()).limit(200))).scalars().all()
    first = (await db.execute(select(func.min(PbxCall.started_at)).where(PbxCall.source == "ami"))).scalar()
    days = int((datetime.now(timezone.utc) - (first if first.tzinfo else first.replace(tzinfo=timezone.utc))).total_seconds() // 86400) if first else 0
    from app.services.pbx import devices
    cfg = security.normalize(row.security)
    ours = await devices.our_addresses(db, cfg)
    auto = [{"ip": ip, "label": label} for ip, label in ours.items() if ip not in {k["ip"] for k in cfg["known_ips"]}][:50]
    st = row.security_state or {}
    return {"settings": cfg, "our_bans": st.get("our_bans") or [], "ours_auto": auto, "check": st.get("check"), "firewall": st.get("firewall"),
            "firewall_off": security.firewall_off(st.get("firewall")), "ports": st.get("ports") or [], "ports_mail": st.get("ports_mail"),
            "events": [_event(e) for e in events], "open": sum(1 for e in events if e.ack_at is None),
            "journal_days": days, "baseline_ready": days >= security.BASELINE_DAYS, "demo": row.simulate, "listening": bool(row.ami_enabled)}


@router.get("/security")
async def get_security(db: AsyncSession = Depends(get_db), _u: User = Depends(sec_read)):
    return await _out(db)


class SecurityIn(BaseModel):
    enabled: bool = True
    emails: list[str] = Field(default_factory=list, max_length=20)
    start: str = Field("07:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field("20:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    days: list[int] = Field(default_factory=lambda: [6, 0, 1, 2, 3, 4], max_length=7)
    international: bool = True
    premium: bool = True
    new_caller: bool = True
    off_hours: bool = True
    burst: bool = True
    long_call: bool = True
    channels: bool = True
    new_device: bool = True
    many_devices: bool = True
    bans: bool = True
    our_bans: bool = True
    known_ips: list[dict] = Field(default_factory=list, max_length=20)        # [{ip: address / CIDR, label}] — «הכתובות שלנו»
    config_drift: bool = True
    new_port: bool = True
    new_admin: bool = True
    new_days: int = Field(30, ge=7, le=365)
    burst_calls: int = Field(8, ge=3, le=100)
    burst_minutes: int = Field(10, ge=1, le=120)
    long_minutes: int = Field(60, ge=5, le=600)
    channels_open: int = Field(6, ge=2, le=30)
    max_devices: int = Field(2, ge=1, le=10)


@router.put("/security")
async def save_security(body: SecurityIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(sec_write)):
    if body.start >= body.end:
        raise HTTPException(status_code=422, detail="שעת ההתחלה צריכה להיות לפני שעת הסיום")
    if not body.days or any(d < 0 or d > 6 for d in body.days):
        raise HTTPException(status_code=422, detail="יש לבחור יום עבודה אחד לפחות")
    cfg = security.normalize(body.model_dump())
    if len(cfg["emails"]) != len({m.strip().lower() for m in body.emails if m.strip()}):
        raise HTTPException(status_code=422, detail="כתובת דוא״ל לא תקינה ברשימת הנמענים")
    if len(cfg["known_ips"]) != len([k for k in body.known_ips if str((k or {}).get("ip") or "").strip()]):
        raise HTTPException(status_code=422, detail="כתובת לא תקינה ב«הכתובות שלנו» (כתובת IP או טווח כמו 10.0.0.0/8, בלי כפילויות)")
    row = await store.get_or_create(db)
    before = security.normalize(row.security)
    row.security, row.updated_by = cfg, user.username
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_SECURITY_SETTINGS", module="telephony", status=200, ip_address=client_ip(request),
                          details={"before": before, "after": cfg})
    return await _out(db)


@router.post("/security/events/{event_id}/ack")
async def ack_event(event_id: str, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(sec_write)):
    """«בדקתי» — takes the event out of the bell; it stays in the history."""
    try:
        import uuid
        eid = uuid.UUID(event_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="האירוע לא נמצא")
    e = await db.get(PbxSecurityEvent, eid)
    if e is None:
        raise HTTPException(status_code=404, detail="האירוע לא נמצא")
    if e.ack_at is None:
        e.ack_at, e.ack_by = datetime.now(timezone.utc), user.username
        await db.commit()
        await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_SECURITY_ACK", module="telephony", status=200, ip_address=client_ip(request),
                              details={"kind": e.kind, "ext": e.ext})
    return _event(e)


@router.post("/security/ack-all")
async def ack_all(request: Request, kind: str | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(sec_write)):
    """«סימון הכול כנבדק»; with `kind` only the events of that kind (the grouped «new ports» row)."""
    q = update(PbxSecurityEvent).where(PbxSecurityEvent.ack_at.is_(None))
    if kind:
        q = q.where(PbxSecurityEvent.kind == kind[:32])
    res = await db.execute(q.values(ack_at=datetime.now(timezone.utc), ack_by=user.username))
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_SECURITY_ACK_ALL", module="telephony", status=200, ip_address=client_ip(request),
                          details={"count": res.rowcount, "kind": kind[:32] if kind else None})
    return await _out(db)
