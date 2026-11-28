"""
«ציוד לקוח» in a ticket (CONCEPT.md §17 stage 4, Т09 / Т40; stage 4b) — the devices of the ticket's company from the portal's
local copies only, never a call to ScreenConnect / Acronis / FortiGate / Microsoft:
* portal  — `svc_assets` (filled by the lab);
* sc      — `sc_machines` of the ScreenConnect groups linked to the company (`sc_group_links`), not removed;
* acronis — `acr_devices` of the Acronis customers linked to the company (`acr_company_links`);
* fortigate — `fw_devices` of the company;
* m365    — `m365_devices` of the company's tenants (all of them).
Each source is offered only with its own permission (the «תיק לקוח» tab or the module's view) and module switch.
A person ties a device (`svc_ticket_assets`, with a snapshot of name / model / serial). Suggested: devices whose serial is the
ticket's SERNUM. The contact's own ScreenConnect computers (`employee_devices`, owner 2026-11-28) come with the card
(`employee`) — shown at once, untied. The device's history: other tickets tied to it (or to its serial); «חוזרת» = another ticket in REPEAT_DAYS.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcAsset, SvcEvent, SvcTicket, SvcTicketAsset
from app.models.user import User
from app.services.service_calls.actions import ActionError

SOURCES = {"portal": "ציוד לקוח", "sc": "ScreenConnect", "acronis": "Acronis", "fortigate": "FortiGate", "m365": "Microsoft 365"}
RIGHTS = {"sc": ("screenconnect", ["portfolio.screenconnect", "screenconnect.view"]), "acronis": ("acronis", ["portfolio.acronis", "acronis.view"]),
          "fortigate": ("firewall", ["portfolio.firewall", "firewall.view"]), "m365": ("m365", ["portfolio.m365", "m365.view"])}
REPEAT_DAYS = 30
LIMIT = 300


async def allowed_sources(db: AsyncSession, user: User) -> list[str]:
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings, user_can
    ms = await get_module_settings(db)
    out = ["portal"]
    for src, (module, perms) in RIGHTS.items():
        if module_enabled(ms, module) and any(user_can(user, p, "read") for p in perms):
            out.append(src)
    return out


def _iso(d) -> Optional[str]:
    return d.isoformat() if d else None


def _entry(source: str, key: str, name, model=None, serial=None, user=None, os=None, status=None, seen=None) -> dict:
    return {"source": source, "source_label": SOURCES[source], "key": str(key), "name": name or "—", "model": model, "serial": serial,
            "user": user, "os": os, "status": status, "last_seen": _iso(seen)}


async def company_devices(db: AsyncSession, company_id, sources: list[str], q: str = "") -> list[dict]:
    if company_id is None:
        return []
    like = f"%{q.strip()}%" if q and q.strip() else None
    out: list[dict] = []
    if "portal" in sources:
        qq = select(SvcAsset).where(SvcAsset.company_id == company_id)
        if like:
            qq = qq.where(or_(SvcAsset.name.ilike(like), SvcAsset.serial.ilike(like), SvcAsset.model.ilike(like)))
        out += [_entry("portal", a.id, a.name or a.model, a.model, a.serial, None, a.kind) for a in (await db.execute(qq.limit(LIMIT))).scalars()]
    if "sc" in sources:
        from app.models.screenconnect import ScGroupLink, ScMachine
        groups = select(ScGroupLink.group_key).where(ScGroupLink.company_id == company_id)
        qq = select(ScMachine).where(ScMachine.group_key.in_(groups), ScMachine.removed_at.is_(None))
        if like:
            qq = qq.where(or_(ScMachine.machine_name.ilike(like), ScMachine.name.ilike(like), ScMachine.serial.ilike(like), ScMachine.user_name.ilike(like)))
        out += [_entry("sc", m.session_id, m.machine_name or m.name, " ".join(x for x in (m.manufacturer, m.model) if x) or None, m.serial,
                       m.user_name, m.os_name, m.status, m.last_connected_at) for m in (await db.execute(qq.limit(LIMIT))).scalars()]
    if "acronis" in sources:
        from app.models.acronis import AcrCompanyLink, AcrDevice
        tenants = select(AcrCompanyLink.tenant_uuid).where(AcrCompanyLink.company_id == str(company_id))
        qq = select(AcrDevice).where(or_(AcrDevice.customer_uuid.in_(tenants), AcrDevice.tenant_uuid.in_(tenants)))
        if like:
            qq = qq.where(AcrDevice.name.ilike(like))
        out += [_entry("acronis", d.resource_id, d.name, None, None, None, d.os_name, d.status, d.last_backup) for d in (await db.execute(qq.limit(LIMIT))).scalars()]
    if "fortigate" in sources:
        from app.models.firewall import FwDevice
        qq = select(FwDevice).where(FwDevice.company_id == company_id)
        out += [_entry("fortigate", d.id, d.name, d.model, d.serial, None, d.version, None, d.last_status_at) for d in (await db.execute(qq)).scalars()
                if not like or q.strip().lower() in f"{d.name} {d.serial} {d.model or ''}".lower()]
    if "m365" in sources:
        from app.models.m365 import M365Device, M365Tenant
        tenants = select(M365Tenant.id).where(M365Tenant.company_id == company_id)
        qq = select(M365Device).where(M365Device.tenant_ref.in_(tenants))
        if like:
            qq = qq.where(or_(M365Device.name.ilike(like), M365Device.serial.ilike(like), M365Device.owner_upn.ilike(like)))
        out += [_entry("m365", d.id, d.name, " ".join(x for x in (d.manufacturer, d.model) if x) or None, d.serial, d.owner_upn,
                       " ".join(x for x in (d.os, d.os_version) if x) or None, d.compliance, d.last_sync) for d in (await db.execute(qq.limit(LIMIT))).scalars()]
    return out


async def history_counts(db: AsyncSession, rows: list[SvcTicketAsset], ticket_id: int, now: datetime) -> dict:
    """For each tied device: other tickets with it (the same source + key, or the same serial) — all and within REPEAT_DAYS."""
    out = {}
    for r in rows:
        cond = or_((SvcTicketAsset.source == r.source) & (SvcTicketAsset.key == r.key), *([SvcTicketAsset.serial == r.serial] if r.serial else []))
        others = (await db.execute(select(SvcTicket.started_at).join(SvcTicketAsset, SvcTicketAsset.ticket_id == SvcTicket.id)
                                   .where(cond, SvcTicket.id != ticket_id).distinct())).scalars().all()
        out[r.id] = {"total": len(others), "recent": sum(1 for d in others if d and d >= now - timedelta(days=REPEAT_DAYS))}
    return out


async def card(db: AsyncSession, t: SvcTicket, user: User, now: Optional[datetime] = None) -> dict:
    now = now or datetime.now(timezone.utc)
    rows = (await db.execute(select(SvcTicketAsset).where(SvcTicketAsset.ticket_id == t.id).order_by(SvcTicketAsset.at))).scalars().all()
    hist = await history_counts(db, rows, t.id, now)
    sources = await allowed_sources(db, user)
    suggested = []
    if t.serial_no and t.company_id:
        tied = {(r.source, r.key) for r in rows}
        suggested = [d for d in await company_devices(db, t.company_id, sources, t.serial_no)
                     if (d["serial"] or "").strip().lower() == t.serial_no.strip().lower() and (d["source"], d["key"]) not in tied]
    tied = {r.key.lower() for r in rows if r.source == "sc"}
    return {"linked": [{"id": r.id, "source": r.source, "source_label": SOURCES.get(r.source, r.source), "key": r.key, "serial": r.serial,
                        **(r.label or {}), "history": hist[r.id], "repeat": hist[r.id]["recent"] > 0} for r in rows],
            "suggested": suggested, "sources": sources, "repeat_days": REPEAT_DAYS,
            "employee": (emp := [{**m, "linked": m["key"].lower() in tied} for m in await employee_machines(db, t.employee_id)] if "sc" in sources else []),
            "computers": await computers_state(db, t, user, sources, emp, tied)}


def _login(v) -> str:
    """«DOMAIN\\user» / «user@domain» / «user» → «user» (lower case) — to match ScreenConnect's logged-in user to an employee."""
    v = str(v or "").strip().lower()
    return v.split("\\")[-1].split("@")[0].strip()


