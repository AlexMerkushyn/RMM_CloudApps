"""The demo transport («מצב הדגמה»): made-up answers in the shape of the contract — for dev (the PBX is not reachable from there),
training and the tests. Never used unless `pbx_settings.simulate` is on, and the page says so."""
from datetime import datetime, timedelta, timezone

from app.services.pbx.contract import CONTRACT, PbxError

NAMES = {"200": "Secretary", "201": "Arie", "202": "Tomer", "203": "Alex", "204": "Avi", "205": "Eyal", "206": "Ron", "207": "Dima", "208": "Dudi"}


def status_data() -> dict:
    now = datetime.now(timezone.utc)
    not_after = (now + timedelta(days=90)).date().isoformat()
    return {
        "helper_version": 1, "contract": CONTRACT, "demo": True,
        "cert": {"cn": "pbx.example.invalid", "not_after": not_after},
        "files": 3,
        "unknown_macs": [{"mac": "3c28a6200099", "last_seen": now.isoformat(), "requests": 4}],
        "registrations": [{"ext": e, "contacts": ([{"ip": "10.0.0.50", "user_agent": "ALE-M7", "expires_in": 3300}] if e in ("200", "202", "203") else [])}
                          for e in NAMES],
        "phones": [{"mac": "3c28a620dc74", "ext": "201", "last_fetch": now.isoformat()}, {"mac": "3c28a620dc41", "ext": "202", "last_fetch": None}],
        "last_pbx_backup": None,
    }


class DemoTransport:
    async def call(self, op: str, args: dict | None, timeout: float) -> dict:
        if op == "status":
            return {"ok": True, "data": status_data()}
        if op == "ext.list":
            return {"ok": True, "data": [{"ext": e, "name": n} for e, n in NAMES.items()]}
        if op == "phones.get":
            return {"ok": True, "data": [{"mac": "3c28a620dc74", "ext": "201"}, {"mac": "3c28a620dc41", "ext": "202"}]}
        if op == "cert.status":
            return {"ok": True, "data": status_data()["cert"] | {"issuer": "Demo CA"}}
        if op == "template.get":
            return {"ok": True, "data": {"xml": ""}}
        raise PbxError("bad_request", "פעולה זו לא זמינה במצב הדגמה")
