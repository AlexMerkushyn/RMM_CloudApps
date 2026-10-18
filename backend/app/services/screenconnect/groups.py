"""
ScreenConnect groups (CustomProperty1, normalized by parse.group_key) and their portal companies. A group reaches a
company only by a person's choice (sc_group_links) — like an Acronis customer or an M365 tenant; the portal only
suggests: the same name / slug as a company, or a longer name of a group already linked («acme laptops» →
the company of «acme»). The session name (Name) is not used: it matches the customer in 7 % of computers.
Inside a group computers are split by Site (CustomProperty2) and / or Tag (CustomProperty8) — both are listed.
Groups are linked only on the module page («קבוצות וחברות», screenconnect.settings) — owner 2026-10-18.
"""
import re
from collections import Counter, defaultdict
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.screenconnect import ScGroupLink, ScMachine


def _prop(props, i: int) -> str:
    return re.sub(r"\s+", " ", props[i] if props and len(props) > i and props[i] else "").strip()


def site_of(props) -> str:
    """CustomProperty2 — «Site:» in our ScreenConnect (labels in its Script.ashx)."""
    return _prop(props, 1)


def tag_of(props) -> str:
    """CustomProperty8 — the owner's «Tag» (some customers, e.g. one with 77 of 87 computers, are split by it, not by Site)."""
    return _prop(props, 7)


def _flat(s: Optional[str]) -> str:
    return re.sub(r"[^0-9a-z֐-׿]", "", (s or "").lower())


async def summary(db: AsyncSession) -> list[dict]:
    """Every group of the computers still in ScreenConnect: spellings, counts, link, suggestion."""
    rows = (await db.execute(select(ScMachine.group_key, ScMachine.group_raw, ScMachine.status, ScMachine.props)
                             .where(ScMachine.removed_at.is_(None)))).all()
    spell: dict[str, Counter] = defaultdict(Counter)
    sites: dict[str, Counter] = defaultdict(Counter)
    tags: dict[str, Counter] = defaultdict(Counter)
    total, online, nosub = Counter(), Counter(), Counter()
    for key, raw, status, props in rows:
        spell[key][raw or ""] += 1
        total[key] += 1
        online[key] += status == "online"
        sites[key][site_of(props)] += 1
        tags[key][tag_of(props)] += 1
        nosub[key] += not site_of(props) and not tag_of(props)
    links = {l.group_key: l for l in (await db.execute(select(ScGroupLink))).scalars()}
    companies = (await db.execute(select(Company.id, Company.name, Company.slug))).all()
    names = {c.id: c.name for c in companies}
    out = []
    for key in sorted(total, key=lambda k: (-total[k], k)):
        link = links.get(key)
        sug = None if link or not key else suggest(key, companies, links)
        out.append({
            "group_key": key, "label": spell[key].most_common(1)[0][0] if key else "",
            "spellings": [s for s, _ in spell[key].most_common()], "machines": total[key], "online": online[key],
            "company_id": str(link.company_id) if link else None, "company": names.get(link.company_id) if link else None,
            "linked_by": link.linked_by if link else None,
            "sites": [[s, n] for s, n in sites[key].most_common() if s], "tags": [[s, n] for s, n in tags[key].most_common() if s],
            "no_site": nosub[key],
            "suggestion": sug,
        })
    return out


def suggest(key: str, companies: list, links: dict) -> Optional[dict]:
    g = _flat(key)
    if len(g) < 2:
        return None
    names = {c.id: c.name for c in companies}
    best: list[tuple[int, object]] = []
    for c in companies:
        cands = {x for x in (_flat(c.name), _flat(c.slug)) if x}
        if g in cands:
            best.append((100, c.id))
        elif len(g) >= 4 and any(len(x) >= 4 and (g.startswith(x) or x.startswith(g)) for x in cands):
            best.append((60, c.id))
    for other, link in links.items():          # «acme laptops» next to a linked «acme»
        o = _flat(other)
        if len(o) >= 3 and o != g and g.startswith(o):
            best.append((80, link.company_id))
    if not best:
        return None
    top = max(s for s, _ in best)
    ids = {cid for s, cid in best if s == top}
    if len(ids) != 1:
        return None                             # two companies fit equally — no guess
    cid = ids.pop()
    return {"company_id": str(cid), "company": names.get(cid), "score": top}


async def keys_of_company(db: AsyncSession, company_id) -> list[str]:
    return list((await db.execute(select(ScGroupLink.group_key).where(ScGroupLink.company_id == company_id))).scalars())


async def company_names_by_group(db: AsyncSession) -> dict[str, tuple[str, str]]:
    rows = (await db.execute(select(ScGroupLink.group_key, Company.id, Company.name).join(Company, Company.id == ScGroupLink.company_id))).all()
    return {k: (str(cid), name) for k, cid, name in rows}


async def linked_count(db: AsyncSession) -> int:
    return (await db.execute(select(func.count()).select_from(ScGroupLink))).scalar() or 0
