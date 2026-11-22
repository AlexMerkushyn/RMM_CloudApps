"""
Telephony stage 6: the journal of calls, matching a number with a company, binding numbers, the demo simulator (services/pbx/calls.py,
routers/telephony.py). The AMI itself is not here (no PBX): every call enters through `calls.ingest`, the one place the listener and the simulator use.
Rows of this test: users / groups / companies / employees «tpc…», calls with linkedid «tpc-…» — removed at the end.
"""
import asyncio
from pathlib import Path
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.employee import Employee
from app.models.pbx import PbxCall, PbxNumber, PbxPhone, PbxSettings
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.pbx import calls

P = "tpc"


def test_number_keys_and_emergency():
    keys = {calls.number_key(x) for x in ("0501234567", "+972-50-123-4567", "972501234567", "00972501234567", "050 123 4567", "50-1234567")}
    assert keys == {"501234567"}
    assert calls.number_key("02-5551234") == calls.number_key("+972 2 5551234") == "025551234"                  # a landline keeps its 0: 9 digits
    assert calls.number_key("") is None and calls.number_key("anonymous") is None and calls.number_key("1234") is None and calls.number_key(None) is None
    for n in ("100", "101", "102", "112", "*100", "+112"):
        assert calls.is_emergency(n), n
    for n in ("1000", "0501234567", "", None, "2001"):
        assert not calls.is_emergency(n), n


