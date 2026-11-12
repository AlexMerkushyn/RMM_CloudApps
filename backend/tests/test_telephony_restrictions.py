"""
Telephony stage C2 — changing the limits of the PBX from the portal (services/pbx/restrictions.py, routers/telephony_restrictions.py; the fake helper v6
follows docs/asterisc/PROMPT_PBX_AGENT_HELPER_V6_C2.md). The real helper's answers are added to the fixtures when the PBX agent delivers v6.
"""
import json
from pathlib import Path

import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.pbx import PbxSettings
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.pbx import restrictions as rs
from app.services.pbx.client import PbxClient
from app.services.pbx.contract import PbxError
from app.services.pbx.demo import FakeHelper, FakeTransport

P = "tpr"


def test_pattern_matcher_and_unsafe_rules():
    assert rs.matches("0[2-9]X.", "0501234567") and rs.matches("1800X.", "1800800800") and rs.matches("+972X.", "+972501234567") and not rs.matches("0[2-9]X.", "00441234567")
    assert rs.matches("0X.", "00441234567") and rs.matches("+X.", "+441234567") and rs.matches("1X.", "1900123456") and rs.matches("00X.", "0012125550100") and rs.matches("ZXX", "112")
    safe = ["0[2-9]X.", "+972X.", "972X.", "1800X.", "1801X.", "1700X.", "1599X.", "1222X.", "00972X."]
    assert all(rs.pattern_problem(p, False) is None for p in safe)
    for bad in ("0X.", "+X.", "00X.", "1X.", "19XXXXXXXX", "X.", ".", "N.", "Z.", "*X", "*"):
        assert rs.pattern_problem(bad, False) == "unsafe_pattern", bad
    assert rs.pattern_problem("*22XX", False) is None and rs.pattern_problem("*22X.", False) == "unsafe_pattern" and rs.pattern_problem("*22X.", True) is None      # a bounded code is fine, an open-ended one is not
    assert rs.pattern_problem("00X.", True) is None and rs.pattern_problem("+X.", True) is None and rs.pattern_problem("X.", True) == "unsafe_pattern"      # with a PIN: abroad is the point
    assert rs.pattern_problem("0 5", False) == "bad_request" and rs.pattern_problem("a" * 33, False) == "bad_request" and rs.pattern_problem("", False) == "bad_request"
    assert rs.clean_patterns(["1800X.", "0[2-9]X.", "1800X."], False) == ["0[2-9]X.", "1800X."]
    for bad in ([], None, "x", ["0[2-9]X.", 5]):
        with pytest.raises(PbxError):
            rs.clean_patterns(bad, False)
    with pytest.raises(PbxError) as e:
        rs.clean_patterns(["0[2-9]X.", "+X."], False)
    assert e.value.code == "unsafe_pattern"


