"""
Custom backup reports over the local copy of Acronis data (acr_* tables; nothing is requested from Acronis here).
Levels: device (one row per protected workload), archive (one row per backup chain), customer (one row per customer).
A report config (saved as acr_report_templates.config):
  {"level": "device", "customers": [uuid…] (empty = all), "device_types": ["machine", "vm", "mssql", "other"],
   "filters": {"status": [...], "no_success_days": 2, "online": "any|online|offline", "plan": "text", "os": "text",
               "has_plan": "any|yes|no", "storage_types": ["online", …], "min_size_gb": 0, "max_size_gb": null,
               "encrypted": "any|yes|no"},
   "columns": [...], "group_by": "none|customer", "sort": {"by": "customer", "dir": "asc"}}
"""
import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.acronis import AcrAlert, AcrArchive, AcrDevice, AcrTenant, AcrUsage, AcrVault
from app.utils.spreadsheet import safe_row

GB = 1024 ** 3
STATUS_HE = {"idle": "תקין", "ok": "תקין", "warning": "אזהרה", "error": "שגיאה", "critical": "קריטי", "running": "רץ כעת",
             "scheduled": "מתוזמן", "no_policies_applied": "ללא תוכנית הגנה", "not_protected": "לא מוגן",
             "interaction_required": "נדרשת התערבות", "cancelling": "מבטל", None: "לא ידוע"}
STORAGE_HE = {"online": "ענן Acronis", "local_folder": "תיקייה מקומית", "network_share": "תיקיית רשת", "amazon_s3": "Amazon S3",
              "microsoft_azure": "Azure", "s3_compatible": "תואם S3", "google": "Google"}

