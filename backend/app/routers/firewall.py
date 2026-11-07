"""
Firewalls of the customers — FortiGate (docs/FIREWALL.md). The FortiGate pushes by itself (Automation Stitch → webhook);
the portal never connects to a firewall and keeps no password of it.

POST /integrations/fortigate/push?kind=status|config|event|test   PUBLIC: the company token (first line of the body)
GET  /firewall/overview                         every FortiGate, with its company                    firewall.view
GET  /firewall/companies                        every company: token set, last push, devices         firewall.view
GET  /firewall/devices/{id}/diagnosis           why «לא מדווח» (refused pushes, replaced token…)    firewall.view | portfolio.firewall
GET  /firewall/company/{id}                     one company: state, devices, events                  firewall.view | portfolio.firewall
GET  /firewall/company/{id}/cli                 the FortiOS block (token placeholder)               firewall.view | portfolio.firewall
POST /firewall/company/{id}/token               a new token + the block with it (shown once)        firewall.settings | portfolio.firewall write
DELETE /firewall/company/{id}/token             pushes refused                                       idem
POST /firewall/company/{id}/links               one more FortiGate: its own token + block            idem
POST /firewall/links/{id}/token                 a new token for that FortiGate only                  idem
DELETE /firewall/links/{id}                     that FortiGate's connection removed                  idem
GET  /firewall/devices/{id}                     one FortiGate: everything it sent                    firewall.view | portfolio.firewall
PUT  /firewall/devices/{id}/alias               the team's own name for it (empty = the reported one) firewall.settings | portfolio.firewall write
GET  /firewall/commands                         the test / removal commands of the token window       firewall.view | portfolio.firewall
DELETE /firewall/devices/{id}                   forget it (its backups too)                          firewall.settings
GET  /firewall/devices/{id}/configs             the backups (no content)                             firewall.view | portfolio.firewall
GET  /firewall/configs/{id}/download            one backup (audited)                                 firewall.backups
GET  /firewall/configs/diff?a=&b=               what changed between two backups (audited)           firewall.backups
GET  /firewall/pushes?company=                  what arrived (the setup check)                       firewall.view | portfolio.firewall
"""
import difflib
import logging
import re
import random
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_any_permission, check_permission, client_ip
from app.models.company import Company
from app.models.firewall import FwConfig, FwDevice, FwEvent, FwLink, FwPush, FwSource
from app.models.user import User
from app.services.firewall import alerts, cli, push as fw
from app.utils.audit_logger import log_audit_event
from app.utils.push_body import BodyTooLarge, ip_over_limit, read_body

log = logging.getLogger(__name__)

router = APIRouter(tags=["firewall"])
view = check_permission("firewall.view", "read")
view_any = check_any_permission(["firewall.view", "portfolio.firewall"], "read")
manage = check_any_permission(["firewall.settings", "portfolio.firewall"], "write")
settings_w = check_permission("firewall.settings", "write")
backups = check_permission("firewall.backups", "read")
MAX_BODY = 20 * 1024 * 1024
IP_PER_MINUTE = 120          # pushes per source address per minute, before anything is read (audit 2026-11-06)
ONLINE_HOURS = alerts.ONLINE_HOURS     # a daily status → «מחובר» while the last one is younger than that


def _iso(v):
    return v.isoformat() if v else None


# ---------- the push (public) ----------

@router.post("/integrations/fortigate/push/{kind}")
async def fortigate_push_kind(kind: str, request: Request, db: AsyncSession = Depends(get_db)):
    """The generated block uses the path (/push/status, /push/config/change …): the FortiOS CLI treats «?» as help, so a
    URI with a query string cannot be pasted (tested on a FGT60E, 2026-10-10)."""
    return await fortigate_push(request, kind=kind, db=db)


