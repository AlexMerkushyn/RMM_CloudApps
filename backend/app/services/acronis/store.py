"""Acronis connections (acronis_settings rows), the client built from one (with the request audit), and the request log.
Several connections are allowed (another account / data center); the first one also holds the global sync options."""
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.acronis import AcronisRequest, AcronisSettings
from app.services.acronis.client import AcronisClient, AcronisError
from app.services.mail2priority.settings_store import decrypt


async def get_or_create(db: AsyncSession) -> AcronisSettings:
    """The first connection (global options live on it); created empty when there is none."""
    row = (await db.execute(select(AcronisSettings).order_by(AcronisSettings.id).limit(1))).scalars().first()
    if row is None:
        row = AcronisSettings(name="Acronis", options={})
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


async def connections(db: AsyncSession) -> list[AcronisSettings]:
    return list((await db.execute(select(AcronisSettings).order_by(AcronisSettings.id))).scalars().all())


async def get_connection(db: AsyncSession, cid: Optional[int]) -> Optional[AcronisSettings]:
    if cid:
        return await db.get(AcronisSettings, cid)
    return await get_or_create(db)


def _audit(source: str, user_name: Optional[str], connection_id: Optional[int]):
    async def write(entry: dict):
        from app.db.session import AsyncSessionLocal
        async with AsyncSessionLocal() as db:
            db.add(AcronisRequest(source=source, user_name=user_name, connection_id=connection_id, **entry))
            await db.commit()
    return write


def build_client(row: AcronisSettings, source: str, user_name: Optional[str] = None,
                 base_url: Optional[str] = None, client_id: Optional[str] = None, secret: Optional[str] = None) -> AcronisClient:
    secret = secret or decrypt(row.client_secret_enc)
    if not (base_url or row.datacenter_url) or not (client_id or row.client_id) or not secret:
        raise AcronisError(f"החיבור «{row.name or 'Acronis'}» לא הוגדר (כתובת מרכז נתונים, Client ID ו-secret)")
    return AcronisClient(base_url or row.datacenter_url, client_id or row.client_id, secret, on_request=_audit(source, user_name, row.id))