# key → (label, kind) — kind drives formatting: text | dt | days | bytes | int | bool | pct
COLUMNS: dict[str, dict[str, tuple[str, str]]] = {
    "device": {
        "customer": ("לקוח", "text"), "unit": ("יחידה", "text"), "device": ("מכשיר", "text"), "type": ("סוג", "text"),
        "os": ("מערכת הפעלה", "text"), "ip": ("כתובת IP", "text"), "online": ("מחובר", "bool"), "agent_version": ("גרסת סוכן", "text"),
        "status": ("מצב הגנה", "text"), "plans": ("תוכניות הגנה", "text"), "last_backup": ("גיבוי אחרון", "dt"),
        "last_success": ("גיבוי מוצלח אחרון", "dt"), "days_since_success": ("ימים מאז גיבוי מוצלח", "days"),
        "next_backup": ("גיבוי הבא", "dt"), "archives": ("ארכיונים", "int"), "backups": ("נקודות שחזור", "int"),
        "storage_size": ("נפח בגיבוי", "bytes"), "original_size": ("נפח מקורי", "bytes"), "last_backup_size": ("נפח גיבוי אחרון", "bytes"),
        "storage_types": ("יעדי גיבוי", "text"), "vaults": ("כספות", "text"), "encrypted": ("מוצפן", "bool"),
        "malware": ("נמצאה נוזקה", "bool"), "alerts_7d": ("התראות 7 ימים", "int"), "cyberfit": ("CyberFit", "int"),
        "license": ("רישיון", "text"), "cpu": ("מעבד", "text"), "memory": ("זיכרון", "bytes"), "disk_size": ("נפח דיסק", "bytes"),
        "used_disk": ("דיסק בשימוש", "bytes"), "domain": ("דומיין", "text"),
    },
    "archive": {
        "customer": ("לקוח", "text"), "device": ("מכשיר", "text"), "plan": ("תוכנית", "text"), "archive": ("ארכיון", "text"),
        "type": ("סוג גיבוי", "text"), "vault": ("כספת", "text"), "storage_type": ("יעד", "text"), "size": ("נפח בגיבוי", "bytes"),
        "original_size": ("נפח מקורי", "bytes"), "ratio": ("יחס דחיסה", "pct"), "backups": ("נקודות שחזור", "int"),
        "first_backup": ("גיבוי ראשון", "dt"), "last_backup": ("גיבוי אחרון", "dt"), "days_since_backup": ("ימים מאז גיבוי", "days"),
        "last_backup_size": ("נפח גיבוי אחרון", "bytes"), "encrypted": ("מוצפן", "bool"), "malware": ("נמצאה נוזקה", "bool"),
    },
    "customer": {
        "customer": ("לקוח", "text"), "path": ("נתיב", "text"), "devices": ("מכשירים", "int"), "protected": ("עם תוכנית הגנה", "int"),
        "ok": ("תקינים", "int"), "warning": ("אזהרה", "int"), "error": ("שגיאה", "int"), "critical": ("קריטי", "int"),
        "ok_pct": ("% תקינים", "pct"), "stale": ("ללא גיבוי מוצלח (סף)", "int"), "offline": ("מנותקים", "int"),
        "storage_size": ("נפח בגיבוי", "bytes"), "cloud_usage": ("שימוש בענן (חיוב)", "bytes"), "archives": ("ארכיונים", "int"),
        "backups": ("נקודות שחזור", "int"), "last_backup": ("גיבוי אחרון", "dt"), "oldest_success": ("הגיבוי המוצלח הוותיק ביותר", "dt"),
        "alerts_7d": ("התראות 7 ימים", "int"), "critical_alerts_7d": ("התראות קריטיות 7 ימים", "int"),
    },
}
COLUMNS["alert"] = {
    "customer": ("לקוח", "text"), "unit": ("יחידה", "text"), "updated": ("עודכן", "dt"), "created": ("נוצר", "dt"),
    "severity": ("חומרה", "text"), "category": ("קטגוריה", "text"), "title": ("התראה", "text"), "device": ("מכשיר", "text"),
    "plan": ("תוכנית", "text"), "description": ("תיאור", "text"),
}
COLUMNS["plan"] = {
    "plan": ("תוכנית הגנה", "text"), "customer": ("לקוח", "text"), "devices": ("מכשירים", "int"), "ok": ("תקינים", "int"),
    "warning": ("אזהרה", "int"), "error": ("שגיאה", "int"), "critical": ("קריטי", "int"), "ok_pct": ("% תקינים", "pct"),
    "stale": ("ללא גיבוי מוצלח (סף)", "int"), "storage_size": ("נפח בגיבוי", "bytes"), "backups": ("נקודות שחזור", "int"),
    "last_success": ("גיבוי מוצלח אחרון", "dt"), "oldest_success": ("הגיבוי המוצלח הוותיק ביותר", "dt"), "storage_types": ("יעדי גיבוי", "text"),
}
SEVERITY_HE = {"critical": "קריטי", "error": "שגיאה", "warning": "אזהרה", "information": "מידע", "info": "מידע"}
COLUMNS["usage"] = {
    "customer": ("לקוח", "text"), "tenant": ("יחידה / לקוח", "text"), "service": ("שירות", "text"), "edition": ("מהדורה", "text"),
    "value": ("שימוש", "num"), "unit": ("יחידת מידה", "text"), "quota": ("מכסה", "num"), "pct": ("% מהמכסה", "pct"),
    "month": ("חודש", "text"), "usage_name": ("מזהה שירות", "text"),
}
USAGE_HE = {"storage": "אחסון בענן", "workstations": "תחנות עבודה", "servers": "שרתים", "vms": "מכונות וירטואליות", "mailboxes": "תיבות דואר",
            "local_storage": "אחסון מקומי", "c2c_storage": "אחסון M365/Google", "mobiles": "מכשירים ניידים", "websites": "אתרים", "nas": "NAS",
            "m365_mailboxes": "תיבות M365", "m365_seats": "משתמשי M365", "m365_sharepoint_sites": "אתרי SharePoint", "m365_teams": "Teams",
            "gworkspace_seats": "משתמשי Google", "adv_security": "Advanced Security", "adv_backup": "Advanced Backup", "hosted_exchange": "Hosted Exchange",
            "immutable_storage": "אחסון בלתי ניתן לשינוי", "storage_total": "אחסון כולל", "total_storage": "סה\"כ אחסון",
            "total_protected_workloads": "סה\"כ עומסים מוגנים", "workstation_storage": "אחסון תחנות עבודה", "fc_seats": "משתמשי File Sync",
            "vm_storage": "אחסון מכונות וירטואליות", "pack_adv_email_security_mailboxes": "Advanced Email Security (תיבות)",
            "server_storage": "אחסון שרתים", "protected_mailbox_storage": "אחסון תיבות מוגנות", "mailbox_storage": "אחסון תיבות דואר",
            "m365_seats_shared": "משתמשי M365 משותפים", "unprotected_mailbox_storage": "אחסון תיבות לא מוגנות",
            "protected_one_drive_storage": "אחסון OneDrive מוגן", "onedrive_storage": "אחסון OneDrive", "bdr_vms_g1": "BDR מכונות וירטואליות",
            "bdr_workstations_g1": "BDR תחנות עבודה", "pack_adv_security": "Advanced Security", "google_team_drive_storage": "אחסון Google Shared Drives",
            "dr_storage": "אחסון Disaster Recovery", "dr_cloud_servers": "שרתי Disaster Recovery בענן", "adv_security_without_edr": "Advanced Security ללא EDR",
            "o365_teams": "Microsoft Teams", "adv_security_edr_workloads": "Advanced Security + EDR", "protected_o365_teams_storage": "אחסון Teams מוגן",
            "assigned_compute_points": "נקודות מחשוב (DR)", "o365_teams_storage": "אחסון Teams",
            "cti.a.p.lic.usage.v1.0~a.security.m365.v1.0": "אבטחת M365", "cti.a.p.lic.usage.v1.0~wizer.sat.seats.v1.0": "הדרכת מודעות אבטחה (Wizer)"}