async def computers_state(db: AsyncSession, t: SvcTicket, user: User, sources: list[str], employee: list[dict], tied: set) -> dict:
    """Why the ticket page's «המחשב של …» shows what it shows (owner 2026-11-28, 2nd round — «I don't see it»): the block is
    always on the page; without linked computers it says why and offers the company's computers whose logged-in user is the
    contact (`guesses`, our copy only) — a person links one to the employee («עובדים» → «מחשבים», never ScreenConnect).
    Also the ScreenConnect computers tied to this ticket (`ticket`), with their details."""
    from app.dependencies import user_can
    from app.models.employee import Employee
    from app.models.screenconnect import ScGroupLink, ScMachine
    out: dict = {"why": None, "guesses": [], "ticket": [], "can_link": False}
    if "sc" not in sources:
        out["why"] = "no_right"
        return out
    mine = {m["key"].lower() for m in employee}
    if tied - mine:
        rows = (await db.execute(select(ScMachine).where(ScMachine.session_id.in_(list(tied - mine))))).scalars().all()
        out["ticket"] = [{**_entry("sc", m.session_id, m.machine_name or m.name, None, m.serial, m.user_name, m.os_name, m.status, m.last_connected_at),
                          "removed": m.removed_at is not None, "details": sc_details(m)} for m in rows]
    if employee:
        return out
    if not (await db.execute(select(ScMachine.session_id).limit(1))).first():
        out["why"] = "not_synced"
    elif not t.company_id:
        out["why"] = "no_company"
    elif not (await db.execute(select(ScGroupLink.group_key).where(ScGroupLink.company_id == t.company_id).limit(1))).first():
        out["why"] = "no_group"
    elif not t.employee_id:
        out["why"] = "no_employee"
    else:
        out["why"] = "no_link"
        emp = await db.get(Employee, t.employee_id)
        names = {x for x in (_login(emp.username), _login(emp.email)) if len(x) >= 2} if emp else set()
        if names:
            from app.services.employee_devices import sc_machines
            out["guesses"] = [{**_entry("sc", m.session_id, m.machine_name or m.name, None, m.serial, m.user_name, m.os_name, m.status, m.last_connected_at),
                               "removed": False, "details": sc_details(m)}
                              for m in await sc_machines(db, t.company_id) if _login(m.user_name) in names][:5]
        out["can_link"] = user_can(user, "portfolio.employees", "write")
    return out


