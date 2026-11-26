"""
Employees ↔ computers (owner 2026-11-26) — the portal's own links between local copies; nothing is written to ScreenConnect or
Acronis (both stay read-only):

* employee_devices — an employee ↔ a ScreenConnect computer (`sc_machines` of the groups linked to the company). A computer
  may be shared («מחשב משותף»): a row per employee. Linking a computer that belongs to someone else needs a choice: `share`
  (both keep it) or `move` (the others lose it); without one → `DeviceConflict` with their names (the UI asks).
* device_pairs — a ScreenConnect computer ↔ the Acronis machine of the same computer, one to one: a new pair replaces the
  old pairs of both sides. `guess_acronis` suggests one (the same serial, MAC or host name) — a person confirms.

Who sees what: ScreenConnect / Acronis data only with the right of that source and its module on (as «ציוד לקוח» in a
ticket, services/service_calls/assets.allowed_sources).
"""
from __future__ import annotations

import re
from typing import Optional

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.employee import DevicePair, Employee, EmployeeDevice

ACR_MACHINES = ("resource.machine", "resource.virtual_machine")      # Acronis types that are a computer (not a database…)
MODES = ("share", "move")


class DeviceError(Exception):
    def __init__(self, status: int, detail):
        super().__init__(str(detail))
        self.status, self.detail = status, detail


class DeviceConflict(DeviceError):
    """The computer belongs to other employees and no `mode` was chosen."""


async def rights(db: AsyncSession, user) -> dict:
    from app.services.service_calls.assets import allowed_sources
    src = await allowed_sources(db, user)
    return {"sc": "sc" in src, "acronis": "acronis" in src}


def _iso(d) -> Optional[str]:
    return d.isoformat() if d else None


def _host(v) -> str:
    return re.split(r"[.\\]", str(v or "").strip().lower())[0]


def _macs(v) -> set:
    items = v if isinstance(v, list) else re.split(r"[,; ]+", str(v or ""))
    return {re.sub(r"[^0-9a-f]", "", str(m).lower()) for m in items if m} - {""}


async def sc_machines(db: AsyncSession, company_id, include_ids: tuple = ()) -> list:
    """The company's ScreenConnect computers that are still there, plus removed ones that are linked (`include_ids`)."""
    from app.models.screenconnect import ScGroupLink, ScMachine
    groups = select(ScGroupLink.group_key).where(ScGroupLink.company_id == company_id)
    cond = ScMachine.group_key.in_(groups) & ScMachine.removed_at.is_(None)
    if include_ids:
        cond = or_(cond, ScMachine.session_id.in_(list(include_ids)))
    return (await db.execute(select(ScMachine).where(cond).order_by(ScMachine.machine_name, ScMachine.name))).scalars().all()


async def acronis_machines(db: AsyncSession, company_id) -> list:
    from app.models.acronis import AcrCompanyLink, AcrDevice
    tenants = select(AcrCompanyLink.tenant_uuid).where(AcrCompanyLink.company_id == str(company_id))
    rows = (await db.execute(select(AcrDevice).where(or_(AcrDevice.customer_uuid.in_(tenants), AcrDevice.tenant_uuid.in_(tenants)))
                             .order_by(AcrDevice.name))).scalars().all()
    return [d for d in rows if (d.type or "").startswith(ACR_MACHINES)]


def guess_acronis(m, acr: list, taken: set) -> Optional[str]:
    """The Acronis machine of a ScreenConnect computer: the same serial, else a common MAC, else the same host name — only
    when exactly one free machine fits."""
    serial = (m.serial or "").strip().lower()
    macs = _macs(m.mac)
    host = _host(m.machine_name)
    free = [d for d in acr if d.resource_id not in taken]
    for test in (lambda d: serial and serial not in ("default string", "to be filled by o.e.m.") and str((d.hardware or {}).get("serial") or "").strip().lower() == serial,
                 lambda d: macs and macs & _macs((d.hardware or {}).get("mac")),
                 lambda d: host and _host(d.name) == host):
        hits = [d for d in free if test(d)]
        if len(hits) == 1:
            return hits[0].resource_id
    return None


def _sc_row(m) -> dict:
    return {"session_id": m.session_id, "name": m.name, "machine_name": m.machine_name, "user_name": m.user_name,
            "status": m.status, "os_name": m.os_name, "serial": m.serial, "model": " ".join(x for x in (m.manufacturer, m.model) if x) or None,
            "is_server": bool(m.is_server), "last_connected_at": _iso(m.last_connected_at), "removed": m.removed_at is not None}


def _acr_row(d) -> dict:
    return {"resource_id": d.resource_id, "name": d.name, "status": d.status, "online": d.online, "os_name": d.os_name,
            "last_backup": _iso(d.last_backup), "last_success": _iso(d.last_success)}


