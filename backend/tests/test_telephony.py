"""
Telephony stage 1 (services/pbx/*, routers/telephony.py, docs/asterisc/INTEGRATION_PLAN.md): the connection to the PBX helper, the status,
the internal numbers, the search by phone. Never the real PBX: the SSH transport is tested against an in-process asyncssh server that
plays the helper; everything else uses the demo transport. Rows of this test: users / groups / company «tptest…» — removed at the end;
the settings row and the module switch are put back as they were.
"""
import asyncio
import json
import tempfile
from pathlib import Path

import asyncssh
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.employee import Employee
from app.models.pbx import PbxSettings
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.pbx import keys
from app.services.pbx.client import PbxClient
from app.services.pbx.contract import PbxError, norm_mac
from app.services.pbx.demo import DemoTransport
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
        for op in ("shell", "asterisk -rx 'core show channels'", "ext.create", "ext.rotate_secret", "sql"):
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
                             ("viewer", {"telephony.view": "read", "portfolio.employees": "read"}), ("noemp", {"telephony.view": "read"}), ("none", {})):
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
                        Employee(company_id=c.id, full_name=f"{PREFIX} Gone", mobile_phone="0509999991", terminated_date=text("now()"))])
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
