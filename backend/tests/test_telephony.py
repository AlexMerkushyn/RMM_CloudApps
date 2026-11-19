"""
Telephony stage 1 (services/pbx/*, routers/telephony.py, docs/asterisc/INTEGRATION_PLAN.md): the connection to the PBX helper, the status,
the internal numbers, the search by phone. Never the real PBX: the SSH transport is tested against an in-process asyncssh server that
plays the helper; everything else uses the demo transport. Rows of this test: users / groups / company «tptest…» — removed at the end;
the settings row and the module switch are put back as they were.
"""
import asyncio
import json
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import asyncssh
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.employee import Employee
from app.models.pbx import PbxExtState, PbxPhone, PbxSettings, PbxTemplateVersion
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.pbx import keys
from app.services.pbx.client import PbxClient
from app.services.pbx.contract import PbxError, norm_mac
from app.services.pbx import cert as pbx_cert, monitor as pbx_monitor, phones as phones_lib, qr as pbx_qr, template as tpl
from app.services.pbx.demo import DemoTransport, FakeHelper, FakeTransport
from app.services.pbx.transport import SshTransport

PREFIX = "tptest"


# ---------- keys ----------

def test_keypair_and_fingerprints():
    private, public = keys.generate()
    assert private.startswith("-----BEGIN OPENSSH PRIVATE KEY-----") and public.startswith("ssh-ed25519 ") and public.endswith(" servicedesk-portal")
    fp = keys.fingerprint(public)
    assert fp.startswith("SHA256:") and "=" not in fp and keys.fingerprint("junk") == ""
    assert keys.clean_host_key("pbx.example.com " + public) == " ".join(public.split()[:2])        # an ssh-keyscan line
    assert keys.clean_host_key(public + "\n") == " ".join(public.split()[:2])
    for bad in ("", "ssh-ed25519", "ssh-ed25519 not-base64!", "hello world"):
        with pytest.raises(ValueError):
            keys.clean_host_key(bad)


def test_norm_mac():
    assert norm_mac("3C:28:A6:20:DC:74") == norm_mac("3c-28-a6-20-dc-74") == norm_mac("3c28a620dc74") == "3c28a620dc74"
    assert norm_mac("3c28a620dc7") == "" and norm_mac("zz28a620dc74") == "" and norm_mac("") == ""


# ---------- the SSH transport against a fake helper ----------

class FakeHelperServer:
    """An asyncssh server: only the portal's key is accepted, the host key is the one we pin, the "helper" answers from `reply`."""
    def __init__(self, client_public: str):
        self.host_key = asyncssh.generate_private_key("ssh-ed25519")
        self.host_public = self.host_key.export_public_key().decode().strip()
        self.reply = lambda req: {"ok": True, "data": {}}
        self.requests = []
        self._auth = tempfile.NamedTemporaryFile("w", suffix=".keys", delete=False)
        self._auth.write(client_public + "\n")
        self._auth.close()
        self.server = None
        self.port = 0

    async def _handle(self, process):
        raw = await process.stdin.read()
        req = json.loads(raw)
        self.requests.append((process.command, req))
        out = self.reply(req)
        process.stdout.write(out if isinstance(out, str) else json.dumps(out))
        process.exit(0)

    async def start(self):
        self.server = await asyncssh.listen("127.0.0.1", 0, server_host_keys=[self.host_key], authorized_client_keys=self._auth.name,
                                            process_factory=self._handle, encoding="utf-8")
        self.port = self.server.sockets[0].getsockname()[1]

    async def stop(self):
        self.server.close()
        await self.server.wait_closed()
        Path(self._auth.name).unlink(missing_ok=True)


def test_ssh_transport_pins_host_key_and_runs_the_helper():
    private, public = keys.generate()
    other_private, _ = keys.generate()

    async def flow():
        srv = FakeHelperServer(public)
        await srv.start()
        try:
            srv.reply = lambda req: {"ok": True, "data": {"helper_version": 1, "contract": "pbx-portal/1", "echo": req["op"]}}
            client = PbxClient(SshTransport("127.0.0.1", srv.port, "portalprov", private, srv.host_public))
            data = await client.status()
            assert data["echo"] == "status" and srv.requests == [("pbx-portal-helper", {"op": "status", "args": {}})]

            # the host key is pinned: another server key is refused before anything is sent
            stranger = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()
            with pytest.raises(PbxError) as e:
                await PbxClient(SshTransport("127.0.0.1", srv.port, "portalprov", private, stranger)).status()
            assert e.value.code == "host_key" and len(srv.requests) == 1
            # a key the PBX does not know
            with pytest.raises(PbxError) as e:
                await PbxClient(SshTransport("127.0.0.1", srv.port, "portalprov", other_private, srv.host_public)).status()
            assert e.value.code == "auth"
            # nothing listens
            with pytest.raises(PbxError) as e:
                await PbxClient(SshTransport("127.0.0.1", 1, "portalprov", private, srv.host_public)).status()
            assert e.value.code == "unreachable"
            # a helper that is too old / answers garbage / reports an error
            srv.reply = lambda req: {"ok": True, "data": {"helper_version": 0}}
            with pytest.raises(PbxError) as e:
                await PbxClient(SshTransport("127.0.0.1", srv.port, "portalprov", private, srv.host_public)).status()
            assert e.value.code == "helper_outdated"
            srv.reply = lambda req: "this is not json"
            with pytest.raises(PbxError) as e:
                await PbxClient(SshTransport("127.0.0.1", srv.port, "portalprov", private, srv.host_public)).status()
            assert e.value.code == "bad_reply"
            srv.reply = lambda req: "x" * 1_100_000
            with pytest.raises(PbxError) as e:
                await PbxClient(SshTransport("127.0.0.1", srv.port, "portalprov", private, srv.host_public)).status()
            assert e.value.code == "bad_reply"
            srv.reply = lambda req: {"ok": False, "error": "locked", "message": "secret path /root/x"}
            with pytest.raises(PbxError) as e:
                await PbxClient(SshTransport("127.0.0.1", srv.port, "portalprov", private, srv.host_public)).call("phones.get")
            assert e.value.code == "locked" and "/root" not in e.value.message           # the helper's text is never shown
            srv.reply = lambda req: {"ok": False, "error": "something_new"}
            with pytest.raises(PbxError) as e:
                await PbxClient(SshTransport("127.0.0.1", srv.port, "portalprov", private, srv.host_public)).call("phones.get")
            assert e.value.code == "internal"
        finally:
            await srv.stop()
    asyncio.run(flow())


def test_only_the_operations_of_the_contract():
    async def flow():
        c = PbxClient(DemoTransport())
        for op in ("shell", "asterisk -rx 'core show channels'", "ext.create", "ext.delete", "sql"):
            with pytest.raises(PbxError) as e:
                await c.call(op)
            assert e.value.code == "bad_request"
        assert (await c.status())["helper_version"] == 1
        assert {x["ext"] for x in await c.ext_list()} >= {"201", "202"}
    asyncio.run(flow())


# ---------- the API ----------

