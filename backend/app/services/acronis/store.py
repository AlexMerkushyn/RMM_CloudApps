"""acronis_settings row, the client built from it (with the request audit), and the request log."""
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.acronis import AcronisRequest, AcronisSettings
from app.services.acronis.client import AcronisClient, AcronisError
from app.services.mail2priority.settings_store import decrypt


async def get_or_create(db: AsyncSession) -> AcronisSettings:
    row = await db.get(AcronisSettings, 1)
    if row is None:
        row = AcronisSettings(id=1, options={})
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


def _audit(source: str, user_name: Optional[str]):
    async def write(entry: dict):
        from app.db.session import AsyncSessionLocal
        async with AsyncSessionLocal() as db:
            db.add(AcronisRequest(source=source, user_name=user_name, **entry))
            await db.commit()
    return write


def build_client(row: AcronisSettings, source: str, user_name: Optional[str] = None,
                 base_url: Optional[str] = None, client_id: Optional[str] = None, secret: Optional[str] = None) -> AcronisClient:
    secret = secret or decrypt(row.client_secret_enc)
    if not (base_url or row.datacenter_url) or not (client_id or row.client_id) or not secret:
        raise AcronisError("החיבור ל-Acronis לא הוגדר (כתובת מרכז נתונים, Client ID ו-secret)")
    return AcronisClient(base_url or row.datacenter_url, client_id or row.client_id, secret, on_request=_audit(source, user_name))