UNIT_HE = {"bytes": "GB", "quantity": "יח׳", "seconds": "שניות"}
DEFAULT_COLUMNS = {
    "alert": ["customer", "updated", "severity", "category", "title", "device", "plan"],
    "plan": ["plan", "customer", "devices", "ok", "warning", "error", "critical", "stale", "storage_size", "last_success"],
    "usage": ["customer", "tenant", "service", "value", "unit", "quota", "pct"],
    "device": ["customer", "device", "type", "status", "plans", "last_success", "days_since_success", "next_backup", "storage_size", "backups", "online"],
    "archive": ["customer", "device", "plan", "storage_type", "size", "backups", "last_backup", "days_since_backup"],
    "customer": ["customer", "devices", "ok", "warning", "error", "critical", "stale", "storage_size", "last_backup", "alerts_7d"],
}


def device_kind(t: str) -> str:
    if t == "resource.machine":
        return "machine"
    if t.startswith("resource.virtual_machine"):
        return "vm"
    if "mssql" in t:
        return "mssql"
    return "other"


def kind_label(t: str) -> str:
    return {"machine": "מחשב/שרת", "vm": "מכונה וירטואלית", "mssql": "SQL", "other": t.replace("resource.", "")}[device_kind(t)]


def _days(dt: Optional[datetime], now: datetime) -> Optional[int]:
    return (now - dt).days if dt else None


async def load(db: AsyncSession, cfg: Optional[dict] = None) -> dict:
    tenants = {t.uuid: t for t in (await db.execute(select(AcrTenant))).scalars()}
    devices = (await db.execute(select(AcrDevice))).scalars().all()
    archives = (await db.execute(select(AcrArchive))).scalars().all()
    vaults = {v.id: v for v in (await db.execute(select(AcrVault))).scalars()}
    since = datetime.now(timezone.utc) - timedelta(days=7)
    alerts = (await db.execute(select(AcrAlert.customer_uuid, AcrAlert.resource_id, AcrAlert.severity)
                               .where(AcrAlert.updated_at >= since))).all()
    usage = dict((await db.execute(select(AcrUsage.tenant_uuid, func.sum(AcrUsage.value))
                                   .where(AcrUsage.usage_name == "storage").group_by(AcrUsage.tenant_uuid))).all())
    usages = (await db.execute(select(AcrUsage))).scalars().all()
    alert_rows = []
    if (cfg or {}).get("level") == "alert":
        from sqlalchemy.orm import defer
        days = int(((cfg or {}).get("filters") or {}).get("period_days") or 7)
        alert_rows = (await db.execute(select(AcrAlert).options(defer(AcrAlert.raw))
                                       .where(AcrAlert.updated_at >= datetime.now(timezone.utc) - timedelta(days=days)))).scalars().all()
    return {"tenants": tenants, "devices": devices, "archives": archives, "vaults": vaults, "alerts": alerts, "usage": usage, "usages": usages,
            "alert_rows": alert_rows}