@router.post("/integrations/fortigate/push/{kind}/{sub}")
async def fortigate_push_kind_sub(kind: str, sub: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await fortigate_push(request, kind=kind, trigger=sub if kind == "config" else None, event=sub if kind == "event" else None, db=db)


@router.post("/integrations/fortigate/push")
async def fortigate_push(request: Request, kind: str = "status", trigger: Optional[str] = None, event: Optional[str] = None,
                         db: AsyncSession = Depends(get_db)):
    """A FortiGate webhook. The token: the first body line «cloudapps-token: …» (or Authorization: Bearer). Never says which check failed."""
    ip0 = client_ip(request)
    if ip_over_limit(ip0, "fw", IP_PER_MINUTE):
        return JSONResponse({"detail": "too many requests"}, status_code=429)
    auth = request.headers.get("authorization") or ""
    found: dict = {}

    async def verify(head: bytes) -> None:
        """The token before the rest of the body is read (header Bearer, or the first line of the body)."""
        text = head.decode("utf-8-sig", "replace").replace("\r\n", "\n")
        token, body = fw.parse.split_token(text)
        if not token and auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        found["token"], found["head_body"] = token, body
        found["src"], found["link"] = await fw.source_for(db, token)

    try:
        if auth.lower().startswith("bearer "):
            await verify(b"")
            raw = await read_body(request, MAX_BODY)
        else:
            raw = await read_body(request, MAX_BODY, verify, head_ends_at_newline=True)
    except BodyTooLarge:
        return JSONResponse({"detail": "too large"}, status_code=413)
    except fw.PushError as e:
        if found.get("token") != "wizard-check":         # the remote-access wizard's probe (cloudflare_setup.probe) is not a FortiGate
            await _reject(db, ip0, "bad_token", found.get("head_body") or "", kind, found.get("token"))
        return JSONResponse({"detail": str(e)}, status_code=e.status)
    text = raw.decode("utf-8-sig", "replace").replace("\r\n", "\n")
    token, body = fw.parse.split_token(text)
    if not token:
        token = found["token"]
    src, link = found["src"], found["link"]
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    if not module_enabled(await get_module_settings(db), "firewall"):
        return JSONResponse({"detail": "invalid token"}, status_code=401)
    try:                                    # at most 60 pushes a minute per company (a loop / a leaked token cannot flood)
        import redis
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2)
        key = f"fw:push:{src.company_id}:{datetime.now(timezone.utc).strftime('%H%M')}"
        n = r.incr(key)
        r.expire(key, 70)
        if n > 60:
            return JSONResponse({"detail": "too many pushes"}, status_code=429)
    except Exception:
        pass
    ip = client_ip(request)
    src.portal_host = (request.headers.get("host") or "")[:255] or None     # which portal address the block uses (remote-access wizard)
    cid = src.company_id
    try:
        res = await fw.handle(db, src, kind, body, ip, trigger=trigger, event=event, link=link)
    except fw.PushError as e:
        if e.status == 409:                 # a FortiGate of another company with this company's token
            await db.rollback()
            await _reject(db, ip, "other_company", body, kind, token, cid)
        return JSONResponse({"detail": str(e)}, status_code=e.status)
    if kind == "config" and res.get("changed"):
        await log_audit_event(user_id=None, user_name="FortiGate push", action="FW_CONFIG_BACKUP", module="firewall",
                              target_id=str(src.company_id), ip_address=ip, details={"serial": res.get("serial"), "trigger": trigger})
    return res


async def _reject(db: AsyncSession, ip: str, reason: str, body: str, kind: str, token: Optional[str], company_id=None) -> None:
    """Remember a refused push for «לא מדווח» (fw_push_rejects, owner 2026-10-22) — the FortiGate's answer stays the same.
    At most 10 a minute per IP and only while the module is on; any problem here is only logged."""
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    try:
        if not module_enabled(await get_module_settings(db), "firewall"):
            return
        import redis
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2)
        k = f"fw:reject:{ip}:{datetime.now(timezone.utc).strftime('%H%M')}"
        n = r.incr(k)
        r.expire(k, 70)
        if n > 10:
            return
        await fw.record_reject(db, reason, body, ip, kind if kind in fw.KINDS else "other", token, company_id)
        await db.commit()
    except Exception as e:                  # Redis down / DB — never more than a log line
        log.warning("fw push reject not recorded: %s", type(e).__name__)
        await db.rollback()


# ---------- screens ----------

def _online(d: FwDevice) -> bool:
    t = d.last_status_at or d.last_config_at
    return bool(t and t > datetime.now(timezone.utc) - timedelta(hours=ONLINE_HOURS))


def _lic_soon(d: FwDevice) -> Optional[str]:
    dates = sorted(l.get("expires") for l in d.licenses or [] if l.get("expires"))
    return dates[0] if dates else None


def _device_out(d: FwDevice, company: Optional[str] = None, full: bool = False) -> dict:
    out = {"id": d.id, "company_id": str(d.company_id), "company": company, "serial": d.serial, "hostname": d.hostname, "alias": d.alias, "name": d.name, "model": d.model,
           "version": d.version, "build": d.build, "release": d.release, "online": _online(d), "ha": d.ha or {}, "perf": d.perf or {},
           "vpn_total": len(d.vpn or []), "vpn_down": len([v for v in d.vpn or [] if v.get("status") != "up"]),
           "checks_high": len([c for c in d.checks or [] if c.get("severity") == "high"]), "checks": len(d.checks or []),
           "license_next": _lic_soon(d), "first_seen": _iso(d.first_seen), "last_status_at": _iso(d.last_status_at),
           "last_config_at": _iso(d.last_config_at), "last_event_at": _iso(d.last_event_at), "last_ip": d.last_ip,
           "vdoms": {k: v for k, v in (d.vdoms or {}).items() if k != "interfaces"}}
    if full:
        ivd = (d.vdoms or {}).get("interfaces") or {}
        out.update({"licenses": d.licenses or [], "vpn": d.vpn or [],
                    "interfaces": [{**i, "vdom": ivd.get(i.get("name"))} if ivd.get(i.get("name")) else i for i in d.interfaces or []],
                    "checks_list": d.checks or [], "info": d.info or {}, "raw_status": d.raw_status})
    return out