@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxCall).where(PbxCall.linkedid.like(P + "-%") | PbxCall.linkedid.like("sim-%")))
            await db.execute(delete(PbxNumber))
            await db.execute(delete(Employee).where(Employee.full_name.like(P + "%")))
            await db.execute(delete(Company).where(Company.slug.like(P + "%")))
            await db.execute(delete(User).where(User.username.like(P + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(P + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": P + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            row = await db.get(PbxSettings, 1)
            saved = None if row is None else {c.name: getattr(row, c.name) for c in PbxSettings.__table__.columns}
            if row is not None:     # the dev server may have a real AMI connection: start clean, put back in teardown
                row.ami_enabled, row.ami_secret_enc, row.ami_private_key_enc = False, None, None
            tokens, users = {}, {}
            for n, perms, ext in (("own", {"telephony.calls_own": "read", "portfolio.home": "read"}, "203"), ("own2", {"telephony.calls_own": "read"}, "204"),
                                  ("all", {"telephony.calls_all": "write", "portfolio.home": "read"}, None), ("allro", {"telephony.calls_all": "read"}, None),
                                  ("none", {}, None), ("tpl", {"telephony.template": "write"}, None), ("tplro", {"telephony.template": "read"}, None), ("admin", {"telephony.settings": "write", "system.modules": "write", "telephony.calls_own": "read"}, "205")):
                g = UserGroup(name=f"{P}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{P}_{n}", email=f"{P}_{n}@example.com", full_name=n, hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id,
                         pbx_extension=ext)
                db.add(u)
                await db.flush()
                users[n] = str(u.id)
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            a, b = Company(name="TPC Alpha", slug=f"{P}-a"), Company(name="TPC Beta", slug=f"{P}-b")
            db.add_all([a, b])
            await db.flush()
            db.add_all([Employee(company_id=a.id, full_name=f"{P} Dana", mobile_phone="050-111-2222", position="CFO"),
                        Employee(company_id=a.id, full_name=f"{P} Eli", mobile_phone="050-333-4444", work_phone="02-5550001"),
                        Employee(company_id=a.id, full_name=f"{P} Gone", mobile_phone="050-555-6666", terminated_date=datetime.now(timezone.utc)),
                        Employee(company_id=a.id, full_name=f"{P} Twin1", mobile_phone="050-777-8888"), Employee(company_id=a.id, full_name=f"{P} Twin2", mobile_phone="050-777-8888"),
                        Employee(company_id=a.id, full_name=f"{P} Shared1", work_phone="03-9990000"), Employee(company_id=b.id, full_name=f"{P} Shared2", work_phone="03-9990000"),
                        # an M365 user waiting for approval in another company, with Dana's number: not on «עובדים», not counted (2026-11-19)
                        Employee(company_id=b.id, full_name=f"{P} M365 waiting", mobile_phone="050-111-2222", source="m365", m365_pending={"new": True})])
            await db.commit()
            return tokens, users, {"a": str(a.id), "b": str(b.id)}, saved

    try:
        app_client.portal.call(cleanup)
        tokens, users, cids, saved = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    modules = app_client.get("/api/system/modules", headers=tokens["admin"]).json()
    app_client.patch("/api/system/modules/telephony", json={"enabled": True}, headers=tokens["admin"])
    yield app_client, tokens, users, cids
    app_client.patch("/api/system/modules/telephony", json={"enabled": modules.get("telephony", False)}, headers=tokens["admin"])

    async def restore():
        async with AsyncSessionLocal() as db:
            row = await db.get(PbxSettings, 1)
            if saved is None:
                if row is not None:
                    await db.delete(row)
            elif row is not None:
                for k, v in saved.items():
                    setattr(row, k, v)
            await db.commit()
    app_client.portal.call(restore)
    app_client.portal.call(cleanup)


def run(client, fn):
    return client.portal.call(fn)


def test_matching_one_many_none_anonymous_and_manual(ctx):
    client, _h, _u, cids = ctx

    async def flow():
        async with AsyncSessionLocal() as db:
            m = await calls.match(db, "+972-50-111-2222")
            assert m["match"] == "one" and str(m["company_id"]) == cids["a"] and m["employee_id"] is not None
            m = await calls.match(db, "02-5550001")
            assert m["match"] == "one"                                                    # a work number of Eli
            assert (await calls.match(db, "0505556666"))["match"] == "none"               # a person who left is not matched
            m = await calls.match(db, "0507778888")
            assert m["match"] == "many" and str(m["company_id"]) == cids["a"] and len(m["candidates"]) == 2 and m["employee_id"] is None   # same company: its page still opens
            m = await calls.match(db, "03-9990000")
            assert m["match"] == "many" and m["company_id"] is None and {c["company_name"] for c in m["candidates"]} == {"TPC Alpha", "TPC Beta"}
            assert (await calls.match(db, "0521234567"))["match"] == "none"
            for hidden in ("", "anonymous", "Unknown", "private", None):
                assert (await calls.match(db, hidden))["match"] == "anonymous"
            assert (await calls.match(db, "2001"))["match"] == "none"                     # an extension is not a customer
            db.add(PbxNumber(number_key="521234567", company_id=uuid.UUID(cids["b"]), created_by="tpc_all"))
            await db.commit()
            m = await calls.match(db, "052-123-4567")
            assert m["match"] == "one" and str(m["company_id"]) == cids["b"]
            m = await calls.match(db, "0501112222")                                       # a binding wins over the employees' numbers
            db.add(PbxNumber(number_key="501112222", company_id=uuid.UUID(cids["b"])))
            await db.commit()
            m = await calls.match(db, "0501112222")
            assert str(m["company_id"]) == cids["b"] and m["employee_id"] is None
            await db.execute(delete(PbxNumber))                                           # the next tests start without bindings
            await db.commit()
    run(client, flow)


def test_ingest_lifecycle_emergency_and_internal(ctx):
    client, _h, _u, cids = ctx

    async def flow():
        t0 = datetime.now(timezone.utc) - timedelta(minutes=5)
        async with AsyncSessionLocal() as db:
            assert await calls.ingest(db, {"linkedid": f"{P}-e1", "external_number": "112", "direction": "in"}) is None               # emergency: not written
            assert await calls.ingest(db, {"linkedid": f"{P}-e2", "external_number": "100"}) is None
            c = await calls.ingest(db, {"linkedid": f"{P}-1", "direction": "in", "external_number": "0503334444", "started_at": t0, "rang_exts": ["201", "203"], "path": "group601"})
            await db.commit()
            assert c.state == "ringing" and c.match == "one" and str(c.company_id) == cids["a"] and c.rang_exts == ["201", "203"] and c.number_key == "503334444"
            await calls.ingest(db, {"linkedid": f"{P}-1", "state": "answered", "answered_at": t0 + timedelta(seconds=12), "ext": "203"})
            await calls.ingest(db, {"linkedid": f"{P}-1", "state": "ended", "ended_at": t0 + timedelta(seconds=72)})
            await db.commit()
            c = (await db.execute(select(PbxCall).where(PbxCall.linkedid == f"{P}-1"))).scalars().one()
            assert c.state == "ended" and c.ext == "203" and c.duration_s == 60 and c.disposition == "answered" and c.external_number == "0503334444" and c.match == "one"
            # a missed incoming call, an anonymous one, an outgoing one, an internal one
            m = await calls.ingest(db, {"linkedid": f"{P}-2", "direction": "in", "external_number": "0521239999", "state": "ended", "ended_at": t0})
            a = await calls.ingest(db, {"linkedid": f"{P}-3", "direction": "in", "external_number": "anonymous", "state": "ended"})
            o = await calls.ingest(db, {"linkedid": f"{P}-4", "direction": "out", "external_number": "0501112222", "ext": "203", "state": "ended", "answered_at": t0, "ended_at": t0 + timedelta(seconds=30)})
            i = await calls.ingest(db, {"linkedid": f"{P}-5", "direction": "internal", "external_number": "201", "ext": "203", "state": "ended"})
            f = await calls.ingest(db, {"linkedid": f"{P}-6", "direction": "out", "external_number": "0529990000", "ext": "203", "state": "ended"})
            await db.commit()
            assert m.disposition == "missed" and m.match == "none" and a.match == "anonymous" and a.disposition == "missed"
            assert o.disposition == "answered" and o.duration_s == 30 and i.match == "none" and i.company_id is None and f.disposition == "failed"
    run(client, flow)


def test_journal_visibility_filters_and_callback(ctx):
    client, h, u, cids = ctx

    async def seed():
        t0 = datetime.now(timezone.utc) - timedelta(hours=1)
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxCall).where(PbxCall.linkedid.like(P + "-%")))
            rows = [("a1", "in", "0501112222", "203", ["201", "203"], "ended", True), ("a2", "in", "0503334444", None, ["201", "203", "204"], "ended", False),
                    ("a3", "in", "0507778888", "204", ["204"], "ended", True), ("a4", "out", "0529991111", "204", [], "ended", True),
                    ("a5", "internal", "201", "203", [], "ended", True)]
            for i, (lid, d, num, ext, rang, st, ans) in enumerate(rows):
                await calls.ingest(db, {"linkedid": f"{P}-{lid}", "direction": d, "external_number": num, "ext": ext, "rang_exts": rang, "state": st, "started_at": t0 + timedelta(minutes=i),
                                        "answered_at": t0 + timedelta(minutes=i, seconds=5) if ans else None, "ended_at": t0 + timedelta(minutes=i, seconds=65)})
            await db.commit()
    run(client, seed)
    # who has only «my calls» sees only what his number answered or rang on; internal calls only on request
    r = client.get("/api/telephony/calls", headers=h["own"]).json()
    mine = sorted(i["external_number"] for i in r["items"])
    assert mine == ["0501112222", "0503334444"]                                         # 203: a1 (answered) and a2 (rang); not a3 / a4 (204's); a5 is internal
    own2 = sorted(i["external_number"] for i in client.get("/api/telephony/calls", headers=h["own2"]).json()["items"])
    assert own2 == ["0503334444", "0507778888", "0529991111"]
    assert client.get("/api/telephony/calls", params={"scope": "all"}, headers=h["own"]).status_code == 403
    assert client.get("/api/telephony/calls", headers=h["none"]).status_code == 403
    allr = client.get("/api/telephony/calls", params={"scope": "all"}, headers=h["allro"]).json()
    assert allr["total"] == 4 and [i["external_number"] for i in allr["items"]][0] == "0529991111"      # newest first, internal left out
    assert client.get("/api/telephony/calls", params={"scope": "all", "direction": "internal"}, headers=h["all"]).json()["total"] == 1
    miss = client.get("/api/telephony/calls", params={"scope": "all", "missed": "true"}, headers=h["all"]).json()["items"]
    assert [i["external_number"] for i in miss] == ["0503334444"]
    assert client.get("/api/telephony/calls", params={"scope": "all", "company_id": cids["a"]}, headers=h["all"]).json()["total"] == 3
    assert client.get("/api/telephony/calls", params={"scope": "all", "q": "4444"}, headers=h["all"]).json()["total"] == 1
    assert client.get("/api/telephony/calls", params={"scope": "all", "q": "TPC Alpha"}, headers=h["all"]).json()["total"] == 3
    assert client.get("/api/telephony/calls", params={"scope": "all", "limit": 2, "offset": 1}, headers=h["all"]).json()["items"].__len__() == 2
    # the card: the company link only for who may open the company
    first = client.get("/api/telephony/calls", headers=h["own"]).json()["items"][0]
    assert first["company_name"] == "TPC Alpha" and first["company_link"] is True and first["employee_name"]
    own2_first = client.get("/api/telephony/calls", params={"scope": "mine"}, headers=h["own2"]).json()["items"][0]
    assert own2_first["company_link"] is False                                         # no «דף הבית» permission: the name and the number, no link
    # «חזרנו ללקוח»: only a missed incoming call, only on one's own calls (or all with the right)
    miss_id = miss[0]["id"]
    assert client.post(f"/api/telephony/calls/{miss_id}/callback", json={"done": True}, headers=h["own2"]).status_code == 200      # 204 rang on it
    assert client.post(f"/api/telephony/calls/{miss_id}/callback", json={"done": True}, headers=h["none"]).status_code == 403
    r = client.get("/api/telephony/calls", params={"scope": "all", "missed": "true"}, headers=h["all"]).json()["items"][0]
    assert r["callback_by"] == f"{P}_own2" and r["callback_at"]
    answered = [i for i in allr["items"] if i["direction"] == "in" and i["answered_at"]][0]["id"]
    assert client.post(f"/api/telephony/calls/{answered}/callback", json={"done": True}, headers=h["all"]).status_code == 409
    assert client.post(f"/api/telephony/calls/{uuid.uuid4()}/callback", json={"done": True}, headers=h["all"]).status_code == 404
    assert client.post(f"/api/telephony/calls/{miss_id}/callback", json={"done": False}, headers=h["own2"]).json()["callback_at"] is None
    # a call that is not mine is not found (not «forbidden»)
    other = [i for i in allr["items"] if i["external_number"] == "0529991111"][0]["id"]
    assert client.post(f"/api/telephony/calls/{other}/callback", json={"done": True}, headers=h["own"]).status_code == 404


def test_binding_numbers_rematches_calls_and_is_audited(ctx):
    client, h, u, cids = ctx

    async def one():
        async with AsyncSessionLocal() as db:
            await calls.ingest(db, {"linkedid": f"{P}-b1", "direction": "in", "external_number": "0541234500", "state": "ended", "rang_exts": ["203"]})
            await db.commit()
    run(client, one)
    body = {"number": "054-123-4500", "company_id": cids["b"], "note": "reception"}
    assert client.post("/api/telephony/numbers", json=body, headers=h["allro"]).status_code == 403
    assert client.post("/api/telephony/numbers", json=body, headers=h["own"]).status_code == 403
    assert client.post("/api/telephony/numbers", json={**body, "number": "123"}, headers=h["all"]).status_code == 422
    assert client.post("/api/telephony/numbers", json={**body, "company_id": str(uuid.uuid4())}, headers=h["all"]).status_code == 404
    emp_a = run(client, lambda: _emp(P + " Dana"))
    assert client.post("/api/telephony/numbers", json={**body, "employee_id": emp_a}, headers=h["all"]).status_code == 422       # Dana is not in Beta
    r = client.post("/api/telephony/numbers", json=body, headers=h["all"])
    assert r.status_code == 200 and r.json() == {"number_key": "541234500", "calls_updated": 1}
    c = [i for i in client.get("/api/telephony/calls", params={"scope": "all", "q": "541234500"}, headers=h["all"]).json()["items"]][0]
    assert c["match"] == "one" and c["company_name"] == "TPC Beta"
    assert "541234500" in [n["number_key"] for n in client.get("/api/telephony/numbers", headers=h["allro"]).json()]
    assert client.delete("/api/telephony/numbers/notanumber", headers=h["all"]).status_code == 404
    d = client.delete("/api/telephony/numbers/541234500", headers=h["all"])
    assert d.status_code == 200 and d.json()["calls_updated"] == 1
    c = client.get("/api/telephony/calls", params={"scope": "all", "q": "541234500"}, headers=h["all"]).json()["items"][0]
    assert c["match"] == "none" and c["company_id"] is None

    async def audit():
        async with AsyncSessionLocal() as db:
            return [r for r in (await db.execute(text("SELECT action FROM audit_logs WHERE action LIKE 'PBX_NUMBER%'"))).scalars().all()]
    assert {"PBX_NUMBER_BIND", "PBX_NUMBER_UNBIND"} <= set(run(client, audit))


def test_number_dialog_info_bind_employee_and_unbind(ctx):
    """«קישור המספר» (PBX report 2026-11-19): see the binding, pick a person of the company, change it, take it away."""
    client, h, _u, cids = ctx
    q = {"number": "+972-50-111-2222"}
    assert client.get("/api/telephony/numbers/info", params=q, headers=h["allro"]).status_code == 403
    assert client.get("/api/telephony/numbers/info", params={"number": "12"}, headers=h["all"]).status_code == 422
    r = client.get("/api/telephony/numbers/info", params=q, headers=h["all"]).json()
    assert r["number_key"] == "501112222" and r["bound"] is None and "employees" not in r
    assert [p["full_name"] for p in r["people"]] == [P + " Dana"]                   # the M365 user waiting for approval is not counted
    assert r["without_binding"] == f"{P} Dana - TPC Alpha"
    assert client.get("/api/telephony/numbers/info", params={"number": "03-9990000"}, headers=h["all"]).json()["without_binding"] == ""   # two companies
    assert client.get("/api/telephony/numbers/info", params={"number": "050-777-8888"}, headers=h["all"]).json()["without_binding"] == "TPC Alpha"
    emps = client.get("/api/telephony/numbers/info", params={**q, "company_id": cids["a"]}, headers=h["all"]).json()["employees"]
    assert emps[0]["full_name"] == P + " Dana" and emps[0]["has_number"] and not any(e["has_number"] for e in emps[1:])
    assert P + " Gone" not in [e["full_name"] for e in emps]                         # left
    assert P + " M365 waiting" not in [e["full_name"] for e in client.get("/api/telephony/numbers/info", params={**q, "company_id": cids["b"]},
                                                                          headers=h["all"]).json()["employees"]]
    dana = emps[0]["employee_id"]
    assert client.post("/api/telephony/numbers", json={**q, "company_id": cids["a"], "employee_id": dana}, headers=h["all"]).status_code == 200
    b = client.get("/api/telephony/numbers/info", params=q, headers=h["all"]).json()["bound"]
    assert b["company_name"] == "TPC Alpha" and b["employee_name"] == P + " Dana" and b["created_by"] == P + "_all"
    assert client.post("/api/telephony/numbers", json={**q, "company_id": cids["b"]}, headers=h["all"]).status_code == 200       # changed: another company, nobody
    b = client.get("/api/telephony/numbers/info", params=q, headers=h["all"]).json()["bound"]
    assert b["company_name"] == "TPC Beta" and b["employee_id"] is None
    assert client.delete("/api/telephony/numbers/501112222", headers=h["all"]).status_code == 200
    assert client.get("/api/telephony/numbers/info", params=q, headers=h["all"]).json()["bound"] is None


async def _emp(name: str) -> str:
    async with AsyncSessionLocal() as db:
        return str((await db.execute(select(Employee.id).where(Employee.full_name == name))).scalar())


def test_simulator_is_demo_only_and_retention(ctx):
    client, h, u, cids = ctx
    admin = h["admin"]
    client.put("/api/telephony/settings", json={"enabled": True, "simulate": False, "host": "", "host_key": ""}, headers=admin)
    r = client.post("/api/telephony/calls/simulate", json={"external_number": "0501112222"}, headers=admin)
    assert r.status_code == 409                                                       # not in demo mode: no fake calls on a real PBX
    assert client.put("/api/telephony/settings", json={"enabled": True, "simulate": True}, headers=admin).status_code == 200
    assert client.post("/api/telephony/calls/simulate", json={"external_number": "0501112222"}, headers=h["own"]).status_code == 403
    assert client.post("/api/telephony/calls/simulate", json={"external_number": "0501112222", "ext": "x1"}, headers=admin).status_code == 422
    assert client.post("/api/telephony/calls/simulate", json={"external_number": "112"}, headers=admin).status_code == 422             # emergency: not written
    r = client.post("/api/telephony/calls/simulate", json={"external_number": "050-777-8888", "state": "ringing"}, headers=admin)
    assert r.status_code == 200 and r.json()["match"] == "many" and r.json()["company_id"] == cids["a"]
    cid = r.json()["id"]
    assert client.post(f"/api/telephony/calls/{cid}/simulate", json={"state": "answered"}, headers=admin).json()["state"] == "answered"
    assert client.post(f"/api/telephony/calls/{cid}/simulate", json={"state": "ended"}, headers=admin).json()["state"] == "ended"
    mine = client.get("/api/telephony/calls", headers=admin).json()["items"]
    assert mine and mine[0]["source"] == "sim" and mine[0]["ext"] == "205" and mine[0]["duration_s"] is not None
    assert client.post(f"/api/telephony/calls/{uuid.uuid4()}/simulate", json={"state": "ended"}, headers=admin).status_code == 409
    # retention: a call older than 12 months goes, a newer one stays
    async def old():
        async with AsyncSessionLocal() as db:
            c = await calls.ingest(db, {"linkedid": f"{P}-old", "direction": "in", "external_number": "0521230000", "state": "ended", "started_at": datetime.now(timezone.utc) - timedelta(days=400)})
            await db.commit()
            n = await calls.purge(db)
            await db.commit()
            left = (await db.execute(select(PbxCall).where(PbxCall.linkedid == f"{P}-old"))).scalars().first()
            return n, left
    n, left = run(client, old)
    assert n >= 1 and left is None
    assert client.get("/api/telephony/calls", headers=admin).json()["total"] >= 1


def test_live_card_and_popup_mode(ctx):
    client, h, u, cids = ctx
    t0 = datetime.now(timezone.utc)

    async def seed():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxCall).where(PbxCall.linkedid.like(P + "-%")))
            await calls.ingest(db, {"linkedid": f"{P}-l1", "direction": "in", "external_number": "0501112222", "state": "answered", "started_at": t0, "answered_at": t0, "ext": "203", "rang_exts": ["203"]})
            await calls.ingest(db, {"linkedid": f"{P}-l2", "direction": "in", "external_number": "0503334444", "state": "ringing", "started_at": t0, "rang_exts": ["204"]})
            await calls.ingest(db, {"linkedid": f"{P}-l3", "direction": "in", "external_number": "0507778888", "state": "ended", "started_at": t0 - timedelta(hours=3), "ended_at": t0 - timedelta(hours=3),
                                    "ext": "203", "rang_exts": ["203"]})                                         # long over: not «live»
            await calls.ingest(db, {"linkedid": f"{P}-l4", "direction": "internal", "external_number": "201", "state": "answered", "started_at": t0, "ext": "203"})
            await db.commit()
    run(client, seed)
    r = client.get("/api/telephony/live", headers=h["own"]).json()
    assert r["mode"] == "auto" and r["extension"] == "203"
    assert [i["external_number"] for i in r["items"]] == ["0501112222"]                    # mine, on now; not 204's, not the old one, not internal
    assert r["items"][0]["state"] == "answered" and r["items"][0]["company_id"] == cids["a"] and r["items"][0]["company_link"] is True
    assert [i["external_number"] for i in client.get("/api/telephony/live", headers=h["own2"]).json()["items"]] == ["0503334444"]      # 204 is ringing
    assert client.get("/api/telephony/live", headers=h["none"]).status_code == 403
    assert client.get("/api/telephony/live", headers=h["all"]).json()["items"] == []        # no number of his own: nothing is «his»
    assert client.put("/api/telephony/me/popup", json={"mode": "sometimes"}, headers=h["own"]).status_code == 422
    assert client.put("/api/telephony/me/popup", json={"mode": "button"}, headers=h["none"]).status_code == 403
    assert client.put("/api/telephony/me/popup", json={"mode": "button"}, headers=h["own"]).json() == {"mode": "button"}
    assert client.get("/api/auth/me", headers=h["own"]).json()["pbx_popup_mode"] == "button"
    assert client.get("/api/telephony/live", headers=h["own"]).json()["mode"] == "button"
    assert client.put("/api/telephony/me/popup", json={"mode": "off"}, headers=h["own"]).status_code == 200
    r = client.get("/api/telephony/live", headers=h["own"]).json()
    assert r["mode"] == "off" and r["items"] == []                                           # off: nothing is sent at all
    client.put("/api/telephony/me/popup", json={"mode": "auto"}, headers=h["own"])