def _match_text(value: Optional[str], needle: str) -> bool:
    return not needle or needle.lower() in (value or "").lower()


def build(data: dict, cfg: dict) -> dict:
    now = datetime.now(timezone.utc)
    level = cfg.get("level") if cfg.get("level") in COLUMNS else "device"
    f = cfg.get("filters") or {}
    customers = set(cfg.get("customers") or [])
    kinds = set(cfg.get("device_types") or ["machine", "vm"])
    tenants, vaults = data["tenants"], data["vaults"]
    stale_days = f.get("no_success_days")

    def cust_name(uid):
        t = tenants.get(uid)
        return t.name if t else "—"

    arch_by_res: dict = {}
    for a in data["archives"]:
        if a.resource_id:
            arch_by_res.setdefault(a.resource_id, []).append(a)
    alerts_by_res, alerts_by_cust, crit_by_cust = {}, {}, {}
    for cust, res, sev in data["alerts"]:
        if res:
            alerts_by_res[res] = alerts_by_res.get(res, 0) + 1
        if cust:
            alerts_by_cust[cust] = alerts_by_cust.get(cust, 0) + 1
            if sev in ("critical", "error"):
                crit_by_cust[cust] = crit_by_cust.get(cust, 0) + 1

    def dev_ok(d) -> bool:
        if customers and d.customer_uuid not in customers:
            return False
        if device_kind(d.type) not in kinds and "all" not in kinds:
            return False
        if f.get("status") and (d.status or "unknown") not in f["status"]:
            return False
        if stale_days not in (None, "") and level not in ("customer", "plan"):     # there the threshold only counts
            last = d.last_success
            if last and (now - last).days < int(stale_days):
                return False
        if f.get("online") == "online" and d.online is not True:
            return False
        if f.get("online") == "offline" and d.online is not False:
            return False
        if not _match_text(d.plan_names, f.get("plan") or "") or not _match_text(d.os_name, f.get("os") or ""):
            return False
        if f.get("has_plan") == "yes" and not d.plan_names:
            return False
        if f.get("has_plan") == "no" and d.plan_names:
            return False
        if f.get("no_next") and (d.next_backup or not d.plan_names):
            return False      # protected but nothing scheduled
        if f.get("min_cyberfit") not in (None, "") and (d.cyberfit is None or d.cyberfit > int(f["min_cyberfit"])):
            return False      # "CyberFit at most N"
        if f.get("q") and not (_match_text(d.name, f["q"]) or _match_text(cust_name(d.customer_uuid), f["q"])):
            return False
        return True

    def arch_ok(a) -> bool:
        if customers and a.customer_uuid not in customers:
            return False
        v = vaults.get(a.vault_id)
        st = v.storage_type if v else None
        if f.get("storage_types") and st not in f["storage_types"]:
            return False
        size_gb = (a.size or 0) / GB
        if f.get("min_size_gb") not in (None, "") and size_gb < float(f["min_size_gb"]):
            return False
        if f.get("max_size_gb") not in (None, "") and size_gb > float(f["max_size_gb"]):
            return False
        if f.get("encrypted") == "yes" and not a.encrypted:
            return False
        if f.get("encrypted") == "no" and a.encrypted:
            return False
        if level == "archive" and stale_days not in (None, "") and a.last_backup and (now - a.last_backup).days < int(stale_days):
            return False      # on the device / customer level the threshold only counts, it doesn't drop archives
        if not _match_text(a.plan_name, f.get("plan") or ""):
            return False
        if f.get("q") and not (_match_text(a.resource_name, f["q"]) or _match_text(cust_name(a.customer_uuid), f["q"])):
            return False
        return True

    rows: list[dict] = []
    if level == "alert":
        sev_f = set(f.get("severity") or [])
        for a in data.get("alert_rows") or []:
            if customers and a.customer_uuid not in customers:
                continue
            if sev_f and (a.severity or "") not in sev_f:
                continue
            if f.get("category") and not _match_text(a.category, f["category"]):
                continue
            if f.get("q") and not any(_match_text(x, f["q"]) for x in (a.title, a.description, a.resource_name, a.plan_name, cust_name(a.customer_uuid))):
                continue
            unit = tenants.get(a.tenant_uuid)
            rows.append({"_customer_uuid": a.customer_uuid, "_resource_id": a.resource_id,
                         "_status": "critical" if a.severity in ("critical", "error") else "warning" if a.severity == "warning" else None,
                         "customer": cust_name(a.customer_uuid), "unit": unit.name if unit and a.tenant_uuid != a.customer_uuid else None,
                         "updated": a.updated_at, "created": a.created_at, "severity": SEVERITY_HE.get(a.severity or "", a.severity),
                         "category": a.category, "title": a.title, "device": a.resource_name, "plan": a.plan_name, "description": a.description})
    elif level == "plan":
        groups: dict = {}
        for d in data["devices"]:
            if not dev_ok(d) or not d.plan_names:
                continue
            for plan in [x.strip() for x in d.plan_names.split(",") if x.strip()] or [d.plan_names]:
                g = groups.setdefault((d.customer_uuid, plan), {"devices": 0, "ok": 0, "warning": 0, "error": 0, "critical": 0, "stale": 0,
                                                                "last_success": None, "oldest_success": None, "res": []})
                g["devices"] += 1
                key = "ok" if d.status in ("idle", "ok", "running", "scheduled") else d.status
                if key in g:
                    g[key] += 1
                if stale_days not in (None, "") and (not d.last_success or (now - d.last_success).days >= int(stale_days)):
                    g["stale"] += 1
                if d.last_success:
                    g["last_success"] = max(g["last_success"] or d.last_success, d.last_success)
                    g["oldest_success"] = min(g["oldest_success"] or d.last_success, d.last_success)
                g["res"].append(d.resource_id)
        for (cust, plan), g in groups.items():
            archs = [a for r in g.pop("res") for a in arch_by_res.get(r, []) if (a.plan_name or "") == plan or not a.plan_name]
            st = sorted({STORAGE_HE.get(vaults[a.vault_id].storage_type, vaults[a.vault_id].storage_type or "") for a in archs if a.vault_id in vaults})
            rows.append({"_customer_uuid": cust, "plan": plan, "customer": cust_name(cust), **g,
                         "ok_pct": round(100 * g["ok"] / g["devices"], 1) if g["devices"] else None,
                         "storage_size": sum(a.size or 0 for a in archs), "backups": sum(a.backup_count or 0 for a in archs),
                         "storage_types": ", ".join(st),
                         "_status": "critical" if g["critical"] or g["error"] else "warning" if g["warning"] else None})
    elif level == "usage":
        for u in data.get("usages") or []:
            t = tenants.get(u.tenant_uuid)
            cust = (t.customer_uuid if t is not None and getattr(t, "customer_uuid", None) else u.tenant_uuid)
            if customers and cust not in customers:
                continue
            label = USAGE_HE.get(u.usage_name or "", u.usage_name or u.name)
            if f.get("q") and not (_match_text(label, f["q"]) or _match_text(cust_name(cust), f["q"])):
                continue
            is_bytes = (u.unit or "") == "bytes"
            rows.append({"_customer_uuid": cust, "customer": cust_name(cust), "tenant": t.name if t else u.tenant_uuid, "service": label,
                         "edition": u.edition, "value": round(u.value / GB, 2) if is_bytes and u.value is not None else u.value,
                         "quota": round(u.quota / GB, 2) if is_bytes and u.quota is not None else u.quota,
                         "pct": round(100 * u.value / u.quota, 1) if u.quota and u.value is not None else None,
                         "month": u.range_start.strftime("%m/%Y") if u.range_start else None, "unit": UNIT_HE.get(u.unit or "", u.unit),
                         "usage_name": u.usage_name})
    elif level == "device":
        for d in data["devices"]:
            if not dev_ok(d):
                continue
            archs = [a for a in arch_by_res.get(d.resource_id, []) if not f.get("storage_types") or arch_ok(a)]
            if f.get("storage_types") and not archs:
                continue
            hw = d.hardware or {}
            st = sorted({STORAGE_HE.get(vaults[a.vault_id].storage_type, vaults[a.vault_id].storage_type or "")
                         for a in archs if a.vault_id in vaults})
            rows.append({
                "_customer_uuid": d.customer_uuid, "_resource_id": d.resource_id, "_status": d.status,
                "customer": cust_name(d.customer_uuid), "unit": d.tenant_name, "device": d.name, "type": kind_label(d.type),
                "os": d.os_name, "ip": d.ip, "online": d.online, "agent_version": d.agent_version,
                "status": STATUS_HE.get(d.status, d.status), "plans": d.plan_names, "last_backup": d.last_backup,
                "last_success": d.last_success, "days_since_success": _days(d.last_success, now), "next_backup": d.next_backup,
                "archives": len(archs), "backups": sum(a.backup_count or 0 for a in archs),
                "storage_size": sum(a.size or 0 for a in archs), "original_size": sum(a.original_size or 0 for a in archs),
                "last_backup_size": max((a.last_backup_size or 0 for a in archs), default=0) or None,
                "storage_types": ", ".join(st), "vaults": ", ".join(sorted({vaults[a.vault_id].name or "" for a in archs if a.vault_id in vaults})),
                "encrypted": any(a.encrypted for a in archs) if archs else None, "malware": any(a.malware_found for a in archs) if archs else None,
                "alerts_7d": alerts_by_res.get(d.resource_id, 0), "cyberfit": d.cyberfit, "license": d.license,
                "cpu": hw.get("cpu"), "memory": hw.get("memory"), "disk_size": hw.get("disk_size"), "used_disk": hw.get("used_disk_size"),
                "domain": hw.get("domain")})
    elif level == "archive":
        for a in data["archives"]:
            if not arch_ok(a):
                continue
            v = vaults.get(a.vault_id)
            rows.append({
                "_customer_uuid": a.customer_uuid, "_resource_id": a.resource_id, "customer": cust_name(a.customer_uuid),
                "device": a.resource_name or a.agent_name, "plan": a.plan_name, "archive": a.name, "type": a.type,
                "vault": v.name if v else None, "storage_type": STORAGE_HE.get(v.storage_type, v.storage_type) if v else None,
                "size": a.size, "original_size": a.original_size,
                "ratio": round(100 * (a.size or 0) / a.original_size, 1) if a.original_size else None,
                "backups": a.backup_count, "first_backup": a.first_backup, "last_backup": a.last_backup,
                "days_since_backup": _days(a.last_backup, now), "last_backup_size": a.last_backup_size,
                "encrypted": a.encrypted, "malware": a.malware_found})
    else:
        agg: dict = {}
        for d in data["devices"]:
            if not dev_ok(d) or not d.customer_uuid:
                continue
            g = agg.setdefault(d.customer_uuid, {"devices": 0, "protected": 0, "ok": 0, "warning": 0, "error": 0, "critical": 0,
                                                 "stale": 0, "offline": 0, "oldest_success": None})
            g["devices"] += 1
            g["protected"] += 1 if d.plan_names else 0
            key = "ok" if d.status in ("idle", "ok", "running", "scheduled") else d.status
            if key in g:
                g[key] += 1
            if d.plan_names and stale_days not in (None, "") and (not d.last_success or (now - d.last_success).days >= int(stale_days)):
                g["stale"] += 1
            g["offline"] += 1 if d.online is False else 0
            if d.last_success and (g["oldest_success"] is None or d.last_success < g["oldest_success"]):
                g["oldest_success"] = d.last_success
        arch_by_cust: dict = {}
        for a in data["archives"]:
            if arch_ok(a):
                arch_by_cust.setdefault(a.customer_uuid, []).append(a)
        for uid in set(agg) | set(arch_by_cust):
            if customers and uid not in customers:
                continue
            g = agg.get(uid, {"devices": 0, "protected": 0, "ok": 0, "warning": 0, "error": 0, "critical": 0, "stale": 0, "offline": 0, "oldest_success": None})
            archs = arch_by_cust.get(uid, [])
            t = tenants.get(uid)
            rows.append({"_customer_uuid": uid, "customer": cust_name(uid), "path": t.path if t else None, **g,
                         "ok_pct": round(100 * g["ok"] / g["devices"], 1) if g["devices"] else None,
                         "storage_size": sum(a.size or 0 for a in archs), "cloud_usage": data["usage"].get(uid),
                         "archives": len(archs), "backups": sum(a.backup_count or 0 for a in archs),
                         "last_backup": max((a.last_backup for a in archs if a.last_backup), default=None),
                         "alerts_7d": alerts_by_cust.get(uid, 0), "critical_alerts_7d": crit_by_cust.get(uid, 0)})

    if f.get("only_problems") and level in ("customer", "plan"):
        rows = [r for r in rows if (r.get("critical") or 0) + (r.get("error") or 0) > 0]
    sort = cfg.get("sort") or {}
    by = sort.get("by") if sort.get("by") in COLUMNS[level] else "customer"
    rev = sort.get("dir") == "desc"
    rows.sort(key=lambda r: (r.get(by) is None, r.get(by) if not isinstance(r.get(by), str) else r.get(by).lower()), reverse=rev)
    if (cfg.get("group_by") == "customer") and level != "customer":
        rows.sort(key=lambda r: (r.get("customer") or "").lower())
    columns = [c for c in (cfg.get("columns") or DEFAULT_COLUMNS[level]) if c in COLUMNS[level]] or DEFAULT_COLUMNS[level]
    totals = {}
    for c in columns:
        kind = COLUMNS[level][c][1]
        if kind in ("bytes", "int") and c not in ("cyberfit",):
            totals[c] = sum(r.get(c) or 0 for r in rows)
    return {"level": level, "columns": [{"key": c, "label": COLUMNS[level][c][0], "kind": COLUMNS[level][c][1]} for c in columns],
            "rows": rows, "totals": totals, "count": len(rows), "generated_at": now.isoformat(),
            "group_by": cfg.get("group_by") or "none", "summary": summary(level, rows)}