async def _company(db: AsyncSession, cid: UUID) -> Company:
    c = await db.get(Company, cid)
    if not c:
        raise HTTPException(status_code=404, detail="החברה לא נמצאה")
    return c


async def _base_url(db: AsyncSession, request: Request, required: bool = True) -> str:
    """Where the FortiGate sends: always the portal's DIRECT address, never the Cloudflare tunnel — even when the person
    who makes the block works through the tunnel (owner 2026-10-18, services/portal_address.py)."""
    from app.services.portal_address import NO_DIRECT, direct_base
    base = await direct_base(db, request)
    if not base and required:
        raise HTTPException(status_code=409, detail=NO_DIRECT)
    return base or ""


async def _advisories(db: AsyncSession) -> tuple[list, list[str]]:
    from app.models.firewall import FwAdvisory
    advs = (await db.execute(select(FwAdvisory))).scalars().all()
    seen = [v for v in (await db.execute(select(FwDevice.version).where(FwDevice.version.isnot(None)))).scalars().all()]
    return advs, seen


async def _releases(db: AsyncSession) -> dict:
    from app.models.firewall import FwFirmware
    return {r.model: r for r in (await db.execute(select(FwFirmware))).scalars()}


def _known(seen: list[str], row) -> list[str]:
    return seen + [v["version"] for v in (row.versions if row else []) or [] if v.get("version")]


def _upd_short(u: dict) -> dict:
    v = lambda x: x["version"] if x else None  # noqa: E731
    return {"recommended": v(u["recommended"]), "update": u["update"], "branch_update": u["branch_update"],
            "latest_in_branch": v(u["latest_in_branch"]), "newest": v(u["newest"]), "fetched_at": u["fetched_at"],
            "offered": len((u["offered"] or {}).get("versions") or [])}


def _fw_short(f: dict) -> dict:
    return {k: f[k] for k in ("count", "exploited", "critical", "upgrade_to", "migrate", "migrate_to", "latest_known", "newer_known")}


