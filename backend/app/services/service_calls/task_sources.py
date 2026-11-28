"""«משימות» from the other modules (owner 2026-11-28, 2nd round: «задачи из других модулей») — what must not be forgotten becomes a
task of the company, from the portal's LOCAL copies only (never a call to Acronis / FortiGate / Microsoft / the PBX / a registrar):

* acronis_fail  — a computer / VM whose backup status is «error» / «critical» (`acr_devices.status`);
* acronis_stale — a computer / VM with a plan and no successful backup for N days (the source's `stale_days`, 0 = Acronis's own);
* fw_offline / fw_firmware / fw_vuln — a FortiGate that stopped reporting, a recommended FortiOS update, a vulnerable FortiOS —
  computed by `firewall.alerts.evaluate` with the firewall module's own thresholds (only these three parts);
* domain_expiry / ssl_expiry — a company's domain / SSL certificate that expires within the source's `days` (a «ביטול התראה» of
  that date in «מעקב דומיינים» counts too);
* m365_alert    — a Microsoft 365 security event of the company's tenants (not demo) still reported by the last sync, from the
  source's `min_severity`;
* missed        — a missed incoming call nobody called back that no single ticket took («לחזור» of `calls.missed_tasks`); the task
  never carries the number (the journal's visibility rule) — «שיחות» shows it to who may see it.

Each kind only while its module is on and its switch is on (`options.tasks.auto`, off by default); the task goes to the source's
`assignee` or (none / not active) follows the manager of the day. A key carries what makes the problem new (a date / a version),
so the task closes by itself when it is gone (`tasks.sweep`) and a new one comes when it returns.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company

SOURCE_OF = {"acronis_fail": "acronis", "acronis_stale": "acronis", "fw_offline": "firewall", "fw_firmware": "firewall",
             "fw_vuln": "firewall", "domain_expiry": "domains", "ssl_expiry": "domains", "m365_alert": "m365", "missed": "calls"}
MODULE_OF = {"acronis": "acronis", "firewall": "firewall", "domains": "domain_tracking", "m365": "m365", "calls": "telephony"}
M365_KINDS = ("admin_added", "signin_foreign", "signin_travel", "signin_failed", "signin_spray", "signin_risky", "risk_detection",
              "risky_user", "signin_legacy", "defender_alert", "mail_forward", "mail_hide_rule", "app_consent", "audit")
SEV_RANK = {"low": 1, "medium": 2, "high": 3}


def _aware(d):
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def _uuid(v) -> Optional[UUID]:
    try:
        return v if isinstance(v, UUID) else UUID(str(v))
    except (TypeError, ValueError):
        return None


async def conditions(db: AsyncSession, kinds: set, sources: dict, since: datetime, now: datetime,
                     companies: Optional[Iterable] = None) -> list[dict]:
    """[{key, kind, company_id, title, description, priority, assignee, call_id}] — `companies` limits them (tests)."""
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    wanted = {k for k in kinds if k in SOURCE_OF}
    if not wanted:
        return []
    ms = await get_module_settings(db)
    wanted = {k for k in wanted if module_enabled(ms, MODULE_OF[SOURCE_OF[k]])}
    only = {_uuid(c) for c in companies} if companies is not None else None
    names = {c.id: c.name for c in (await db.execute(select(Company))).scalars()}
    out: list[dict] = []

    def add(kind: str, key: str, company_id, title: str, description: Optional[str] = None, call_id=None):
        if company_id is None and only is not None:
            return
        if only is not None and company_id not in only:
            return
        src = sources.get(SOURCE_OF[kind], {})
        co = names.get(company_id)
        out.append({"key": key[:120], "kind": kind, "ticket": None, "company_id": company_id,
                    "title": f"{title} — {co}" if co else title, "description": description, "due_at": None,
                    "assignee_id": _uuid(src.get("assignee")) if src.get("assignee") else None, "follow": "manager",
                    "priority": src.get("priority") or "normal", "call_id": call_id})

    if wanted & {"acronis_fail", "acronis_stale"}:
        await _acronis(db, wanted, sources.get("acronis", {}), now, add)
    if wanted & {"fw_offline", "fw_firmware", "fw_vuln"}:
        await _firewall(db, wanted, now, add)
    if wanted & {"domain_expiry", "ssl_expiry"}:
        await _domains(db, wanted, sources.get("domains", {}), now, add)
    if "m365_alert" in wanted:
        await _m365(db, sources.get("m365", {}), since, add)
    if "missed" in wanted:
        await _missed(db, since, add)
    return out


async def _acronis(db: AsyncSession, wanted: set, src: dict, now: datetime, add) -> None:
    from app.models.acronis import AcrCompanyLink, AcrDevice, AcronisSettings
    from app.services.acronis.reports import device_kind
    company_of = {}
    for link in (await db.execute(select(AcrCompanyLink))).scalars():
        cid = _uuid(link.company_id)
        if cid:
            company_of[link.tenant_uuid] = cid
    if not company_of:
        return
    days = int(src.get("stale_days") or 0)
    if not days:
        row = (await db.execute(select(AcronisSettings).order_by(AcronisSettings.id).limit(1))).scalars().first()
        days = int(((row.options or {}) if row else {}).get("stale_days") or 2)
    rows = (await db.execute(select(AcrDevice).where(AcrDevice.customer_uuid.in_(list(company_of))))).scalars().all()
    for d in rows:
        if device_kind(d.type or "") not in ("machine", "vm"):
            continue
        cid = company_of.get(d.customer_uuid)
        last = _aware(d.last_success)
        mark = last.isoformat() if last else "never"
        if "acronis_fail" in wanted and d.status in ("error", "critical"):
            add("acronis_fail", f"acr:fail:{d.resource_id}:{mark}", cid, f"גיבוי Acronis נכשל — {d.name}",
                f"מצב: {d.status} · גיבוי מוצלח אחרון: {last.astimezone().strftime('%d/%m/%Y %H:%M') if last else 'אף פעם'}")
        elif "acronis_stale" in wanted and d.plan_names and (not last or (now - last).days >= days):
            add("acronis_stale", f"acr:stale:{d.resource_id}:{mark}", cid, f"אין גיבוי Acronis {days} ימים — {d.name}",
                f"גיבוי מוצלח אחרון: {last.astimezone().strftime('%d/%m/%Y %H:%M') if last else 'אף פעם'}")


async def _firewall(db: AsyncSession, wanted: set, now: datetime, add) -> None:
    from app.models.firewall import FwAdvisory, FwDevice, FwFirmware, FwLink, FwSettings, FwSource
    from app.services.firewall import alerts as fw_alerts
    st = await db.get(FwSettings, 1)
    cfg = fw_alerts.normalize(st.alerts if st else {})
    part = {"offline": "fw_offline", "firmware_update": "fw_firmware", "vulns": "fw_vuln"}
    for k in list(cfg):
        if isinstance(cfg[k], dict) and "enabled" in cfg[k]:
            cfg[k] = {**cfg[k], "enabled": part.get(k) in wanted}
    advisories = (await db.execute(select(FwAdvisory))).scalars().all()
    devices = (await db.execute(select(FwDevice))).scalars().all()
    seen = [d.version for d in devices if d.version]
    releases = {r.model: r for r in (await db.execute(select(FwFirmware))).scalars()}
    srcs = {s.company_id: s for s in (await db.execute(select(FwSource))).scalars()}
    linked = {x.company_id for x in (await db.execute(select(FwLink).where(FwLink.token_hash.isnot(None), FwLink.enabled.is_(True)))).scalars()}
    for d in devices:
        s = srcs.get(d.company_id)
        if s is None or not (s.token_hash or d.company_id in linked):       # a disconnected company is not watched
            continue
        for i in fw_alerts.evaluate(d, cfg, advisories, seen, False, [], now, releases):
            kind = part.get(i["kind"])
            if kind not in wanted:
                continue
            if kind == "fw_offline":
                last = _aware(d.last_status_at or d.last_config_at)
                key = f"fw:{d.serial}:offline:{last.isoformat() if last else ''}"
            else:
                key = f"fw:{d.serial}:{i['key']}"
            add(kind, key, d.company_id, f"{i['title']} — {d.name}", i.get("detail"))


async def _domains(db: AsyncSession, wanted: set, src: dict, now: datetime, add) -> None:
    from app.models.domain import Domain
    from app.services.domain_overrides import expiry_muted
    days = int(src.get("days") or 14)
    for d in (await db.execute(select(Domain).where(Domain.company_id.isnot(None)))).scalars():
        for kind, key, date, label in (("ssl_expiry", "ssl_expiry", d.ssl_expiry_date, "תעודת SSL"),
                                       ("domain_expiry", "domain_expiry", d.domain_expiry_date, "רישום הדומיין")):
            if kind not in wanted or not date:
                continue
            left = (_aware(date) - now).days
            if -56 <= left <= days and not expiry_muted(d, key):
                when = "כבר פג" if left < 0 else "היום" if left == 0 else f"בעוד {left} ימים"
                add(kind, f"dom:{d.id}:{key}:{date.date().isoformat()}", d.company_id, f"לחדש {label} של {d.url} ({when})",
                    f"תוקף עד {date.strftime('%d/%m/%Y')}")


async def _m365(db: AsyncSession, src: dict, since: datetime, add) -> None:
    from app.models.m365 import M365Event, M365Tenant
    mn = SEV_RANK.get(src.get("min_severity") or "high", 3)
    tenants = {t.id: t for t in (await db.execute(select(M365Tenant).where(M365Tenant.mode != "demo"))).scalars()}
    if not tenants:
        return
    rows = (await db.execute(select(M365Event).where(M365Event.tenant_ref.in_(list(tenants)), M365Event.kind.in_(M365_KINDS),
                                                     M365Event.first_seen >= since))).scalars().all()
    for e in rows:
        t = tenants[e.tenant_ref]
        if SEV_RANK.get(e.severity, 0) < mn:
            continue
        synced = _aware(t.last_sync_at)
        if synced and _aware(e.last_seen) and _aware(e.last_seen) < synced - timedelta(hours=1):   # the last sync no longer reports it
            continue
        add("m365_alert", f"m365:{e.id}", t.company_id, f"Microsoft 365: {e.title}",
            " · ".join(x for x in (e.user_upn, (t.label or t.display_name)) if x) or None)


async def _missed(db: AsyncSession, since: datetime, add) -> None:
    from app.models.pbx import PbxCall
    from app.models.service_calls import SvcTask
    from app.services.pbx.calls import missed_cond
    other = select(SvcTask.call_id).where(SvcTask.call_id.isnot(None), SvcTask.kind != "missed")
    rows = (await db.execute(select(PbxCall).where(missed_cond(), PbxCall.callback_at.is_(None), PbxCall.started_at >= since,
                                                   PbxCall.id.notin_(other)))).scalars().all()
    for c in rows:
        at = _aware(c.started_at).astimezone()
        add("missed", f"missed:{c.id}", c.company_id, f"לחזור לשיחה שלא נענתה מ-{at.strftime('%d/%m %H:%M')}"
            + ("" if c.company_id else " (מספר לא מזוהה)"), "המספר ופרטי השיחה — ב«שיחות» (טלפוניה). כשחוזרים — «חזרנו ללקוח» שם.", call_id=c.id)
