"""
Auto-fill of a company's «דף הבית» (companies.portfolio_data, docs/PORTFOLIO_HOME.md § Автозаполнение) from what the
integrations already know — Microsoft 365 (m365_tenants: organization, domains, licenses) and the local Active Directory
(ad_sync_sources.environment: domain, DCs, sites, servers, the network of the pushing server, its public IP).

Rules (owner's request 2026-10-08 — fill the page as much as possible without manual work, never lose what a person typed):
- a fact goes into the field with its label: first in its section, for the template's sections also in any other section
  (a person may have moved it); a missing field / section is created;
- a field is written only while it is empty or still holds what the auto-fill wrote last time (`page.auto[field_id]`);
  a value a person changed is never touched again;
- several sources of one field (the domains of Microsoft 365 and of AD) are merged without duplicates;
- an empty fact never erases; written only through `portfolio_home.normalize`.
Automatic runs: after a Microsoft 365 sync and after an AD push (option `fill_home` of each, on by default); the button
«מילוי אוטומטי» on the page runs every source at once (POST /portfolio-home/{id}/autofill). The demo tenant never fills.
"""
import ipaddress
import re
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.services import portfolio_home as ph

M365, AD = "Microsoft 365", "Active Directory"
SOURCE_LABEL = {"m365": M365, "ad": AD}
OWN_SECTIONS = {M365: "half", AD: "half"}          # sections of the auto-fill itself (created when missing)
TEMPLATE_SECTIONS = {ph._n(s["title"]) for s in ph.DEFAULT_TEMPLATE["sections"]}
DOMAIN_LEVEL = {0: "Windows 2000", 1: "Windows Server 2003 interim", 2: "Windows Server 2003", 3: "Windows Server 2008",
                4: "Windows Server 2008 R2", 5: "Windows Server 2012", 6: "Windows Server 2012 R2", 7: "Windows Server 2016",
                10: "Windows Server 2025"}
MAIL_SKU = re.compile(r"EXCHANGE|ENTERPRISEPACK|STANDARDPACK|O365_BUSINESS_(ESSENTIALS|PREMIUM)|SPB|SPE_|M365|O365_|DESKLESSPACK", re.I)
MAX_LINES = 40
SERVICE_ADMIN = re.compile(r"Directory Synchronization|^Sync_|^MSOL_|^AAD_", re.I)


def _lines(items: Iterable[str], limit: int = MAX_LINES) -> str:
    items = [i for i in items if i]
    more = len(items) - limit
    return "\n".join(items[:limit] + ([f"… ועוד {more}"] if more > 0 else []))


def _join(items: Iterable[str], limit: int = 30) -> str:
    out: list = []
    for i in items:
        i = str(i or "").strip()
        if i and i.lower() not in (x.lower() for x in out):
            out.append(i)
    more = len(out) - limit
    return ", ".join(out[:limit]) + (f" ועוד {more}" if more > 0 else "")


def _date(v: Any) -> str:
    if not v:
        return ""
    try:
        d = v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d.strftime("%d/%m/%Y")
    except ValueError:
        return ""


# ---------------------------------------------------------------- Microsoft 365