@router.get("/firewall/overview")
async def overview(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    from app.services.firewall import catalog, psirt
    names = {c.id: c.name for c in (await db.execute(select(Company))).scalars()}
    devs = (await db.execute(select(FwDevice).order_by(func.coalesce(FwDevice.alias, FwDevice.hostname, FwDevice.serial)))).scalars().all()
    advs, seen = await _advisories(db)
    rel = await _releases(db)
    rows = []
    for d in devs:
        row = rel.get(catalog.model_code(d.serial))
        rows.append({**_device_out(d, names.get(d.company_id)), "firmware": _fw_short(psirt.firmware(d.version, advs, _known(seen, row))),
                     "updates": _upd_short(catalog.for_device(d, row, advs))})
    since = datetime.now(timezone.utc) - timedelta(days=7)
    events = (await db.execute(select(FwEvent).where(FwEvent.received_at >= since).order_by(desc(FwEvent.id)).limit(100))).scalars().all()
    return {"devices": rows, "totals": {"devices": len(rows), "online": len([r for r in rows if r["online"]]),
                                        "companies": len({r["company_id"] for r in rows}), "vpn_down": sum(r["vpn_down"] for r in rows),
                                        "checks_high": sum(r["checks_high"] for r in rows),
                                        "vulnerable": len([r for r in rows if r["firmware"]["count"]]),
                                        "exploited": len([r for r in rows if r["firmware"]["exploited"]]),
                                        "updates": len([r for r in rows if r["updates"]["update"]])},
            "events": [{"id": e.id, "company": names.get(e.company_id), "company_id": str(e.company_id), "device_id": e.device_id, "kind": e.kind,
                        "title": e.title, "received_at": _iso(e.received_at)} for e in events]}


@router.get("/firewall/companies")
async def companies(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    srcs = {s.company_id: s for s in (await db.execute(select(FwSource))).scalars()}
    counts = dict((await db.execute(select(FwDevice.company_id, func.count()).group_by(FwDevice.company_id))).all())
    out = []
    for c in (await db.execute(select(Company).where(Company.is_active.isnot(False)).order_by(Company.name))).scalars():
        s = srcs.get(c.id)
        out.append({"company_id": str(c.id), "company": c.name, "token_set": bool(s and s.token_hash), "last_push_at": _iso(s.last_push_at) if s else None,
                    "devices": counts.get(c.id, 0)})
    return out


@router.get("/firewall/company/{cid}")
async def company(cid: UUID, request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(view_any)):
    c = await _company(db, cid)
    s = await db.get(FwSource, cid)
    devs = (await db.execute(select(FwDevice).where(FwDevice.company_id == cid).order_by(func.coalesce(FwDevice.alias, FwDevice.hostname, FwDevice.serial)))).scalars().all()
    events = (await db.execute(select(FwEvent).where(FwEvent.company_id == cid).order_by(desc(FwEvent.id)).limit(50))).scalars().all()
    return {"company_id": str(c.id), "company": c.name, "base_url": await _base_url(db, request, required=False),
            "sftp_on": bool(await _sftp_target(db, request)),
            "source": {"token_set": bool(s and s.token_hash), "sftp_user": s.sftp_user if s else None,
                       "sftp_last_at": _iso(s.sftp_last_at) if s else None, "token_hint": s.token_hint if s else None, "token_created_at": _iso(s.token_created_at) if s else None,
                       "token_created_by": s.token_created_by if s else None, "last_push_at": _iso(s.last_push_at) if s else None,
                       "last_ip": s.last_ip if s else None, "options": (s.options if s else {}) or {}},
            "devices": [_device_out(d, c.name) for d in devs],
            "links": [_link_out(x) for x in (await db.execute(select(FwLink).where(FwLink.company_id == cid).order_by(FwLink.id))).scalars()],
            "events": [{"id": e.id, "device_id": e.device_id, "kind": e.kind, "title": e.title, "details": e.details, "received_at": _iso(e.received_at)} for e in events]}


def _link_out(x: FwLink) -> dict:
    return {"id": x.id, "label": x.label, "enabled": x.enabled, "token_set": bool(x.token_hash), "token_hint": x.token_hint,
            "token_created_at": _iso(x.token_created_at), "token_created_by": x.token_created_by, "options": x.options or {},
            "sftp_last_at": _iso(x.sftp_last_at), "device_id": x.device_id, "last_push_at": _iso(x.last_push_at), "last_ip": x.last_ip}


class CliIn(BaseModel):
    syntax: str = Field("7.2", pattern="^(7.0|7.2)$")
    hour: Optional[int] = Field(None, ge=0, le=23)
    events: bool = True
    # a multi-VDOM FortiGate: its VDOM names (None = one VDOM); cli.clean_vdoms keeps only valid FortiOS names
    vdoms: Optional[list[str]] = None
    label: Optional[str] = Field(None, max_length=120)


def _vdoms(body: "CliIn") -> Optional[list[str]]:
    v = cli.clean_vdoms(body.vdoms)
    if body.vdoms is not None and not v:
        raise HTTPException(status_code=422, detail="מצב VDOM: יש לרשום לפחות VDOM אחד (למשל root)")
    return v


@router.get("/firewall/company/{cid}/cli")
async def company_cli(cid: UUID, request: Request, syntax: str = Query("7.2", pattern="^(7.0|7.2)$"), events: bool = True,
                      vdoms: Optional[str] = None, db: AsyncSession = Depends(get_db), _u: User = Depends(view_any)):
    await _company(db, cid)
    s = await db.get(FwSource, cid)
    o = (s.options if s else {}) or {}
    base = await _base_url(db, request)
    target = await _sftp_target(db, request)
    sftp_cfg = {**target, "user": "<SFTP_USER>", "password": "<SFTP_PASSWORD>"} if target else None
    vd = cli.clean_vdoms(vdoms) if vdoms else None
    return {"cli": cli.render(base, "<TOKEN>", o.get("hour", 2), o.get("minute", 17), syntax, events, sftp_cfg, vd), "test": cli.test_commands(vd),
            "removal": cli.removal(events, vd), "base_url": base, "sftp": bool(sftp_cfg)}


async def _sftp_target(db: AsyncSession, request: Request) -> Optional[dict]:
    """Where the FortiGate sends backups by SFTP — only while the receiver is on with a port (fw_settings)."""
    from app.models.firewall import FwSettings
    row = await db.get(FwSettings, 1)
    if not row or not row.sftp_enabled or not row.sftp_port:
        return None
    base = await _base_url(db, request, required=False)
    host = (row.sftp_public_host or "").strip() or (cli.target(base)[0] if base else "")
    return {"host": host, "port": row.sftp_public_port or row.sftp_port}


@router.post("/firewall/company/{cid}/token")
async def new_token(cid: UUID, body: CliIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage)):
    """A new token (the previous one stops at once) and the FortiOS block with it — shown once."""
    c = await _company(db, cid)
    s = await db.get(FwSource, cid)
    if s is None:
        s = FwSource(company_id=cid, enabled=True, options={})
        db.add(s)
    token = "fgt_" + secrets.token_urlsafe(32)
    s.token_hash, s.token_hint = fw.token_hash(token), token[:8]
    s.token_created_at, s.token_created_by, s.enabled = datetime.now(timezone.utc), user.username, True
    o = dict(s.options or {})
    o.setdefault("minute", random.randint(5, 55))           # not every customer at the same minute
    if body.hour is not None:
        o["hour"] = body.hour
    o.setdefault("hour", 2)
    vd = _vdoms(body)
    o["syntax"], o["events"], o["vdoms"] = body.syntax, body.events, vd
    s.options = o
    from app.services.firewall import sftp as fw_sftp
    sftp_user, sftp_password = fw_sftp.new_account()     # the SFTP drop account changes with the token (shown once too)
    s.sftp_user, s.sftp_pass_hash = sftp_user, fw_sftp.pass_hash(sftp_password)
    target = await _sftp_target(db, request)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="FW_TOKEN", module="firewall", target_id=str(cid),
                          ip_address=client_ip(request), details={"company": c.name, "hint": s.token_hint})
    base = await _base_url(db, request)
    sftp_cfg = {**target, "user": sftp_user, "password": sftp_password} if target else None
    return {"token": token, "cli": cli.render(base, token, o["hour"], o["minute"], body.syntax, body.events, sftp_cfg, vd), "test": cli.test_commands(vd),
            "removal": cli.removal(body.events, vd), "base_url": base, "sftp": bool(sftp_cfg)}


