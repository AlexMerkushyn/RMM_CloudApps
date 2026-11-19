"""
Telephony stage B — security monitoring of the PBX (services/pbx/security.py, routers/telephony_security.py, the bell).
The rules run on a FAKE clock in 2031 (a Tuesday), so no real call of the journal can fall into a scan window; everything the test writes (calls «tps-…»,
events created in 2031, the registration baseline, a desk phone, a user group) is removed at the end and the baseline table is put back as it was.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.pbx import PbxCall, PbxPhone, PbxRegSeen, PbxSecurityEvent, PbxSettings
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.pbx import security as sec

P = "tps"
NOW = datetime(2031, 3, 4, 8, 0, tzinfo=timezone.utc)            # Tuesday 10:00 in Israel — inside the working hours


def test_classify_destinations():
    cases = {"0501234567": "israel", "02-555-1234": "israel", "+972501234567": "israel", "972501234567": "israel", "00972501234567": "israel",
             "1800800800": "service", "1700123456": "service", "1599123456": "service", "1234": "other",
             "1900123456": "premium", "1919123456": "premium", "1956123456": "premium",
             "0044207946000": "international", "+442079460000": "international", "001212555": "international", "+12125550100": "international",
             "": "other", "anonymous": "other", "203": "other", None: "other"}
    for raw, want in cases.items():
        assert sec.classify(raw) == want, raw


def test_mask_agent_family_and_hours():
    assert sec.mask("0044207946000") == "0044… (13)" and sec.mask("+442079460000") == "+442… (12)" and sec.mask(None) == ""
    assert sec.agent_family("ALE M7 2.14.26.000.2646 3c28a620dc74") == sec.agent_family("ALE M7 2.14.23.000.2608 3c28a620dc81") == "ALE M7"
    assert sec.agent_family("Linphone Android/5.2.1 (Pixel 7) LinphoneSDK/5.3") != "ALE M7" and sec.agent_family(None) == "unknown"
    cfg = sec.normalize({})
    assert sec.in_hours(NOW, cfg)                                                                   # Tuesday 10:00
    assert not sec.in_hours(NOW.replace(hour=1), cfg)                                              # 03:00 at night
    assert not sec.in_hours(NOW + timedelta(days=4), cfg)                                          # Saturday


def test_normalize_settings():
    n = sec.normalize({"emails": ["A@x.co", "bad", "a@x.co"], "burst_calls": 9999, "start": "21:00", "end": "07:00", "days": ["1", 9, "x"], "channels": 0, "enabled": 0})
    assert n["emails"] == ["a@x.co"] and n["burst_calls"] == 100 and (n["start"], n["end"]) == ("07:00", "20:00") and n["days"] == [1]
    assert n["channels"] is False and n["enabled"] is False and sec.normalize(None) == sec.normalize({})


@pytest.fixture()
def clean(app_client):
    async def wipe():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxCall).where(PbxCall.linkedid.like(P + "-%")))
            await db.execute(delete(PbxSecurityEvent).where(PbxSecurityEvent.created_at >= datetime(2031, 1, 1, tzinfo=timezone.utc)))
            await db.execute(delete(PbxPhone).where(PbxPhone.mac.like("abcdef0000%")))
            await db.commit()

    async def keep():
        async with AsyncSessionLocal() as db:
            return [(r.ext, r.ip, r.agent, r.first_seen, r.last_seen) for r in (await db.execute(select(PbxRegSeen))).scalars().all()]

    async def put_back(rows):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxRegSeen))
            for e, i, a, f, l in rows:
                db.add(PbxRegSeen(ext=e, ip=i, agent=a, first_seen=f, last_seen=l))
            await db.commit()
    app_client.portal.call(wipe)
    saved = app_client.portal.call(keep)
    yield app_client
    app_client.portal.call(wipe)
    app_client.portal.call(put_back, saved)


def _call(n, ext, number, at, **kw):
    return PbxCall(linkedid=f"{P}-{n}", direction="out", state=kw.pop("state", "ended"), started_at=at, ext=ext, external_number=number, trunk="Bezeq", source="ami", **kw)


def test_scan_calls_rules_and_once_only(clean):
    cfg = sec.normalize({})

    async def go():
        async with AsyncSessionLocal() as db:
            db.add_all([
                _call("old", "303", "0501111111", NOW - timedelta(days=10)),                              # 303 called out before → not «new»
                _call("intl", "301", "0044207946000", NOW - timedelta(minutes=5)),                        # abroad
                _call("prem", "303", "1919123456", NOW - timedelta(minutes=6)),                           # premium
                _call("night", "303", "0502222222", NOW - timedelta(hours=7)),                           # outside the window (and outside the scan window, below)
                _call("svc", "303", "1800800800", NOW - timedelta(minutes=7)),                            # an Israeli service number: nothing
                _call("long", "303", "0503333333", NOW - timedelta(minutes=30), duration_s=3 * 3600),    # a three-hour call
            ])
            db.add_all([_call(f"b{i}", "304", "0504444444", NOW - timedelta(minutes=i)) for i in range(1, 9)])           # 8 calls in 8 minutes: a burst (304 is also «new»)
            db.add_all([_call(f"o{i}", f"31{i}", "0505555555", NOW - timedelta(minutes=2), state="answered") for i in range(6)])   # 6 open at once
            await db.commit()
            first = await sec.scan_calls(db, cfg, NOW)
            await db.commit()
            again = await sec.scan_calls(db, cfg, NOW)
            await db.commit()
            ev = (await db.execute(select(PbxSecurityEvent).where(PbxSecurityEvent.created_at >= datetime(2031, 1, 1, tzinfo=timezone.utc)))).scalars().all()
            off = await sec.scan_calls(db, {**cfg, "enabled": False}, NOW)
            return first, again, off, [(e.kind, e.severity, e.ext, e.detail) for e in ev]
    first, again, off, ev = clean.portal.call(go)
    kinds = [k for k, *_ in ev]
    assert again == 0 and off == 0 and first == len(ev)                                                  # once per key; a switched-off watcher writes nothing
    assert ("international", "critical", "301") in [(k, s, e) for k, s, e, _ in ev] and ("premium", "critical", "303") in [(k, s, e) for k, s, e, _ in ev]
    assert kinds.count("burst") == 1 and kinds.count("channels") == 1 and kinds.count("long_call") == 1
    newcallers = {e for k, _s, e, _d in ev if k == "new_caller"}
    assert "303" not in newcallers and "301" in newcallers and "304" in newcallers                      # 303 has a history; 301 / 304 do not
    assert not any(d.get("number") == "1800…" or (e == "303" and k == "off_hours") for k, _s, e, d in ev)  # the service number and the old night call stay quiet
    assert all("0044207946000" not in str(d) for *_x, d in ev) and any(d.get("number") == "0044… (13)" for *_x, d in ev)       # only a prefix + length is kept


def test_scan_registrations_new_places(clean):
    cfg = sec.normalize({})
    m7 = "ALE M7 2.14.26.000.2646 3c28a620dc74"

    def status(*regs):
        return {"registrations": [{"ext": e, "contacts": [{"ip": ip, "user_agent": ua, "expires_in": 100} for ip, ua in cts]} for e, cts in regs]}

    async def go():
        out = {}
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxRegSeen))
            db.add(PbxPhone(mac="abcdef000001", ext="391"))
            await db.commit()
            out["first"] = await sec.scan_registrations(db, status(("391", [("192.0.2.10", m7)]), ("392", [])), cfg, NOW)                       # empty baseline: silent
            await db.commit()
            out["update"] = await sec.scan_registrations(db, status(("391", [("192.0.2.10", m7.replace("2.14.26", "2.14.30"))])), cfg, NOW)   # firmware update: same device
            await db.commit()
            out["new_ip"] = await sec.scan_registrations(db, status(("391", [("203.0.113.9", m7)])), cfg, NOW)                                  # desk phone from a new IP
            await db.commit()
            out["linphone"] = await sec.scan_registrations(db, status(("392", [("198.51.100.5", "Linphone Android/5.2.1")])), cfg, NOW)          # a number with no history
            await db.commit()
            out["linphone_again"] = await sec.scan_registrations(db, status(("392", [("198.51.100.5", "Linphone Android/5.2.1")])), cfg, NOW)
            await db.commit()
            out["many"] = await sec.scan_registrations(db, status(("392", [("198.51.100.5", "Linphone Android/5.2.1"), ("198.51.100.5", "Linphone Android/5.2.1"), ("198.51.100.5", "Linphone Android/5.2.1")])), cfg, NOW)
            await db.commit()
            ev = (await db.execute(select(PbxSecurityEvent).where(PbxSecurityEvent.created_at >= datetime(2031, 1, 1, tzinfo=timezone.utc)))).scalars().all()
            out["events"] = sorted((e.ext, e.kind, e.severity) for e in ev)
            await db.execute(delete(PbxRegSeen))
            await db.commit()
        return out
    out = clean.portal.call(go)
    assert (out["first"], out["update"]) == (0, 0)
    assert out["new_ip"] == 1 and out["linphone"] == 1 and out["linphone_again"] == 0 and out["many"] == 1
    assert out["events"] == [("391", "new_device", "high"), ("392", "many_devices", "medium"), ("392", "new_device", "medium")]


def test_api_settings_events_ack_and_bell(clean):
    client = clean

    async def setup():
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": P + "%"})
            await db.execute(delete(User).where(User.username.like(P + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(P + "%")))
            heads = {}
            for n, perms in (("w", {"telephony.settings": "write", "telephony.view": "read", "system.modules": "write"}), ("r", {"telephony.settings": "read"}), ("none", {"telephony.view": "read"})):
                g = UserGroup(name=f"{P}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{P}_{n}", email=f"{P}_{n}@example.com", full_name=n, hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                heads[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            row = await db.get(PbxSettings, 1)
            saved = None if row is None else row.security
            db.add(PbxSecurityEvent(key=f"{P}-ev-1", kind="international", severity="critical", ext="301", title="שיחה לחו״ל ממספר 301", detail={"number": "0044… (13)"}, created_at=NOW))
            db.add(PbxSecurityEvent(key=f"{P}-ev-port", kind="new_port", severity="high", title="פורט חדש פתוח במרכזייה: tcp/4444", detail={"port": "tcp/4444"}, created_at=NOW))
            await db.commit()
            return heads, saved

    async def teardown(saved):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxSecurityEvent).where(PbxSecurityEvent.key.like(P + "-%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": P + "%"})
            await db.execute(delete(User).where(User.username.like(P + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(P + "%")))
            row = await db.get(PbxSettings, 1)
            if row is not None:
                row.security = saved or {}
            await db.commit()
    heads, saved = client.portal.call(setup)
    was_on = client.get("/api/system/modules", headers=heads["w"]).json().get("telephony", False)
    client.patch("/api/system/modules/telephony", json={"enabled": True}, headers=heads["w"])
    try:
        assert client.get("/api/telephony/security", headers=heads["none"]).status_code == 403
        r = client.get("/api/telephony/security", headers=heads["r"])
        assert r.status_code == 200 and r.json()["settings"]["burst_calls"] == 8 and any(e["id"] for e in r.json()["events"])
        assert client.put("/api/telephony/security", json={"emails": ["boss@example.com"], "burst_calls": 5}, headers=heads["r"]).status_code == 403
        bad = client.put("/api/telephony/security", json={"start": "20:00", "end": "07:00"}, headers=heads["w"])
        assert bad.status_code == 422
        bad = client.put("/api/telephony/security", json={"emails": ["not-an-address"]}, headers=heads["w"])
        assert bad.status_code == 422
        ok = client.put("/api/telephony/security", json={"emails": ["Boss@Example.com"], "burst_calls": 5, "premium": False}, headers=heads["w"])
        assert ok.status_code == 200 and ok.json()["settings"]["emails"] == ["boss@example.com"] and ok.json()["settings"]["burst_calls"] == 5 and ok.json()["settings"]["premium"] is False
        got = client.get("/api/telephony/security", headers=heads["w"]).json()
        assert isinstance(got["firewall_off"], bool) and isinstance(got["ports"], list) and "ports_mail" in got
        assert client.post("/api/telephony/security/ack-all", params={"kind": "new_port"}, headers=heads["r"]).status_code == 403
        only = client.post("/api/telephony/security/ack-all", params={"kind": "new_port"}, headers=heads["w"]).json()["events"]   # the grouped «ports» row
        assert [e["ack_at"] is not None for e in only if e["title"].endswith("tcp/4444")] == [True]
        ev = [e for e in only if e["title"].startswith("שיחה לחו״ל ממספר 301")][0]
        assert ev["ack_at"] is None                                                                        # other kinds untouched
        bell = [i for i in client.get("/api/notifications", headers=heads["r"]).json()["items"] if i["kind"] == "telephony" and i["key"].startswith("tpsec:")]
        assert bell and bell[0]["link"] == "/telephony?tab=security" and bell[0]["severity"] == "error"                      # a critical event shows in the bell of who sees settings
        assert not [i for i in client.get("/api/notifications", headers=heads["none"]).json()["items"] if i["key"].startswith("tpsec:")]
        assert client.post(f"/api/telephony/security/events/{ev['id']}/ack", headers=heads["r"]).status_code == 403
        assert client.post("/api/telephony/security/events/not-a-uuid/ack", headers=heads["w"]).status_code == 404
        acked = client.post(f"/api/telephony/security/events/{ev['id']}/ack", headers=heads["w"])
        assert acked.status_code == 200 and acked.json()["ack_by"] == f"{P}_w"
        assert not [i for i in client.get("/api/notifications", headers=heads["w"]).json()["items"] if i["key"].startswith("tpsec:") and i["text"] == ev["title"]]   # acknowledged: out of the bell
        # «הכתובות שלנו» (owner 2026-11-18): saved, a wrong one refused; a ban of ours is its own bell item while it lasts
        ok = client.put("/api/telephony/security", json={"known_ips": [{"ip": "84.109.44.178", "label": "משרד"}]}, headers=heads["w"])
        assert ok.status_code == 200 and ok.json()["settings"]["known_ips"] == [{"ip": "84.109.44.178", "label": "משרד"}] and ok.json()["settings"]["our_bans"] is True
        assert client.put("/api/telephony/security", json={"known_ips": [{"ip": "999.1.1.1"}]}, headers=heads["w"]).status_code == 422

        async def set_bans(bans):
            async with AsyncSessionLocal() as db:
                row = await db.get(PbxSettings, 1)
                prev = row.security_state
                row.security_state = {**(prev or {}), "our_bans": bans}
                await db.commit()
                return prev
        prev_state = client.portal.call(set_bans, [{"ip": "84.109.44.178", "label": "משרד", "jail": "asterisk-iptables", "since": "2031-03-04T10:00:00"}])
        try:
            bell = [i for i in client.get("/api/notifications", headers=heads["r"]).json()["items"] if i["key"].startswith("tpourban:")]
            assert bell and bell[0]["severity"] == "error" and "84.109.44.178" in bell[0]["title"] and "משרד" in bell[0]["text"]
            assert client.get("/api/telephony/security", headers=heads["r"]).json()["our_bans"][0]["ip"] == "84.109.44.178"

            async def set_check(check):
                async with AsyncSessionLocal() as db:
                    row = await db.get(PbxSettings, 1)
                    row.security_state = {**(row.security_state or {}), "check": check}
                    await db.commit()
            # the minute check failing for 15 minutes is a bell item with the reason; a check a person switched off is not
            client.portal.call(set_check, {"at": "2031-03-04T10:00:00+00:00", "ok": False, "reason": "המרכזייה לא ענתה: timeout", "last_ok": None})
            bell = [i for i in client.get("/api/notifications", headers=heads["r"]).json()["items"] if i["key"].startswith("tpcheck:")]
            assert bell and "לא רצה" in bell[0]["title"] and "timeout" in bell[0]["text"]
            assert client.get("/api/telephony/security", headers=heads["r"]).json()["check"]["reason"] == "המרכזייה לא ענתה: timeout"
            client.portal.call(set_check, {"at": "2031-03-04T10:00:00+00:00", "ok": False, "reason": "מעקב האבטחה כבוי", "last_ok": None})
            assert not [i for i in client.get("/api/notifications", headers=heads["r"]).json()["items"] if i["key"].startswith("tpcheck:")]
            client.portal.call(set_check, None)
        finally:
            client.portal.call(set_bans, (prev_state or {}).get("our_bans") or [])
    finally:
        client.patch("/api/system/modules/telephony", json={"enabled": was_on}, headers=heads["w"])
        client.portal.call(teardown, saved)


def test_mail_goes_once_and_only_for_serious_events(clean):
    sent = []

    async def fake_send(smtp, to, subject, body):
        sent.append((to, subject))
        return True, None

    async def fake_smtp(db):
        return object()

    async def go():
        import app.services.domain_email_service as des
        orig = (des.send_html, des.resolve_any_smtp)
        des.send_html, des.resolve_any_smtp = fake_send, fake_smtp
        try:
            async with AsyncSessionLocal() as db:
                now = datetime.now(timezone.utc)
                db.add_all([PbxSecurityEvent(key=f"{P}-m1", kind="international", severity="critical", ext="301", title="t1", created_at=now),
                            PbxSecurityEvent(key=f"{P}-m2", kind="long_call", severity="medium", ext="301", title="t2", created_at=now)])
                await db.commit()
                none = await sec.mail_new(db, sec.normalize({}), "https://x/y")                                  # no recipients: nothing leaves
                cfg = sec.normalize({"emails": ["boss@example.com"]})
                one = await sec.mail_new(db, cfg, "https://x/y")
                two = await sec.mail_new(db, cfg, "https://x/y")
                await db.commit()
                m2 = (await db.execute(select(PbxSecurityEvent).where(PbxSecurityEvent.key == f"{P}-m2"))).scalar_one()
                await db.execute(delete(PbxSecurityEvent).where(PbxSecurityEvent.key.like(P + "-%")))
                await db.commit()
                return none, one, two, m2.mailed_at
        finally:
            des.send_html, des.resolve_any_smtp = orig
    none, one, two, medium_mailed = clean.portal.call(go)
    assert none["sent"] == 0 and one["sent"] == 1 and two["sent"] == 0 and medium_mailed is None
    assert len(sent) == 1 and sent[0][0] == ["boss@example.com"] and "שיחה" not in sent[0][1] and "מרכזייה" in sent[0][1]


def _status_fx(name):
    import json
    from pathlib import Path
    return json.loads((Path(__file__).parent / "fixtures" / "pbx_helper" / f"{name}.json").read_text(encoding="utf-8"))["data"]


def test_scan_status_baseline_bans_drift_ports_admins(clean):
    import copy
    cfg = sec.normalize({})
    base = _status_fx("security.status")

    async def go():
        out = {}
        async with AsyncSessionLocal() as db:
            n, st = await sec.scan_status(db, base, cfg, {}, NOW)                                         # the first fill: silent
            out["first"] = n
            n, st2 = await sec.scan_status(db, base, cfg, st, NOW)                                        # nothing changed
            out["same"] = n
            banned = _status_fx("security.status.banned")
            out["ban"] = (await sec.scan_status(db, banned, cfg, st, NOW))[0]
            out["ban_again"] = (await sec.scan_status(db, banned, cfg, st, NOW))[0]                       # once per ban
            moved = copy.deepcopy(base)
            moved["ports"].append({"proto": "tcp", "bind": "0.0.0.0", "port": 4444, "process": "nc"})
            moved["ports"].append({"proto": "tcp", "bind": "127.0.0.1", "port": 5555, "process": "x"})    # a local port is not a signal
            moved["config_hash"]["outbound_routes"] = "f" * 64
            moved["config_hash"]["ampusers"] = "e" * 64
            moved["admins"] = ["compu", "mallory"]
            moved["ssh"]["password_auth"] = "yes"
            out["moved"] = (await sec.scan_status(db, moved, cfg, st, NOW))[0]
            down = copy.deepcopy(base)
            down["fail2ban"]["running"] = False
            out["down_first"] = (await sec.scan_status(db, down, cfg, {}, NOW))[0]                         # a stopped fail2ban is shown even on the first fill
            out["off"] = (await sec.scan_status(db, moved, {**cfg, "enabled": False}, st, NOW))[0]
            await db.commit()
            ev = (await db.execute(select(PbxSecurityEvent).where(PbxSecurityEvent.created_at >= datetime(2031, 1, 1, tzinfo=timezone.utc)))).scalars().all()
            out["events"] = sorted((e.kind, e.severity) for e in ev)
            out["summary"] = sec.summarize_status(base)
        return out
    out = clean.portal.call(go)
    assert (out["first"], out["same"], out["ban"], out["ban_again"], out["off"], out["down_first"]) == (0, 0, 1, 0, 0, 1)
    assert out["moved"] == 5                                                                               # a port, two hashes, an admin, SSH passwords (a local port is no signal)
    kinds = out["events"]
    assert ("ban", "medium") in kinds and ("new_port", "high") in kinds and ("new_admin", "critical") in kinds and ("new_admin", "high") in kinds
    assert ("config_drift", "critical") in kinds and ("config_drift", "high") in kinds and ("protection", "critical") in kinds
    assert out["summary"]["admins"] == ["compu"] and "tcp/22" in out["summary"]["ports"] and out["summary"]["password_auth"] == "restricted"
    assert not any(p.startswith("tcp/5555") for p in out["summary"]["ports"])


def test_restrictions_api_read_only(clean, monkeypatch):
    """GET /telephony/restrictions (step C1): needs telephony.restrictions; an old helper is explained, not an error; the answer is the helper's, nothing is written."""
    import json
    from pathlib import Path
    from app.routers import telephony_restrictions as tr
    from app.services.pbx import store as pbx_store
    from app.services.pbx.client import PbxClient
    from app.services.pbx.demo import FakeHelper, FakeTransport
    client = clean
    helper = FakeHelper(version=5)
    helper.restrictions = json.loads((Path(__file__).parent / "fixtures" / "pbx_helper" / "restrictions.get.json").read_text(encoding="utf-8"))["data"]
    monkeypatch.setattr(pbx_store, "build_client", lambda row: PbxClient(FakeTransport(helper)))
    tr._cache.clear()

    async def setup():
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": P + "%"})
            await db.execute(delete(User).where(User.username.like(P + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(P + "%")))
            heads = {}
            for n, perms in (("res", {"telephony.restrictions": "read", "system.modules": "write"}), ("set", {"telephony.settings": "write"})):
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
            row.last_status = {"helper_version": 5}
            await db.commit()
            return heads, saved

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
    was_on = client.get("/api/system/modules", headers=heads["res"]).json().get("telephony", False)
    client.patch("/api/system/modules/telephony", json={"enabled": True}, headers=heads["res"])
    try:
        assert client.get("/api/telephony/restrictions", headers=heads["set"]).status_code == 403                 # telephony.settings alone does not open the limits
        r = client.get("/api/telephony/restrictions", headers=heads["res"])
        assert r.status_code == 200 and r.json()["available"] is True and r.json()["helper_version"] == 5
        by = {x["name"]: x["kind"] for x in r.json()["routes"]}
        assert by == {"Emergency": "emergency", "Bezeq_Outbound": "open", "International": "pin"}
        assert [t["maxchans"] for t in r.json()["trunks"]] == [8, 8] and r.json()["pinsets"][0]["pins"] == 1 and r.json()["changes"] == []
        assert "pin" not in json.dumps(r.json()["pinsets"]).replace("pins", "")                                  # only a count, never a value
        calls = [c[0] for c in helper.calls]
        assert calls.count("restrictions.get") == 1 and "ext.rotate_secret" not in calls and not any(c.endswith(".set") or c.endswith(".put") for c in calls)
        client.get("/api/telephony/restrictions", headers=heads["res"])                                          # the second call within seconds shares the answer
        assert [c[0] for c in helper.calls].count("restrictions.get") == 1
        tr._cache.clear()
        helper.version = 4
        helper.calls.clear()
        async def stale():
            async with AsyncSessionLocal() as db:
                row = await db.get(PbxSettings, 1)
                row.last_status = {"helper_version": 4}
                await db.commit()
        client.portal.call(stale)
        old = client.get("/api/telephony/restrictions", headers=heads["res"]).json()
        assert old["available"] is False and old["reason"] == "helper_outdated" and old["helper_version"] == 4
        helper.version = 5
        tr._cache.clear()
        helper.fail["restrictions.get"] = "rate_limited"
        err = client.get("/api/telephony/restrictions?refresh=true", headers=heads["res"]).json()
        assert err["available"] is False and err["reason"] == "rate_limited"
    finally:
        client.patch("/api/system/modules/telephony", json={"enabled": was_on}, headers=heads["res"])
        client.portal.call(teardown, saved)
        tr._cache.clear()


def test_our_address_banned_is_critical_and_devices_parsed(clean):
    """Owner 2026-11-18: fail2ban banned the office and nobody knew for 30 minutes. A ban of OUR address (the owner's list, or where our numbers
    registered from lately) is critical — mailed at once and kept in the baseline for the bell; another address stays an ordinary ban."""
    import copy
    from app.services.pbx import devices
    cfg = sec.normalize({"known_ips": [{"ip": "84.109.44.178", "label": "משרד"}, {"ip": "10.0.0.0/8", "label": "VPN"}, {"ip": "x"}]})
    assert cfg["known_ips"] == [{"ip": "84.109.44.178", "label": "משרד"}, {"ip": "10.0.0.0/8", "label": "VPN"}]
    base = _status_fx("security.status")
    banned = copy.deepcopy(base)
    banned["fail2ban"]["bans"] = [{"jail": "asterisk-iptables", "ip": "84.109.44.178", "since": "2031-01-01T10:00:00"},
                                  {"jail": "asterisk-iptables", "ip": "203.0.113.9", "since": "2031-01-01T10:00:00"},
                                  {"jail": "sshd", "ip": "198.51.100.7", "since": "2031-01-01T10:00:00"}]
    banned["firewall"] = {"blocked": [{"ip": "10.1.2.3", "source": "responsive", "since": "2031-01-01T10:01:00"}]}

    async def go():
        async with AsyncSessionLocal() as db:
            db.add(PbxRegSeen(ext="201", ip="198.51.100.7", agent="Linphone", first_seen=NOW - timedelta(days=3), last_seen=NOW - timedelta(days=1)))
            await db.commit()
            ours = await devices.our_addresses(db, cfg, NOW)
            _n, st = await sec.scan_status(db, base, cfg, {}, NOW, ours)
            n, cur = await sec.scan_status(db, banned, cfg, st, NOW, ours)
            again = (await sec.scan_status(db, banned, cfg, st, NOW, ours))[0]
            await db.commit()
            ev = (await db.execute(select(PbxSecurityEvent).where(PbxSecurityEvent.created_at >= datetime(2031, 1, 1, tzinfo=timezone.utc)))).scalars().all()
            await db.execute(delete(PbxRegSeen).where(PbxRegSeen.ip == "198.51.100.7"))
            await db.commit()
            return ours, n, again, cur, sorted((e.kind, e.severity, e.detail.get("ip")) for e in ev)
    ours, n, again, cur, ev = clean.portal.call(go)
    assert ours["84.109.44.178"] == "משרד" and ours["198.51.100.7"] == "נרשמו ממנה 201"
    assert n == 4 and again == 0
    assert ("our_ban", "critical", "84.109.44.178") in ev and ("our_ban", "critical", "198.51.100.7") in ev       # the office, and where 201 registered from
    assert ("our_ban", "critical", "10.1.2.3") in ev                                                                 # the PBX firewall (when the helper reports it), in our VPN range
    assert ("ban", "medium", "203.0.113.9") in ev and not any(k == "ban" and ip == "84.109.44.178" for k, _s, ip in ev)
    assert {b["ip"] for b in cur["our_bans"]} == {"84.109.44.178", "198.51.100.7", "10.1.2.3"}
    # the devices of the «שלוחות» tab: what the User-Agent tells
    ale = devices.parse_agent("ALE M7 2.14.26.000.2646 3c28a620dc74")
    assert (ale["kind"], ale["brand"], ale["model"], ale["version"], ale["mac"]) == ("desk", "ALE", "M7", "2.14.26.000.2646", "3c28a620dc74")
    lin = devices.parse_agent("Linphone-Desktop/5.2.6 (DESKTOP-ALEX) windows/10 Qt/5.15.2 LinphoneSDK/5.3.47")
    assert (lin["kind"], lin["app"], lin["version"], lin["device_name"], lin["os"]) == ("desktop", "Linphone-Desktop", "5.2.6", "DESKTOP-ALEX", "windows 10")
    mob = devices.parse_agent("LinphoneAndroid/5.2.5 (Galaxy S21) LinphoneSDK/5.3.47 (tags/5.3.47^0)")
    assert (mob["kind"], mob["device_name"], mob["os"]) == ("mobile", "Galaxy S21", "Android")
    assert devices.parse_agent("MicroSIP/3.21.3")["kind"] == "softphone" and devices.parse_agent("")["kind"] == "other"
    assert devices.ip_kind("84.109.44.178", {"84.109.44.178": "משרד"}) == {"kind": "ours", "label": "משרד"}
    assert devices.ip_kind("192.168.1.20", {})["kind"] == "internal" and devices.ip_kind("8.8.8.8", {})["kind"] == "internet"


def test_bans_tick_runs_without_the_phone_monitor_and_never_loses_a_ban(clean):
    """The PBX agent saw no security.status from production since 2026-11-12: the check hung on the desk-phone monitor switch and on a
    status answer, silently. Now: it runs with the monitor off, a refused restrictions.get loses nothing, every run leaves {at, ok, reason}."""
    import copy
    import app.core.permissions as perms
    from app.services.pbx import store as pbx_store
    from app.services.pbx.contract import PbxError
    from app.tasks import pbx_tasks
    data = copy.deepcopy(_status_fx("security.status"))
    data["versions"] = {"helper": 8}
    data["fail2ban"]["bans"] = [{"jail": "asterisk-iptables", "ip": "84.109.44.178", "since": "2031-01-01T11:00:00"}]
    data["firewall"] = {"input_policy": "ACCEPT", "input_policy6": "ACCEPT", "freepbx": {"installed": True, "enabled": False, "running": False}, "blocked": []}
    calls = []

    class Fake:
        async def security_status(self):
            calls.append("security.status")
            return data

        async def restrictions(self):
            calls.append("restrictions.get")
            raise PbxError("rate_limited")

    async def go():
        saved = {}
        async with AsyncSessionLocal() as db:
            row = await pbx_store.get_or_create(db)
            for k in ("enabled", "simulate", "monitor", "security", "security_state", "last_status"):
                saved[k] = getattr(row, k)
            row.enabled, row.simulate, row.monitor, row.last_status = True, False, {"enabled": False}, None        # the phone monitor OFF, no status yet
            row.security = {"known_ips": [{"ip": "84.109.44.178", "label": "משרד"}]}
            row.security_state = {}
            await db.commit()
        orig = (perms.module_enabled, pbx_store.configured, pbx_store.build_client)
        perms.module_enabled, pbx_store.configured, pbx_store.build_client = (lambda ms, key: True), (lambda r: True), (lambda r: Fake())
        try:
            res = await pbx_tasks._bans()
            async with AsyncSessionLocal() as db:
                row = await pbx_store.get_or_create(db)
                state = dict(row.security_state or {})
                ev = (await db.execute(select(PbxSecurityEvent).where(PbxSecurityEvent.kind == "our_ban", PbxSecurityEvent.created_at >= NOW - timedelta(days=3650)))).scalars().all()
                found = [e.detail.get("ip") for e in ev if (e.detail or {}).get("since") == "2031-01-01T11:00:00"]
                row.security = {"enabled": False}                                                                   # switched off by a person
                await db.commit()
            off = await pbx_tasks._bans()
            async with AsyncSessionLocal() as db:
                row = await pbx_store.get_or_create(db)
                off_check = dict((row.security_state or {}).get("check") or {})
                await db.execute(delete(PbxSecurityEvent).where(PbxSecurityEvent.kind == "our_ban", PbxSecurityEvent.title.like("%84.109.44.178%")))
                for k, v in saved.items():
                    setattr(row, k, v)
                await db.commit()
            return res, state, found, off, off_check
        finally:
            perms.module_enabled, pbx_store.configured, pbx_store.build_client = orig
    res, state, found, off, off_check = clean.portal.call(go)
    assert calls == ["security.status", "restrictions.get"] and res["ok"] is True and res["our_bans"] == 1
    assert found == ["84.109.44.178"]                                                            # kept although restrictions.get was refused
    assert state["check"]["ok"] is True and state["check"]["last_ok"] and state["firewall"]["freepbx"]["running"] is False and state["firewall"]["input_policy"] == "ACCEPT"
    assert off == {"skipped": "security off"} and off_check["ok"] is False and off_check["reason"] in sec.CHECK_CHOSEN


def test_ports_mailed_once_a_day_without_a_list_and_rtp_is_no_port(clean):
    """Owner 2026-11-19: a mail every 6-7 minutes with a huge port list. Asterisk's RTP ports (a new one per call) and UDP client sockets are no
    «listening port»; «new port» events are never mailed one by one — one short e-mail a day; while the PBX firewall is off it only says so."""
    import copy
    sent = []

    async def fake_send(smtp, to, subject, body):
        sent.append((subject, body))
        return True, None

    async def fake_smtp(db):
        return object()

    assert sec.noise_port("udp", 12000) and sec.noise_port("udp6", "45000") and not sec.noise_port("udp", 5060) and not sec.noise_port("tcp", 12000)
    assert sec.firewall_off({"input_policy": "ACCEPT", "freepbx": {"running": False}}) and not sec.firewall_off({"input_policy": "DROP", "freepbx": {"running": False}})
    assert not sec.firewall_off({"input_policy": "ACCEPT", "freepbx": {"running": True}}) and not sec.firewall_off(None)
    base = _status_fx("security.status")
    cfg = sec.normalize({"emails": ["boss@example.com"]})

    async def go():
        import app.services.domain_email_service as des
        orig = (des.send_html, des.resolve_any_smtp)
        des.send_html, des.resolve_any_smtp = fake_send, fake_smtp
        out = {}
        try:
            async with AsyncSessionLocal() as db:
                n, st = await sec.scan_status(db, base, cfg, {}, NOW)
                call = copy.deepcopy(base)
                call["ports"] += [{"proto": "udp", "bind": "0.0.0.0", "port": 13544, "process": "asterisk"},      # RTP of a call
                                  {"proto": "udp", "bind": "0.0.0.0", "port": 51234, "process": "python3"}]       # an ephemeral client socket
                out["rtp"] = (await sec.scan_status(db, call, cfg, st, NOW))[0]
                db.add_all([PbxSecurityEvent(key=f"{P}-p1", kind="new_port", severity="high", title="פורט חדש פתוח במרכזייה: tcp/4444", detail={"port": "tcp/4444"}, created_at=NOW),
                            PbxSecurityEvent(key=f"{P}-p2", kind="new_port", severity="high", title="פורט חדש פתוח במרכזייה: udp/17000", detail={"port": "udp/17000"}, created_at=NOW)])
                await db.commit()
                out["settled"] = await sec.settle_noise(db, NOW)
                await db.commit()
                ev = {e.key: e for e in (await db.execute(select(PbxSecurityEvent).where(PbxSecurityEvent.key.like(P + "-p%")))).scalars().all()}
                out["acks"] = (ev[f"{P}-p1"].ack_at is None, ev[f"{P}-p2"].ack_at is not None)
                out["mail_new"] = (await sec.mail_new(db, cfg, "https://x/y"))["sent"]                       # a port is never mailed by itself
                early = NOW.replace(hour=3)                                                                   # 05:00 in Israel, before the working day
                out["early"] = await sec.ports_digest(db, cfg, {**st, "firewall": None}, "https://x/y", early)
                out["no_mails"] = await sec.ports_digest(db, sec.normalize({}), st, "https://x/y", NOW)
                out["day"] = await sec.ports_digest(db, cfg, {**st, "firewall": None}, "https://x/y", NOW)      # an open new port: «N new ports»
                out["again"] = await sec.ports_digest(db, cfg, {**st, "firewall": None, "ports_mail": out["day"]}, "https://x/y", NOW)
                fw = {"input_policy": "ACCEPT", "freepbx": {"running": False}}
                out["fw"] = await sec.ports_digest(db, cfg, {**st, "firewall": fw}, "https://x/y", NOW + timedelta(days=1))
                await db.commit()
                out["mailed"] = (await db.execute(select(PbxSecurityEvent.mailed_at).where(PbxSecurityEvent.key == f"{P}-p1"))).scalar()
                await db.execute(delete(PbxSecurityEvent).where(PbxSecurityEvent.key.like(P + "-%")))
                await db.commit()
        finally:
            des.send_html, des.resolve_any_smtp = orig
        return out
    out = clean.portal.call(go)
    assert out["rtp"] == 0 and out["acks"] == (True, True) and out["settled"] >= 1 and out["mail_new"] == 0
    assert out["early"] is None and out["no_mails"] is None and out["day"] == "20310304" and out["again"] is None and out["fw"] == "20310305"
    assert out["mailed"] is not None and len(sent) == 2
    (s1, b1), (s2, b2) = sent
    assert "פורטים חדשים" in s1 and "tcp/4444" not in b1 and "https://x/y" in b1                         # no list, a link
    assert "חומת האש" in s2 and "כבויה" in b2 and "tcp/" not in b2