@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxPhone).where(PbxPhone.updated_by.like(PREFIX + "%")))
            await db.execute(delete(PbxExtState))
            await db.execute(delete(PbxTemplateVersion).where(PbxTemplateVersion.created_by.like(PREFIX + "%") | (PbxTemplateVersion.source == "pbx")))
            await db.execute(delete(Employee).where(Employee.full_name.like(PREFIX + "%")))
            await db.execute(delete(Company).where(Company.slug.like(PREFIX + "%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            row = await db.get(PbxSettings, 1)
            saved = None if row is None else {c.name: getattr(row, c.name) for c in PbxSettings.__table__.columns}
            tokens, users = {}, {}
            for n, perms in (("admin", {"telephony.settings": "write", "telephony.view": "read", "portfolio.employees": "read", "system.modules": "write"}),
                             ("viewer", {"telephony.view": "read", "portfolio.employees": "read"}), ("noemp", {"telephony.view": "read"}), ("none", {}),
                             ("pbxadmin", {"telephony.settings": "write", "telephony.view": "read", "telephony.phones": "write", "telephony.template": "write",
                                           "telephony.assign": "write", "system.modules": "write"}),
                             ("assigner", {"telephony.assign": "write", "telephony.view": "read"}), ("phonero", {"telephony.phones": "read"}),
                             ("tplro", {"telephony.template": "read"}),
                             ("provown", {"telephony.provision_own": "write"}), ("provany", {"telephony.provision_any": "write"}),
                             ("setonly", {"telephony.settings": "read"})):
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                users[n] = str(u.id)
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            c = Company(name="TPTEST co", slug=f"{PREFIX}-co")
            db.add(c)
            await db.flush()
            db.add_all([Employee(company_id=c.id, full_name=f"{PREFIX} Dana", mobile_phone="050-123-4567", position="CFO"),
                        Employee(company_id=c.id, full_name=f"{PREFIX} Ron", work_phone="+972 2 5551234 / 5551299"),
                        Employee(company_id=c.id, full_name=f"{PREFIX} Gone", mobile_phone="0509999991", terminated_date=text("now()")),
                        # an M365 user still waiting on «אישור לעובדים» is not on «עובדים» — the phone search does not find it (2026-11-19)
                        Employee(company_id=c.id, full_name=f"{PREFIX} M365 waiting", mobile_phone="050-123-4567", source="m365", m365_pending={"new": True})])
            await db.commit()
            return tokens, users, saved

    try:
        app_client.portal.call(cleanup)
        tokens, users, saved = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    modules = app_client.get("/api/system/modules", headers=tokens["admin"]).json()
    yield app_client, tokens, users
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


def test_module_is_off_until_switched_on_and_permissions(ctx):
    client, h, _u = ctx
    client.patch("/api/system/modules/telephony", json={"enabled": False}, headers=h["admin"])
    assert client.get("/api/telephony/settings", headers=h["admin"]).status_code == 403          # off: even the administrator
    assert client.patch("/api/system/modules/telephony", json={"enabled": True}, headers=h["admin"]).status_code == 200
    assert client.get("/api/telephony/settings", headers=h["none"]).status_code == 403
    assert client.get("/api/telephony/settings", headers=h["viewer"]).status_code == 403          # view ≠ settings
    assert client.get("/api/telephony/settings", headers=h["admin"]).status_code == 200
    assert client.put("/api/telephony/settings", json={}, headers=h["viewer"]).status_code == 403
    assert client.post("/api/telephony/settings/keypair", headers=h["viewer"]).status_code == 403
    assert client.get("/api/telephony/status", headers=h["none"]).status_code == 403


def test_settings_keypair_never_leaks_the_private_key_and_demo_status(ctx):
    client, h, _u = ctx
    client.patch("/api/system/modules/telephony", json={"enabled": True}, headers=h["admin"])
    s = client.get("/api/telephony/settings", headers=h["admin"]).json()
    assert "private_key_enc" not in s and "private_key" not in s
    assert client.get("/api/telephony/status", headers=h["viewer"]).status_code in (409, 200)
    k = client.post("/api/telephony/settings/keypair", headers=h["admin"])
    assert k.status_code == 200
    out = k.json()
    assert out["has_key"] and out["public_key"].startswith("ssh-ed25519 ") and "PRIVATE" not in json.dumps(out)
    assert out["public_key_fingerprint"] == keys.fingerprint(out["public_key"])
    # enabling a real connection needs address + host key
    r = client.put("/api/telephony/settings", json={"enabled": True, "host": "pbx.example.com", "ssh_port": 22, "ssh_user": "portalprov", "host_key": ""},
                   headers=h["admin"])
    assert r.status_code == 422
    r = client.put("/api/telephony/settings", json={"enabled": True, "host": "pbx.example.com", "host_key": "nonsense"}, headers=h["admin"])
    assert r.status_code == 422
    r = client.put("/api/telephony/settings", json={"enabled": True, "host": "bad host;rm", "host_key": ""}, headers=h["admin"])
    assert r.status_code == 422
    # demo mode: no connection, made-up answers, and it is marked
    r = client.put("/api/telephony/settings", json={"enabled": True, "simulate": True}, headers=h["admin"])
    assert r.status_code == 200 and r.json()["simulate"] is True
    chk = client.post("/api/telephony/settings/check", headers=h["admin"]).json()
    assert chk["ok"] is True and chk["status"]["helper_version"] == 1
    st = client.get("/api/telephony/status", headers=h["viewer"]).json()
    assert st["demo"] is True and st["registrations"] and st["cert"]["not_after"]
    ex = client.get("/api/telephony/extensions", headers=h["viewer"]).json()
    assert [e["ext"] for e in ex][:3] == ["200", "201", "202"] and all(e["user"] is None for e in ex)
    # an unreachable real PBX is reported in Hebrew, without the inner message
    client.put("/api/telephony/settings", json={"enabled": True, "simulate": False, "host": "127.0.0.1", "ssh_port": 1,
                                                 "host_key": keys.generate()[1]}, headers=h["admin"])
    chk = client.post("/api/telephony/settings/check", headers=h["admin"]).json()
    assert chk["ok"] is False and chk["code"] == "unreachable"
    assert client.get("/api/telephony/status", headers=h["viewer"]).status_code == 502
    client.put("/api/telephony/settings", json={"enabled": False, "simulate": False}, headers=h["admin"])


def test_user_extension_unique_and_validated(ctx):
    client, h, u = ctx
    client.patch("/api/system/modules/telephony", json={"enabled": True}, headers=h["admin"])
    url = lambda n: f"/api/telephony/users/{u[n]}/extension"
    assert client.put(url("viewer"), json={"extension": "9001"}, headers=h["viewer"]).status_code == 403
    assert client.put(url("viewer"), json={"extension": "9001"}, headers=h["admin"]).status_code == 200
    assert client.get("/api/auth/me", headers=h["viewer"]).json()["pbx_extension"] == "9001"                  # the profile shows the number and its QR button
    assert client.put(url("noemp"), json={"extension": "9001"}, headers=h["admin"]).status_code == 409        # one number = one user
    for bad in ("1", "abcd", "1234567", "20 1", "٢٠١"):
        assert client.put(url("noemp"), json={"extension": bad}, headers=h["admin"]).status_code == 422, bad
    assert client.put(url("viewer"), json={"extension": ""}, headers=h["admin"]).status_code == 200            # clear
    assert client.put(url("noemp"), json={"extension": "9001"}, headers=h["admin"]).status_code == 200         # now free
    rows = {r["username"]: r["pbx_extension"] for r in client.get("/api/telephony/users", headers=h["admin"]).json()}
    assert rows[f"{PREFIX}_noemp"] == "9001" and rows[f"{PREFIX}_viewer"] is None
    assert client.put(f"/api/telephony/users/{'0' * 8}-0000-4000-8000-{'0' * 12}/extension", json={"extension": "1234"}, headers=h["admin"]).status_code == 404
    client.put(url("noemp"), json={"extension": None}, headers=h["admin"])


def test_search_by_phone_any_format(ctx):
    client, h, _u = ctx
    client.patch("/api/system/modules/telephony", json={"enabled": True}, headers=h["admin"])
    for q in ("0501234567", "+972-50-123-4567", "972501234567", "050 123 4567", "00972501234567"):
        r = client.get("/api/telephony/search", params={"q": q}, headers=h["viewer"])
        assert r.status_code == 200, q
        names = [x["full_name"] for x in r.json()]
        assert names == [f"{PREFIX} Dana"], (q, names)
        assert r.json()[0]["company_name"] == "TPTEST co" and r.json()[0]["matched"] == ["mobile_phone"] and r.json()[0]["active"] is True
    # a work number written with a prefix and a second number in the same field
    assert [x["full_name"] for x in client.get("/api/telephony/search", params={"q": "02-5551299"}, headers=h["viewer"]).json()] == [f"{PREFIX} Ron"]
    gone = client.get("/api/telephony/search", params={"q": "0509999991"}, headers=h["viewer"]).json()
    assert [x["full_name"] for x in gone] == [f"{PREFIX} Gone"] and gone[0]["active"] is False
    assert client.get("/api/telephony/search", params={"q": "0501111111"}, headers=h["viewer"]).json() == []
    # a short number / digits-less text is refused, and so is a user who cannot read «עובדים»
    assert client.get("/api/telephony/search", params={"q": "12345"}, headers=h["viewer"]).status_code == 422
    assert client.get("/api/telephony/search", params={"q": "abc"}, headers=h["viewer"]).status_code == 422
    assert client.get("/api/telephony/search", params={"q": "0501234567"}, headers=h["noemp"]).status_code == 403
    assert client.get("/api/telephony/search", params={"q": "0501234567"}, headers=h["none"]).status_code == 403


# ---------- stage 2: phones and the template ----------

def test_template_rules_and_preview():
    xml = ('<config><setting id="SettingDateFormat" value="2" override="true"/><setting id="Account1Password" value="SECRET-PW"/>'
           '<setting id="SipAdminPwd" value="x"/><setting id="WebUserPassword" value="y"/><setting id="Account1UserName" value="201"/></config>')
    cur = '<config><setting id="SettingDateFormat" value="1" override="true"/><setting id="Old" value="o"/></config>'
    p = tpl.preview(cur, xml)
    assert p["settings"] == 1 and p["dropped"] == ["Account1Password", "Account1UserName", "SipAdminPwd", "WebUserPassword"]
    # what the generator writes itself, and a repeated id, go too (the rule of pbx-portal-helper)
    q = tpl.preview(None, '<setting id="DeviceProvisionUrl" value="u"/><setting id="Account1Enable" value="1"/><setting id="Account1AuthName" value="a"/>'
                          '<setting id="A" value="1"/><setting id="A" value="2"/><!-- c -->')
    assert q["settings"] == 1 and q["dropped"] == ["A", "Account1AuthName", "Account1Enable", "DeviceProvisionUrl"]
    assert p["changed"] == [{"id": "SettingDateFormat", "old": "1", "new": "2"}] and p["removed"] == ["Old"] and p["added"] == []
    assert "SECRET-PW" not in json.dumps(p)                                        # the values of dropped keys are never shown
    for bad, why in (('<setting id="bad id!" value="1"/>', "bad_setting"), ('<setting id="X"/>', "bad_setting"), ("", "empty"), ("<config", "not_xml"), ("<config/>", "no_settings"), ("x" * (tpl.MAX_BYTES + 1), "too_large"),
                     ('<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><config>&b;</config>', "not_xml")):
        with pytest.raises(ValueError) as e:
            tpl.parse(bad)
        assert str(e.value) == why, bad
    assert phones_lib.is_ale("3C:28:A6:20:DC:74") and not phones_lib.is_ale("00:11:22:33:44:55")
    d = phones_lib.drift([{"mac": "aa", "ext": "1"}, {"mac": "3c28a620dc74", "ext": "201"}, {"mac": "3c28a620dc41", "ext": "202"}],
                         [{"mac": "3c28a620dc74", "ext": "201"}, {"mac": "3c28a620dc41", "ext": "203"}, {"mac": "3c28a6200001", "ext": "204"}])
    assert d["only_pbx"] == ["3c28a6200001"] and d["different"] == [{"mac": "3c28a620dc41", "portal": "202", "pbx": "203"}]


def test_fake_helper_obeys_the_contract():
    async def flow():
        h = FakeHelper(phones={f"3c28a620000{i}": "201" for i in range(6)})
        c = PbxClient(FakeTransport(h))
        with pytest.raises(PbxError) as e:
            await c.call("phones.put", {"phones": []})
        assert e.value.code == "empty_list"
        with pytest.raises(PbxError) as e:
            await c.call("phones.put", {"phones": [{"mac": "3c28a6200000", "ext": "201"}]})                # drops 5 > 3
        assert e.value.code == "too_many_removed"
        r = await c.call("phones.put", {"phones": [{"mac": "3c28a6200000", "ext": "201"}, {"mac": "3c28a6200001", "ext": "999"}], "confirm_removals": True})
        assert r["files"] == 1 and r["skipped"] == [{"mac": "3c28a6200001", "reason": "unknown extension"}] and len(r["removed"]) == 5
        with pytest.raises(PbxError) as e:
            await c.call("phones.put", {"phones": [{"mac": "zz", "ext": "201"}]})
        assert e.value.code == "bad_mac"
    asyncio.run(flow())


@pytest.fixture()
def pbx(ctx):
    """The demo transport with a fresh helper per test; the settings in demo mode."""
    client, h, u = ctx
    client.patch("/api/system/modules/telephony", json={"enabled": True}, headers=h["pbxadmin"])
    DemoTransport.helper = FakeHelper(phones={"3c28a620dc74": "201", "3c28a620dc41": "202"}, unknown=[{"mac": "3c28a6200099", "requests": 3}])
    assert client.put("/api/telephony/settings", json={"enabled": True, "simulate": True}, headers=h["pbxadmin"]).status_code == 200

    async def wipe():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxPhone))
            await db.commit()
    client.portal.call(wipe)
    yield client, h, DemoTransport.helper
    client.portal.call(wipe)
    DemoTransport.helper = FakeHelper()


def test_phones_flow_import_add_edit_delete_and_rollback(pbx):
    client, h, helper = pbx
    A = {"headers": h["pbxadmin"]}
    assert client.get("/api/telephony/phones", headers=h["phonero"]).json()["phones"] == []
    d = client.get("/api/telephony/phones", headers=h["pbxadmin"]).json()
    assert d["pbx_error"] is None and d["drift"]["only_pbx"] == ["3c28a620dc41", "3c28a620dc74"] and [u["mac"] for u in d["unknown"]] == ["3c28a6200099"]
    assert client.post("/api/telephony/phones/import", **A).json() == {"added": 2}
    assert client.post("/api/telephony/phones/import", **A).json() == {"added": 0}                                       # nothing twice
    d = client.get("/api/telephony/phones", headers=h["pbxadmin"]).json()
    assert d["drift"] == {"only_portal": [], "only_pbx": [], "different": []} and [p["ext"] for p in d["phones"]] == ["201", "202"]
    assert d["phones"][0]["registered"] == 0 and d["phones"][1]["registered"] == 1
    # adding: validation first
    new = {"mac": "3C-28-A6-20-00-05", "ext": "203", "model": "M7", "note": "Alex's desk"}
    assert client.post("/api/telephony/phones", json={**new, "mac": "nope"}, **A).status_code == 422
    assert client.post("/api/telephony/phones", json={**new, "ext": "999"}, **A).status_code == 422                       # not on the PBX
    assert client.post("/api/telephony/phones", json={**new, "mac": "00:11:22:33:44:55"}, **A).status_code == 409         # not ALE: confirm
    assert client.post("/api/telephony/phones", json={**new, "mac": "3c28a620dc74"}, **A).status_code == 409              # duplicate
    r = client.post("/api/telephony/phones", json=new, **A)
    assert r.status_code == 200 and r.json()["phone"]["mac"] == "3c28a6200005" and r.json()["files"] == 3
    assert helper.phones["3c28a6200005"] == "203"                                                                        # the PBX has it
    assert client.post("/api/telephony/phones", json={**new, "mac": "00:11:22:33:44:55", "confirm_non_ale": True}, **A).status_code == 200
    # a PBX that refuses: the portal keeps nothing
    helper.fail["phones.put"] = "locked"
    r = client.post("/api/telephony/phones", json={**new, "mac": "3c28a6200006"}, **A)
    assert r.status_code == 409
    assert "3c28a6200006" not in {p["mac"] for p in client.get("/api/telephony/phones", headers=h["pbxadmin"]).json()["phones"]}
    del helper.fail["phones.put"]
    # edit / delete
    assert client.put("/api/telephony/phones/3c28a6200005", json={"ext": "204", "note": "moved"}, **A).status_code == 200 and helper.phones["3c28a6200005"] == "204"
    assert client.put("/api/telephony/phones/3c28a6200005", json={"ext": "777"}, **A).status_code == 422
    assert client.put("/api/telephony/phones/ffffffffffff", json={"ext": "201"}, **A).status_code == 404
    r = client.delete("/api/telephony/phones/3c28a6200005", **A)
    assert r.status_code == 200 and r.json()["removed"] == ["3c28a6200005"] and "3c28a6200005" not in helper.phones
    # the last phone cannot be removed (the PBX refuses an empty list) and then it is still there
    for m in ("001122334455", "3c28a620dc41"):
        client.delete(f"/api/telephony/phones/{m}", **A)
    assert client.delete("/api/telephony/phones/3c28a620dc74", **A).status_code == 422
    assert "3c28a620dc74" in {p["mac"] for p in client.get("/api/telephony/phones", headers=h["pbxadmin"]).json()["phones"]}


def test_phones_drift_sync_and_unknown_assignment(pbx):
    client, h, helper = pbx
    A = {"headers": h["pbxadmin"]}
    client.post("/api/telephony/phones/import", **A)
    helper.phones["3c28a6200077"] = "205"                                  # someone edited phones.csv by hand
    helper.phones["3c28a620dc41"] = "206"
    d = client.get("/api/telephony/phones", headers=h["pbxadmin"]).json()["drift"]
    assert d["only_pbx"] == ["3c28a6200077"] and d["different"] == [{"mac": "3c28a620dc41", "portal": "202", "pbx": "206"}]
    assert client.post("/api/telephony/phones/sync", json={"direction": "from_pbx"}, **A).status_code == 422             # needs confirm
    r = client.post("/api/telephony/phones/sync", json={"direction": "to_pbx"}, **A)
    assert r.status_code == 200 and helper.phones == {"3c28a620dc74": "201", "3c28a620dc41": "202"}                     # the portal is the truth
    helper.phones["3c28a6200077"] = "205"
    assert client.post("/api/telephony/phones/sync", json={"direction": "from_pbx", "confirm": True}, **A).status_code == 200
    assert {p["mac"] for p in client.get("/api/telephony/phones", headers=h["pbxadmin"]).json()["phones"]} == {"3c28a620dc74", "3c28a620dc41", "3c28a6200077"}
    # «טלפון חדש»: only a MAC the PBX reported, only with the assign right
    body = {"mac": "3c28a6200099", "ext": "207", "note": "new at reception"}
    assert client.post("/api/telephony/phones/assign", json={**body, "mac": "3c28a6200123"}, headers=h["assigner"]).status_code == 422
    assert client.post("/api/telephony/phones", json=body, headers=h["assigner"]).status_code == 403                    # the list needs phones write
    assert client.post("/api/telephony/phones/assign", json=body, headers=h["phonero"]).status_code == 403
    r = client.post("/api/telephony/phones/assign", json=body, headers=h["assigner"])
    assert r.status_code == 200 and helper.phones["3c28a6200099"] == "207"
    assert client.get("/api/telephony/phones", headers=h["pbxadmin"]).json()["unknown"] == []
    # bulk removal needs the explicit flag
    helper.phones.update({f"3c28a62000a{i}": "201" for i in range(5)})
    client.post("/api/telephony/phones/sync", json={"direction": "from_pbx", "confirm": True}, **A)
    for m in [f"3c28a62000a{i}" for i in range(5)]:
        helper.phones.pop(m, None)
    r = client.post("/api/telephony/phones/sync", json={"direction": "to_pbx"}, **A)
    assert r.status_code == 200                                              # restores the 5 (adds are fine)
    async def drop_many():
        async with AsyncSessionLocal() as db:
            for p in (await db.execute(select(PbxPhone).where(PbxPhone.mac.like("3c28a62000a%")))).scalars().all():
                await db.delete(p)
            await db.commit()
    client.portal.call(drop_many)
    assert client.post("/api/telephony/phones/sync", json={"direction": "to_pbx"}, **A).status_code == 422             # drops 5 > 3 without the flag
    assert client.post("/api/telephony/phones/sync", json={"direction": "to_pbx", "confirm_removals": True}, **A).status_code == 200


def test_phone_permissions_and_audit_without_secrets(pbx):
    client, h, _helper = pbx
    assert client.get("/api/telephony/phones", headers=h["none"]).status_code == 403
    assert client.get("/api/telephony/phones", headers=h["viewer"]).status_code == 403                  # telephony.view alone is not the list
    assert client.get("/api/telephony/phones", headers=h["phonero"]).status_code == 200
    assert client.get("/api/telephony/phones", headers=h["assigner"]).status_code == 403
    un = client.get("/api/telephony/unknown", headers=h["assigner"])
    assert un.status_code == 200 and [u["mac"] for u in un.json()["unknown"]] == ["3c28a6200099"] and un.json()["extensions"]
    assert client.get("/api/telephony/unknown", headers=h["none"]).status_code == 403
    for method, url, body in (("post", "/api/telephony/phones", {"mac": "3c28a6200001", "ext": "201"}), ("put", "/api/telephony/phones/3c28a6200001", {"ext": "201"}),
                              ("delete", "/api/telephony/phones/3c28a6200001", None), ("post", "/api/telephony/phones/import", None),
                              ("post", "/api/telephony/phones/sync", {"direction": "to_pbx"}), ("put", "/api/telephony/template", {"xml": "<a/>"}),
                              ("post", "/api/telephony/template/preview", {"xml": "<a/>"})):
        r = getattr(client, method)(url, headers=h["phonero"], **({"json": body} if body is not None else {}))
        assert r.status_code == 403, (method, url)


def test_template_save_versions_and_restore(pbx):
    client, h, helper = pbx
    A = {"headers": h["pbxadmin"]}
    t = client.get("/api/telephony/template", **A).json()
    assert t["settings"] == 3 and len(t["versions"]) == 1 and t["versions"][0]["source"] == "pbx"                    # the first sight is version 1
    assert client.get("/api/telephony/template", headers=h["tplro"]).status_code == 200
    assert client.get("/api/telephony/template", headers=h["phonero"]).status_code == 403
    xml = ('<?xml version="1.0"?><config><setting id="SettingDateFormat" value="1" override="true"/><setting id="SettingRingerText1" value="ring2"/>'
           '<setting id="NewKey" value="7"/><setting id="Account1Password" value="SECRET-PW"/><setting id="SipAdminPwd" value="x"/></config>')
    p = client.post("/api/telephony/template/preview", json={"xml": xml}, **A)
    assert p.status_code == 200 and p.json()["dropped"] == ["Account1Password", "SipAdminPwd"] and p.json()["added"] == ["NewKey"]
    assert p.json()["changed"] == [{"id": "SettingDateFormat", "old": "2", "new": "1"}] and "SECRET-PW" not in p.text
    assert client.post("/api/telephony/template/preview", json={"xml": "<broken"}, **A).status_code == 422
    assert client.put("/api/telephony/template", json={"xml": xml}, headers=h["tplro"]).status_code == 403
    r = client.put("/api/telephony/template", json={"xml": xml}, **A)
    assert r.status_code == 200 and r.json()["dropped"] == ["Account1Password", "SipAdminPwd"] and r.json()["settings"] == 3
    assert "SECRET-PW" not in helper.template and "NewKey" in helper.template and "SECRET-PW" not in r.text
    versions = client.get("/api/telephony/template", **A).json()["versions"]
    assert [v["source"] for v in versions] == ["portal", "pbx"]
    first = versions[-1]["id"]
    got = client.get(f"/api/telephony/template/versions/{first}", **A).json()
    assert "SettingDateFormat" in got["xml"] and "NewKey" not in got["xml"]
    rr = client.post(f"/api/telephony/template/versions/{first}/restore", **A)
    assert rr.status_code == 200 and "NewKey" not in helper.template and rr.json()["version"]["source"] == "restore"
    assert client.post("/api/telephony/template/versions/999999/restore", **A).status_code == 404
    helper.fail["template.put"] = "gen_failed"
    assert client.put("/api/telephony/template", json={"xml": xml}, **A).status_code == 422                          # the PBX says no: no new version
    assert len(client.get("/api/telephony/template", **A).json()["versions"]) == 3
    async def audit_text():
        async with AsyncSessionLocal() as db:
            return " ".join(str(r) for r in (await db.execute(text("SELECT details::text FROM audit_logs WHERE action LIKE 'PBX_TEMPLATE%'"))).scalars().all())
    assert "SECRET-PW" not in client.portal.call(audit_text)


# ---------- the real answers of the PBX helper (docs/asterisc/helper-fixtures, copied to tests/fixtures/pbx_helper) ----------

FIX = Path(__file__).parent / "fixtures" / "pbx_helper"


def _fx(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


class FixtureTransport:
    """Replays what the real helper answered (the same for any arguments): enough to see that the portal reads real answers."""
    def __init__(self):
        self.calls = []

    async def call(self, op, args, timeout):
        self.calls.append((op, args))
        return _fx({"phones.put": "phones.put.add4"}.get(op, op))


def test_real_answers_are_read_by_the_client():
    async def flow():
        c = PbxClient(FixtureTransport())
        st = await c.status()
        assert st["helper_version"] == 7 and st["cert"]["cn"] == "pbx.cloudapps.co.il" and len(st["phones"]) == 7 and st["phones"][1]["last_fetch"]
        c201 = next(r for r in st["registrations"] if r["ext"] == "201")["contacts"][0]
        assert c201["user_agent"].startswith("ALE M7") and c201["expires_in"] > 0                 # v3 reads the full contacts (v1/v2: empty user agent, 0)
        assert [e["ext"] for e in await c.ext_list()] == [str(n) for n in range(200, 209)]
        assert len(await c.call("phones.get")) == 3
        assert (await c.call("phones.put", {"phones": [{"mac": "3c28a620dc74", "ext": "201"}]}))["files"] == 7
        assert (await c.call("cert.status"))["not_after"] == "2027-02-05"
        assert (await c.call("template.put", {"xml": "<setting id='A' value='1'/>"}))["settings"] == 57
    asyncio.run(flow())
    # every error the helper answered is one the portal knows (an unknown one would be shown as «internal»)
    from app.services.pbx.contract import ERRORS
    for f in FIX.glob("err.*.json"):
        assert json.loads(f.read_text(encoding="utf-8"))["error"] in ERRORS, f.name


def test_real_answers_of_the_password_operations():
    """Helper v2 (PBX report 2026-11-09 §7): the answers of ext.rotate_secret / admin.password.* — the portal reads them, an error is a known one, the fake
    helper of the tests has the same shape, and no answer carries a secret."""
    from app.services.pbx.contract import ERRORS
    from app.services.pbx.demo import FakeHelper

    class One:
        def __init__(self, name):
            self.name = name

        async def call(self, op, args, timeout):
            return _fx(self.name)

    def run(name, op, args=None):
        return asyncio.run(PbxClient(One(name)).call(op, args))

    assert run("ext.rotate_secret", "ext.rotate_secret", {"ext": "205"}) == {"ext": "205", "rotated": True, "devices": 0}
    assert run("admin.password.set", "admin.password.set", {"password": "A" * 16}) == {"set": True, "phones": 7}
    assert run("admin.password.status.set", "admin.password.status")["set"] is True
    assert run("admin.password.status.not_set", "admin.password.status") == {"set": False, "updated_at": None}
    for name, op, code in (("err.unknown_ext.rotate", "ext.rotate_secret", "unknown_ext"), ("err.unknown_ext.rotate_nondigit", "ext.rotate_secret", "unknown_ext"),
                           ("err.locked.rotate", "ext.rotate_secret", "locked"), ("err.gen_failed.rotate", "ext.rotate_secret", "gen_failed"),
                           ("err.gen_failed.admin", "admin.password.set", "gen_failed"), ("err.bad_request.admin_short", "admin.password.set", "bad_request"),
                           ("err.bad_request.admin_symbols", "admin.password.set", "bad_request"), ("err.bad_request.rotate_extra", "ext.rotate_secret", "bad_request"),
                           ("err.bad_request.rotate_type", "ext.rotate_secret", "bad_request")):
        with pytest.raises(PbxError) as e:
            run(name, op)
        assert e.value.code == code and code in ERRORS, name
    # the fake helper answers with the same keys as the real one
    f = FakeHelper()
    assert set(f.handle("ext.rotate_secret", {"ext": "205"})["data"]) == set(_fx("ext.rotate_secret")["data"])
    assert set(f.handle("admin.password.set", {"password": "A" * 16})["data"]) == set(_fx("admin.password.set")["data"])
    assert set(f.handle("admin.password.status", {})["data"]) == set(_fx("admin.password.status.set")["data"])
    # no real answer carries a secret
    for n in ("ext.rotate_secret", "admin.password.set", "admin.password.status.set"):
        assert not set(_fx(n)["data"]) & {"secret", "password", "pwd", "admin_pwd"}


def test_real_answers_of_the_protected_rotation():
    """Helper v3 (PBX report 2026-11-11): `ext.rotate_secret` with `protect` — the portal reads the three answers, the errors, and the fake has the same keys."""
    from app.services.pbx.contract import ERRORS
    from app.services.pbx.demo import FakeHelper

    class One:
        def __init__(self, name):
            self.name = name

        async def call(self, op, args, timeout):
            return _fx(self.name)

    def run(name):
        return asyncio.run(PbxClient(One(name)).call("ext.rotate_secret", {"ext": "201", "protect": True}))

    assert run("ext.rotate_secret.protect") == {"ext": "201", "rotated": True, "devices": 1, "protected_s": 1800, "resync_sent": 1}
    assert run("ext.rotate_secret.protect_noresync")["resync_sent"] == 0 and run("ext.rotate_secret.protect_noresync")["protected_s"] == 1800     # the owner is asked to press «Auto Provision Now»
    assert run("ext.rotate_secret.protect_nocontacts")["protected_s"] == 0
    for name in ("err.bad_request.protect_type", "err.bad_request.protect_false"):
        with pytest.raises(PbxError) as e:
            run(name)
        assert e.value.code == "bad_request" and "bad_request" in ERRORS
    got = FakeHelper(version=3).handle("ext.rotate_secret", {"ext": "201", "protect": True})["data"]
    assert set(got) == set(_fx("ext.rotate_secret.protect")["data"])
    assert FakeHelper(version=3).handle("ext.rotate_secret", {"ext": "201", "protect": False})["ok"] is False     # as the real helper: protect must be true


def test_real_answers_of_security_status():
    """Helper v4 (PBX report 2026-11-11 security-feed): `security.status` — read by the client from the REAL answers; the fake has the same keys."""
    from app.services.pbx.demo import FakeHelper

    class One:
        def __init__(self, name):
            self.name = name

        async def call(self, op, args, timeout):
            return _fx(self.name)

    ok = asyncio.run(PbxClient(One("security.status")).security_status())
    assert set(ok) == {"fail2ban", "ports", "config_hash", "admins", "ssh", "versions", "backup"} and ok["admins"] == ["compu"] and ok["ssh"]["password_auth"] == "restricted"
    assert len(ok["config_hash"]) == 8 and all(len(v) == 64 for v in ok["config_hash"].values()) and ok["fail2ban"]["bans"] == []
    banned = asyncio.run(PbxClient(One("security.status.banned")).security_status())
    assert banned["fail2ban"]["bans"][0]["jail"] == "ale-prov-auth" and banned["fail2ban"]["bans"][0]["ip"] == "192.0.2.77"
    with pytest.raises(PbxError) as e:
        asyncio.run(PbxClient(One("err.security.status.rate_limited")).security_status())
    assert e.value.code == "rate_limited"
    assert set(FakeHelper(version=4).handle("security.status", {})["data"]) == set(ok)
    assert FakeHelper(version=3).handle("security.status", {})["ok"] is False                      # an older helper has no such operation
    assert asyncio.run(PbxClient(One("status")).status())["helper_version"] == 7


def test_real_answers_of_restrictions_and_changes():
    """Helper v5 / step C1 (PBX report 2026-11-11 helper-v5-c1): `restrictions.get` and `change.list` — read by the client from the REAL answers."""
    from app.services.pbx.demo import FakeHelper

    class One:
        def __init__(self, name):
            self.name = name

        async def call(self, op, args, timeout):
            return _fx(self.name)

    r = asyncio.run(PbxClient(One("restrictions.get")).restrictions())
    assert set(r) == {"routes", "trunks", "pinsets", "extensions", "lockdown"} and r["lockdown"] == {"on": False}
    by = {x["name"]: x for x in r["routes"]}
    assert by["Emergency"]["emergency"] and by["Emergency"]["patterns"] == []                               # an emergency route never shows its patterns
    assert by["Bezeq_Outbound"]["patterns"] == ["+972X.", "0[2-9]X.", "1222X.", "1599X.", "1700X.", "1800X.", "1801X.", "972X."] and by["Bezeq_Outbound"]["pinset"] is None
    assert by["International"]["pinset"] == 2 and r["pinsets"] == [{"id": 2, "description": "International", "pins": 1}]
    assert [(t["name"], t["maxchans"]) for t in r["trunks"]] == [("Bezeq", 8), ("Bezeq_JLM", 8)] and len(r["extensions"]) == 9 and [e["max_contacts"] for e in r["extensions"]][:4] == [2, 2, 2, 3]
    assert asyncio.run(PbxClient(One("change.list")).changes()) != [] and len(asyncio.run(PbxClient(One("change.list")).changes())) == 10
    with pytest.raises(PbxError) as e:
        asyncio.run(PbxClient(One("err.restrictions.get.rate_limited")).restrictions())
    assert e.value.code == "rate_limited"
    assert set(FakeHelper(version=5).handle("restrictions.get", {})["data"]) == set(r)
    assert FakeHelper(version=4).handle("restrictions.get", {})["ok"] is False and FakeHelper(version=5).handle("change.list", {})["data"] == {"changes": []}
    assert asyncio.run(PbxClient(One("status")).status())["helper_version"] == 7


def test_real_template_is_read_and_a_round_trip_changes_nothing():
    xml = _fx("template.get")["data"]["xml"]                        # no root element, a comment in front: not what the first parser expected
    assert tpl.count(xml) == 57
    p = tpl.preview(xml, xml)
    assert p["settings"] == 57 and p["dropped"] == [] and p["added"] == [] and p["removed"] == [] and p["changed"] == [] and p["unchanged"] == 57
    # a phone export wraps the same lines in <settings>: the same 57 settings
    assert tpl.count("<?xml version=\"1.0\"?><settings>" + xml + "</settings>") == 57
    assert _fx("template.put")["data"]["dropped"] == ["Account1Server1Address", "Account1Server1Port", "Account1RegName", "Account1DisplayName",
                                                      "Account1UserName", "SipAdminPwd", "Account1Label"]
    assert all(tpl.is_personal(i) for i in _fx("template.put")["data"]["dropped"])                  # our preview drops what the PBX drops


def test_api_on_real_answers(ctx, monkeypatch):
    client, h, _u = ctx
    from app.services.pbx import store as pbx_store
    client.patch("/api/system/modules/telephony", json={"enabled": True}, headers=h["pbxadmin"])
    assert client.put("/api/telephony/settings", json={"enabled": True, "simulate": True}, headers=h["pbxadmin"]).status_code == 200
    monkeypatch.setattr(pbx_store, "build_client", lambda row: PbxClient(FixtureTransport()))

    async def wipe():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxPhone))
            await db.execute(delete(PbxTemplateVersion).where(PbxTemplateVersion.created_by.like(PREFIX + "%") | (PbxTemplateVersion.source == "pbx")))
            await db.commit()
    client.portal.call(wipe)
    try:
        st = client.get("/api/telephony/status", headers=h["viewer"]).json()
        assert st["cert"]["not_after"] == "2027-02-06" and len(st["registrations"]) == 9
        assert client.post("/api/telephony/phones/import", headers=h["pbxadmin"]).json() == {"added": 3}
        d = client.get("/api/telephony/phones", headers=h["pbxadmin"]).json()
        assert d["drift"] == {"only_portal": [], "only_pbx": [], "different": []} and d["unknown"] == [] and len(d["extensions"]) == 9
        fetched = {x["mac"]: x["last_fetch"] is not None for x in _fx("status")["data"]["phones"]}
        assert [p["last_fetch"] is not None for p in d["phones"]] == [fetched[p["mac"]] for p in d["phones"]] and any(fetched.values())        # as the PBX says
        t = client.get("/api/telephony/template", headers=h["pbxadmin"]).json()
        assert t["settings"] == 57 and t["versions"][0]["source"] == "pbx"
        pr = client.post("/api/telephony/template/preview", json={"xml": t["xml"]}, headers=h["pbxadmin"]).json()
        assert pr["changed"] == [] and pr["added"] == [] and pr["removed"] == [] and pr["dropped"] == []
    finally:
        client.portal.call(wipe)