async def _link_token(db: AsyncSession, request: Request, user: User, link: FwLink, body: CliIn, company: Company) -> dict:
    """A (new) token + SFTP account for one more FortiGate of the company — the other FortiGates keep working."""
    from app.services.firewall import sftp as fw_sftp
    vd = _vdoms(body)
    token = "fgt_" + secrets.token_urlsafe(32)
    link.token_hash, link.token_hint = fw.token_hash(token), token[:8]
    link.token_created_at, link.token_created_by, link.enabled = datetime.now(timezone.utc), user.username, True
    o = dict(link.options or {})
    o.setdefault("minute", random.randint(5, 55))
    o["hour"] = body.hour if body.hour is not None else o.get("hour", 2)
    o["syntax"], o["events"], o["vdoms"] = body.syntax, body.events, vd
    link.options = o
    if body.label is not None:
        link.label = body.label.strip()[:120] or None
    sftp_user, sftp_password = fw_sftp.new_account()
    link.sftp_user, link.sftp_pass_hash = sftp_user, fw_sftp.pass_hash(sftp_password)
    target = await _sftp_target(db, request)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="FW_LINK_TOKEN", module="firewall", target_id=str(company.id),
                          ip_address=client_ip(request), details={"company": company.name, "link": link.id, "label": link.label, "hint": link.token_hint})
    base = await _base_url(db, request)
    sftp_cfg = {**target, "user": sftp_user, "password": sftp_password} if target else None
    return {"token": token, "link_id": link.id, "cli": cli.render(base, token, o["hour"], o["minute"], body.syntax, body.events, sftp_cfg, vd),
            "test": cli.test_commands(vd), "removal": cli.removal(body.events, vd), "base_url": base, "sftp": bool(sftp_cfg)}


@router.post("/firewall/company/{cid}/links")
async def new_link(cid: UUID, body: CliIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage)):
    """One more FortiGate of the company (owner 2026-10-14): its own token and block; nothing changes for the others."""
    c = await _company(db, cid)
    if await db.get(FwSource, cid) is None:
        db.add(FwSource(company_id=cid, enabled=True, options={}))      # the company's container (no token of its own)
    if (await db.execute(select(func.count()).select_from(FwLink).where(FwLink.company_id == cid))).scalar() >= 20:
        raise HTTPException(status_code=422, detail="עד 20 פיירוולים נוספים לחברה")
    link = FwLink(company_id=cid, enabled=True, options={}, label=(body.label or "").strip()[:120] or None)
    db.add(link)
    await db.flush()
    return await _link_token(db, request, user, link, body, c)


async def _link(db: AsyncSession, lid: int) -> FwLink:
    x = await db.get(FwLink, lid)
    if not x:
        raise HTTPException(status_code=404, detail="החיבור לא נמצא")
    return x


@router.post("/firewall/links/{lid}/token")
async def link_token(lid: int, body: CliIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage)):
    link = await _link(db, lid)
    return await _link_token(db, request, user, link, body, await _company(db, link.company_id))


@router.delete("/firewall/links/{lid}")
async def link_delete(lid: int, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage)):
    """The connection goes (its token and SFTP account stop at once); the FortiGate's data and backups stay."""
    link = await _link(db, lid)
    cid = link.company_id
    await db.delete(link)
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="FW_LINK_DELETE", module="firewall", target_id=str(cid),
                          ip_address=client_ip(request), details={"link": lid})
    return {"ok": True}


@router.delete("/firewall/company/{cid}/token")
async def drop_token(cid: UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage)):
    s = await db.get(FwSource, cid)
    if s:
        s.token_hash, s.token_hint = None, None
        await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="FW_TOKEN_REVOKE", module="firewall", target_id=str(cid),
                          ip_address=client_ip(request), details={})
    return {"ok": True}


async def _dev(db: AsyncSession, did: int) -> FwDevice:
    d = await db.get(FwDevice, did)
    if not d:
        raise HTTPException(status_code=404, detail="הפיירוול לא נמצא")
    return d


@router.get("/firewall/devices/{did}/diagnosis")
async def device_diagnosis(did: int, request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(view_any)):
    """Why «לא מדווח» (owner 2026-10-22): refused pushes, a replaced / revoked token, pushes that did not take, the address."""
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    from app.services.firewall import diagnose
    d = await _dev(db, did)
    return await diagnose.explain(db, d, _online(d), ONLINE_HOURS, module_enabled(await get_module_settings(db), "firewall"),
                                  await _base_url(db, request, required=False))


