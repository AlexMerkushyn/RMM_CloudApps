"""The portal's client of the PBX helper: one call at a time (a lock), only the operations of the contract, every answer checked."""
import asyncio
from typing import Optional

from app.services.pbx.contract import CONTRACT, ERRORS, MIN_HELPER_VERSION, OPS, PbxError
from app.services.pbx.transport import Transport

TIMEOUTS = {"phones.put": 60, "template.put": 60, "prov.generate": 60}     # the rest: 20 s (the contract)
_lock = asyncio.Lock()


class PbxClient:
    def __init__(self, transport: Transport):
        self._t = transport

    async def call(self, op: str, args: Optional[dict] = None) -> dict | list:
        """The `data` of an ok answer (a dict, or a list for ext.list / phones.get); the helper's error becomes PbxError(code)."""
        if op not in OPS:
            raise PbxError("bad_request", f"פעולה לא מוכרת: {op}")
        async with _lock:
            out = await self._t.call(op, args, TIMEOUTS.get(op, 20))
        if out.get("ok") is True:
            data = out.get("data")
            return data if isinstance(data, (dict, list)) else {}
        code = str(out.get("error") or "internal")
        raise PbxError(code if code in ERRORS else "internal")

    async def status(self) -> dict:
        data = await self.call("status")
        if not isinstance(data, dict):
            raise PbxError("bad_reply")
        try:
            version = int(data.get("helper_version"))
        except (TypeError, ValueError):
            raise PbxError("bad_reply")
        if version < MIN_HELPER_VERSION or (data.get("contract") and data.get("contract") != CONTRACT):
            raise PbxError("helper_outdated")
        return data

    async def ext_list(self) -> list[dict]:
        data = await self.call("ext.list")
        items = data if isinstance(data, list) else []
        return [{"ext": str(i["ext"]), "name": str(i.get("name") or "")} for i in items if isinstance(i, dict) and i.get("ext")]