async def employee_machines(db: AsyncSession, employee_id) -> list[dict]:
    """The ScreenConnect computers of the ticket's contact («עובדים» → «מחשבים», owner 2026-11-28) — shown in «ציוד» and next to
    the phone without tying them to the ticket; a removed one stays (greyed), like in the employees table."""
    if not employee_id:
        return []
    from app.models.employee import EmployeeDevice
    from app.models.screenconnect import ScMachine
    q = (select(ScMachine).join(EmployeeDevice, EmployeeDevice.sc_session_id == ScMachine.session_id)
         .where(EmployeeDevice.employee_id == employee_id).order_by(ScMachine.machine_name))
    return [{**_entry("sc", m.session_id, m.machine_name or m.name, " ".join(x for x in (m.manufacturer, m.model) if x) or None, m.serial,
                      m.user_name, m.os_name, m.status, m.last_connected_at), "removed": m.removed_at is not None, "details": sc_details(m)}
            for m in (await db.execute(q)).scalars()]


def sc_details(m) -> dict:
    """What the ticket page shows of a contact's computer (owner 2026-11-28) — only fields of our copy `sc_machines` (never the
    notes, the screenshot or anything `parse.DROP_*` removed); empty ones are left out."""
    ram = f"{round(m.ram_mb / 1024)} GB" if m.ram_mb else None
    cpu = " · ".join(x for x in (m.cpu, f"{m.cpu_cores} ליבות" if m.cpu_cores else None) if x) or None
    rows = {"session_name": m.name, "machine_name": m.machine_name, "domain": m.domain, "user": m.user_name,
            "os": " ".join(x for x in (m.os_name, m.os_version) if x) or None, "server": "כן" if m.is_server else None,
            "maker": " ".join(x for x in (m.manufacturer, m.model) if x) or None, "serial": m.serial, "cpu": cpu, "ram": ram,
            "private_ip": m.private_ip, "public_ip": m.public_ip, "mac": m.mac, "client_version": m.client_version,
            "online_since": _iso(m.online_since), "last_connected": _iso(m.last_connected_at), "last_disconnected": _iso(m.last_disconnected_at),
            "last_boot": _iso(m.last_boot_at), "last_activity": _iso(m.last_activity_at), "group": m.group_raw}
    return {k: v for k, v in rows.items() if v}


