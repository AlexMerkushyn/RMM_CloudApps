"""The queue's search finds a ticket by its customer the way «תיק לקוח» finds the customer (owner 2026-12-04: «we look customers up by
a domain or a tag of theirs — the tickets search did not find them»): the company's name, the «דף הבית» data — the same parts as the
portfolio list's search (`frontend/src/components/PortfolioHome/homeUtil.portfolioText`: about, tags, sections' titles / texts /
fields / contacts, general / services_location / used_services) — and the domains linked to the company in «מעקב דומיינים».
Reads only our DB. Keep `portfolio_text` equal to `portfolioText` (tests/test_service_calls.py checks a tag, a field and a domain)."""
from __future__ import annotations

import time
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.domain import Domain

CACHE_S = 60          # the queue reads itself every 20 s with the same search — the companies' texts are taken once a minute
_cache: dict[str, Any] = {"at": 0.0, "rows": []}


def _s(v: Any) -> str:
    return "" if v is None else str(v)


def portfolio_text(pd: Any) -> str:
    """The searchable text of a company's «דף הבית» — the Python twin of homeUtil.portfolioText."""
    if not isinstance(pd, dict):
        return ""
    out: list[str] = [_s(pd.get("about")), *[_s(x) for x in (pd.get("tags") if isinstance(pd.get("tags"), list) else [])]]

    def fields(lst: Any) -> None:
        for x in lst if isinstance(lst, list) else []:
            if isinstance(x, dict):
                out.extend([_s(x.get("label")), _s(x.get("value"))])

    for sec in pd.get("sections") if isinstance(pd.get("sections"), list) else []:
        if not isinstance(sec, dict):
            continue
        out.extend([_s(sec.get("title")), _s(sec.get("text"))])
        fields(sec.get("fields"))
        for c in sec.get("contacts") if isinstance(sec.get("contacts"), list) else []:
            if isinstance(c, dict):
                out.extend(_s(c.get(k)) for k in ("name", "role", "phone", "email", "note"))
    for k in ("general", "services_location", "used_services"):
        fields(pd.get(k))
    return "\n".join(out).lower()


async def _texts(db: AsyncSession) -> list[tuple[UUID, str]]:
    now = time.monotonic()
    if now - _cache["at"] < CACHE_S and _cache["rows"]:
        return _cache["rows"]
    comps = (await db.execute(select(Company.id, Company.name, Company.portfolio_data))).all()
    doms: dict[UUID, list[str]] = {}
    for cid, url in (await db.execute(select(Domain.company_id, Domain.url).where(Domain.company_id.is_not(None)))).all():
        doms.setdefault(cid, []).append(_s(url))
    rows = [(cid, "\n".join([_s(name).lower(), portfolio_text(pd), *[d.lower() for d in doms.get(cid, [])]])) for cid, name, pd in comps]
    _cache.update(at=now, rows=rows)
    return rows


def forget() -> None:
    """Tests change a company and search at once."""
    _cache.update(at=0.0, rows=[])


async def matching(db: AsyncSession, q: str) -> list[UUID]:
    """The companies a «תיק לקוח» search for `q` would list."""
    q = (q or "").strip().lower()
    if not q:
        return []
    return [cid for cid, text in await _texts(db) if q in text]
