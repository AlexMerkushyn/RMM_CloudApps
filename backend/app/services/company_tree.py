"""The parent chain of a company (`companies.parent_id`): a child company sees what its main company has.

Owner 2026-11-26: every «נהלי עבודה» procedure of the main company is shown in its child companies too (read-only there — it is
edited only in its own company). `routers/companies._check_parent` refuses cycles; the walk here is still cycle-safe and bounded.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company

MAX_DEPTH = 10


async def ancestors(db: AsyncSession, company_id: UUID) -> list[Company]:
    """The company's parent, its parent's parent, … (nearest first; the company itself is not included)."""
    out: list[Company] = []
    seen = {company_id}
    pid = (await db.execute(select(Company.parent_id).where(Company.id == company_id))).scalar()
    while pid and pid not in seen and len(out) < MAX_DEPTH:
        seen.add(pid)
        c = await db.get(Company, pid)
        if not c:
            break
        out.append(c)
        pid = c.parent_id
    return out


async def with_ancestors(db: AsyncSession, company_id: UUID) -> list[UUID]:
    """[the company, its parent, …] — the companies whose procedures the company sees."""
    return [company_id, *[c.id for c in await ancestors(db, company_id)]]