# ---------- stage 3: Linphone QR ----------

def test_qr_png_and_failing_closed(monkeypatch):
    img = pbx_qr.png("https://pbx.example.invalid:8443/l/?t=" + "a" * 64)
    assert img[:8] == b"\x89PNG\r\n\x1a\n" and len(img) > 500
    for bad in ("http://x/l/?t=1", "ftp://x", "", None, "https://x y", "https://" + "a" * 400):
        with pytest.raises(ValueError) as e:
            pbx_qr.png(bad)
        assert "x y" not in str(e.value) and "aaaa" not in str(e.value)               # the link is never in an error message
    import redis

    def down(*a, **k):
        raise ConnectionError("redis is down")
    monkeypatch.setattr(redis, "from_url", down)
    assert asyncio.run(pbx_qr.take_slot("some-user")) is False                        # no counter → no QR (a secret is handed out)


def test_qr_permissions_privacy_limits_and_bell(pbx, monkeypatch, caplog):
    import logging
    client, h, helper = pbx
    A = {"headers": h["pbxadmin"]}
    users = {r["username"]: r["id"] for r in client.get("/api/telephony/users", **A).json()}
    assert client.put(f"/api/telephony/users/{users[PREFIX + '_provown']}/extension", json={"extension": "203"}, **A).status_code == 200
    seen = []
    real = pbx_qr.png
    monkeypatch.setattr(pbx_qr, "png", lambda url: (seen.append(url), real(url))[1])
    caplog.set_level(logging.DEBUG)
    try:
        # who may make what
        assert client.get("/api/telephony/provision", headers=h["none"]).status_code == 403
        o = client.get("/api/telephony/provision", headers=h["provown"]).json()
        assert o["can_own"] and not o["can_any"] and o["own"]["extension"] == "203" and o["own"]["name"] == "Alex" and o["own"]["devices"] and o["extensions"] == []
        o = client.get("/api/telephony/provision", headers=h["provany"]).json()
        assert o["can_any"] and len(o["extensions"]) == 9 and o["own"] is None
        assert client.post("/api/telephony/provision/qr", json={"ext": "203"}, headers=h["none"]).status_code == 403
        assert client.post("/api/telephony/provision/qr", json={"ext": "203"}, headers=h["viewer"]).status_code == 403          # view alone is not enough
        assert client.post("/api/telephony/provision/qr", json={"ext": "204"}, headers=h["provown"]).status_code == 403         # not his number
        assert client.post("/api/telephony/provision/qr", json={"ext": "20 4"}, headers=h["provany"]).status_code == 422
        assert client.post("/api/telephony/provision/qr", json={"ext": "999"}, headers=h["provany"]).status_code == 422         # the PBX: unknown number
        assert helper.links_issued == 0 and seen == []
        r = client.post("/api/telephony/provision/qr", json={"ext": "203"}, headers=h["provown"])
        assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content[:4] == b"\x89PNG"
        assert "no-store" in r.headers["cache-control"] and "t=" not in json.dumps(dict(r.headers))
        assert client.post("/api/telephony/provision/qr", json={"ext": "204"}, headers=h["provany"]).status_code == 200
        assert len(seen) == 2 and all(u.startswith("https://") and "t=" in u for u in seen)
        # the picture AND the link (Linphone on a computer, owner 2026-11-18): one no-store answer, the link only there
        r = client.post("/api/telephony/provision/qr", json={"ext": "204", "format": "json"}, headers=h["provany"])
        j = r.json()
        assert r.status_code == 200 and j["qr"].startswith("data:image/png;base64,") and j["link"] == seen[-1] and "no-store" in r.headers["cache-control"]
        assert client.post("/api/telephony/provision/qr", json={"ext": "204", "format": "svg"}, headers=h["provany"]).status_code == 422
        # the link exists only inside the request: not in the logs, not in the audit
        assert not any("t=" + "0" * 16 in rec.getMessage() for rec in caplog.records)

        async def audit():
            async with AsyncSessionLocal() as db:
                return [str(x) for x in (await db.execute(text("SELECT action || ' ' || coalesce(details::text, '') FROM audit_logs WHERE action LIKE '%provision%' OR action = 'PBX_LINPHONE_QR'"))).scalars().all()]
        rows = client.portal.call(audit)
        assert any("PBX_LINPHONE_QR" in r and '"ext": "203"' in r for r in rows)
        assert not any("example.invalid" in r or "t=" in r or "0000000000" in r for r in rows)
        # a user's own limit: 5 per hour (this user made 1 above)
        codes = [client.post("/api/telephony/provision/qr", json={"ext": "203"}, headers=h["provown"]).status_code for _ in range(5)]
        assert codes == [200, 200, 200, 200, 429]
        # the PBX helper's own limit comes through as 429 with a Hebrew message, and nothing is claimed as made
        helper.fail["linphone.link"] = "rate_limited"
        r = client.post("/api/telephony/provision/qr", json={"ext": "205"}, headers=h["provany"])
        assert r.status_code == 429 and "הגביל" in r.json()["detail"]
        del helper.fail["linphone.link"]
        # the bell of who runs the telephony: how many QR codes were made in 24 h
        items = [i for i in client.get("/api/notifications", **A).json()["items"] if i["kind"] == "telephony"]
        assert len(items) == 1 and "הונפקו" in items[0]["title"] and "t=" not in json.dumps(items[0])
        assert not [i for i in client.get("/api/notifications", headers=h["provown"]).json()["items"] if i["kind"] == "telephony"]
    finally:
        async def clean():
            async with AsyncSessionLocal() as db:
                await db.execute(text("DELETE FROM audit_logs WHERE action = 'PBX_LINPHONE_QR'"))
                await db.commit()
        client.portal.call(clean)