def test_summarize_counts_hours_and_missed_rules():
    """Pure numbers (services/pbx/stats.py): Israel-time hours, internal calls left out, Shidurit is not a miss, minutes per company."""
    from types import SimpleNamespace as N

    from app.services.pbx import stats
    cid = uuid.uuid4()

    def call(direction="in", start="2026-03-01T08:30:00+00:00", ans=None, dur=None, ext=None, disp=None, cb=None, company=None, state="ended"):
        s = datetime.fromisoformat(start)
        return N(direction=direction, started_at=s, answered_at=s + timedelta(seconds=ans) if ans is not None else None, duration_s=dur, ext=ext, disposition=disp,
                 callback_at=cb, company_id=company, state=state)
    rows = [call(ans=10, dur=120, ext="201", company=cid), call(ans=20, dur=60, ext="202", company=cid), call(), call(disp="shidurit"), call(cb=datetime.now(timezone.utc), company=cid),
            call(state="ringing"), call("out", dur=30, ext="201"), call("internal", ans=1, dur=500, ext="201")]
    r = stats.summarize(rows, {cid: "TPC"})
    t = r["totals"]
    assert (t["calls"], t["in"], t["out"], t["answered"], t["missed"], t["shidurit"], t["callbacks"]) == (7, 6, 1, 2, 2, 1, 1)
    assert t["missed_pct"] == 33.3 and t["avg_answer_s"] == 15 and t["talk_s"] == 210       # the internal 500 s is not counted
    assert r["hours"][10]["in"] == 6 and r["hours"][10]["missed"] == 2 and r["hours"][10]["out"] == 1      # 08:30 UTC in March = 10:30 in Israel (winter time, +2)
    assert r["weekdays"][6]["in"] == 6                                                       # 2026-03-01 is a Sunday
    assert r["by_company"] == [{"company_id": str(cid), "name": "TPC", "calls": 3, "in": 3, "out": 0, "talk_s": 180, "missed": 1}]
    assert {e["ext"]: (e["answered"], e["out"], e["talk_s"]) for e in r["by_ext"]} == {"201": (1, 1, 150), "202": (1, 0, 60)}
    empty = stats.summarize([])
    assert empty["totals"]["missed_pct"] == 0.0 and empty["totals"]["avg_answer_s"] is None and empty["by_company"] == []