async def link(db: AsyncSession, t: SvcTicket, user: User, source: str, key: str) -> SvcTicketAsset:
    if source not in SOURCES:
        raise ActionError(422, "מקור לא מוכר")
    if source not in await allowed_sources(db, user):
        raise ActionError(403, "אין הרשאה לציוד מהמקור הזה")
    found = next((d for d in await company_devices(db, t.company_id, [source]) if d["key"] == str(key)), None)
    if found is None:
        raise ActionError(404, "המכשיר לא נמצא אצל החברה של הקריאה")
    if (await db.execute(select(SvcTicketAsset.id).where(SvcTicketAsset.ticket_id == t.id, SvcTicketAsset.source == source, SvcTicketAsset.key == str(key)))).scalar():
        raise ActionError(409, "המכשיר כבר מקושר לקריאה")
    row = SvcTicketAsset(ticket_id=t.id, source=source, key=str(key)[:80], serial=(found["serial"] or None) and found["serial"][:120], user_id=user.id,
                         label={k: found[k] for k in ("name", "model", "user", "os")})
    db.add(row)
    db.add(SvcEvent(ticket_id=t.id, kind="device_linked", source="portal", user_id=user.id, at=datetime.now(timezone.utc),
                    data={"source": SOURCES[source], "name": found["name"], "serial": found["serial"]}))
    await db.commit()
    return row


async def unlink(db: AsyncSession, t: SvcTicket, user: User, link_id: int) -> None:
    row = await db.get(SvcTicketAsset, link_id)
    if row is None or row.ticket_id != t.id:
        raise ActionError(404, "המכשיר לא מקושר לקריאה")
    await db.delete(row)
    db.add(SvcEvent(ticket_id=t.id, kind="device_unlinked", source="portal", user_id=user.id, at=datetime.now(timezone.utc),
                    data={"name": (row.label or {}).get("name")}))
    await db.commit()


async def device_tickets(db: AsyncSession, link_id: int) -> list[SvcTicket]:
    r = await db.get(SvcTicketAsset, link_id)
    if r is None:
        raise ActionError(404, "המכשיר לא נמצא")
    cond = or_((SvcTicketAsset.source == r.source) & (SvcTicketAsset.key == r.key), *([SvcTicketAsset.serial == r.serial] if r.serial else []))
    return (await db.execute(select(SvcTicket).join(SvcTicketAsset, SvcTicketAsset.ticket_id == SvcTicket.id).where(cond)
                             .distinct().order_by(SvcTicket.started_at.desc().nullslast()).limit(100))).scalars().all()