async def _tenant_facts(db: AsyncSession, t) -> dict:
    """What one account says about the company (the pieces facts_m365 puts together)."""
    from app.models.m365 import M365Sku, M365User
    org = t.organization or {}
    summary = t.summary or {}
    domains = [d for d in (t.domains or []) if d]
    skus = (await db.execute(select(M365Sku).where(M365Sku.tenant_ref == t.id))).scalars().all()
    paid = sorted((x for x in skus if not x.free and (x.enabled_units or x.consumed_units)), key=lambda x: -(x.enabled_units or 0))
    users = (await db.execute(select(M365User).where(M365User.tenant_ref == t.id, M365User.deleted_at.is_(None)))).scalars().all()
    renewal = str(summary.get("next_renewal") or "")[:10]
    sec = t.security or {}
    on_prem = org.get("on_prem_sync")
    return {
        "name": t.label or t.display_name or "", "domains": domains,
        "custom": [d for d in domains if not d.lower().endswith(".onmicrosoft.com")],
        "initial": [d for d in domains if d.lower().endswith(".onmicrosoft.com") and ".mail." not in d.lower()],
        "licences": [f"{x.name or x.part_number}: {x.consumed_units}/{x.enabled_units}" for x in paid],
        "users": summary.get("enabled") or 0,
        "admins": sorted({u.display_name or u.upn for u in users if u.admin_roles and u.enabled and (u.display_name or u.upn)
                          and u.kind != "service" and not SERVICE_ADMIN.search(u.display_name or u.upn or "")}),
        "renewal": renewal if renewal >= datetime.now(timezone.utc).date().isoformat() else "",
        "address": _join([org.get("street"), " ".join(x for x in (org.get("city"), org.get("postal_code")) if x), org.get("state"),
                          org.get("country") if (org.get("country") or "").upper() != "IL" else ""]),
        "phone": (org.get("phones") or [""])[0],
        "security": ("Security defaults פעיל" if sec.get("security_defaults") else
                     f"גישה מותנית: {len(sec.get('ca_policies') or [])} מדיניות" + (" (MFA לכולם)" if sec.get("ca_mfa_all") else "")
                     if sec.get("ca_policies") else "ללא Security defaults / גישה מותנית" if sec.get("security_defaults") is False else ""),
        "mail": "Microsoft 365 (Exchange Online)" if any(MAIL_SKU.search(x.part_number or "") and x.consumed_units for x in paid)
        or any((u.mailbox or {}).get("quota") for u in users) else "",
        "on_prem": "" if on_prem is None else
        ("כן" + (f" (אחרון {_date(org.get('on_prem_last_sync'))})" if org.get("on_prem_last_sync") else "")) if on_prem else "לא",
        "tech_mail": (org.get("technical_mails") or [""])[0], "display": t.display_name or "", "default_domain": t.default_domain or "",
        "tenant_id": t.tenant_id or "",
    }


async def facts_m365(db: AsyncSession, company_id) -> list[tuple]:
    """The page's values from ALL the company's real Microsoft 365 accounts (owner 2026-10-30): one account — as before; several —
    the address / phone / mail of the first that has them, the domains, admins and users of all, the per-account lines (name, licences,
    security, AD sync) prefixed with the account's name, the nearest renewal."""
    from app.models.m365 import M365Tenant
    ts = [t for t in (await db.execute(select(M365Tenant).where(M365Tenant.company_id == company_id, M365Tenant.mode != "demo")
                                       .order_by(M365Tenant.id))).scalars().all() if t.domains or t.display_name]
    if not ts:
        return []
    fs = [await _tenant_facts(db, t) for t in ts]
    many = len(fs) > 1
    uniq = lambda key: list(dict.fromkeys(d for f in fs for d in f[key]))      # noqa: E731
    first = lambda key: next((f[key] for f in fs if f[key]), "")               # noqa: E731
    licences = _lines(l for f in fs for l in ([f"{f['name'] or f['tenant_id']} — {x}" for x in f["licences"]] if many else f["licences"]))
    users = sum(f["users"] for f in fs)
    renewals = [f["renewal"] for f in fs if f["renewal"]]
    domains, custom, initial = uniq("domains"), uniq("custom"), uniq("initial")
    return [
        ("מידע כללי", "כתובת", "text", first("address")),
        ("מידע כללי", "טלפון", "phone", first("phone")),
        ("מיקום שירותים", "דומיין", "text", _join(custom or initial)),
        ("מיקום שירותים", "דואר", "text", first("mail")),
        ("שירותים בשימוש", "Microsoft 365", "yesno", "כן"),
        (M365, "שם הארגון", "text", _join([f["display"] for f in fs if f["display"]]) if many else fs[0]["display"]),
        (M365, "דומיין ראשי", "text", _join([f["default_domain"] for f in fs if f["default_domain"]]) if many else fs[0]["default_domain"]),
        (M365, "דומיינים", "text", _join(domains)),
        (M365, "Tenant ID", "text", _join([f["tenant_id"] for f in fs]) if many else fs[0]["tenant_id"]),
        (M365, "רישיונות", "multiline", licences),
        (M365, "משתמשים פעילים", "number", str(users or "")),
        (M365, "מנהלי מערכת", "multiline", _lines(uniq("admins"), 15)),
        (M365, "אבטחה", "text", _join([f"{f['name'] or f['tenant_id']}: {f['security']}" for f in fs if f["security"]]) if many else fs[0]["security"]),
        (M365, "סנכרון מ-AD מקומי", "text", _join([f"{f['name'] or f['tenant_id']}: {f['on_prem']}" for f in fs if f["on_prem"]]) if many else fs[0]["on_prem"]),
        (M365, "מייל להתראות טכניות", "email", first("tech_mail")),
        (M365, "חידוש קרוב", "date", min(renewals) if renewals else ""),
    ]


