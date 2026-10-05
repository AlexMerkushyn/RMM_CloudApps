"""Test helper: keep the portal's «דף הבית» templates aside while a module runs with the built-in one, then put them back."""
from sqlalchemy import delete, select

from app.models.portfolio_home import PortfolioHomeTemplate
from app.services import portfolio_home as ph


async def swap_in_builtin(db, name: str) -> list:
    saved = [{c.name: getattr(t, c.name) for c in PortfolioHomeTemplate.__table__.columns}
             for t in (await db.execute(select(PortfolioHomeTemplate))).scalars().all()]
    await db.execute(delete(PortfolioHomeTemplate))
    db.add(PortfolioHomeTemplate(name=name, data=ph.as_template(ph.DEFAULT_TEMPLATE), is_default=True, created_by="test"))
    return saved


async def restore(db, saved: list) -> None:
    await db.execute(delete(PortfolioHomeTemplate))
    for row in saved:
        await db.execute(PortfolioHomeTemplate.__table__.insert().values(**row))
    await db.commit()