# ---------- stage 4: the PBX certificate ----------

def _row(**kw):
    from types import SimpleNamespace
    return SimpleNamespace(host="127.0.0.1", last_status={}, cert_last={}, cert_manual_ok_at=None, **kw)


class _FakeDb:
    async def commit(self):
        pass


def _renew(helper, *, issue=None, verify=None, manual=True, row=None):
    row = row or _row()

    async def default_issue(csr, token, email):
        assert "BEGIN CERTIFICATE REQUEST" in csr and token == "cf-secret" and email == "a@example.com"
        return "-----BEGIN CERTIFICATE-----\nX\n-----END CERTIFICATE-----\n"

    async def default_verify(host, domain=pbx_cert.DOMAIN, port=8443):
        return (datetime.now(timezone.utc).date() + timedelta(days=90)).isoformat()
    res = asyncio.run(pbx_cert.renew(_FakeDb(), row, PbxClient(FakeTransport(helper)), token="cf-secret", email="a@example.com", by="tester", manual=manual,
                                     issue=issue or default_issue, verify=verify or default_verify))
    return res, row


def test_cert_renewal_steps_and_failures(monkeypatch):
    h = FakeHelper()
    h.cert_days = 10
    res, row = _renew(h)
    assert res["ok"] and res["step"] is None and res["manual"] and row.cert_manual_ok_at is not None and row.cert_last == res
    assert h.cert_days == 90 and row.last_status["cert"]["cn"] == pbx_cert.DOMAIN and not pbx_cert.is_running()
    assert [c[0] for c in h.calls] == ["cert.status", "cert.csr", "cert.install"]                          # in this order, nothing else
    # an automatic run does not unlock the automatic renewal by itself
    res, row = _renew(FakeHelper(), manual=False)
    assert res["ok"] and row.cert_manual_ok_at is None
    # every step reports where it stopped and the lock is released
    h = FakeHelper(); h.fail["cert.csr"] = "locked"
    res, _ = _renew(h)
    assert not res["ok"] and res["step"] == "csr" and "cf-secret" not in json.dumps(res)

    async def bad_issue(csr, token, email):
        raise pbx_cert.CertError("issue", "Let's Encrypt לא הנפיק תעודה")
    res, _ = _renew(FakeHelper(), issue=bad_issue)
    assert res["step"] == "issue" and "cf-secret" not in json.dumps(res)
    h = FakeHelper(); h.fail["cert.install"] = "cert_mismatch"
    res, _ = _renew(h)
    assert res["step"] == "install"
    async def wrong_verify(host, domain=pbx_cert.DOMAIN, port=8443):
        return "2020-01-01"
    res, _ = _renew(FakeHelper(), verify=wrong_verify)
    assert res["step"] == "verify" and not res["ok"]
    async def boom(csr, token, email):
        raise RuntimeError("secret path /root/cf.ini token cf-secret")
    res, _ = _renew(FakeHelper(), issue=boom)
    assert res["step"] == "internal" and "cf-secret" not in json.dumps(res) and "/root" not in json.dumps(res)
    # a second renewal at the same time does nothing (the lock)
    monkeypatch.setattr(pbx_cert, "take_lock", lambda: False)
    h = FakeHelper()
    res, _ = _renew(h)
    assert res["step"] == "lock" and h.calls == []
    # a CSR for another name is never sent to Let's Encrypt
    monkeypatch.undo()
    from app.services.pbx import demo as pbx_demo

    def other():
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        k = ec.generate_private_key(ec.SECP256R1())
        c = (x509.CertificateSigningRequestBuilder().subject_name(x509.Name([]))
             .add_extension(x509.SubjectAlternativeName([x509.DNSName("evil.example.com")]), False).sign(k, hashes.SHA256()))
        return c.public_bytes(serialization.Encoding.PEM).decode()
    monkeypatch.setattr(pbx_demo, "_demo_csr", other)
    called = []

    async def spy(csr, token, email):
        called.append(1)
        return ""
    res, _ = _renew(FakeHelper(), issue=spy)
    assert res["step"] == "csr" and called == []