def summary(level: str, rows: list) -> list:
    """A few headline numbers of the report (cards above the table, first rows of the Excel sheet)."""
    customers = len({r.get("_customer_uuid") for r in rows if r.get("_customer_uuid")})
    out = [{"label": "לקוחות", "value": customers, "kind": "int"}]
    if level == "device":
        bad = sum(1 for r in rows if r.get("_status") in ("critical", "error"))
        warn = sum(1 for r in rows if r.get("_status") == "warning")
        out += [{"label": "מכשירים", "value": len(rows), "kind": "int"},
                {"label": "קריטי / שגיאה", "value": bad, "kind": "int", "tone": "error" if bad else "success"},
                {"label": "אזהרה", "value": warn, "kind": "int", "tone": "warning" if warn else None},
                {"label": "נפח בגיבוי", "value": sum(r.get("storage_size") or 0 for r in rows), "kind": "bytes"}]
    elif level == "archive":
        out += [{"label": "ארכיונים", "value": len(rows), "kind": "int"},
                {"label": "נפח בגיבוי", "value": sum(r.get("size") or 0 for r in rows), "kind": "bytes"},
                {"label": "נפח מקורי", "value": sum(r.get("original_size") or 0 for r in rows), "kind": "bytes"},
                {"label": "נקודות שחזור", "value": sum(r.get("backups") or 0 for r in rows), "kind": "int"}]
    elif level == "customer":
        out += [{"label": "מכשירים", "value": sum(r.get("devices") or 0 for r in rows), "kind": "int"},
                {"label": "קריטי / שגיאה", "value": sum((r.get("critical") or 0) + (r.get("error") or 0) for r in rows), "kind": "int", "tone": "error"},
                {"label": "לקוחות עם בעיות", "value": sum(1 for r in rows if (r.get("critical") or 0) + (r.get("error") or 0)), "kind": "int"},
                {"label": "נפח בגיבוי", "value": sum(r.get("storage_size") or 0 for r in rows), "kind": "bytes"}]
    elif level == "plan":
        out += [{"label": "תוכניות", "value": len({r["plan"] for r in rows}), "kind": "int"},
                {"label": "מכשירים", "value": sum(r.get("devices") or 0 for r in rows), "kind": "int"},
                {"label": "תוכניות עם בעיות", "value": sum(1 for r in rows if r.get("_status") == "critical"), "kind": "int", "tone": "error"},
                {"label": "נפח בגיבוי", "value": sum(r.get("storage_size") or 0 for r in rows), "kind": "bytes"}]
    elif level == "alert":
        out += [{"label": "התראות", "value": len(rows), "kind": "int"},
                {"label": "קריטי / שגיאה", "value": sum(1 for r in rows if r.get("_status") == "critical"), "kind": "int", "tone": "error"},
                {"label": "אזהרה", "value": sum(1 for r in rows if r.get("_status") == "warning"), "kind": "int", "tone": "warning"},
                {"label": "מכשירים", "value": len({r.get("device") for r in rows if r.get("device")}), "kind": "int"}]
    elif level == "usage":
        out += [{"label": "שורות שימוש", "value": len(rows), "kind": "int"},
                {"label": "אחסון בענן (GB)", "value": round(sum(r.get("value") or 0 for r in rows if r.get("usage_name") == "storage"), 1), "kind": "num"},
                {"label": "מעל 90% מהמכסה", "value": sum(1 for r in rows if (r.get("pct") or 0) >= 90), "kind": "int", "tone": "warning"}]
    return out