def test_stats_endpoint_and_missed_bell(ctx):
    client, h, u, cids = ctx

    async def seed():
        t0 = datetime.now(timezone.utc) - timedelta(hours=2)
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxCall).where(PbxCall.linkedid.like(P + "-%")))
            rows = [("m1", "in", "0501112222", None, ["203"], None), ("m2", "in", "0503334444", None, ["204"], None), ("m3", "in", "0501112222", None, ["203"], "shidurit"),
                    ("m4", "in", "0501112222", "203", ["203"], "answered")]
            for i, (lid, d, num, ext, rang, disp) in enumerate(rows):
                await calls.ingest(db, {"linkedid": f"{P}-{lid}", "direction": d, "external_number": num, "ext": ext, "rang_exts": rang, "state": "ended", "disposition": disp,
                                        "started_at": t0 + timedelta(minutes=i), "answered_at": t0 + timedelta(minutes=i, seconds=8) if ext else None,
                                        "ended_at": t0 + timedelta(minutes=i, seconds=68)})
            await db.commit()
    run(client, seed)

    def bell(who):
        return [i for i in client.get("/api/notifications", headers=h[who]).json()["items"] if i["kind"] == "telephony" and "שלא נענו" in i["title"]]
    # «mine» sees the misses that rang on its number (m1 only; the Shidurit one is not a miss), the all-calls reader sees both (m1, m2)
    assert bell("own") and bell("own")[0]["title"].startswith("1 ")
    assert bell("allro") and bell("allro")[0]["title"].startswith("2 ")
    assert not bell("none") and not bell("admin")                       # no permission / no calls permission of the right kind with that number: nothing for admin (own, ext 205, nothing rang there)
    m1 = next(i for i in client.get("/api/telephony/calls", params={"scope": "all", "missed": "true"}, headers=h["all"]).json()["items"] if i["external_number"] == "0501112222")
    assert client.post(f"/api/telephony/calls/{m1['id']}/callback", json={"done": True}, headers=h["all"]).status_code == 200
    assert not bell("own")                                              # called back = leaves the bell …
    assert len(client.get("/api/telephony/calls", params={"scope": "all", "missed": "true"}, headers=h["all"]).json()["items"]) == 2   # … but stays in the journal filter (Shidurit is out)
    st = client.get("/api/telephony/stats", params={"days": 30}, headers=h["allro"])
    assert st.status_code == 200
    t = st.json()["totals"]
    assert t["in"] >= 4 and t["missed"] >= 2 and any(c["name"] == "TPC Alpha" for c in st.json()["by_company"])
    assert client.get("/api/telephony/stats", headers=h["own"]).status_code == 403                    # statistics are for who sees all calls
    assert client.get("/api/telephony/stats", params={"days": 3}, headers=h["allro"]).status_code == 422