@router.get("/firewall/devices/{did}")
async def device(did: int, db: AsyncSession = Depends(get_db), _u: User = Depends(view_any)):
    from app.services.firewall import catalog, psirt
    d = await _dev(db, did)
    c = await db.get(Company, d.company_id)
    advs, seen = await _advisories(db)
    row = (await _releases(db)).get(catalog.model_code(d.serial))
    return {**_device_out(d, c.name if c else None, full=True), "firmware": psirt.firmware(d.version, advs, _known(seen, row)),
            "updates": catalog.for_device(d, row, advs)}


@router.delete("/firewall/devices/{did}")
async def device_delete(did: int, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_w)):
    d = await _dev(db, did)
    await log_audit_event(user_id=user.id, user_name=user.username, action="FW_DEVICE_DELETE", module="firewall", target_id=str(d.company_id),
                          ip_address=client_ip(request), details={"serial": d.serial, "hostname": d.hostname, "alias": d.alias})
    await db.delete(d)
    await db.commit()
    return {"ok": True}


class AliasIn(BaseModel):
    alias: Optional[str] = Field(None, max_length=120)


@router.put("/firewall/devices/{did}/alias")
async def device_alias(did: int, body: AliasIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(manage)):
    """The team's own name for a FortiGate (owner 2026-10-27). Empty = back to the name it reports; the reported one keeps updating."""
    d = await _dev(db, did)
    old = d.name
    d.alias = (body.alias or "").strip()[:120] or None
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="FW_DEVICE_RENAME", module="firewall", target_id=str(d.company_id),
                          ip_address=client_ip(request), details={"serial": d.serial, "from": old, "to": d.name})
    return _device_out(d)


@router.get("/firewall/commands")
async def commands(events: bool = True, vdoms: Optional[str] = None, _u: User = Depends(view_any)):
    """The test and removal commands for the «טוקן» window (they do not depend on the token): one command per box."""
    vd = cli.clean_vdoms(vdoms) if vdoms else None
    return {"daily": cli.test_command("daily", vd), "change": cli.test_command("change", vd), "removal": cli.removal(events, vd)}


@router.get("/firewall/devices/{did}/configs")
async def device_configs(did: int, db: AsyncSession = Depends(get_db), _u: User = Depends(view_any)):
    await _dev(db, did)
    rows = (await db.execute(select(FwConfig.id, FwConfig.sha256, FwConfig.size, FwConfig.header, FwConfig.received_at, FwConfig.last_seen_at,
                                    FwConfig.trigger).where(FwConfig.device_id == did).order_by(desc(FwConfig.id)))).all()
    return [{"id": r[0], "sha256": r[1], "size": r[2], "header": r[3], "received_at": _iso(r[4]), "last_seen_at": _iso(r[5]), "trigger": r[6]} for r in rows]


async def _config(db: AsyncSession, cfg_id: int) -> FwConfig:
    c = await db.get(FwConfig, cfg_id)
    if not c:
        raise HTTPException(status_code=404, detail="הגיבוי לא נמצא")
    return c