def test_certbot_run_keeps_the_token_in_a_private_file_and_removes_it(monkeypatch):
    from app.services import tls_service as tls
    seen = {}

    async def fake_run(cmd, timeout=600, stdin=None):
        creds = Path(cmd[cmd.index("--dns-cloudflare-credentials") + 1])
        seen["cmd"] = cmd
        seen["mode"] = oct(creds.stat().st_mode & 0o777)
        seen["dir_mode"] = oct(creds.parent.stat().st_mode & 0o777)
        seen["content"] = creds.read_text()
        seen["dir"] = creds.parent
        Path(cmd[cmd.index("--fullchain-path") + 1]).write_text("-----BEGIN CERTIFICATE-----\nOK\n-----END CERTIFICATE-----\n")
        return 0, "ok"
    monkeypatch.setattr(tls, "_run", fake_run)
    out = asyncio.run(pbx_cert.issue_by_csr("CSR-PEM", "cf-secret", "a@example.com"))
    assert "OK" in out and seen["mode"] == "0o600" and seen["dir_mode"] == "0o700" and "cf-secret" in seen["content"]
    assert "cf-secret" not in " ".join(seen["cmd"]) and "--csr" in seen["cmd"] and "--staging" not in seen["cmd"] and "dns-cloudflare" in seen["cmd"]
    assert not seen["dir"].exists()                                                                 # the token and the work folder are gone

    async def failing(cmd, timeout=600, stdin=None):
        return 1, "...\nSome challenges have failed.\nDetail: DNS problem for cf-secret"
    monkeypatch.setattr(tls, "_run", failing)
    with pytest.raises(pbx_cert.CertError) as e:
        asyncio.run(pbx_cert.issue_by_csr("CSR-PEM", "cf-secret", "a@example.com"))
    assert e.value.step == "issue" and "cf-secret" not in e.value.message and "Detail" in e.value.message
    assert not list(tls.DATA.glob(".pbxcert-*"))
    with pytest.raises(pbx_cert.CertError) as e:
        asyncio.run(pbx_cert.verify_served("127.0.0.1", pbx_cert.DOMAIN, 1))                         # nothing serves TLS there
    assert e.value.step == "verify"
    assert pbx_cert.DOMAIN in pbx_cert.csr_names(pbx_demo_csr())