def clean_org(org: dict) -> dict:
    """The /organization fields the page uses (m365_tenants.organization)."""
    s = lambda v, n=255: str(v).strip()[:n] if v else ""
    return {"street": s(org.get("street")), "city": s(org.get("city")), "state": s(org.get("state")),
            "postal_code": s(org.get("postalCode"), 20), "country": s(org.get("countryLetterCode"), 4),
            "phones": [s(p, 60) for p in (org.get("businessPhones") or [])[:5] if p],
            "technical_mails": [s(m) for m in (org.get("technicalNotificationMails") or [])[:5] if m],
            "on_prem_sync": org.get("onPremisesSyncEnabled") if isinstance(org.get("onPremisesSyncEnabled"), bool) else None,
            "on_prem_last_sync": s(org.get("onPremisesLastSyncDateTime"), 40), "created": s(org.get("createdDateTime"), 40)}


# ---------------------------------------------------------------- Active Directory

def _public(ip: Optional[str]) -> str:
    try:
        return ip if ip and ipaddress.ip_address(ip).is_global else ""
    except ValueError:
        return ""


def _cidr(ip: str, mask: str) -> str:
    try:
        return str(ipaddress.ip_interface(f"{ip}/{mask}").network)
    except ValueError:
        return ""


def _v4(items: Any) -> list:
    out = []
    for x in items or []:
        try:
            if ipaddress.ip_address(str(x)).version == 4:
                out.append(str(x))
        except ValueError:
            pass
    return out


async def facts_ad(db: AsyncSession, company_id) -> list[tuple]:
    from app.models.ad_sync import AdSyncSource, AdUser
    src = await db.get(AdSyncSource, company_id)
    if src is None or not src.last_push_at:
        return []
    e = src.environment or {}
    dom = e.get("domain") or {}
    net = e.get("network") or []
    nets, gws, dns = [], [], []
    for n in net:
        ips, masks = n.get("ip") or [], n.get("mask") or []
        nets += [_cidr(i, m) for i, m in zip(ips, masks) if ":" not in i]
        gws += _v4(n.get("gateway"))
        dns += _v4(n.get("dns"))
    subnets = e.get("subnets") or []
    dcs = e.get("dcs") or []
    servers = e.get("servers") or []
    host = e.get("host") or {}
    dhcp = e.get("dhcp_servers") or []
    if not dhcp:
        dhcp = [n.get("dhcp_server") for n in net if n.get("dhcp") and n.get("dhcp_server")]
    exchange = e.get("exchange") or {}
    pol = e.get("password_policy") or {}
    users = (await db.execute(select(AdUser.sam, AdUser.enabled).where(AdUser.company_id == company_id, AdUser.deleted_at.is_(None)))).all()
    entra = any((s or "").lower().startswith(("msol_", "aad_", "sync_")) for s, _ in users)
    level = dom.get("domain_level")
    stations = e.get("workstations") or {}
    ex_text = _join([exchange.get("organization")] + [f"{x.get('name')} ({x.get('version')})" if x.get("version") else x.get("name")
                                                      for x in exchange.get("servers") or []]) if exchange else ""
    host_text = _join([host.get("name"), host.get("os"), " ".join(x for x in (host.get("manufacturer"), host.get("model")) if x)])
    policy = "" if not pol else _join([f"אורך מינימלי {pol['min_length']}" if pol.get("min_length") is not None else "",
                                       "מורכבות" if pol.get("complexity") else "",
                                       f"תוקף {pol['max_age_days']} ימים" if pol.get("max_age_days") else "ללא תפוגה" if pol.get("max_age_days") == 0 else "",
                                       f"נעילה אחרי {pol['lockout']} ניסיונות" if pol.get("lockout") else "ללא נעילה" if pol.get("lockout") == 0 else ""])
    return [
        ("רשת ואינטרנט", "כתובת IP חיצונית", "ip", _public(src.last_ip)),
        ("רשת ואינטרנט", "רשת פנימית", "text", _join(nets + [s.get("name") for s in subnets])),
        ("רשת ואינטרנט", "Default Gateway", "ip", _join(gws)),
        ("רשת ואינטרנט", "שרתי DNS", "text", _join(dns)),
        ("רשת ואינטרנט", "DHCP", "text", _join(dhcp)),
        ("מיקום שירותים", "דומיין", "text", dom.get("name") or src.last_domain or ""),
        ("מיקום שירותים", "שרתים", "text", _join([s.get("name") for s in servers], 15)),
        ("מיקום שירותים", "דואר", "text", "Exchange מקומי" if exchange else ""),
        (AD, "דומיין", "text", dom.get("name") or src.last_domain or ""),
        (AD, "NetBIOS", "text", dom.get("netbios") or ""),
        (AD, "Forest", "text", dom.get("forest") or ""),
        (AD, "רמת תפקוד", "text", DOMAIN_LEVEL.get(int(level), str(level)) if str(level or "").isdigit() else ""),
        (AD, "סיומות UPN", "text", _join(dom.get("upn_suffixes") or [])),
        (AD, "בקרי תחום", "multiline", _lines(" — ".join(x for x in (d.get("name"), d.get("ip"), d.get("os"), d.get("site"),
                                                                     "PDC" if d.get("pdc") else "", "GC" if d.get("gc") else "") if x) for d in dcs)),
        (AD, "אתרים ותתי-רשתות", "multiline", _lines(" — ".join(x for x in (s.get("name"), s.get("site"), s.get("location")) if x) for s in subnets)),
        (AD, "שרתים", "multiline", _lines(" — ".join(x for x in (s.get("name"), s.get("os"), "" if s.get("enabled", True) else "מושבת") if x) for s in servers)),
        (AD, "תחנות עבודה", "multiline", _lines(f"{os_}: {n}" for os_, n in sorted(stations.items(), key=lambda x: -x[1]))),
        (AD, "משתמשים פעילים", "number", str(sum(1 for _, en in users if en)) if users else ""),
        (AD, "מדיניות סיסמאות", "text", policy),
        (AD, "Entra Connect (סנכרון ל-365)", "yesno", "כן" if entra else ""),
        (AD, "Exchange מקומי", "text", ex_text),
        (AD, "שרת הסנכרון", "text", host_text),
    ]