@router.get("/firewall/configs/{cfg_id}/download")
async def config_download(cfg_id: int, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(backups)):
    c = await _config(db, cfg_id)
    d = await db.get(FwDevice, c.device_id)
    await log_audit_event(user_id=user.id, user_name=user.username, action="FW_CONFIG_DOWNLOAD", module="firewall", target_id=str(d.company_id),
                          ip_address=client_ip(request), details={"serial": d.serial, "config": c.id})
    name = f"{d.name}_{c.received_at.strftime('%Y%m%d-%H%M')}.conf".replace(" ", "_")
    return Response(content=fw.decrypt(c.data_enc).encode(), media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/firewall/configs/diff")
async def config_diff(a: int, b: int, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(backups)):
    ca, cb = await _config(db, a), await _config(db, b)
    if ca.device_id != cb.device_id:
        raise HTTPException(status_code=422, detail="שני הגיבויים צריכים להיות של אותו פיירוול")
    old, new = (ca, cb) if ca.id < cb.id else (cb, ca)
    lines = list(difflib.unified_diff(fw.decrypt(old.data_enc).splitlines(), fw.decrypt(new.data_enc).splitlines(),
                                      fromfile=old.received_at.isoformat(), tofile=new.received_at.isoformat(), n=3, lineterm=""))
    d = await db.get(FwDevice, ca.device_id)
    await log_audit_event(user_id=user.id, user_name=user.username, action="FW_CONFIG_DIFF", module="firewall", target_id=str(d.company_id),
                          ip_address=client_ip(request), details={"serial": d.serial, "a": old.id, "b": new.id})
    return {"from": _iso(old.received_at), "to": _iso(new.received_at), "diff": "\n".join(lines[:20000]),
            "added": len([x for x in lines if x.startswith("+") and not x.startswith("+++")]),
            "removed": len([x for x in lines if x.startswith("-") and not x.startswith("---")])}


@router.get("/firewall/pushes")
async def pushes(company: Optional[UUID] = None, limit: int = Query(100, ge=1, le=1000), db: AsyncSession = Depends(get_db), user: User = Depends(view_any)):
    from app.dependencies import user_can
    if not company and not user_can(user, "firewall.view", "read"):
        raise HTTPException(status_code=403, detail="אין הרשאה")
    stmt = select(FwPush)
    if company:
        stmt = stmt.where(FwPush.company_id == company)
    rows = (await db.execute(stmt.order_by(desc(FwPush.id)).limit(limit))).scalars().all()
    return [{"id": p.id, "company_id": str(p.company_id) if p.company_id else None, "device_id": p.device_id, "kind": p.kind, "size": p.size,
             "ip": p.ip, "ok": p.ok, "result": p.result, "preview": p.preview, "received_at": _iso(p.received_at)} for p in rows]



# ---------- settings: the SFTP receiver of full backups (services/firewall/sftp.py) ----------

RESERVED_PORTS = {22, 80, 443, 3000, 5432, 6379, 8000, 8010, 8080}


class SettingsIn(BaseModel):
    sftp_enabled: bool = False
    sftp_port: Optional[int] = Field(None, ge=1024, le=65535)
    sftp_public_host: Optional[str] = Field(None, max_length=255)
    sftp_public_port: Optional[int] = Field(None, ge=1, le=65535)
    max_mb: int = Field(20, ge=1, le=200)


async def _settings_out(db: AsyncSession, request: Request) -> dict:
    from app.models.firewall import FwSettings
    from app.services.firewall import sftp as fw_sftp
    row = await db.get(FwSettings, 1)
    if row is not None:
        await db.refresh(row)            # after a commit the row is expired (async: no lazy load)
    st = fw_sftp.state()
    fp = None
    if row and row.host_key_enc:
        fp = fw_sftp.fingerprint(await fw_sftp.host_key(db))
        await db.refresh(row)
    base = await _base_url(db, request, required=False)
    host = ((row.sftp_public_host if row else None) or "").strip() or (cli.target(base)[0] if base else "")
    return {"sftp_enabled": bool(row and row.sftp_enabled), "sftp_port": row.sftp_port if row else None,
            "sftp_public_host": row.sftp_public_host if row else None, "sftp_public_port": row.sftp_public_port if row else None,
            "max_mb": row.max_mb if row else 20, "effective_host": host,
            "effective_port": ((row.sftp_public_port or row.sftp_port) if row else None), "fingerprint": fp,
            "state": {k: st.get(k) for k in ("listening", "port", "error", "since", "last_upload", "last_auth_fail", "heartbeat")},
            "accounts": (await db.execute(select(func.count()).select_from(FwSource).where(FwSource.sftp_user.isnot(None)))).scalar(),
            "alerts": __import__("app.services.firewall.alerts", fromlist=["normalize"]).normalize(row.alerts if row else {}),
            "psirt_at": _iso(row.psirt_at) if row else None, "catalog_at": _iso(row.catalog_at) if row else None, "psirt_error": row.psirt_error if row else None,
            "updated_at": _iso(row.updated_at) if row else None, "updated_by": row.updated_by if row else None}


@router.get("/firewall/settings")
async def fw_settings(request: Request, db: AsyncSession = Depends(get_db), _u: User = Depends(check_permission("firewall.settings", "read"))):
    return await _settings_out(db, request)


@router.put("/firewall/settings")
async def fw_settings_save(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_w)):
    """Turns the receiver on / off and sets the approved port; the API picks it up within ~20 seconds."""
    from app.models.firewall import FwSettings
    if body.sftp_enabled and not body.sftp_port:
        raise HTTPException(status_code=422, detail="כדי להפעיל צריך פורט מאושר")
    if body.sftp_port in RESERVED_PORTS:
        raise HTTPException(status_code=422, detail=f"הפורט {body.sftp_port} תפוס על ידי שירות אחר של השרת — בחרו פורט אחר (1024–65535)")
    host = (body.sftp_public_host or "").strip()
    if host and not re.fullmatch(r"[A-Za-z0-9.-]+", host):
        raise HTTPException(status_code=422, detail="שם השרת לא תקין (בלי https:// ובלי פורט)")
    row = await db.get(FwSettings, 1)
    if row is None:
        row = FwSettings(id=1)
        db.add(row)
    before = {"enabled": row.sftp_enabled, "port": row.sftp_port}
    row.sftp_enabled, row.sftp_port, row.sftp_public_host = body.sftp_enabled, body.sftp_port, host or None
    row.sftp_public_port, row.max_mb, row.updated_by = body.sftp_public_port, body.max_mb, user.username
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="FW_SFTP_SETTINGS", module="firewall", ip_address=client_ip(request),
                          details={"before": before, "after": {"enabled": body.sftp_enabled, "port": body.sftp_port, "public": [host, body.sftp_public_port]}})
    return await _settings_out(db, request)