def pbx_demo_csr():
    from app.services.pbx.demo import _demo_csr
    return _demo_csr()


def test_cert_api_manual_renewal_unlocks_the_automatic_one_and_daily_run(pbx, monkeypatch):
    client, h, helper = pbx
    A = {"headers": h["pbxadmin"]}
    from app.tasks import pbx_tasks
    queued = []
    monkeypatch.setattr(pbx_tasks.pbx_cert_renew, "delay", lambda by: queued.append(by))
    c = client.get("/api/telephony/cert", headers=h["viewer"]).json()
    assert c["cn"] == pbx_cert.DOMAIN and c["days_left"] in (89, 90) and c["auto"] is False and c["auto_unlocked"] is False and c["demo"] is True
    assert client.post("/api/telephony/cert/renew", headers=h["viewer"]).status_code == 403
    assert client.get("/api/telephony/cert", headers=h["setonly"]).status_code == 200          # the module settings tab «תעודת SSL» (2026-11-19)
    assert client.post("/api/telephony/cert/renew", headers=h["setonly"]).status_code == 403
    assert client.put("/api/telephony/cert/settings", json={"auto": True}, **A).status_code == 409           # not before a person's renewal succeeded
    assert client.put("/api/telephony/cert/settings", json={"auto": False, "email": "not-an-email"}, **A).status_code == 422
    assert client.post("/api/telephony/cert/renew", **A).json() == {"queued": True} and queued == [PREFIX + "_pbxadmin"]
    helper.cert_days = 12
    res = client.portal.call(lambda: pbx_tasks.run_renewal(PREFIX + "_pbxadmin", True))               # what the Celery task does
    assert res["ok"] and helper.cert_days == 90
    c = client.get("/api/telephony/cert", **A).json()
    assert c["last"]["ok"] and c["last"]["manual"] and c["auto_unlocked"] is True
    r = client.put("/api/telephony/cert/settings", json={"auto": True, "email": "Admin@Example.com"}, **A)
    assert r.status_code == 200 and r.json()["auto"] is True and r.json()["email"] == "admin@example.com"

    # the daily run: real (not demo) connection through the fake helper; renews at < 30 days, only when switched on
    from app.services.pbx import store as pbx_store
    monkeypatch.setattr(pbx_store, "build_client", lambda row: PbxClient(FakeTransport(helper)))

    async def token():
        return "cf-secret"

    async def issue(csr, tok, email):
        return await pbx_cert.demo_issue(csr, tok, email)

    async def verify(host, domain=pbx_cert.DOMAIN, port=8443):
        return (datetime.now(timezone.utc).date() + timedelta(days=90)).isoformat()
    monkeypatch.setattr(pbx_tasks, "_token", token)
    monkeypatch.setattr(pbx_cert, "issue_by_csr", issue)
    monkeypatch.setattr(pbx_cert, "verify_served", verify)

    async def real_mode(on: bool, **kw):
        async with AsyncSessionLocal() as db:
            row = await db.get(PbxSettings, 1)
            row.simulate, row.enabled = (not on), True
            row.host, row.host_key, row.private_key_enc = ("127.0.0.1", "ssh-ed25519 AAAA", b"x") if on else (None, None, None)
            for k, v in kw.items():
                setattr(row, k, v)
            await db.commit()
    client.portal.call(lambda: real_mode(True))
    try:
        helper.cert_days = 60
        d = client.portal.call(pbx_tasks._daily)
        assert d["checked"] and d["renewed"] is False and helper.cert_days == 60                         # 60 days left: nothing to do
        helper.cert_days = 20
        d = client.portal.call(pbx_tasks._daily)
        assert d["renewed"] is True and helper.cert_days == 90 and client.get("/api/telephony/cert", **A).json()["last"]["by"] == "system"
        # switched off: no renewal even when it is due
        client.portal.call(lambda: real_mode(True, cert_auto=False))
        helper.cert_days = 5
        assert client.portal.call(pbx_tasks._daily)["renewed"] is False and helper.cert_days == 5
        # the bell tells (it is the status the daily run just read)
        items = [i for i in client.get("/api/notifications", **A).json()["items"] if i["kind"] == "telephony" and "תעודת" in i["title"]]
        assert items and items[0]["severity"] == "error" and "5" in items[0]["title"] and items[0]["link"] == "/admin/modules/telephony?tab=cert"   # the certificate lives in the module settings
        # after a failure the run waits (no new attempt for 20 hours) and the bell shows it
        client.portal.call(lambda: real_mode(True, cert_auto=True, cert_last={"at": datetime.now(timezone.utc).isoformat(), "ok": False, "step": "issue", "error": "boom", "by": "system", "manual": False}))
        assert client.portal.call(pbx_tasks._daily)["renewed"] is False and helper.cert_days == 5
        assert [i for i in client.get("/api/notifications", **A).json()["items"] if i["title"] == "חידוש תעודת המרכזייה נכשל"]
        assert not [i for i in client.get("/api/notifications", headers=h["provown"]).json()["items"] if i["kind"] == "telephony"]
    finally:
        client.portal.call(lambda: real_mode(False, cert_auto=False, cert_last={}, cert_manual_ok_at=None))


