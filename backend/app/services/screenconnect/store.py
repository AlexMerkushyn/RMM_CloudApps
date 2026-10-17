"""ScreenConnect settings (sc_settings, one row), the client built from them (with the request audit) and the links."""
from typing import Optional
from urllib.parse import quote as urlquote

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.screenconnect import ScRequest, ScSettings
from app.services.mail2priority.settings_store import decrypt
from app.services.screenconnect.client import ScClient, ScError

DEFAULT_GROUP = "All Machines"


async def get_or_create(db: AsyncSession) -> ScSettings:
    row = await db.get(ScSettings, 1)
    if row is None:
        row = ScSettings(id=1, enabled=False, verify_tls=True, host_group=DEFAULT_GROUP, full_minutes=60, delta_minutes=5, last_sync={})
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


def configured(row: Optional[ScSettings]) -> bool:
    return bool(row and row.base_url and row.secret_enc)


def _audit(source: str, user_name: Optional[str]):
    async def write(entry: dict):
        from app.db.session import AsyncSessionLocal
        async with AsyncSessionLocal() as db:
            db.add(ScRequest(source=source, user_name=user_name, **entry))
            await db.commit()
    return write


def build_client(row: ScSettings, source: str, user_name: Optional[str] = None, *, base_url: Optional[str] = None,
                 secret: Optional[str] = None, connect_ip: Optional[str] = None, verify: Optional[bool] = None) -> ScClient:
    secret = secret or (decrypt(row.secret_enc) if row.secret_enc else "")
    url = base_url or row.base_url
    if not url or not secret:
        raise ScError("החיבור ל-ScreenConnect לא הוגדר (כתובת השרת והסוד של RESTful API Manager)")
    return ScClient(url, secret, connect_ip=row.connect_ip if connect_ip is None else connect_ip,
                    verify=row.verify_tls if verify is None else verify, on_request=_audit(source, user_name))


def links(row: Optional[ScSettings], session_id: str) -> dict:
    """«Open in ScreenConnect»: the Host page of the session and joining it. The technician signs in to ScreenConnect
    with his own account — the portal never gives access."""
    if not row or not row.base_url:
        return {}
    group = urlquote(row.host_group or DEFAULT_GROUP, safe="")
    base = f"{row.base_url}/Host#Access/{group}//{session_id}"
    return {"open": base, "join": f"{base}/Join"}