# ---------- FortiOS advisories and e-mail alerts ----------

@router.get("/firewall/advisories")
async def advisories(db: AsyncSession = Depends(get_db), _u: User = Depends(view)):
    """Fortinet PSIRT advisories of FortiOS (newest first) with the FortiGates each one concerns."""
    from app.services.firewall import psirt
    advs, seen = await _advisories(db)
    names = {c.id: c.name for c in (await db.execute(select(Company))).scalars()}
    devs = (await db.execute(select(FwDevice))).scalars().all()
    out = []
    for a in sorted(advs, key=lambda x: x.published or datetime.min.replace(tzinfo=timezone.utc), reverse=True):
        hit = [d for d in devs if d.version and any(v["id"] == a.id for v in psirt.vulns_for(d.version, [a]))]
        out.append({"id": a.id, "title": a.title, "url": a.url, "published": _iso(a.published), "cvss": a.cvss, "severity": a.severity,
                    "exploited": a.exploited, "cves": a.cves, "affected": a.affected, "fixed": a.fixed,
                    "devices": [{"id": d.id, "name": d.name, "company": names.get(d.company_id), "company_id": str(d.company_id),
                                 "version": d.version} for d in hit]})
    from app.models.firewall import FwSettings
    st = await db.get(FwSettings, 1)
    return {"advisories": out, "refreshed_at": _iso(st.psirt_at) if st else None, "error": st.psirt_error if st else None}


@router.post("/firewall/advisories/refresh")
async def advisories_refresh(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_w)):
    """The PSIRT advisories and the FortiOS releases of our models (catalog.py) now, not at the next Celery refresh."""
    from app.models.firewall import FwSettings
    from app.services.firewall import catalog, psirt
    try:
        res = await psirt.refresh(db)
        err = None
    except Exception as e:
        res, err = {}, str(e)[:500]
    try:
        res = {**res, "catalog": await catalog.refresh(db)}
    except Exception as e:          # the releases are optional: the advisories still count
        res = {**res, "catalog_error": str(e)[:300]}
    st = await db.get(FwSettings, 1)
    if st is None:
        st = FwSettings(id=1)
        db.add(st)
    st.psirt_at, st.psirt_error = datetime.now(timezone.utc), err
    st.catalog_at = datetime.now(timezone.utc)
    await db.commit()
    if err:
        raise HTTPException(status_code=502, detail=f"לא ניתן לקרוא את עדכוני Fortinet: {err}")
    return res


class AlertsIn(BaseModel):
    alerts: dict


@router.put("/firewall/settings/alerts")
async def alerts_save(body: AlertsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_w)):
    from app.models.firewall import FwSettings
    from app.services.firewall import alerts as al
    from app.services.system_mail import split_recipients
    cfg = al.normalize(body.alerts)
    bad = [r for r in split_recipients(cfg["recipients"]) if "@" not in r or " " in r]
    if bad:
        raise HTTPException(status_code=422, detail=f"כתובת לא תקינה: {bad[0]}")
    st = await db.get(FwSettings, 1)
    if st is None:
        st = FwSettings(id=1)
        db.add(st)
    st.alerts, st.updated_by = cfg, user.username
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="FW_ALERTS", module="firewall", ip_address=client_ip(request),
                          details={k: v for k, v in cfg.items() if k != "recipients"})
    return cfg


@router.post("/firewall/alerts/test")
async def alerts_test(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(settings_w)):
    """A test e-mail to the alert recipients (what each FortiGate would get now — nothing is marked as sent)."""
    from app.models.firewall import FwSettings
    from app.services.firewall import alerts as al
    from app.services.system_mail import split_recipients
    st = await db.get(FwSettings, 1)
    cfg = al.normalize(st.alerts if st else {})
    to = split_recipients(cfg["recipients"])
    if not to:
        raise HTTPException(status_code=422, detail="אין נמענים")
    advs, seen = await _advisories(db)
    d = (await db.execute(select(FwDevice).order_by(desc(FwDevice.last_status_at)).limit(1))).scalars().first()
    if d is None:
        raise HTTPException(status_code=409, detail="אין עדיין פיירוול מדווח")
    items = al.evaluate(d, cfg, advs, seen, bool(st and st.sftp_enabled), [], datetime.now(timezone.utc), await _releases(db)) or \
        [{"kind": "reboot", "key": "test", "title": "הודעת בדיקה", "detail": "כרגע אין התראות לפיירוול הזה"}]
    for i in items:
        if i["kind"] == "offline":
            i["reasons"] = await al._why(db, d)
    from app.routers.internal_kms import _portal_url
    c = await db.get(Company, d.company_id)
    res = await al._send(db, to, f"[בדיקה] {c.name if c else ''}", d, items, await _portal_url(db))
    if not res["ok"]:
        raise HTTPException(status_code=502, detail=f"השליחה נכשלה: {res['error']}")
    return {"ok": True, "to": to, "items": len(items)}
