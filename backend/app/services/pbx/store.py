"""Telephony settings (pbx_settings, one row) and the client built from them."""
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.pbx import PbxSettings
from app.services.mail2priority.settings_store import decrypt
from app.services.pbx.client import PbxClient
from app.services.pbx.contract import PbxError
from app.services.pbx.demo import DemoTransport
from app.services.pbx.transport import SshTransport


async def get_or_create(db: AsyncSession) -> PbxSettings:
    row = await db.get(PbxSettings, 1)
    if row is None:
        row = PbxSettings(id=1, enabled=False, simulate=False, ssh_port=22, ssh_user="portalprov", last_status={})
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


def configured(row: Optional[PbxSettings]) -> bool:
    return bool(row and (row.simulate or (row.host and row.host_key and row.private_key_enc)))


def build_client(row: PbxSettings) -> PbxClient:
    if row.simulate:
        return PbxClient(DemoTransport())
    key = decrypt(row.private_key_enc) if row.private_key_enc else ""
    if not (row.host and row.host_key and key):
        raise PbxError("not_configured")
    return PbxClient(SshTransport(row.host, row.ssh_port, row.ssh_user, key, row.host_key))