async def overview(db: AsyncSession, company_id, can: dict) -> dict:
    """Everything the page and the import need: the links of every employee and the company's computers."""
    links = (await db.execute(select(EmployeeDevice).where(EmployeeDevice.company_id == company_id))).scalars().all()
    by_emp: dict = {}
    by_machine: dict = {}
    for r in links:
        by_emp.setdefault(str(r.employee_id), []).append(r.sc_session_id)
        by_machine.setdefault(r.sc_session_id, []).append(str(r.employee_id))
    out = {"rights": can, "links": by_emp, "machines": [], "acronis": []}
    if not can["sc"]:
        return out
    machines = await sc_machines(db, company_id, tuple(by_machine))
    pairs = {p.sc_session_id: p.acr_resource_id for p in
             (await db.execute(select(DevicePair).where(DevicePair.company_id == company_id))).scalars().all()}
    acr = await acronis_machines(db, company_id) if can["acronis"] else []
    acr_by_id = {d.resource_id: d for d in acr}
    taken = set(pairs.values())
    for m in machines:
        row = _sc_row(m)
        row["employees"] = by_machine.get(m.session_id, [])
        if can["acronis"]:
            rid = pairs.get(m.session_id)
            row["acronis"] = _acr_row(acr_by_id[rid]) if rid in acr_by_id else ({"resource_id": rid, "name": None, "gone": True} if rid else None)
            row["acronis_guess"] = None if rid else guess_acronis(m, acr, taken)
        out["machines"].append(row)
    if can["acronis"]:
        paired = {v: k for k, v in pairs.items()}
        out["acronis"] = [{**_acr_row(d), "sc_session_id": paired.get(d.resource_id)} for d in acr]
    return out


async def _machine(db: AsyncSession, company_id, session_id: str):
    ms = {m.session_id: m for m in await sc_machines(db, company_id)}
    m = ms.get((session_id or "").strip().lower())
    if m is None:
        raise DeviceError(404, "המחשב לא נמצא בין מחשבי ScreenConnect של החברה")
    return m


def _label(m) -> str:
    return m.machine_name or m.name or m.session_id


async def link(db: AsyncSession, company_id, emp: Employee, session_id: str, mode: Optional[str], actor: str) -> dict:
    """Ties a computer to an employee. Someone else has it: `mode` share | move, or DeviceConflict. Not committed."""
    from app.services import employee_history as hist
    m = await _machine(db, company_id, session_id)
    rows = (await db.execute(select(EmployeeDevice).where(EmployeeDevice.company_id == company_id,
                                                          EmployeeDevice.sc_session_id == m.session_id))).scalars().all()
    if any(r.employee_id == emp.id for r in rows):
        return {"ok": True, "moved_from": []}
    others = [r for r in rows if r.employee_id != emp.id]
    moved = []
    if others:
        names = {e.id: e for e in (await db.execute(select(Employee).where(Employee.id.in_([r.employee_id for r in others])))).scalars()}
        if mode not in MODES:
            raise DeviceConflict(409, {"code": "device_taken", "computer": _label(m),
                                       "employees": [{"id": str(r.employee_id), "name": names[r.employee_id].full_name if r.employee_id in names else "—"}
                                                     for r in others]})
        if mode == "move":
            for r in others:
                await db.delete(r)
                if r.employee_id in names:
                    hist.record(db, names[r.employee_id], "device", "manual", actor, note=f"המחשב «{_label(m)}» הועבר ל{emp.full_name}")
                    moved.append(names[r.employee_id].full_name)
    db.add(EmployeeDevice(company_id=company_id, employee_id=emp.id, sc_session_id=m.session_id, linked_by=actor))
    hist.record(db, emp, "device", "manual", actor, note=f"שויך המחשב «{_label(m)}» (ScreenConnect)"
                + (" — מחשב משותף" if others and mode == "share" else ""))
    return {"ok": True, "moved_from": moved}


async def unlink(db: AsyncSession, company_id, emp: Employee, session_id: str, actor: str) -> None:
    from app.services import employee_history as hist
    sid = (session_id or "").strip().lower()
    r = (await db.execute(select(EmployeeDevice).where(EmployeeDevice.employee_id == emp.id, EmployeeDevice.sc_session_id == sid))).scalar_one_or_none()
    if r is None:
        raise DeviceError(404, "המחשב אינו משויך לעובד")
    from app.models.screenconnect import ScMachine
    m = await db.get(ScMachine, sid)
    await db.delete(r)
    hist.record(db, emp, "device", "manual", actor, note=f"הוסר המחשב «{_label(m) if m else sid}»")


async def pair(db: AsyncSession, company_id, session_id: str, resource_id: Optional[str], actor: str) -> None:
    """The Acronis machine of a ScreenConnect computer (None = no pair). Not committed."""
    m = await _machine(db, company_id, session_id)
    rid = (resource_id or "").strip().lower() or None
    if rid and rid not in {d.resource_id for d in await acronis_machines(db, company_id)}:
        raise DeviceError(404, "מחשב Acronis לא נמצא בין המחשבים של החברה")
    await db.execute(delete(DevicePair).where(or_(DevicePair.sc_session_id == m.session_id,
                                                  *([DevicePair.acr_resource_id == rid] if rid else []))))
    if rid:
        db.add(DevicePair(sc_session_id=m.session_id, acr_resource_id=rid, company_id=company_id, linked_by=actor))


async def move_links(db: AsyncSession, from_ids: list, to_id) -> None:
    """A merge keeps one employee: the computers of the removed rows go to it (without doubles)."""
    if not from_ids:
        return
    have = set((await db.execute(select(EmployeeDevice.sc_session_id).where(EmployeeDevice.employee_id == to_id))).scalars())
    for r in (await db.execute(select(EmployeeDevice).where(EmployeeDevice.employee_id.in_(from_ids)))).scalars().all():
        if r.sc_session_id in have:
            await db.delete(r)
        else:
            r.employee_id = to_id
            have.add(r.sc_session_id)