# ---------- stage 5: the monitor of desk phones ----------

IL = pbx_monitor.TZ


def _at(day: int, hh: int, mm: int = 0):
    """Nov 2026 (Israel standard time): the 8th is a Sunday."""
    return datetime(2026, 11, day, hh, mm, tzinfo=IL).astimezone(timezone.utc)


def test_monitor_settings_and_working_window():
    d = pbx_monitor.normalize(None)
    assert d["enabled"] and d["minutes"] == 30 and d["start"] == "08:00" and d["end"] == "18:00" and d["days"] == [6, 0, 1, 2, 3] and d["ignore"] == []
    n = pbx_monitor.normalize({"minutes": 1, "start": "9:00", "end": "07:00", "days": [9, "x"], "ignore": ["205", "x", "205"], "enabled": 0})
    assert n["minutes"] == 5 and n["start"] == "08:00" and n["end"] == "18:00" and n["days"] == [6, 0, 1, 2, 3] and n["ignore"] == ["205"] and n["enabled"] is False
    assert pbx_monitor.normalize({"minutes": 9999})["minutes"] == 720
    cfg = pbx_monitor.normalize(None)
    assert pbx_monitor.window_start(_at(8, 10), cfg) == _at(8, 8)                  # Sunday 10:00: inside, started at 08:00
    assert pbx_monitor.window_start(_at(8, 7, 59), cfg) is None and pbx_monitor.window_start(_at(8, 18), cfg) is None
    assert pbx_monitor.window_start(_at(13, 10), cfg) is None and pbx_monitor.window_start(_at(14, 10), cfg) is None      # Friday, Saturday
    assert pbx_monitor.window_start(_at(12, 17, 59), cfg) == _at(12, 8)             # Thursday evening


def test_monitor_alerts_count_from_the_start_of_the_working_day():
    from types import SimpleNamespace as NS
    cfg = pbx_monitor.normalize(None)
    off = lambda since: NS(registered=False, unregistered_since=since)
    on = NS(registered=True, unregistered_since=None)
    desk = {"201", "202", "203"}
    states = {"201": off(_at(7, 20)), "202": on, "203": off(_at(8, 9))}                # 201 off since last evening, 203 since 09:00
    assert pbx_monitor.alerts(states, desk, cfg, _at(8, 8, 10)) == []                      # 10 min of the working day: not yet
    a = pbx_monitor.alerts(states, desk, cfg, _at(8, 8, 31))
    assert [x["ext"] for x in a] == ["201"] and a[0]["offline_min"] == 31
    a = pbx_monitor.alerts(states, desk, cfg, _at(8, 9, 20))
    assert [x["ext"] for x in a] == ["201"]                                                 # 203 only 20 min
    a = pbx_monitor.alerts(states, desk, cfg, _at(8, 9, 31))
    assert [x["ext"] for x in a] == ["201", "203"] and a[1]["offline_min"] == 31
    assert pbx_monitor.alerts(states, desk, cfg, _at(8, 19)) == [] and pbx_monitor.alerts(states, desk, cfg, _at(13, 10)) == []      # outside the hours
    assert pbx_monitor.alerts(states, {"202", "204"}, cfg, _at(8, 12)) == []              # registered / never seen
    assert pbx_monitor.alerts(states, desk, {**cfg, "ignore": ["201", "203"]}, _at(8, 12)) == []
    assert pbx_monitor.alerts(states, desk, {**cfg, "enabled": False}, _at(8, 12)) == []
    assert pbx_monitor.alerts(states, {"209"}, cfg, _at(8, 12)) == []                       # a number without a desk phone is not watched


def test_monitor_record_keeps_its_own_history(ctx):
    client, _h, _u = ctx

    def status(*regs):
        return {"registrations": [{"ext": e, "contacts": [{"ip": "1.2.3.4"}] * n} for e, n in regs]}

    async def flow():
        t0 = datetime(2026, 11, 8, 9, 0, tzinfo=timezone.utc)
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxExtState))
            await pbx_monitor.record(db, status(("201", 0), ("202", 2)), t0)
            await db.commit()
            rows = {r.ext: r for r in (await db.execute(select(PbxExtState))).scalars().all()}
            assert rows["201"].registered is False and rows["201"].unregistered_since == t0 and rows["201"].last_registered_at is None     # the clock starts now
            assert rows["202"].registered and rows["202"].devices == 2 and rows["202"].last_registered_at == t0 and rows["202"].unregistered_since is None
            t1 = t0 + timedelta(minutes=5)
            await pbx_monitor.record(db, status(("201", 0), ("202", 0)), t1)
            await db.commit()
            for r in (await db.execute(select(PbxExtState))).scalars().all():
                await db.refresh(r)
            rows = {r.ext: r for r in (await db.execute(select(PbxExtState))).scalars().all()}
            assert rows["201"].unregistered_since == t0                                         # still off: the same start
            assert rows["202"].registered is False and rows["202"].unregistered_since == t1 and rows["202"].last_registered_at == t0
            t2 = t1 + timedelta(minutes=5)
            await pbx_monitor.record(db, status(("201", 1), ("202", 0)), t2)
            await db.commit()
            for r in (await db.execute(select(PbxExtState))).scalars().all():
                await db.refresh(r)
            rows = {r.ext: r for r in (await db.execute(select(PbxExtState))).scalars().all()}
            assert rows["201"].registered and rows["201"].last_registered_at == t2 and rows["201"].unregistered_since is None
            await db.execute(delete(PbxExtState))
            await db.commit()
    client.portal.call(flow)