def test_argument_rules_and_digest():
    assert rs.clean_args("trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 8, "evil": 1}) == {"trunk": "Bezeq", "maxchans": 8}
    assert rs.clean_args("ext.max_contacts.set", {"ext": "201", "max_contacts": 2}) == {"ext": "201", "max_contacts": 2}
    assert rs.clean_args("change.rollback", {"change_id": "20261111-233500-ab12"}) == {"change_id": "20261111-233500-ab12"}
    for op, a in (("trunk.maxchans.set", {"trunk": "B", "maxchans": 51}), ("trunk.maxchans.set", {"trunk": "B", "maxchans": True}), ("trunk.maxchans.set", {"trunk": "", "maxchans": 5}),
                  ("ext.max_contacts.set", {"ext": "201", "max_contacts": 0}), ("ext.max_contacts.set", {"ext": "20a", "max_contacts": 2}), ("change.rollback", {"change_id": "../etc"}),
                  ("route.patterns.set", {"route": "", "patterns": []}), ("pin.add", {})):
        with pytest.raises(PbxError):
            rs.clean_args(op, a)
    d = [{"object": "trunk:Bezeq", "field": "maxchans", "before": 8, "after": 6}]
    assert rs.digest(d) == rs.digest(json.loads(json.dumps(d))) and rs.digest(d) != rs.digest([{**d[0], "after": 7}]) and len(rs.digest(d)) == 64


def _call(helper, op, args):
    return helper.handle(op, args)


def test_fake_helper_v6_follows_the_contract():
    h = FakeHelper(version=6)
    ok = _call(h, "route.patterns.set", {"route": "Bezeq_Outbound", "patterns": ["0[2-9]X.", "+972X.", "1800X."]})                  # no dry_run: a preview
    assert ok["ok"] and ok["data"]["applied"] is False and ok["data"]["change_id"] is None and ok["data"]["diff"][0]["field"] == "patterns" and h.changes == []
    for bad in ({"dry_run": "false"}, {"dry_run": 0}, {"dry_run": False}):                                                           # only a real False writes, and only with a reason
        r = _call(h, "trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 6, **bad})
        assert r["ok"] is False and r["error"] == "bad_request"
    assert _call(h, "route.patterns.set", {"route": "Emergency", "patterns": ["112"]})["error"] == "emergency_route"
    assert _call(h, "route.patterns.set", {"route": "Nope", "patterns": ["0X"]})["error"] == "unknown_route"
    assert _call(h, "route.patterns.set", {"route": "Bezeq_Outbound", "patterns": ["+X."]})["error"] == "unsafe_pattern"
    assert _call(h, "route.patterns.set", {"route": "International", "patterns": ["00X.", "+X."]})["ok"]                                  # with a PIN abroad is allowed
    assert _call(h, "trunk.maxchans.set", {"trunk": "Nope", "maxchans": 5})["error"] == "unknown_trunk" and _call(h, "ext.max_contacts.set", {"ext": "999", "max_contacts": 2})["error"] == "unknown_ext"
    assert _call(h, "ext.max_contacts.set", {"ext": "201", "max_contacts": 2, "extra": 1})["error"] == "bad_request"                    # a field of the contract only
    w1 = _call(h, "ext.max_contacts.set", {"ext": "206", "max_contacts": 2, "dry_run": False, "by": "tester", "reason": "two devices"})["data"]
    assert w1["applied"] and w1["reloaded"] and w1["change_id"] and w1["diff"] == [{"object": "ext:206", "field": "max_contacts", "before": 3, "after": 2}]
    assert _call(h, "ext.max_contacts.set", {"ext": "206", "max_contacts": 2, "dry_run": False, "reason": "again"})["data"] == {"change_id": None, "applied": False, "diff": [], "reloaded": False}    # already so
    w2 = _call(h, "trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 6, "dry_run": False, "reason": "limit"})["data"]
    assert [e["max_contacts"] for e in h._restr()["extensions"] if e["ext"] == "206"] == [2] and h._restr()["trunks"][0]["maxchans"] == 6
    lst = _call(h, "change.list", {})["data"]["changes"]
    assert [c["change_id"] for c in lst] == [w2["change_id"], w1["change_id"]] and lst[1]["by"] == "tester" and "diff" not in lst[0] and _call(h, "change.get", {"change_id": w1["change_id"]})["data"]["diff"]
    assert _call(h, "change.get", {"change_id": "20000101-000000-0000"})["error"] == "not_found"
    pre = _call(h, "change.rollback", {"change_id": w1["change_id"]})["data"]
    assert pre["applied"] is False and pre["diff"][0]["after"] == 3
    rb = _call(h, "change.rollback", {"change_id": w1["change_id"], "dry_run": False, "reason": "undo"})["data"]
    assert rb["applied"] and [e["max_contacts"] for e in h._restr()["extensions"] if e["ext"] == "206"] == [3]
    assert _call(h, "change.rollback", {"change_id": w1["change_id"], "dry_run": False, "reason": "undo"})["error"] == "conflict"          # already rolled back
    assert _call(h, "change.rollback", {"change_id": "20000101-000000-0000"})["error"] == "not_found"
    h2 = FakeHelper(version=6)
    a = _call(h2, "trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 7, "dry_run": False, "reason": "a"})["data"]
    _call(h2, "trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 5, "dry_run": False, "reason": "b"})
    assert _call(h2, "change.rollback", {"change_id": a["change_id"]})["error"] == "conflict"                                            # a newer change of the same object blocks it
    h3 = FakeHelper(version=6)
    for i in range(10):
        assert _call(h3, "trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 20 + i, "dry_run": False, "reason": "x"})["ok"]
    assert _call(h3, "trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 40, "dry_run": False, "reason": "x"})["error"] == "rate_limited"
    assert _call(FakeHelper(version=5), "trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 6})["error"] == "bad_request"                    # an older helper has no writes


def _fx(name):
    return json.loads((Path(__file__).parent / "fixtures" / "pbx_helper" / f"{name}.json").read_text(encoding="utf-8"))


def test_real_answers_of_the_write_operations():
    """Helper v6 (PBX report 2026-11-12 helper-v6-c2): the REAL answers of preview / write / rollback / journal / errors are read by the client; the fake has the same keys."""
    import asyncio

    class One:
        def __init__(self, name):
            self.name = name

        async def call(self, op, args, timeout):
            return _fx(self.name)

    def run(name, op="route.patterns.set", args=None, dry_run=True, **kw):
        return asyncio.run(PbxClient(One(name)).change(op, args or {"route": "Bezeq_Outbound", "patterns": ["0[2-9]X."]}, dry_run=dry_run, **kw))
    pre = run("route.patterns.set.preview")
    assert pre["applied"] is False and pre["change_id"] is None and pre["diff"][0]["object"] == "route:Bezeq_Outbound" and "*22X." in pre["diff"][0]["after"] and "1222X." in pre["diff"][0]["before"]
    assert rs.digest(pre["diff"]) == rs.digest(_fx("route.patterns.set.preview")["data"]["diff"])
    w = run("ext.max_contacts.set.applied", "ext.max_contacts.set", {"ext": "206", "max_contacts": 2}, dry_run=False, by="u", reason="two devices")
    assert w["applied"] and w["reloaded"] and w["change_id"] == "20261112-001142-cb75" and rs.CHANGE_ID_RE.match(w["change_id"]) and w["diff"][0] == {"object": "ext:206", "field": "max_contacts", "before": 3, "after": 2}
    assert run("trunk.maxchans.set.preview", "trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 10})["diff"][0]["after"] == 10
    assert run("ext.max_contacts.set.preview", "ext.max_contacts.set", {"ext": "206", "max_contacts": 2})["diff"][0]["before"] == 3
    rb = run("change.rollback.preview", "change.rollback", {"change_id": "20261112-001142-cb75"})
    assert rb["diff"][0]["before"] == 2 and rb["diff"][0]["after"] == 3 and run("change.rollback.applied", "change.rollback", {"change_id": "20261112-001142-cb75"}, dry_run=False, reason="undo")["applied"]
    one = asyncio.run(PbxClient(One("change.get")).change_get("20261112-001142-cb75"))
    assert one["diff"] and one["rollbackable"] and not one["rolled_back"] and one["by"] == "pbx-agent"
    lst = asyncio.run(PbxClient(One("change.list.after_write")).changes())
    assert "20261112-001142-cb75" in [c["change_id"] for c in lst] and all(set(c) == {"change_id", "at", "op", "by", "reason", "summary", "rollbackable", "rolled_back"} for c in lst)
    assert [c["rolled_back"] for c in lst if c["change_id"] in ("20261112-001142-cb75", "20261112-001149-677b")] == [True, True]
    assert len(asyncio.run(PbxClient(One("change.list")).changes())) == 10                      # the journal as the owner left it before the C3/C4 tests
    for name, code, extra in (("err.route.patterns.set.unsafe_pattern", "unsafe_pattern", "international"), ("err.route.patterns.set.emergency_route", "emergency_route", None),
                              ("err.route.patterns.set.unknown_route", "unknown_route", None), ("err.route.patterns.set.bad_request_dry_run", "bad_request", None),
                              ("err.route.patterns.set.bad_request_reason", "bad_request", None), ("err.change.rollback.conflict", "conflict", "20261112-001149-677b"),
                              ("err.change.rollback.already", "conflict", "already"), ("err.change.rollback.of_rollback", "conflict", None)):
        with pytest.raises(PbxError) as e:
            run(name)
        assert e.value.code == code and (extra is None or extra in e.value.message), name
    with pytest.raises(PbxError) as e:
        run("err.trunk.maxchans.set.unknown_trunk", "trunk.maxchans.set", {"trunk": "Nope", "maxchans": 5})
    assert e.value.code == "unknown_trunk"
    with pytest.raises(PbxError) as e:
        run("err.ext.max_contacts.set.unknown_ext", "ext.max_contacts.set", {"ext": "999", "max_contacts": 2})
    assert e.value.code == "unknown_ext"
    with pytest.raises(PbxError) as e:
        asyncio.run(PbxClient(One("err.change.get.not_found")).change_get("20261112-001142-cb75"))
    assert e.value.code == "not_found"
    # the fake answers with the same keys as the real helper
    h = FakeHelper(version=6)
    fake = h.handle("ext.max_contacts.set", {"ext": "206", "max_contacts": 2, "dry_run": False, "by": "u", "reason": "x"})["data"]
    assert set(fake) == set(w) and set(h.handle("change.get", {"change_id": fake["change_id"]})["data"]) == set(_fx("change.get")["data"])
    assert set(h.handle("change.list", {})["data"]["changes"][0]) == set(lst[0])


def test_real_answers_of_c3_c4_helper_v7():
    """Helper v7 (PBX report 2026-11-12 helper-v7-c3c4): the REAL answers of PIN / fail2ban / unban / lockdown are read by the client; the fake has the same keys."""
    import asyncio

    class One:
        def __init__(self, name):
            self.name = name

        async def call(self, op, args, timeout):
            return _fx(self.name)

    def run(name, op, args, dry_run=True, **kw):
        return asyncio.run(PbxClient(One(name)).change(op, args, dry_run=dry_run, **kw))
    pre = run("pin.add.preview", "pin.add", {"pinset": 2})
    assert pre["diff"] == [{"object": "pinset:2", "field": "pins", "before": 1, "after": 2}] and pre["change_id"] is None
    assert run("pin.clear.preview", "pin.clear", {"pinset": 2})["diff"][0]["after"] == 0
    add = run("pin.add.applied", "pin.add", {"pinset": 3, "pin": "48291637"}, dry_run=False, by="u", reason="r")
    assert add["applied"] and add["reloaded"] and rs.CHANGE_ID_RE.match(add["change_id"]) and "48291637" not in json.dumps(add)
    assert run("pin.clear.applied", "pin.clear", {"pinset": 3}, dry_run=False, reason="r")["diff"][0]["before"] == 1
    f2b = run("fail2ban.set.preview", "fail2ban.set", {"jail": "asterisk-iptables", "bantime_s": 7200})
    assert f2b["diff"] == [{"object": "jail:asterisk-iptables", "field": "bantime_s", "before": 3600, "after": 7200}]
    assert run("fail2ban.set.preview_nochange", "fail2ban.set", {"jail": "asterisk-iptables", "bantime_s": 3600})["diff"] == []
    f2b_done = run("fail2ban.set.applied", "fail2ban.set", {"jail": "asterisk-iptables", "bantime_s": 7200}, dry_run=False, reason="r")
    assert f2b_done["reloaded"]
    assert run("change.rollback.fail2ban.applied", "change.rollback", {"change_id": "20261112-072133-d7b4"}, dry_run=False, reason="r")["diff"][0]["after"] == 3600
    ub = run("fail2ban.unban.preview", "fail2ban.unban", {"ip": "192.0.2.77"})
    assert ub["diff"][0] == {"object": "ban:192.0.2.77", "field": "jails", "before": ["asterisk-iptables"], "after": []}
    assert run("fail2ban.unban.preview_not_banned", "fail2ban.unban", {"ip": "192.0.2.78"})["diff"] == []
    assert run("fail2ban.unban.applied", "fail2ban.unban", {"ip": "192.0.2.77"}, dry_run=False, reason="r")["reloaded"] is False
    lk = run("lockdown.preview", "lockdown", {"on": True})
    assert lk["diff"] == [{"object": "lockdown", "field": "on", "before": False, "after": True}] and lk["note"].endswith("active outgoing calls are not cut")
    assert run("lockdown.preview_off", "lockdown", {"on": False})["diff"] == []
    on = run("lockdown.applied", "lockdown", {"on": True}, dry_run=False, reason="r")
    assert on["applied"] and on["reloaded"] and run("lockdown.applied_off", "lockdown", {"on": False}, dry_run=False, reason="r")["diff"][0]["after"] is False
    errs = (("err.pin.add.unknown_pinset", "pin.add", {"pinset": 99}, "unknown_pinset", None), ("err.pin.add.bad_request_format", "pin.add", {"pinset": 2, "pin": "12"}, "bad_request", None),
            ("err.pin.add.too_simple", "pin.add", {"pinset": 2, "pin": "1234"}, "bad_request", None), ("err.pin.add.conflict", "pin.add", {"pinset": 2, "pin": "48291637"}, "conflict", "already"),
            ("err.pin.add.no_pin", "pin.add", {"pinset": 2}, "bad_request", None), ("err.pin.clear.unknown_pinset", "pin.clear", {"pinset": 99}, "unknown_pinset", None),
            ("err.fail2ban.set.unknown_jail", "fail2ban.set", {"jail": "sshd", "bantime_s": 600}, "unknown_jail", None), ("err.fail2ban.set.locked", "fail2ban.set", {"jail": "recidive", "bantime_s": 600}, "locked", "סיסמה"),
            ("err.fail2ban.set.bad_request", "fail2ban.set", {"jail": "recidive", "bantime_s": 5}, "bad_request", None), ("err.fail2ban.unban.bad_request", "fail2ban.unban", {"ip": "x"}, "bad_request", None),
            ("err.lockdown.bad_request", "lockdown", {"on": True}, "bad_request", None), ("err.lockdown.change_rollback", "change.rollback", {"change_id": "20261112-072141-8d27"}, "conflict", "opposite"),
            ("err.change.rollback.not_rollbackable", "change.rollback", {"change_id": "20261112-072024-6889"}, "conflict", "cannot be rolled back"))
    for name, op, args, code, extra in errs:
        with pytest.raises(PbxError) as e:
            run(name, op, args)
        assert e.value.code == code and (extra is None or extra in e.value.message), name
    rg = _fx("restrictions.get.lockdown_on")["data"]["lockdown"]
    assert rg["on"] is True and set(rg) == {"on", "since", "by", "reason"} and _fx("restrictions.get")["data"]["lockdown"] == {"on": False}
    jl = asyncio.run(PbxClient(One("change.list.after_write")).changes())
    assert [c["op"] for c in jl][:2] == ["lockdown", "lockdown"] and next(c for c in jl if c["op"] == "pin.add")["rollbackable"] is False and next(c for c in jl if c["op"] == "fail2ban.set")["rollbackable"] is True
    # the fake answers with the same keys
    h = FakeHelper(version=7)
    for op, args, real in (("pin.add", {"pinset": 2, "pin": "48291637"}, add), ("fail2ban.set", {"jail": "asterisk-iptables", "bantime_s": 7200}, f2b_done), ("lockdown", {"on": True}, on)):
        got = h.handle(op, {**args, "dry_run": False, "by": "u", "reason": "x"})
        assert got["ok"] and set(got["data"]) == set(real), (op, got)


def test_client_change_rules():
    import asyncio
    h = FakeHelper(version=6)
    c = PbxClient(FakeTransport(h))
    pre = asyncio.run(c.change("trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 6}, dry_run=True, by="u"))
    assert pre["applied"] is False and h.changes == [] and h.calls[-1][1]["dry_run"] is True
    with pytest.raises(PbxError):
        asyncio.run(c.change("trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 6}, dry_run=False, by="u"))                         # a real write needs a reason
    with pytest.raises(PbxError):
        asyncio.run(c.change("pin.add", {}, dry_run=True))
    done = asyncio.run(c.change("trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 6}, dry_run=False, by="u", reason="why"))
    assert done["applied"] and h.calls[-1][1] == {"trunk": "Bezeq", "maxchans": 6, "dry_run": False, "by": "u", "reason": "why"}
    assert asyncio.run(c.change_get(done["change_id"]))["reason"] == "why"


def test_restrictions_change_api_flow(app_client, monkeypatch):
    """preview → apply with the digest → audit → rollback; wrong digest / no reason / no permission / old helper / unsafe pattern are refused; nothing else is sent."""
    from app.routers import telephony_restrictions as tr
    from app.services.pbx import store as pbx_store
    from app.services.pbx.contract import ERRORS
    client = app_client
    assert {"unsafe_pattern", "conflict", "verify_failed", "unknown_route", "emergency_route", "not_found", "unknown_trunk"} <= set(ERRORS)
    helper = FakeHelper(version=6)
    monkeypatch.setattr(pbx_store, "build_client", lambda row: PbxClient(FakeTransport(helper)))
    tr._cache.clear()

    async def setup():
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": P + "%"})
            await db.execute(delete(User).where(User.username.like(P + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(P + "%")))
            heads = {}
            for n, perms in (("w", {"telephony.restrictions": "write", "system.modules": "write"}), ("r", {"telephony.restrictions": "read"}), ("set", {"telephony.settings": "write"})):
                g = UserGroup(name=f"{P}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{P}_{n}", email=f"{P}_{n}@example.com", full_name=n, hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                heads[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            row = await db.get(PbxSettings, 1)
            saved = None if row is None else {c.name: getattr(row, c.name) for c in PbxSettings.__table__.columns}
            if row is None:
                row = PbxSettings(id=1)
                db.add(row)
            row.enabled, row.simulate, row.host, row.host_key, row.private_key_enc = True, False, "127.0.0.1", "ssh-ed25519 AAAA", b"x"
            await db.commit()
            return heads, saved

    async def audit(action):
        async with AsyncSessionLocal() as db:
            return [dict(r._mapping) for r in (await db.execute(text("SELECT action, status, details FROM audit_logs WHERE user_name = :u AND action = :a ORDER BY timestamp"),
                                                                {"u": f"{P}_w", "a": action})).all()]

    async def teardown(saved):
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": P + "%"})
            await db.execute(delete(User).where(User.username.like(P + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(P + "%")))
            row = await db.get(PbxSettings, 1)
            if saved is None:
                if row is not None:
                    await db.delete(row)
            elif row is not None:
                for k, v in saved.items():
                    setattr(row, k, v)
            await db.commit()
    heads, saved = client.portal.call(setup)
    was_on = client.get("/api/system/modules", headers=heads["w"]).json().get("telephony", False)
    client.patch("/api/system/modules/telephony", json={"enabled": True}, headers=heads["w"])
    W, R = heads["w"], heads["r"]
    body = {"op": "trunk.maxchans.set", "args": {"trunk": "Bezeq", "maxchans": 6}}
    try:
        for who in ("r", "set"):                                                                                                              # read-only / unrelated permission: no writing
            assert client.post("/api/telephony/restrictions/preview", json=body, headers=heads[who]).status_code == 403
            assert client.post("/api/telephony/restrictions/apply", json={**body, "reason": "x", "digest": "d"}, headers=heads[who]).status_code == 403
        pv = client.post("/api/telephony/restrictions/preview", json=body, headers=W)
        assert pv.status_code == 200 and pv.json()["changed"] and pv.json()["diff"] == [{"object": "trunk:Bezeq", "field": "maxchans", "before": 8, "after": 6}] and helper.changes == []
        digest = pv.json()["digest"]
        assert client.post("/api/telephony/restrictions/apply", json={**body, "digest": digest}, headers=W).status_code == 422                 # no reason
        assert client.post("/api/telephony/restrictions/apply", json={**body, "reason": "x", "digest": "0" * 64}, headers=W).status_code == 409   # not what was shown
        assert client.post("/api/telephony/restrictions/apply", json={**body, "reason": "x"}, headers=W).status_code == 409                    # no digest at all
        assert helper.changes == []
        bad_args = [{"op": "trunk.maxchans.set", "args": {"trunk": "Bezeq", "maxchans": 99}}, {"op": "ext.max_contacts.set", "args": {"ext": "201", "max_contacts": 9}},
                    {"op": "route.patterns.set", "args": {"route": "Bezeq_Outbound", "patterns": ["0[2-9]X.", "+X."]}}, {"op": "route.patterns.set", "args": {"route": "Emergency", "patterns": ["112"]}},
                    {"op": "route.patterns.set", "args": {"route": "Nope", "patterns": ["0X"]}}, {"op": "change.rollback", "args": {"change_id": "x"}}]
        assert [client.post("/api/telephony/restrictions/preview", json=b, headers=W).status_code for b in bad_args] == [422] * 6
        assert client.post("/api/telephony/restrictions/preview", json={"op": "ext.rotate_secret", "args": {}}, headers=W).status_code == 422             # not an operation of this contract
        ok = client.post("/api/telephony/restrictions/apply", json={**body, "reason": "peak was 6", "digest": digest}, headers=W)
        assert ok.status_code == 200 and ok.json()["applied"] and ok.json()["reloaded"] and ok.json()["change_id"] and len(helper.changes) == 1
        assert helper.changes[0]["by"] == f"{P}_w" and helper.changes[0]["reason"] == "peak was 6"
        assert client.post("/api/telephony/restrictions/apply", json={**body, "reason": "again", "digest": digest}, headers=W).status_code == 409    # already so: nothing to change
        au = client.portal.call(audit, "PBX_RESTRICTION_CHANGE")
        assert len(au) == 1 and au[0]["details"]["change_id"] == ok.json()["change_id"] and au[0]["details"]["diff"][0]["after"] == 6 and au[0]["details"]["reason"] == "peak was 6"
        # the view shows the change, the helper's journal is readable
        tr._cache.clear()
        view = client.get("/api/telephony/restrictions", headers=R).json()
        assert view["trunks"][0]["maxchans"] == 6 and view["changes"][0]["change_id"] == ok.json()["change_id"]
        one = client.get(f"/api/telephony/restrictions/changes/{ok.json()['change_id']}", headers=R)
        assert one.status_code == 200 and one.json()["diff"][0]["field"] == "maxchans" and client.get("/api/telephony/restrictions/changes/zzz", headers=R).status_code == 404
        # rollback: preview → apply
        rb = {"op": "change.rollback", "args": {"change_id": ok.json()["change_id"]}}
        rpv = client.post("/api/telephony/restrictions/preview", json=rb, headers=W).json()
        assert rpv["diff"][0]["before"] == 6 and rpv["diff"][0]["after"] == 8
        assert client.post("/api/telephony/restrictions/apply", json={**rb, "reason": "undo", "digest": rpv["digest"]}, headers=W).status_code == 200 and helper._restr()["trunks"][0]["maxchans"] == 8
        assert client.post("/api/telephony/restrictions/apply", json={**rb, "reason": "undo", "digest": rpv["digest"]}, headers=W).status_code in (409,)       # already rolled back
        # the PIN count and the emergency route stay as they are; an older helper refuses writing at all
        helper.version = 5
        old = client.post("/api/telephony/restrictions/preview", json=body, headers=W)
        assert old.status_code == 409 and "6" in old.json()["detail"]
        helper.version = 6
        # the helper's refusal is shown, not hidden
        helper.fail["trunk.maxchans.set"] = "locked"
        assert client.post("/api/telephony/restrictions/preview", json=body, headers=W).status_code == 409
        del helper.fail["trunk.maxchans.set"]
        sent = [c[0] for c in helper.calls]
        assert not set(sent) & {"ext.rotate_secret", "phones.put", "template.put", "admin.password.set"}
    finally:
        client.patch("/api/system/modules/telephony", json={"enabled": was_on}, headers=W)
        client.portal.call(teardown, saved)
        tr._cache.clear()


def test_c3_c4_argument_rules():
    assert rs.clean_args("pin.add", {"pinset": 2}) == {"pinset": 2} and rs.clean_args("pin.add", {"pinset": 2, "pin": "739204"}) == {"pinset": 2, "pin": "739204"}
    for bad in ({"pinset": 2, "pin": "1234"}, {"pinset": 2, "pin": "111111"}, {"pinset": 2, "pin": "98765"}, {"pinset": 2, "pin": "12ab56"}, {"pinset": 2, "pin": "123"}, {"pinset": 0}, {"pinset": True}, {"pinset": "2"}):
        with pytest.raises(PbxError):
            rs.clean_args("pin.add", bad)
    assert rs.clean_args("pin.clear", {"pinset": 2, "pin": "739204"}) == {"pinset": 2}                           # a PIN is never sent with a clear
    assert rs.clean_args("fail2ban.set", {"jail": "asterisk-iptables", "bantime_s": 7200, "x": 1}) == {"jail": "asterisk-iptables", "bantime_s": 7200}
    for bad in ({"jail": "asterisk-iptables"}, {"jail": "a b", "bantime_s": 100}, {"jail": "x", "bantime_s": 59}, {"jail": "x", "maxretry": 51}, {"jail": "x", "findtime_s": 86401}, {"jail": "x", "maxretry": True}):
        with pytest.raises(PbxError):
            rs.clean_args("fail2ban.set", bad)
    assert rs.clean_args("fail2ban.unban", {"ip": "203.0.113.9"}) == {"ip": "203.0.113.9"} and rs.clean_args("fail2ban.unban", {"ip": "2001:db8::1"})["ip"] == "2001:db8::1"
    for bad in ({"ip": "999.1.1.1"}, {"ip": "1.2.3.0/24"}, {"ip": ""}, {}):
        with pytest.raises(PbxError):
            rs.clean_args("fail2ban.unban", bad)
    assert rs.clean_args("lockdown", {"on": True}) == {"on": True}
    for bad in ({"on": "true"}, {"on": 1}, {}):
        with pytest.raises(PbxError):
            rs.clean_args("lockdown", bad)
    assert rs.pin_too_simple("1234") and rs.pin_too_simple("0000") and rs.pin_too_simple("987654") and not rs.pin_too_simple("739204")
    pins = {rs.new_pin() for _ in range(200)}
    assert all(len(p) == 6 and p.isdigit() and not rs.pin_too_simple(p) for p in pins) and len(pins) > 100


def test_fake_helper_v7_follows_the_contract():
    h = FakeHelper(version=7)
    pre = _call(h, "pin.add", {"pinset": 2})["data"]                                                            # a preview needs no PIN
    assert pre["diff"] == [{"object": "pinset:2", "field": "pins", "before": 1, "after": 2}] and pre["applied"] is False and h.changes == []
    assert _call(h, "pin.add", {"pinset": 2, "dry_run": False, "reason": "x"})["error"] == "bad_request"          # a real write needs the PIN
    assert _call(h, "pin.add", {"pinset": 9})["error"] == "unknown_pinset" and _call(h, "pin.add", {"pinset": 2, "pin": "1111"})["error"] == "bad_request"
    assert _call(h, "pin.add", {"pinset": 2, "pin": "482913", "dry_run": False, "reason": "x"})["error"] == "conflict"                  # already in the set
    w = _call(h, "pin.add", {"pinset": 2, "pin": "739204", "dry_run": False, "reason": "new technician"})["data"]
    assert w["applied"] and h._restr()["pinsets"][0]["pins"] == 2 and "739204" not in json.dumps(w) and "739204" not in json.dumps(_call(h, "change.list", {})["data"])
    assert _call(h, "change.rollback", {"change_id": w["change_id"]})["error"] == "conflict"                           # a PIN add cannot be rolled back
    assert _call(h, "pin.clear", {"pinset": 2})["data"]["diff"][0]["after"] == 0 and h._restr()["pinsets"][0]["pins"] == 2
    f1 = _call(h, "fail2ban.set", {"jail": "asterisk-iptables", "bantime_s": 7200, "maxretry": 5, "dry_run": False, "reason": "longer bans"})["data"]
    assert [d["field"] for d in f1["diff"]] == ["bantime_s"] and h._f2b()["jails"]["asterisk-iptables"]["bantime_s"] == 7200                     # only a changed field is in the diff
    assert _call(h, "fail2ban.set", {"jail": "nope", "bantime_s": 100})["error"] == "unknown_jail" and _call(h, "fail2ban.set", {"jail": "asterisk-iptables"})["error"] == "bad_request"
    h._f2b()["protect"] = True
    assert _call(h, "fail2ban.set", {"jail": "asterisk-iptables", "bantime_s": 100})["error"] == "locked"                  # a password-rotation protection is active
    h._f2b()["protect"] = False
    back = _call(h, "change.rollback", {"change_id": f1["change_id"], "dry_run": False, "reason": "undo"})["data"]
    assert back["applied"] and h._f2b()["jails"]["asterisk-iptables"]["bantime_s"] == 3600
    h._f2b()["bans"].append({"jail": "asterisk-iptables", "ip": "203.0.113.9"})
    un = _call(h, "fail2ban.unban", {"ip": "203.0.113.9"})["data"]
    assert un["diff"] == [{"object": "ban:203.0.113.9", "field": "jails", "before": ["asterisk-iptables"], "after": []}] and _call(h, "fail2ban.unban", {"ip": "198.51.100.1"})["data"]["diff"] == []
    assert _call(h, "fail2ban.unban", {"ip": "x"})["error"] == "bad_request"
    on = _call(h, "lockdown", {"on": True})["data"]
    assert on["diff"] == [{"object": "lockdown", "field": "on", "before": False, "after": True}] and h._restr()["lockdown"] == {"on": False}
    assert _call(h, "lockdown", {"on": True, "dry_run": False, "reason": "incident"})["data"]["applied"] and h._restr()["lockdown"]["on"] is True
    assert _call(h, "lockdown", {"on": True})["data"]["diff"] == [] and _call(h, "lockdown", {"on": "yes"})["error"] == "bad_request"
    assert _call(h, "lockdown", {"on": False, "dry_run": False, "reason": "over"})["data"]["applied"] and h._restr()["lockdown"] == {"on": False}
    assert _call(h, "change.list", {})["data"]["changes"][0]["op"] == "lockdown"
    for i in range(10):                                                                                          # the lockdown has its own limit: 10 other writes do not block it
        _call(h, "fail2ban.set", {"jail": "ale-prov-auth", "maxretry": 11 + i, "dry_run": False, "reason": "x"})
    assert _call(h, "fail2ban.set", {"jail": "ale-prov-auth", "maxretry": 40, "dry_run": False, "reason": "x"})["error"] == "rate_limited"
    assert _call(h, "lockdown", {"on": True, "dry_run": False, "reason": "incident"})["ok"]
    assert _call(FakeHelper(version=6), "lockdown", {"on": True})["error"] == "bad_request"                              # helper 6 has no such operation


def test_restrictions_c3_c4_api_flow(app_client, monkeypatch):
    """PIN (shown once, never stored / audited / mailed), fail2ban, unban and the red button through the API; helper 6 refuses them; the bell shows the lockdown."""
    from app.routers import telephony_restrictions as tr
    from app.services import domain_email_service as des
    from app.services.pbx import store as pbx_store
    client = app_client
    helper = FakeHelper(version=7)
    monkeypatch.setattr(pbx_store, "build_client", lambda row: PbxClient(FakeTransport(helper)))
    mails = []

    async def fake_send(smtp, to, subject, body):
        mails.append((to, subject, body))
        return True, None

    async def fake_smtp(db):
        return object()
    monkeypatch.setattr(des, "send_html", fake_send)
    monkeypatch.setattr(des, "resolve_any_smtp", fake_smtp)
    tr._cache.clear()

    async def setup():
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": P + "%"})
            await db.execute(delete(User).where(User.username.like(P + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(P + "%")))
            heads = {}
            for n, perms in (("w", {"telephony.restrictions": "write", "system.modules": "write", "telephony.settings": "read"}), ("r", {"telephony.restrictions": "read", "telephony.settings": "read"})):
                g = UserGroup(name=f"{P}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{P}_{n}", email=f"{P}_{n}@example.com", full_name=n, hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                heads[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            row = await db.get(PbxSettings, 1)
            saved = None if row is None else {c.name: getattr(row, c.name) for c in PbxSettings.__table__.columns}
            if row is None:
                row = PbxSettings(id=1)
                db.add(row)
            row.enabled, row.simulate, row.host, row.host_key, row.private_key_enc = True, False, "127.0.0.1", "ssh-ed25519 AAAA", b"x"
            row.security_state = {"fail2ban": {"jails": [{"name": "asterisk-iptables", "bantime_s": 3600, "findtime_s": 3600, "maxretry": 5, "currently_banned": 0}], "bans": []}}
            await db.commit()
            return heads, saved

    async def audit_rows():
        async with AsyncSessionLocal() as db:
            return [dict(r._mapping) for r in (await db.execute(text("SELECT action, details FROM audit_logs WHERE user_name = :u"), {"u": f"{P}_w"})).all()]

    async def teardown(saved):
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": P + "%"})
            await db.execute(delete(User).where(User.username.like(P + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(P + "%")))
            row = await db.get(PbxSettings, 1)
            if saved is None:
                if row is not None:
                    await db.delete(row)
            elif row is not None:
                for k, v in saved.items():
                    setattr(row, k, v)
            await db.commit()
    heads, saved = client.portal.call(setup)
    was_on = client.get("/api/system/modules", headers=heads["w"]).json().get("telephony", False)
    client.patch("/api/system/modules/telephony", json={"enabled": True}, headers=heads["w"])
    W = heads["w"]

    def post(path, op, args, **kw):
        return client.post(f"/api/telephony/restrictions/{path}", json={"op": op, "args": args, **kw}, headers=W)

    def apply(op, args, reason="because"):
        pv = post("preview", op, args)
        assert pv.status_code == 200, pv.text
        return post("apply", op, args, reason=reason, digest=pv.json()["digest"])
    try:
        # PIN: the preview shows a count, the write returns the new PIN once
        pv = post("preview", "pin.add", {"pinset": 2, "pin": "739204"})                                           # a PIN sent with a preview is dropped, not used
        assert pv.status_code == 200 and pv.json()["diff"] == [{"object": "pinset:2", "field": "pins", "before": 1, "after": 2}] and "pin" not in helper.calls[-1][1]
        ok = apply("pin.add", {"pinset": 2, "pin": "111222"}, "new technician")
        assert ok.status_code == 200 and ok.headers["cache-control"] == "no-store" and len(ok.json()["secret"]["pin"]) == 6 and ok.json()["secret"]["pin"] != "111222"
        pin = ok.json()["secret"]["pin"]
        assert helper._restr()["pinsets"][0]["pins"] == 2 and pin in helper.pin_values[2]
        assert pin not in json.dumps(ok.json()["diff"]) and pin not in json.dumps(client.portal.call(audit_rows), default=str) and not any(pin in m[2] or pin in m[1] for m in mails) and mails
        assert pin not in client.get("/api/telephony/restrictions?refresh=true", headers=W).text
        assert all(pin not in json.dumps({k: v for k, v in c.items() if k not in ("undo",)}, default=str) for c in helper.changes)                  # not in the journal either
        tr._cache.clear()
        assert post("preview", "pin.add", {"pinset": 9}).status_code == 422
        clr = apply("pin.clear", {"pinset": 2}, "owner asked")
        assert clr.status_code == 200 and helper._restr()["pinsets"][0]["pins"] == 0 and "secret" not in clr.json()
        # fail2ban: set (rollbackable), the page's baseline, unban
        tr._cache.clear()
        view = client.get("/api/telephony/restrictions", headers=W).json()
        assert view["fail2ban"]["jails"][0]["name"] == "asterisk-iptables"
        f = apply("fail2ban.set", {"jail": "asterisk-iptables", "bantime_s": 7200}, "longer bans")
        assert f.status_code == 200 and helper._f2b()["jails"]["asterisk-iptables"]["bantime_s"] == 7200
        assert post("preview", "fail2ban.set", {"jail": "asterisk-iptables"}).status_code == 422 and post("preview", "fail2ban.set", {"jail": "nope", "maxretry": 3}).status_code == 422
        helper._f2b()["protect"] = True
        locked = post("preview", "fail2ban.set", {"jail": "asterisk-iptables", "bantime_s": 100})
        assert locked.status_code == 409 and "הגנה פעילה" in locked.json()["detail"]                                      # a clear explanation, not the helper's raw text
        helper._f2b()["protect"] = False
        rb = apply("change.rollback", {"change_id": f.json()["change_id"]}, "undo")
        assert rb.status_code == 200 and helper._f2b()["jails"]["asterisk-iptables"]["bantime_s"] == 3600
        helper._f2b()["bans"].append({"jail": "asterisk-iptables", "ip": "203.0.113.9"})
        assert apply("fail2ban.unban", {"ip": "203.0.113.9"}, "office was banned").status_code == 200 and helper._f2b()["bans"] == []
        assert post("preview", "fail2ban.unban", {"ip": "bad"}).status_code == 422
        assert apply("fail2ban.unban", {"ip": "203.0.113.9"}).status_code == 409                                              # nothing left to unban
        # the red button: on → the bell shows it at once → off
        assert post("preview", "lockdown", {"on": False}).json()["changed"] is False
        on = apply("lockdown", {"on": True}, "unknown calls abroad")
        assert on.status_code == 200 and helper._restr()["lockdown"]["on"] is True
        bell = [i for i in client.get("/api/notifications", headers=W).json()["items"] if i["key"].startswith("tplock:")]
        assert bell and bell[0]["severity"] == "error" and "חסומות" in bell[0]["title"]
        assert any("כפתור אדום" in m[1] for m in mails)
        off = apply("lockdown", {"on": False}, "incident over")
        assert off.status_code == 200 and helper._restr()["lockdown"] == {"on": False}
        assert not [i for i in client.get("/api/notifications", headers=W).json()["items"] if i["key"].startswith("tplock:")]
        # an older helper refuses these (and still takes the v6 operations)
        helper.version = 6
        old = post("preview", "lockdown", {"on": True})
        assert old.status_code == 409 and "7" in old.json()["detail"] and post("preview", "trunk.maxchans.set", {"trunk": "Bezeq", "maxchans": 5}).status_code == 200
        helper.version = 7
        assert not set(c[0] for c in helper.calls) & {"ext.rotate_secret", "phones.put", "template.put", "admin.password.set"}
    finally:
        client.patch("/api/system/modules/telephony", json={"enabled": was_on}, headers=W)
        client.portal.call(teardown, saved)
        tr._cache.clear()