def _fmt(value: Any, kind: str) -> Any:
    if value is None:
        return ""
    if kind == "dt":
        return value.astimezone(timezone.utc).strftime("%d/%m/%Y %H:%M") if isinstance(value, datetime) else value
    if kind == "bool":
        return "כן" if value else "לא"
    if kind == "bytes":
        return round(value / GB, 2)
    return value     # num / int / days / pct / text


def to_csv(report: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(safe_row([c["label"] + (" (GB)" if c["kind"] == "bytes" else "") for c in report["columns"]]))
    for r in report["rows"]:
        w.writerow(safe_row([_fmt(r.get(c["key"]), c["kind"]) for c in report["columns"]]))
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(report: dict, title: str) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "דוח"
    ws.sheet_view.rightToLeft = True
    ws.append(safe_row([title]))
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(safe_row([f"הופק: {datetime.now().strftime('%d/%m/%Y %H:%M')} · {report['count']} שורות · נתונים מ-Acronis (קריאה בלבד)"]))
    for item in report.get("summary") or []:
        v = item["value"]
        ws.append(safe_row([item["label"], f"{round(v / GB, 1)} GB" if item.get("kind") == "bytes" else v]))
        ws.cell(ws.max_row, 1).font = Font(bold=True)
    ws.append([])
    head = [c["label"] + (" (GB)" if c["kind"] == "bytes" else "") for c in report["columns"]]
    ws.append(safe_row(head))
    hdr_row = ws.max_row
    for cell in ws[hdr_row]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    status_fill = {"critical": "F8CBAD", "error": "F8CBAD", "warning": "FFE699"}
    last_group = None
    for r in report["rows"]:
        if report.get("group_by") == "customer" and report["level"] != "customer" and r.get("customer") != last_group:
            last_group = r.get("customer")
            ws.append(safe_row([last_group]))
            ws.cell(ws.max_row, 1).font = Font(bold=True)
            ws.cell(ws.max_row, 1).fill = PatternFill("solid", fgColor="DDEBF7")
        ws.append(safe_row([_fmt(r.get(c["key"]), c["kind"]) for c in report["columns"]]))
        fill = status_fill.get(r.get("_status"))
        if fill:
            for cell in ws[ws.max_row]:
                cell.fill = PatternFill("solid", fgColor=fill)
    if report["totals"]:
        ws.append(safe_row([("סה\"כ" if i == 0 else _fmt(report["totals"].get(c["key"]), c["kind"]) if c["key"] in report["totals"] else "")
                            for i, c in enumerate(report["columns"])]))
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True)
    for i, c in enumerate(report["columns"], 1):
        ws.column_dimensions[get_column_letter(i)].width = 14 if c["kind"] in ("int", "bytes", "days", "pct", "bool") else 22 if c["kind"] == "dt" else 30
    ws.freeze_panes = ws.cell(hdr_row + 1, 1)
    ws.auto_filter.ref = f"A{hdr_row}:{get_column_letter(len(head))}{ws.max_row}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