def test_ami_settings_secret_never_returned_key_and_conditions(ctx):
    client, h, u, cids = ctx
    A = {"headers": h["admin"]}
    assert client.get("/api/telephony/ami", headers=h["none"]).status_code == 403
    assert client.get("/api/telephony/ami", headers=h["own"]).status_code == 403
    r = client.get("/api/telephony/ami", **A).json()
    assert r["enabled"] is False and r["ssh_user"] == "portalami" and r["ami_user"] == "portal_ro" and r["has_secret"] is False and r["has_key"] is False
    # on needs a key, a secret and the PBX address + host key
    on = {"enabled": True, "ssh_user": "portalami", "ami_user": "portal_ro", "secret": "s3cr3t-value"}
    assert client.put("/api/telephony/ami", json=on, **A).status_code == 422
    k = client.post("/api/telephony/ami/keypair", **A).json()
    assert k["has_key"] and k["public_key"].startswith("ssh-ed25519 ") and "PRIVATE" not in json.dumps(k)
    assert k["authorized_line"].startswith('from="172.18.100.53",restrict,port-forwarding,permitopen="127.0.0.1:5038",command="/bin/false" ssh-ed25519 ') and k["fingerprint"].startswith("SHA256:")
    assert client.put("/api/telephony/ami", json=on, **A).status_code == 422            # still no PBX address / host key
    saved = client.put("/api/telephony/ami", json={**on, "enabled": False}, **A)
    assert saved.status_code == 200 and saved.json()["has_secret"] is True and "s3cr3t-value" not in saved.text
    assert "s3cr3t-value" not in client.get("/api/telephony/ami", **A).text
    # the AMI user may not change without its secret; an empty secret keeps the saved one
    assert client.put("/api/telephony/ami", json={"enabled": False, "ssh_user": "portalami", "ami_user": "other", "secret": ""}, **A).status_code == 422
    assert client.put("/api/telephony/ami", json={"enabled": False, "ssh_user": "portalami", "ami_user": "portal_ro", "secret": ""}, **A).json()["has_secret"] is True
    assert client.put("/api/telephony/ami", json={**on, "secret": "a\nb", "enabled": False}, **A).status_code == 422
    assert client.put("/api/telephony/ami", json={**on, "ssh_user": "Bad User!"}, **A).status_code == 422
    # the audit row never holds the secret
    async def audit():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(text("SELECT details::text FROM audit_logs WHERE action LIKE 'PBX_AMI%' AND user_name = :u"), {"u": f"{P}_admin"})).scalars().all()
        return rows
    rows = run(client, audit)
    assert rows and not any("s3cr3t-value" in x for x in rows)
    # a new key switches the listener off (the PBX must get the new line first)
    async def enable():
        async with AsyncSessionLocal() as db:
            row = await db.get(PbxSettings, 1)
            row.ami_enabled, row.simulate = True, False
            await db.commit()
    run(client, enable)
    bell = [i for i in client.get("/api/notifications", **A).json()["items"] if i["kind"] == "telephony" and "ההאזנה לשיחות" in i["title"]]
    assert bell and "servicedesk-pbx" in bell[0]["text"]                  # switched on, but the service reports nothing: the admin is told
    assert not [i for i in client.get("/api/notifications", headers=h["own"]).json()["items"] if "ההאזנה לשיחות" in i["title"]]
    assert client.post("/api/telephony/ami/keypair", **A).json()["enabled"] is False
    assert not [i for i in client.get("/api/notifications", **A).json()["items"] if "ההאזנה לשיחות" in i["title"]]                   # off again: no warning