def test_monitor_api_tick_and_bell(pbx, monkeypatch):
    client, h, helper = pbx
    A = {"headers": h["pbxadmin"]}
    from app.tasks import pbx_tasks
    from app.services.pbx import store as pbx_store
    m = client.get("/api/telephony/monitor", headers=h["viewer"]).json()
    assert m["settings"]["minutes"] == 30 and m["items"] == [] and m["check_fails"] == 0
    assert client.put("/api/telephony/monitor", json={"minutes": 20}, headers=h["viewer"]).status_code == 403
    assert client.get("/api/telephony/monitor", headers=h["setonly"]).status_code == 200      # the module settings tab «ניטור טלפונים שולחניים» (2026-11-19)
    assert client.put("/api/telephony/monitor", json={"minutes": 20}, headers=h["setonly"]).status_code == 403
    assert client.get("/api/telephony/monitor", headers=h["none"]).status_code == 403
    assert client.put("/api/telephony/monitor", json={"minutes": 2}, **A).status_code == 422
    assert client.put("/api/telephony/monitor", json={"start": "9:00"}, **A).status_code == 422
    assert client.put("/api/telephony/monitor", json={"start": "18:00", "end": "08:00"}, **A).status_code == 422
    assert client.put("/api/telephony/monitor", json={"days": []}, **A).status_code == 422
    assert client.put("/api/telephony/monitor", json={"ignore": ["x"]}, **A).status_code == 422
    r = client.put("/api/telephony/monitor", json={"minutes": 5, "start": "00:00", "end": "23:59", "days": [0, 1, 2, 3, 4, 5, 6], "ignore": ["205"]}, **A)
    assert r.status_code == 200 and r.json()["settings"]["minutes"] == 5 and r.json()["settings"]["ignore"] == ["205"]
    # desk phones: 201 and 202 (the demo helper has 202 registered, 201 not); the tick runs against the fake as a real connection
    client.post("/api/telephony/phones/import", **A)
    monkeypatch.setattr(pbx_store, "build_client", lambda row: PbxClient(FakeTransport(helper)))

    async def real_mode(on: bool, **kw):
        async with AsyncSessionLocal() as db:
            row = await db.get(PbxSettings, 1)
            row.simulate, row.enabled = (not on), True
            row.host, row.host_key, row.private_key_enc = ("127.0.0.1", "ssh-ed25519 AAAA", b"x") if on else (None, None, None)
            for k, v in kw.items():
                setattr(row, k, v)
            await db.commit()
    client.portal.call(lambda: real_mode(True))
    try:
        assert client.portal.call(pbx_tasks._monitor)["ok"] is True                                  # (it also feeds the security baseline: tests/test_telephony_security.py)
        m = client.get("/api/telephony/monitor", **A).json()
        by = {i["ext"]: i for i in m["items"]}
        assert by["202"]["registered"] and by["202"]["watched"] and by["201"]["registered"] is False and by["201"]["unregistered_since"]
        # the clock of a number first seen without a device starts now: no alarm yet; move it back to see the bell
        async def age():
            async with AsyncSessionLocal() as db:
                st = await db.get(PbxExtState, "201")
                st.unregistered_since = datetime.now(timezone.utc) - timedelta(hours=2)
                await db.commit()
        client.portal.call(age)
        monkeypatch.setattr(pbx_monitor, "window_start", lambda now, cfg: now - timedelta(hours=5))          # «inside the working hours»
        items = [i for i in client.get("/api/notifications", **A).json()["items"] if i["title"].startswith("טלפון ")]
        assert [i["title"] for i in items] == ["טלפון 201 לא מחובר למרכזייה"] and "שעות" in items[0]["text"] and items[0]["link"] == "/telephony?tab=numbers"
        by = {i["ext"]: i for i in client.get("/api/telephony/monitor", **A).json()["items"]}
        assert by["201"]["alert"] >= 5 and by["202"]["alert"] is None and by["205"]["watched"] is False        # 205 is ignored / has no desk phone
        assert [i for i in client.get("/api/notifications", headers=h["viewer"]).json()["items"] if i["title"].startswith("טלפון ")]       # whoever sees the page sees it
        assert not [i for i in client.get("/api/notifications", headers=h["provown"]).json()["items"] if i["kind"] == "telephony"]
        # ignored numbers and a switched-off monitor are silent
        client.put("/api/telephony/monitor", json={"minutes": 5, "start": "00:00", "end": "23:59", "days": [0, 1, 2, 3, 4, 5, 6], "ignore": ["201"]}, **A)
        assert not [i for i in client.get("/api/notifications", **A).json()["items"] if i["title"].startswith("טלפון ")]
        client.put("/api/telephony/monitor", json={"enabled": False, "ignore": []}, **A)
        assert client.portal.call(pbx_tasks._monitor)["skipped"]
        client.put("/api/telephony/monitor", json={"enabled": True, "minutes": 5, "start": "00:00", "end": "23:59", "days": [0, 1, 2, 3, 4, 5, 6], "ignore": []}, **A)
        # a PBX that does not answer: after 3 failed checks the bell says so, one answer clears it
        helper.fail["status"] = "locked"
        for n in (1, 2):
            assert client.portal.call(pbx_tasks._monitor)["fails"] == n
            assert not [i for i in client.get("/api/notifications", **A).json()["items"] if i["title"] == "אין חיבור לשרת הטלפוניה"]
        assert client.portal.call(pbx_tasks._monitor)["fails"] == 3
        assert [i["link"] for i in client.get("/api/notifications", **A).json()["items"] if i["title"] == "אין חיבור לשרת הטלפוניה"] == ["/admin/modules/telephony"]
        del helper.fail["status"]
        assert client.portal.call(pbx_tasks._monitor)["ok"] is True
        assert client.get("/api/telephony/monitor", **A).json()["check_fails"] == 0
        # the phone list shows what the monitor saw
        d = client.get("/api/telephony/phones", **A).json()["phones"]
        assert {p["ext"]: p["last_registered_at"] is not None for p in d}["202"] is True
    finally:
        client.portal.call(lambda: real_mode(False, monitor={}, check_fails=0))

        async def forget_baseline():                                          # the ticks above learned the fake registrations (192.0.2.x): not for the real table
            from app.models.pbx import PbxRegSeen, PbxSecurityEvent
            async with AsyncSessionLocal() as db:
                await db.execute(delete(PbxRegSeen).where(PbxRegSeen.ip.like("192.0.2.%")))
                await db.execute(delete(PbxSecurityEvent).where(PbxSecurityEvent.kind.in_(("new_device", "many_devices")), PbxSecurityEvent.detail["ip"].astext.like("192.0.2.%")))
                await db.commit()
        client.portal.call(forget_baseline)


def test_extension_list_is_cached_and_a_missing_number_is_looked_up_fresh():
    from app.services.pbx import client as pbx_client
    pbx_client.clear_ext_cache()

    async def flow():
        h = FakeHelper()
        c = PbxClient(FakeTransport(h))
        for _ in range(5):
            await c.ext_list()
        assert [op for op, _a in h.calls].count("ext.list") == 1                         # five page loads, one call to the PBX
        h.exts["209"] = "New"                                                           # created on the PBX a moment ago
        assert "209" not in [e["ext"] for e in await c.ext_list()]                      # the cache is still the old list
        assert await c.has_ext("209") is True and [op for op, _a in h.calls].count("ext.list") == 2   # missing → one fresh look
        assert await c.has_ext("999") is False and [op for op, _a in h.calls].count("ext.list") == 3
        assert "209" in [e["ext"] for e in await c.ext_list()]                          # and the fresh list is what is kept
        assert [op for op, _a in h.calls].count("ext.list") == 3
        other = PbxClient(FakeTransport(FakeHelper()))                                  # another PBX never reads this cache
        assert "209" not in [e["ext"] for e in await other.ext_list()]
        pbx_client.clear_ext_cache()
        await c.ext_list()
        assert [op for op, _a in h.calls].count("ext.list") == 4
    asyncio.run(flow())
    pbx_client.clear_ext_cache()


def test_unmirror_turns_hebrew_values_round_and_is_its_own_inverse():
    mirrored = "םולש 201"                                   # «שלום 102» written back to front
    xml = ('<config><setting id="DssKey1Label" value="%s"/><setting id="SettingDateFormat" value="2"/><setting id="Url" value="http://a/b?x=1&amp;y=2"/>'
           '<setting id="Account1Password" value="לסיסמה"/><setting id="DssKey1Label" value="dup"/></config>' % mirrored)
    out, changed = tpl.unmirror(xml)
    assert changed == [{"id": "DssKey1Label", "old": mirrored, "new": "102 שלום"}]
    p = tpl.parse(out)
    assert p["DssKey1Label"]["value"] == "102 שלום" and p["SettingDateFormat"]["value"] == "2" and p["Url"]["value"] == "http://a/b?x=1&y=2"   # numbers / URLs stay
    assert "Account1Password" not in p and "SECRET" not in out                                  # personal keys are left out, not converted
    back, again = tpl.unmirror(out)
    assert tpl.parse(back)["DssKey1Label"]["value"] == mirrored and len(again) == 1            # reversing twice gives the start
    with pytest.raises(ValueError):
        tpl.unmirror("<broken")


def test_unmirror_endpoint_changes_nothing_until_saved(pbx):
    client, h, helper = pbx
    A = {"headers": h["pbxadmin"]}
    xml = '<config><setting id="DssKey1Label" value="םולש"/><setting id="SettingDateFormat" value="2" override="true"/></config>'
    assert client.put("/api/telephony/template", json={"xml": xml}, **A).status_code == 200
    r = client.post("/api/telephony/template/unmirror", **A)
    assert r.status_code == 200 and r.json()["changed"] == [{"id": "DssKey1Label", "old": "םולש", "new": "שלום"}]
    assert client.get("/api/telephony/template", **A).json()["xml"].count("םולש") == 1             # nothing was saved by the call
    pv = client.post("/api/telephony/template/preview", json={"xml": r.json()["xml"]}, **A).json()
    assert pv["changed"] == [{"id": "DssKey1Label", "old": "םולש", "new": "שלום"}]
    assert client.post("/api/telephony/template/unmirror", headers=h["phonero"]).status_code == 403


def test_lines_tab_every_number_with_its_devices(pbx):
    """«שלוחות» (owner 2026-11-18): every internal number, what is registered on it (kind, model, MAC, address), our MAC list and the history."""
    client, h, helper = pbx
    assert client.get("/api/telephony/lines", headers=h["viewer"]).status_code == 403                                   # the phones permission, like «טלפונים»
    assert client.post("/api/telephony/phones/import", headers=h["pbxadmin"]).json() == {"added": 2}
    d = client.get("/api/telephony/lines", headers=h["phonero"]).json()
    lines = {x["ext"]: x for x in d["lines"]}
    assert d["stale"] is False and list(lines) == sorted(lines, key=int) and {"200", "201", "202"} <= set(lines)
    l202 = lines["202"]
    assert l202["registered"] == 1 and l202["name"] and l202["phones"][0]["mac"] == "3c28a620dc41"
    dev = l202["devices"][0]
    assert (dev["kind"], dev["brand"], dev["model"], dev["ip"]) == ("desk", "ALE", "M7", "10.0.0.50")
    assert dev["where"]["kind"] in ("internal", "ours")                                                                 # «ours» once our numbers registered from it
    assert dev["phone"]["mac"] == "3c28a620dc41" and dev["kind_label"] == "טלפון שולחני"                               # the one desk phone of the number
    assert lines["201"]["registered"] == 0 and lines["201"]["phones"][0]["mac"] == "3c28a620dc74"

