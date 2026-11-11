"""The portal's client of the PBX helper: one call at a time (a lock), only the operations of the contract, every answer checked."""
import asyncio
import time
from typing import Optional

from app.services.pbx.contract import CONTRACT, ERRORS, MIN_HELPER_VERSION, OPS, PbxError
from app.services.pbx.transport import Transport

TIMEOUTS = {"phones.put": 60, "template.put": 60, "prov.generate": 60, "ext.rotate_secret": 90, "admin.password.set": 90,
            "route.patterns.set": 90, "trunk.maxchans.set": 90, "ext.max_contacts.set": 90, "change.rollback": 90,
            "pin.add": 90, "pin.clear": 90, "fail2ban.set": 90, "fail2ban.unban": 60, "lockdown": 90}     # the rest: 20 s (the contract)
SHOW_HELPER_MESSAGE = ("conflict", "unsafe_pattern", "verify_failed")
_lock = asyncio.Lock()
# the list of extensions changes rarely, and every page asked for it again (the PBX agent saw 31 calls in half an hour, 4–10 s apart): kept
# for 2 minutes per PBX; a number that is not in it is looked up fresh once (a new extension must not be refused for two minutes)
EXT_TTL = 120
_ext_cache: dict[str, tuple[float, list[dict]]] = {}


def clear_ext_cache() -> None:
    _ext_cache.clear()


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
        if code == "locked" and "password-rotation" in str(out.get("message") or ""):          # fail2ban cannot be reloaded now (it would drop the temporary protection of a phone's password change)
            raise PbxError("locked", "יש כרגע הגנה פעילה על החלפת סיסמה למספר — נסו שוב בעוד כמה דקות (עד 30)")
        if code in SHOW_HELPER_MESSAGE and out.get("message"):                    # the helper's own explanation (English, no secrets): which change blocks a rollback, why a pattern is refused
            raise PbxError(code, f"{ERRORS[code]} ({str(out['message'])[:200]})")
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

    async def ext_list(self, fresh: bool = False) -> list[dict]:
        key = getattr(self._t, "cache_key", None)
        hit = _ext_cache.get(key) if key else None
        if hit and not fresh and time.monotonic() - hit[0] < EXT_TTL:
            return [dict(e) for e in hit[1]]
        data = await self.call("ext.list")
        items = data if isinstance(data, list) else []
        out = [{"ext": str(i["ext"]), "name": str(i.get("name") or "")} for i in items if isinstance(i, dict) and i.get("ext")]
        if key:
            _ext_cache[key] = (time.monotonic(), out)
        return [dict(e) for e in out]

    async def has_ext(self, ext: str) -> bool:
        """Whether the PBX has this number: the cached list first, a fresh one when the number is missing from it."""
        if any(e["ext"] == ext for e in await self.ext_list()):
            return True
        return any(e["ext"] == ext for e in await self.ext_list(fresh=True))

    async def security_status(self) -> dict:
        """The read-only state of the PBX's protection (helper v4+): fail2ban, listening ports, hashes of the configuration, admins, ssh. The helper
        answers at most once per 20 s (`rate_limited`)."""
        data = await self.call("security.status")
        if not isinstance(data, dict) or not isinstance(data.get("fail2ban"), dict):
            raise PbxError("bad_reply")
        return data

    async def restrictions(self) -> dict:
        """The limits of the PBX as they are now (helper v5, read-only, at most once per 5 s): outgoing routes with their patterns, trunk channel limits, PIN
        sets (only how many PINs), extensions' `max_contacts`. Emergency routes come without patterns; PIN values never."""
        data = await self.call("restrictions.get")
        if not isinstance(data, dict) or not isinstance(data.get("routes"), list):
            raise PbxError("bad_reply")
        return data

    async def changes(self) -> list[dict]:
        data = await self.call("change.list")
        items = data.get("changes") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise PbxError("bad_reply")
        return [c for c in items if isinstance(c, dict)]

    async def change(self, op: str, args: dict, *, dry_run: bool, by: str = "", reason: str = "") -> dict:
        """One writing operation of stage C2 (helper v6). `dry_run=True` is the preview (nothing is written); a real write needs a reason. The helper's
        `diff` is returned as is — the portal shows it and signs what was shown."""
        from app.services.pbx.restrictions import WRITE_OPS, clean_args
        if op not in WRITE_OPS:
            raise PbxError("bad_request", f"פעולה לא מוכרת: {op}")
        body = {**clean_args(op, args), "dry_run": dry_run, "by": by[:64] or "portal"}
        if not dry_run:
            if not reason.strip():
                raise PbxError("bad_request", "חובה לציין סיבה")
            body["reason"] = reason.strip()[:200]
            if op == "pin.add" and "pin" not in body:
                raise PbxError("bad_request", "חסר PIN")
        data = await self.call(op, body)
        if not isinstance(data, dict) or not isinstance(data.get("diff"), list):
            raise PbxError("bad_reply")
        return data

    async def change_get(self, change_id: str) -> dict:
        data = await self.call("change.get", {"change_id": change_id})
        if not isinstance(data, dict) or not isinstance(data.get("diff"), list):
            raise PbxError("bad_reply")
        return data