def test_month_range_and_company_report():
    from app.services.pbx import stats as st
    a, b = st.month_range("2026-12")
    assert a.isoformat() == "2026-11-30T22:00:00+00:00" and b.isoformat() == "2026-12-31T22:00:00+00:00"       # Israel winter time, UTC+2
    a, b = st.month_range("2026-07")
    assert a.isoformat() == "2026-06-30T21:00:00+00:00"                                                          # summer time, UTC+3
    with pytest.raises(ValueError):
        st.month_range("nope")


def test_company_report_endpoint(ctx):
    client, h, u, cids = ctx
    assert client.get("/api/telephony/stats/companies", params={"month": "2026-13"}, headers=h["all"]).status_code == 422
    assert client.get("/api/telephony/stats/companies", params={"month": "2026-10"}, headers=h["own"]).status_code == 403
    r = client.get("/api/telephony/stats/companies", params={"month": datetime.now(timezone.utc).strftime("%Y-%m")}, headers=h["all"])
    assert r.status_code == 200
    j = r.json()
    assert {"month", "companies", "totals", "unmatched", "truncated"} <= set(j)
    assert all({"in", "out", "talk_s", "calls", "missed"} <= set(c) for c in j["companies"])


def test_dial_number_forms():
    from app.routers.telephony_dial import dial_number
    assert [dial_number(x) for x in ("+972501234567", "972501234567", "050-123-4567", "02-5551234", "1800123456", "*2000")] == \
        ["0501234567", "0501234567", "0501234567", "025551234", "1800123456", "2000"]
    assert [dial_number(x) for x in ("100", "112", "", None, "anonymous", "+447700900123", "00447700900123", "12", "05012")] == [None] * 9


def test_dial_from_the_journal_rings_my_phone(ctx, monkeypatch):
    """«התקשרות חזרה» (owner 2026-11-19): the PBX (helper ≥ 9) rings MY number — one device or all — and then dials the number of a call
    of the journal I may see. No hand-typed number, no hidden / emergency / abroad, nothing without a registered device."""
    from app.services.pbx import store as pbx_store
    from app.services.pbx.client import PbxClient
    from app.services.pbx.demo import FakeHelper, FakeTransport
    client, h, _u, _c = ctx
    helper = FakeHelper()
    monkeypatch.setattr(pbx_store, "build_client", lambda row: PbxClient(FakeTransport(helper)))
    assert client.put("/api/telephony/settings", json={"enabled": True, "simulate": True}, headers=h["admin"]).status_code == 200
    now = datetime.now(timezone.utc)

    async def calls():
        async with AsyncSessionLocal() as db:
            ids = {}
            for key, num, rang in (("mine", "+972501234567", ["203"]), ("hidden", "anonymous", ["203"]), ("abroad", "+447700900123", ["203"]),
                                   ("other", "0502223333", ["204"])):
                c = PbxCall(linkedid=f"{P}-dial-{key}", direction="in", state="ended", started_at=now, external_number=num, rang_exts=rang, candidates=[],
                            match="none", source="ami")
                db.add(c)
                await db.flush()
                ids[key] = str(c.id)
            await db.commit()
            return ids
    ids = run(client, calls)
    url = lambda k: f"/api/telephony/calls/{ids[k]}/dial"                                   # noqa: E731
    assert client.post(url("mine"), json={}, headers=h["none"]).status_code == 403
    assert client.get("/api/telephony/me/devices", headers=h["none"]).status_code == 403
    # helper < 9: not yet
    d = client.get("/api/telephony/me/devices", headers=h["own"]).json()
    assert d["ext"] == "203" and d["ready"] is False and "9" in d["reason"] and len(d["devices"]) == 1
    r = client.post(url("mine"), json={}, headers=h["own"])
    assert r.status_code == 409 and helper.originated == []
    helper.version = 9
    d = client.get("/api/telephony/me/devices", headers=h["own"]).json()
    assert d["ready"] is True and d["devices"][0]["id"] == "10.0.0.50:" and d["devices"][0]["kind"] == "desk"
    # all devices / one device
    r = client.post(url("mine"), json={}, headers=h["own"])
    assert r.status_code == 200 and r.json()["number"] == "0501234567" and helper.originated[-1] == {"ext": "203", "number": "0501234567"}
    r = client.post(url("mine"), json={"device": "10.0.0.50:"}, headers=h["own"])
    assert r.status_code == 200 and helper.originated[-1] == {"ext": "203", "number": "0501234567", "contact": {"ip": "10.0.0.50", "port": None}}
    assert client.post(url("mine"), json={"device": "10.9.9.9:5060"}, headers=h["own"]).status_code == 409    # not registered now
    # not dialable / not mine / no device / no number of my own
    assert client.post(url("hidden"), json={}, headers=h["own"]).status_code == 422
    assert client.post(url("abroad"), json={}, headers=h["own"]).status_code == 422
    assert client.post(url("other"), json={}, headers=h["own"]).status_code == 404                     # a call of 204: not in my journal
    r = client.post(url("other"), json={}, headers=h["own2"])
    assert r.status_code == 409 and "אין מכשיר" in r.json()["detail"]                                   # 204 has no device registered
    r = client.post(url("mine"), json={}, headers=h["all"])
    assert r.status_code == 409 and "מספר פנימי" in r.json()["detail"]                                  # sees every call, but has no number
    helper.fail["call.originate"] = "rate_limited"
    assert client.post(url("mine"), json={}, headers=h["own"]).status_code == 409
    n = len(helper.originated)

    async def audit():
        async with AsyncSessionLocal() as db:
            return (await db.execute(text("SELECT count(*) FROM audit_logs WHERE action = 'PBX_CALL_DIAL' AND user_name LIKE :p"), {"p": P + "%"})).scalar()
    assert run(client, audit) >= 3 and n == 2


