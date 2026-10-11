"""
Which customer a monitored domain belongs to (docs/PROJECT_STATE.md §5.7 «שיוך לחברה», owner 2026-10-11): the portal
SUGGESTS, a person confirms (one domain or «אישור כל ההצעות הבטוחות»). Never links by itself.

Evidence, strongest first:
  m365      the domain (or its zone) is a verified domain of the company's Microsoft 365 tenant   → high
  employees ≥ 2 of the company's employees have e-mail addresses @ the zone                     → high (≥ 5) / medium
  owner     the registrant in WHOIS looks like the company's name                               → low
Only our own tables are read (m365_tenants.domains, employees.email, companies.name, domains.registrant_name).
"""
import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.domain import Domain
from app.services.domain_intel.common import registrable_domain

STOP = {"ltd", "inc", "llc", "co", "company", "the", "group", "בעמ", "בע\"מ", "בע'מ", "בעמ.", "limited", "il", "and", "of"}
CONF_ORDER = {"high": 0, "medium": 1, "low": 2}


def _words(name: str) -> set[str]:
    n = re.sub(r"[^\w֐-׿ ]+", " ", (name or "").lower())
    return {w for w in n.split() if len(w) > 1 and w not in STOP}


def _alike(a: str, b: str) -> bool:
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return False
    common = wa & wb
    return bool(common) and len(common) / min(len(wa), len(wb)) >= 0.6


async def evidence(db: AsyncSession) -> tuple[dict, dict, list]:
    """zone → [(company_id, reason, confidence)] from M365 and e-mails; and the companies."""
    from app.models.employee import Employee
    from app.models.m365 import M365Tenant
    by_zone: dict[str, list] = {}
    companies = (await db.execute(select(Company).where(Company.is_active.isnot(False)))).scalars().all()
    names = {c.id: c.name for c in companies}
    for t in (await db.execute(select(M365Tenant))).scalars().all():
        if not t.company_id or t.company_id not in names:
            continue
        for d in t.domains or []:
            d = str(d).lower()
            if d.endswith(".onmicrosoft.com"):
                continue
            by_zone.setdefault(registrable_domain(d), []).append((t.company_id, f"דומיין מאומת ב-Microsoft 365 של {names[t.company_id]}", "high"))
    counts: Counter = Counter()
    for cid, email in (await db.execute(select(Employee.company_id, Employee.email).where(Employee.email.like("%@%")))).all():
        zone = registrable_domain(email.rsplit("@", 1)[1].strip().lower())
        counts[(zone, cid)] += 1
    for (zone, cid), n in counts.items():
        if n >= 2 and cid in names:
            by_zone.setdefault(zone, []).append((cid, f"{n} עובדים של {names[cid]} עם כתובת @{zone}", "high" if n >= 5 else "medium"))
    return by_zone, names, companies


def suggest_one(d: Domain, by_zone: dict, companies: list) -> dict | None:
    zone = registrable_domain(d.url)
    cands = list(by_zone.get(zone) or [])
    if not cands and d.registrant_name:
        for c in companies:
            if _alike(d.registrant_name, c.name):
                cands.append((c.id, f"שם הבעלים ברישום («{d.registrant_name}») דומה לשם החברה", "low"))
    if not cands:
        return None
    by_company: dict = {}
    for cid, reason, conf in cands:
        cur = by_company.setdefault(cid, {"reasons": [], "confidence": conf})
        cur["reasons"].append(reason)
        if CONF_ORDER[conf] < CONF_ORDER[cur["confidence"]]:
            cur["confidence"] = conf
    best = sorted(by_company.items(), key=lambda kv: (CONF_ORDER[kv[1]["confidence"]], -len(kv[1]["reasons"])))
    cid, info = best[0]
    conflict = len(best) > 1 and best[1][1]["confidence"] == info["confidence"]
    return {"company_id": str(cid), "reason": " · ".join(info["reasons"]), "confidence": "low" if conflict else info["confidence"],
            "others": [str(c) for c, _ in best[1:4]]}


async def refresh(db: AsyncSession) -> int:
    """company_suggestion of every domain that has no company yet (and was not dismissed)."""
    by_zone, names, companies = await evidence(db)
    n = 0
    for d in (await db.execute(select(Domain).where(Domain.company_id.is_(None)))).scalars().all():
        if (d.company_suggestion or {}).get("dismissed"):
            continue
        s = suggest_one(d, by_zone, companies)
        if s:
            s["company"] = names.get(__import__("uuid").UUID(s["company_id"]))
            n += 1
        d.company_suggestion = s
    await db.commit()
    return n