def _str(v: Any, n: int = 255) -> str:
    return str(v).strip()[:n] if v is not None and not isinstance(v, (dict, list)) else ""


def _strs(v: Any, n: int = 20, size: int = 255) -> list:
    return [s for s in (_str(x, size) for x in (v if isinstance(v, list) else [v] if v else [])[:n]) if s]


def clean_env(raw: Any) -> Optional[dict]:
    """The «environment» block of an AD push (script.py) → what is stored; unknown keys are dropped, sizes capped."""
    if not isinstance(raw, dict):
        return None
    d = raw.get("domain") if isinstance(raw.get("domain"), dict) else {}
    lst = lambda k, n: [x for x in (raw.get(k) or [])[:n] if isinstance(x, dict)] if isinstance(raw.get(k), list) else []
    host = raw.get("host") if isinstance(raw.get("host"), dict) else {}
    ex = raw.get("exchange") if isinstance(raw.get("exchange"), dict) else None
    pol = raw.get("password_policy") if isinstance(raw.get("password_policy"), dict) else {}
    ws = raw.get("workstations") if isinstance(raw.get("workstations"), dict) else {}

    def num(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return None
    return {
        "domain": {"name": _str(d.get("name")), "netbios": _str(d.get("netbios"), 32), "forest": _str(d.get("forest")),
                   "domain_level": _str(d.get("domain_level"), 4), "forest_level": _str(d.get("forest_level"), 4),
                   "upn_suffixes": _strs(d.get("upn_suffixes"), 30)},
        "dcs": [{"name": _str(x.get("name")), "ip": _str(x.get("ip"), 64), "os": _str(x.get("os")), "site": _str(x.get("site")),
                 "gc": bool(x.get("gc")), "pdc": bool(x.get("pdc"))} for x in lst("dcs", 50)],
        "subnets": [{"name": _str(x.get("name"), 64), "site": _str(x.get("site")), "location": _str(x.get("location"))} for x in lst("subnets", 200)],
        "servers": [{"name": _str(x.get("name")), "os": _str(x.get("os")), "enabled": x.get("enabled") is not False} for x in lst("servers", 300)],
        "workstations": {_str(k, 120): n for k, v in list(ws.items())[:60] if (n := num(v)) is not None and _str(k, 120)},
        "dhcp_servers": _strs(raw.get("dhcp_servers"), 20),
        "exchange": None if not ex else {"organization": _str(ex.get("organization")),
                                         "servers": [{"name": _str(x.get("name")), "version": _str(x.get("version"), 80)}
                                                     for x in (ex.get("servers") or [])[:20] if isinstance(x, dict)]},
        "password_policy": {k: num(pol.get(k)) for k in ("min_length", "max_age_days", "lockout", "history")} | {"complexity": bool(pol.get("complexity"))} if pol else {},
        "network": [{"name": _str(x.get("name")), "ip": _strs(x.get("ip"), 10, 64), "mask": _strs(x.get("mask"), 10, 64),
                     "gateway": _strs(x.get("gateway"), 5, 64), "dns": _strs(x.get("dns"), 8, 64), "dhcp": bool(x.get("dhcp")),
                     "dhcp_server": _str(x.get("dhcp_server"), 64), "mac": _str(x.get("mac"), 32)} for x in lst("network", 10)],
        "host": {"name": _str(host.get("name")), "os": _str(host.get("os")), "manufacturer": _str(host.get("manufacturer")),
                 "model": _str(host.get("model")), "memory_gb": num(host.get("memory_gb"))},
    }


# ---------------------------------------------------------------- writing

def _find(page: dict, section: str, label: str) -> tuple[Optional[dict], Optional[dict]]:
    secs = [s for s in page["sections"] if s["kind"] == "fields"]
    own = next((s for s in secs if ph._n(s["title"]) == ph._n(section)), None)
    if own:
        f = next((f for f in own["fields"] if ph._n(f["label"]) == ph._n(label)), None)
        if f:
            return own, f
    if ph._n(section) in TEMPLATE_SECTIONS:      # a template field a person moved to another section
        for s in secs:
            if s["title"] in OWN_SECTIONS:
                continue
            f = next((f for f in s["fields"] if ph._n(f["label"]) == ph._n(label)), None)
            if f:
                return s, f
    return own, None


def apply(page: Any, source: str, facts: list[tuple], now: Optional[datetime] = None) -> tuple[dict, dict]:
    """Writes the facts of one source into a page (rules in the module doc). Returns (page, {"filled", "updated", "kept"})."""
    page = ph.normalize(page)
    auto = page["auto"]
    at = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    stats = {"filled": 0, "updated": 0, "kept": 0}
    for section, label, type_, value in facts:
        value = str(value or "").strip()
        sec, f = _find(page, section, label)
        if f is None:
            if not value:
                continue
            if sec is None:
                sec = {"id": ph._id(), "title": section, "kind": "fields", "width": OWN_SECTIONS.get(section, "third"), "fields": []}
                page["sections"].append(sec)
            f = {"id": ph._id(), "label": label, "value": "", "type": type_}
            sec["fields"].append(f)
        rec = auto.get(f["id"])
        if f["value"] and (rec is None or f["value"] != rec["value"]):
            if value and value != f["value"]:
                stats["kept"] += 1               # a person's value — never overwritten
            continue
        by = dict(rec["by"]) if rec else {}
        if value:
            by[source] = value
        else:
            by.pop(source, None)
        parts = [by[k] for k in ph.AUTO_SOURCES if by.get(k)]
        new = "\n".join(parts) if type_ == "multiline" or f["type"] == "multiline" else (
            parts[0] if type_ in ("yesno", "number", "date") else _join(p for x in parts for p in x.split(", ")))
        if not f["value"] and not new:
            continue
        if new != f["value"]:
            stats["updated" if f["value"] else "filled"] += 1
            if not f["value"] and f["type"] == "text" and type_ != "text":
                f["type"] = type_
            f["value"] = new
        auto[f["id"]] = {"by": by, "value": new, "at": at}
    return ph.normalize(page), stats


async def sources(db: AsyncSession, company_id) -> list[str]:
    """The sources that can fill the page of a company now (for the «מילוי אוטומטי» button)."""
    from app.models.ad_sync import AdSyncSource
    from app.models.m365 import M365Tenant
    out = []
    rows = (await db.execute(select(M365Tenant.domains, M365Tenant.display_name).where(M365Tenant.company_id == company_id, M365Tenant.mode != "demo"))).all()
    if any(r.domains or r.display_name for r in rows):
        out.append("m365")
    if (await db.execute(select(AdSyncSource.company_id).where(AdSyncSource.company_id == company_id, AdSyncSource.last_push_at.isnot(None)))).first():
        out.append("ad")
    return out


async def run(db: AsyncSession, company: Company, sources: Iterable[str] = ("m365", "ad")) -> dict:
    """Fills the page of a company from the given sources (the caller commits). An empty page starts from the default template."""
    from app.routers.portfolio_home import default_template
    page = ph.from_template((await default_template(db))[1]) if ph.is_empty(company.portfolio_data) else company.portfolio_data
    total = {"filled": 0, "updated": 0, "kept": 0, "sources": []}
    for src in sources:
        facts = await (facts_m365 if src == "m365" else facts_ad)(db, company.id)
        if not facts:
            continue
        page, st = apply(page, src, facts)
        total["sources"].append(src)
        for k in ("filled", "updated", "kept"):
            total[k] += st[k]
    if total["sources"]:
        company.portfolio_data = page
    return total