def test_rotate_secret_and_admin_password(ctx, monkeypatch):
    from app.services.pbx import store as pbx_store
    from app.services.pbx.client import PbxClient
    from app.services.pbx.demo import FakeHelper, FakeTransport
    client, h, u, cids = ctx
    helper = FakeHelper()
    monkeypatch.setattr(pbx_store, "build_client", lambda row: PbxClient(FakeTransport(helper)))
    A = {"headers": h["admin"]}
    assert client.put("/api/telephony/settings", json={"enabled": True, "simulate": True}, **A).status_code == 200
    # who may: telephony.settings write only
    for who in ("none", "own", "all", "allro"):
        assert client.post("/api/telephony/ext/203/rotate", json={"confirm": True}, headers=h[who]).status_code == 403
        assert client.post("/api/telephony/admin-password", json={"confirm": True}, headers=h[who]).status_code == 403
        assert client.post("/api/telephony/admin-password/reveal", headers=h[who]).status_code == 403
    # rotate: an explicit confirm, a valid and an existing number; the answer never carries a secret
    assert client.post("/api/telephony/ext/203/rotate", json={}, **A).status_code == 422
    assert client.post("/api/telephony/ext/2 3/rotate", json={"confirm": True}, **A).status_code == 422
    assert client.post("/api/telephony/ext/999/rotate", json={"confirm": True}, **A).status_code == 422
    async def phones(mac=None, ext=None):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxPhone))
            if mac:
                db.add(PbxPhone(mac=mac, ext=ext))
            await db.commit()
    client.portal.call(phones, "3c28a620dc41", "202")
    r = client.post("/api/telephony/ext/202/rotate", json={"confirm": True}, **A)                  # a desk phone is bound: the office would be banned (fail2ban)
    assert r.status_code == 409 and "טלפון שולחני" in r.json()["detail"] and helper.rotated == []          # helper v1: refused
    helper.version = 3                                                                                    # helper v3: protects the office from fail2ban + check-sync
    r = client.post("/api/telephony/ext/202/rotate", json={"confirm": True}, **A)
    assert r.status_code == 200 and r.json()["protected_s"] == 1800 and r.json()["resync_sent"] == 1 and helper.rotated == ["202"]
    assert ("ext.rotate_secret", {"ext": "202", "protect": True}) in helper.calls
    client.portal.call(phones)
    helper.version, helper.rotated = 1, []
    r = client.post("/api/telephony/ext/203/rotate", json={"confirm": True}, **A)                  # no desk phone: as before, no `protect` argument
    assert r.status_code == 200 and r.json()["protected_s"] is None and ("ext.rotate_secret", {"ext": "203"}) in helper.calls
    helper.rotated = []
    r = client.post("/api/telephony/ext/203/rotate", json={"confirm": True}, **A)
    assert r.status_code == 200 and r.json()["rotated"] is True and helper.rotated == ["203"] and "secret" not in r.text.lower()
    helper.fail["ext.rotate_secret"] = "locked"
    assert client.post("/api/telephony/ext/203/rotate", json={"confirm": True}, **A).status_code == 409
    del helper.fail["ext.rotate_secret"]
    # the admin password: nothing set yet
    st = client.get("/api/telephony/admin-password", **A).json()
    assert st["configured"] is False and st["pbx"] == {"set": False, "updated_at": None}
    assert client.post("/api/telephony/admin-password/reveal", **A).status_code == 404
    assert client.post("/api/telephony/admin-password", json={}, **A).status_code == 422                                  # confirm
    for bad in ("short", "has space 12345678", "symbol!1234567890", "x" * 33):
        assert client.post("/api/telephony/admin-password", json={"password": bad, "confirm": True}, **A).status_code == 422
    # a failure of the PBX saves nothing
    helper.fail["admin.password.set"] = "gen_failed"
    assert client.post("/api/telephony/admin-password", json={"confirm": True}, **A).status_code == 422
    assert client.get("/api/telephony/admin-password", **A).json()["configured"] is False
    del helper.fail["admin.password.set"]
    # generated: the helper got it, the answer and the audit do not carry it, reveal does (audited)
    r = client.post("/api/telephony/admin-password", json={"confirm": True}, **A)
    assert r.status_code == 200 and r.json()["configured"] is True and r.json()["pbx"]["set"] is True
    pwd = helper.admin_pwd
    assert pwd and len(pwd) == 16 and pwd not in r.text and pwd not in client.get("/api/telephony/admin-password", **A).text
    rv = client.post("/api/telephony/admin-password/reveal", **A)
    assert rv.status_code == 200 and rv.json()["password"] == pwd and "no-store" in rv.headers["cache-control"]
    # typed one replaces it
    assert client.post("/api/telephony/admin-password", json={"password": "Typed1234567890", "confirm": True}, **A).status_code == 200
    assert client.post("/api/telephony/admin-password/reveal", **A).json()["password"] == "Typed1234567890" == helper.admin_pwd

    async def audit():
        async with AsyncSessionLocal() as db:
            return [str(x) for x in (await db.execute(text("SELECT action || ' ' || coalesce(details::text, '') FROM audit_logs WHERE action LIKE 'PBX_ADMIN_PWD%' OR action = 'PBX_EXT_ROTATE'"))).scalars().all()]
    rows = run(client, audit)
    assert any(r.startswith("PBX_ADMIN_PWD_REVEAL") for r in rows) and any(r.startswith("PBX_EXT_ROTATE") and '"ext": "203"' in r for r in rows)
    assert not any(pwd in r or "Typed1234567890" in r for r in rows)


