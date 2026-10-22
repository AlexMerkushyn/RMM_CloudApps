"""
The domains of the companies' «בית» pages join «מעקב דומיינים» by themselves (owner 2026-10-22, docs/PROJECT_STATE.md §5.7).

Where from: every field of a page whose label speaks of a domain («דומיין», «דומיין ראשי», «דומיינים», «… domain») — filled
by hand or by the auto-fill from Microsoft 365 / AD (services/home_autofill.py) — and every «url» field (the web site).
Each name becomes its registrable domain (mail.x.co.il → x.co.il); a name without a public suffix (corp.local, a host
name) is never added. Not added either: what `domain_settings.auto_exclude` lists («x.y» = it and its subdomains,
«.x» = every name ending so; defaults onmicrosoft.com, .localhost, .inc, .local) — a domain a person deletes from the
monitoring after it was added here joins that list, so it does not come back — and everything while `auto_add` is off.

A new domain is linked to the company whose page lists it (only one company — when several pages list it, it stays
for a person, like any other suggestion), marked `domains.auto_added` and scanned. The bell («מעקב דומיינים») says what
was added in the last 7 days. Runs in Celery (`home_domains_sync`: hourly and right after a page is saved).
"""
import re
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.domain import Domain
from app.models.domain_settings import DEFAULT_AUTO_EXCLUDE
from app.services import portfolio_home as ph
from app.services.domain_intel.common import InvalidDomain, _extract, normalize_domain, registrable_domain

FIELD_HINT = re.compile(r"דומיי|domain", re.I)          # דומיין / דומיינים (final ן vs נ)
TOKEN = re.compile(r"(?:https?://)?(?:[a-z0-9֐-׿](?:[a-z0-9֐-׿-]{0,61}[a-z0-9֐-׿])?\.)+[a-z֐-׿][a-z0-9֐-׿-]{1,62}(?:/\S*)?", re.I)
NOTICE_DAYS = 7


def excluded(domain: str, rules) -> bool:
    d = domain.lower()
    for r in rules or []:
        r = str(r).strip().lower()
        if not r:
            continue
        if r.startswith("."):
            if d.endswith(r) or d == r[1:]:
                return True
        elif d == r or d.endswith("." + r):
            return True
    return False


def page_domains(data) -> list[tuple[str, str]]:
    """[(registrable domain, field label)] of one page, in page order, without duplicates."""
    out: dict[str, str] = {}
    for s in ph.normalize(data)["sections"]:
        if s["kind"] != "fields":
            continue
        for f in s["fields"]:
            if not f.get("value") or not (f.get("type") == "url" or FIELD_HINT.search(f.get("label") or "")):
                continue
            for raw in TOKEN.findall(f["value"]):
                try:
                    host = normalize_domain(raw)
                except InvalidDomain:
                    continue
                if not _extract(host).suffix:            # corp.local, a server name — not on the Internet
                    continue
                out.setdefault(registrable_domain(host), f.get("label") or "")
    return list(out.items())


async def run(db: AsyncSession, scan: bool = True, only: Optional[list] = None) -> dict:
    """Adds what is missing; returns {added: [{url, company}], skipped: n}. `only` = these companies (the tests)."""
    from app.services import domain_service as svc
    st = await svc.get_settings(db)
    if st is not None and not st.auto_add:
        return {"added": [], "off": True}
    rules = list(st.auto_exclude if st is not None and st.auto_exclude is not None else DEFAULT_AUTO_EXCLUDE)
    existing = set((await db.execute(select(Domain.url))).scalars())
    where: dict[str, list] = {}
    q = select(Company).where(Company.is_active.isnot(False), Company.portfolio_data.isnot(None))
    if only is not None:
        q = q.where(Company.id.in_(only))
    for c in (await db.execute(q)).scalars():
        for dom, label in page_domains(c.portfolio_data):
            where.setdefault(dom, []).append((c, label))
    now = datetime.now(timezone.utc)
    added, skipped = [], 0
    for dom, hits in where.items():
        if dom in existing or excluded(dom, rules):
            skipped += 1
            continue
        companies = {c.id: (c, label) for c, label in hits}
        one = next(iter(companies.values())) if len(companies) == 1 else None
        d = Domain(url=dom, last_check_status="pending", company_id=one[0].id if one else None,
                   auto_added={"at": now.isoformat(), "company_id": str(one[0].id) if one else None,
                               "company": one[0].name if one else ", ".join(c.name for c, _ in companies.values())[:250],
                               "field": one[1] if one else ""})
        db.add(d)
        added.append(d)
    await db.commit()
    if scan:
        from app.tasks.domain_tasks import queue_scan
        for d in added:
            queue_scan(str(d.id))
    return {"added": [{"url": d.url, "company": (d.auto_added or {}).get("company")} for d in added], "skipped": skipped}


def queue() -> None:
    """Right after a «בית» page / the settings changed — never from the tests (conftest)."""
    try:
        from app.tasks.domain_tasks import home_domains_sync
        home_domains_sync.delay()
    except Exception:
        pass


async def remember_deleted(db: AsyncSession, d: Domain) -> None:
    """A domain added here and then deleted by a person joins auto_exclude — it does not come back by itself."""
    if not d.auto_added:
        return
    from app.services import domain_service as svc
    st = await svc.get_settings(db, create=True)
    rules = list(st.auto_exclude if st.auto_exclude is not None else DEFAULT_AUTO_EXCLUDE)
    if not excluded(d.url, rules):
        st.auto_exclude = rules + [d.url]


async def notice(db: AsyncSession) -> Optional[dict]:
    """The bell item: what was added in the last NOTICE_DAYS days."""
    rows = [d for d in (await db.execute(select(Domain).where(Domain.auto_added.isnot(None)))).scalars()
            if (d.auto_added or {}).get("at", "") >= _days_ago(NOTICE_DAYS)]
    if not rows:
        return None
    rows.sort(key=lambda d: d.auto_added["at"], reverse=True)
    names = ", ".join(d.url for d in rows[:4]) + (f" ועוד {len(rows) - 4}" if len(rows) > 4 else "")
    return {"key": f"dom-auto:{rows[0].auto_added['at']}:{len(rows)}", "kind": "domains", "severity": "warn",
            "title": f"{len(rows)} דומיינים נוספו למעקב מדפי הבית" if len(rows) > 1 else f"דומיין נוסף למעקב: {rows[0].url}",
            "text": names if len(rows) > 1 else f"מדף הבית של {rows[0].auto_added.get('company') or '—'}",
            "link": "/domains", "at": rows[0].auto_added["at"]}


def _days_ago(n: int) -> str:
    from datetime import timedelta
    return (datetime.now(timezone.utc) - timedelta(days=n)).isoformat()