def test_live_stream_frames_and_permissions(ctx):
    from app.services.pbx import events as ev
    client, h, u, cids = ctx
    assert client.get("/api/telephony/live/stream", headers=h["none"]).status_code == 403
    assert client.get("/api/telephony/live/stream", headers=h["all"]).status_code == 409        # no extension of his own: nothing to wait for

    class FakePubSub:
        def __init__(self, msgs):
            self.msgs, self.closed = list(msgs), False

        async def get_message(self, ignore_subscribe_messages=True, timeout=0):
            return self.msgs.pop(0) if self.msgs else None

        async def unsubscribe(self, *a):
            pass

        async def aclose(self):
            self.closed = True

    class FakeRedis:
        async def aclose(self):
            pass

    async def collect(msgs, disconnect_after):
        ps, n, out = FakePubSub(msgs), [0], []

        async def gone():
            n[0] += 1
            return n[0] > disconnect_after
        async for f in ev.frames(FakeRedis(), ps, gone):
            out.append(f)
        return out, ps
    # hello first; a burst of two messages is ONE tick; an idle wait is a heartbeat; the pub/sub is closed at the end
    out, ps = asyncio.run(collect([{"data": b"1"}, {"data": b"1"}, None, None], 2))
    assert out[0].startswith("retry: 3000\nevent: hello") and ps.closed
    assert out.count("event: tick\ndata: 1\n\n") == 1 and any(f.startswith(": hb") for f in out)

    async def real():
        r, ps = await ev.open_stream()
        try:
            await ev.publish()
            for _ in range(4):                                       # the first reads may be the subscribe confirmation
                m = await ps.get_message(ignore_subscribe_messages=True, timeout=1)
                if m:
                    return m["data"]
        finally:
            await ps.unsubscribe(ev.CHANNEL)
            await ps.aclose()
            await r.aclose()
    assert asyncio.run(real()) in (b"1", "1")


def _fixture_template():
    return json.load(open(Path(__file__).parent / "fixtures" / "pbx_helper" / "template.get.json"))["data"]["xml"]


def test_apply_blf_pure():
    from app.services.pbx import template as tpl
    xml = _fixture_template()
    rows, slots = tpl.program_keys(xml)
    assert slots == 11 and [r["ext"] for r in rows] == ["200", "201", "202", "205", "204", "208", "203", "206", "207"] and rows[0]["label"] == "תוריכזמ"     # key 5 (type 60) is not BLF
    new, changed, n = tpl.apply_blf(xml, [{"ext": "201", "label": "Arie"}, {"ext": "202", "label": "טומר"}])
    d = dict(tpl.parse_all(new))
    assert n == 11 and (d["ProgramKey1Type"], d["ProgramKey1Value"], d["ProgramKey1Label"]) == ("59", "201", "Arie") and d["ProgramKey2Label"] == "טומר"
    assert all(d[f"ProgramKey{i}Type"] == "0" and d[f"ProgramKey{i}Value"] == "" and d[f"ProgramKey{i}Label"] == "" for i in range(3, 12))     # the rest is cleared
    assert d["ProgramKey2Account"] == "1" and d["SettingRingerText1"] == "ring2" and "Aom1ProgramKey1Type" in d                              # the rest of the template is kept
    assert not any(k in d for k in ("SipAdminPwd", "Account1UserName")) and all(c["id"].startswith("ProgramKey") for c in changed)
    with pytest.raises(ValueError, match="too_many_keys"):
        tpl.apply_blf(xml, [{"ext": str(200 + i), "label": ""} for i in range(12)])
    with pytest.raises(ValueError, match="no_slots"):
        tpl.apply_blf('<setting id="X" value="1"/>', [{"ext": "201", "label": ""}])
    assert dict(tpl.parse_all(tpl.apply_blf(xml, [{"ext": "201", "label": 'a"b'}])[0]))["ProgramKey1Label"] == 'a"b'                           # attribute-safe round trip


def test_blf_endpoints(ctx, monkeypatch):
    from app.services.pbx import store as pbx_store
    from app.services.pbx.client import PbxClient
    from app.services.pbx.demo import FakeHelper, FakeTransport
    client, h, u, cids = ctx
    helper = FakeHelper(template=_fixture_template())
    monkeypatch.setattr(pbx_store, "build_client", lambda row: PbxClient(FakeTransport(helper)))
    A = {"headers": h["admin"]}
    assert client.put("/api/telephony/settings", json={"enabled": True, "simulate": True}, **A).status_code == 200
    run(client, _reset_blf)
    T, R = {"headers": h["tpl"]}, {"headers": h["tplro"]}
    for who in ("none", "own", "all"):
        assert client.get("/api/telephony/blf", headers=h[who]).status_code == 403
    assert client.put("/api/telephony/blf", json={"rows": []}, **R).status_code == 403              # read alone does not save
    assert client.post("/api/telephony/blf/generate", **R).status_code == 403
    # nothing saved yet: the keys the template has now are offered as the start
    g = client.get("/api/telephony/blf", **R).json()
    assert g["source"] == "template" and g["slots"] == 11 and g["rows"][1] == {"ext": "201", "label": "הירא"} and g["label_max"] == 24
    assert client.post("/api/telephony/blf/generate", **T).status_code == 422                        # an empty list: nothing to lay over
    for bad in ([{"ext": "20 1", "label": ""}], [{"ext": "201", "label": "a"}, {"ext": "201", "label": "b"}], [{"ext": "201", "label": "x<y"}], [{"ext": "201", "label": "x" * 25}]):
        assert client.put("/api/telephony/blf", json={"rows": bad}, **T).status_code == 422
    rows = [{"ext": "201", "label": " Arie "}, {"ext": "202", "label": "תומר"}]
    assert client.put("/api/telephony/blf", json={"rows": rows}, **T).json()["rows"][0]["label"] == "Arie"
    g = client.get("/api/telephony/blf", **R).json()
    assert g["source"] == "saved" and [r["ext"] for r in g["rows"]] == ["201", "202"]
    r = client.post("/api/telephony/blf/generate", **T)
    assert r.status_code == 200 and r.json()["slots"] == 11 and 'id="ProgramKey2Label" value="תומר"' in r.json()["xml"] and helper.template == _fixture_template()    # nothing written to the PBX
    p = client.post("/api/telephony/template/preview", json={"xml": r.json()["xml"]}, **T)
    assert p.status_code == 200 and p.json()["changed"]                                                # the usual preview shows the difference
    helper.template = '<setting id="X" value="1" override="true"/>'
    assert client.post("/api/telephony/blf/generate", **T).status_code == 422                        # a template without ProgramKey slots
    run(client, _reset_blf)


async def _reset_blf():
    async with AsyncSessionLocal() as db:
        row = await db.get(PbxSettings, 1)
        if row is not None:
            row.blf_rows = []
            await db.commit()
