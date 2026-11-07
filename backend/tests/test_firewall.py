"""
Firewalls — FortiGate push (services/firewall/*, routers/firewall.py, docs/FIREWALL.md): parsing of the CLI output, the
generated FortiOS block, the push (status, configuration backups — encrypted, only when changed — events), the screens and
permissions. Companies / users fwtest*; the FortiGate serials FGTTEST*.
"""
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.firewall import FwConfig, FwDevice, FwEvent, FwPushReject
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.firewall import cli, parse
from app.services.firewall.push import decrypt

PREFIX = "fwtest"
STATUS = """FGT60F # get system status
Version: FortiGate-60F v7.2.8,build1639,240313 (GA.M)
First GA patch build date: 220331
Security Level: 1
Firmware Signature: certified
Virus-DB: 92.03001(2024-10-10 03:24)
IPS-DB: 28.00893(2024-10-09 01:30)
Serial-Number: FGTTEST0000001
BIOS version: 05000029
Hostname: FGT-Office
Operation Mode: NAT
Current HA mode: standalone
Last reboot reason: warm reboot

FGT60F # get system performance status
CPU states: 3% user 1% system 0% nice 96% idle 0% iowait 0% irq 0% softirq
Memory: 1983444k total, 1024484k used (51.6%), 795664k free (40.1%), 163296k freeable (8.3%)
Average network usage: 26 / 6 kbps in 1 minute, 25 / 6 kbps in 10 minutes
Average sessions: 107 sessions in 1 minute, 120 sessions in 10 minutes
Uptime: 23 days,  2 hours,  31 minutes

FGT60F # get vpn ipsec tunnel summary
'HQ-VPN' 82.80.1.1:0  selectors(total,up): 2/2  rx(pkt,err): 12345/0  tx(pkt,err): 23456/0
'Branch' 31.168.2.2:0  selectors(total,up): 1/0  rx(pkt,err): 0/0  tx(pkt,err): 4/0

FGT60F # get system interface physical
== [onboard]
        ==[wan1]
                mode: dhcp
                ip: 82.81.10.20 255.255.255.0
                status: up
                speed: 1000Mbps (Duplex: full)
        ==[internal1]
                mode: static
                ip: 0.0.0.0 0.0.0.0
                status: down
                speed: n/a

FGT60F # diagnose autoupdate versions
AV Engine
---------
Version: 7.00025 signed
Contract Expiry Date: Thu Jan 15 2026
Last Updated using manual update on Mon Sep 30 07:19:00 2024

IPS Attack Engine
---------
Version: 7.00534 signed
Contract Expiry Date: Thu Jan 15 2026

Industrial Attack Definitions
---------
Version: 6.00741 signed
Contract Expiry Date: Mon Mar 02 2026
"""
CONFIG = """FGT60F # get system status
Serial-Number: FGTTEST0000001
Hostname: FGT-Office

FGT60F # show
#config-version=FGT60F-7.2.8-FW-build1639-240313:opmode=0:vdom=0:user=admin
#conf_file_ver=1234
config system global
    set hostname "FGT-Office"
end
config system interface
    edit "wan1"
        set role wan
        set allowaccess ping https ssh http
    next
    edit "internal"
        set allowaccess ping https ssh
    next
end
config system admin
    edit "admin"
        set accprofile "super_admin"
    next
end
config firewall policy
    edit 1
        set name "temp"
        set srcintf "internal"
        set dstintf "wan1"
        set action accept
        set srcaddr "all"
        set dstaddr "all"
        set service "ALL"
    next
end
config firewall vip
    edit "RDP"
        set mappedip "192.168.1.10"
        set mappedport 3389
    next
end
"""


def test_parse_status_and_config():
    st = parse.status(STATUS)
    assert st["model"] == "FortiGate 60F" and st["version"] == "7.2.8" and st["build"] == "1639" and st["release"] == "GA.M"
    assert st["serial"] == "FGTTEST0000001" and st["hostname"] == "FGT-Office" and st["ha_mode"] == "standalone"
    p = parse.perf(STATUS)
    assert p["cpu"] == 4 and p["mem_pct"] == 51.6 and p["sessions"] == 107 and p["uptime_days"] == 23
    v = parse.vpn(STATUS)
    assert [(t["name"], t["status"]) for t in v] == [("HQ-VPN", "up"), ("Branch", "down")]
    i = parse.interfaces(STATUS)
    assert i[0] == {"name": "wan1", "mode": "dhcp", "ip": "82.81.10.20", "status": "up", "speed": "1000Mbps (Duplex: full)"} and i[1]["ip"] is None
    lic = parse.licenses(STATUS)
    assert {(l["name"], l["expires"]) for l in lic} == {("AV Engine", "2026-01-15"), ("IPS Attack Engine", "2026-01-15"), ("Industrial Attack Definitions", "2026-03-02")}
    cfg = parse.config_body(CONFIG)
    assert cfg.startswith("#config-version=") and parse.config_header(cfg).startswith("FGT60F-7.2.8")
    keys = {c["key"] for c in parse.checks(cfg)}
    assert {"wan_admin:wan1", "cleartext:wan1", "admin_trust:admin", "admin_2fa:admin", "admin_default", "any_any:1", "vips", "admin_port"} <= keys
    assert "wan_admin:internal" not in keys
    assert parse.split_token("cloudapps-token: abc123\nhello\nworld") == ("abc123", "hello\nworld")
    assert parse.split_token("hello") == (None, "hello")
    # FortiOS inserts %%results%% as a JSON value: a quoted string with \n, or an object
    import json
    assert parse.split_token("cloudapps-token: abc123\n" + json.dumps(STATUS))[1] == STATUS
    assert parse.split_token('cloudapps-token: t\n{"output": "Serial-Number: X"}')[1] == "Serial-Number: X"
    assert parse.split_token('cloudapps-token: t\n{"devid": "FGT1", "logdesc": "Reboot"}')[1] == 'devid="FGT1"\nlogdesc="Reboot"'


def test_cli_block():
    block = cli.render("https://portal.example.com:4444", "fgt_TOKEN", 3, 17, "7.2")
    assert 'set uri "portal.example.com/api/integrations/fortigate/push/status"' in block and "set port 4444" in block
    assert 'push/config/change"' in block and "?" not in block           # the FortiOS CLI cuts a line at «?» (help)
    assert 'set http-body "cloudapps-token: fgt_TOKEN\n%%results%%"' in block and "%%results." not in block   # the previous action's output
    assert "config actions" in block and "set trigger-hour 3" in block and "set event-type config-change" in block
    assert "Authorization" not in block and "token=" not in block                    # never in a header / URL
    for cmd in ("execute", "delete", "purge", "set admin"):                           # read-only commands only
        assert all(cmd not in line for line in block.splitlines() if line.strip().startswith(("get", "show", "diagnose")) or "script" in line)
    old = cli.render("https://portal.example.com", "x" * 30, syntax="7.0")
    assert ('set action "cloudapps-status" "cloudapps-status-send" "cloudapps-network" "cloudapps-network-send" "cloudapps-licenses" '
            '"cloudapps-licenses-send" "cloudapps-config" "cloudapps-config-send"') in old and "set port 443" in old
    assert block.count("get system status | grep Serial-Number") == 3       # every status part names its device
    rm = cli.removal()
    assert 'delete "cloudapps-daily"' in rm and 'delete "cloudapps-event-send"' in rm


@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(FwDevice).where(FwDevice.serial.like("FGTTEST%")))
            await db.execute(delete(FwPushReject).where((FwPushReject.serial.like("FGTTEST%")) | (FwPushReject.ip == "testclient")))
            await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            c1, c2 = Company(name=PREFIX + " אחת", slug=PREFIX + "-1"), Company(name=PREFIX + " שתיים", slug=PREFIX + "-2")
            db.add_all([c1, c2])
            tokens = {}
            for n, perms in {"admin": {"firewall.view": "read", "firewall.settings": "write", "firewall.backups": "read"},
                             "viewer": {"firewall.view": "read"}, "tab": {"portfolio.firewall": "write"}, "none": {"tickets.submit": "write"}}.items():
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            await db.commit()
            return tokens, str(c1.id), str(c2.id)
    try:
        app_client.portal.call(cleanup)
        tokens, c1, c2 = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, tokens, c1, c2
    app_client.portal.call(cleanup)


def _push(client, token, kind, body, **q):
    """Like the generated block: the kind (and the trigger / event) in the path."""
    sub = q.get("trigger") or q.get("event")
    return client.post(f"/api/integrations/fortigate/push/{kind}" + (f"/{sub}" if sub else ""), content=f"cloudapps-token: {token}\n{body}".encode())


def test_push_flow_backups_and_permissions(ctx):
    client, h, c1, c2 = ctx
    assert client.post(f"/api/firewall/company/{c1}/token", headers=h["viewer"], json={}).status_code == 403
    r = client.post(f"/api/firewall/company/{c1}/token", headers=h["tab"], json={"syntax": "7.2", "hour": 4})
    assert r.status_code == 200
    tok = r.json()["token"]
    assert tok in r.json()["cli"] and "set trigger-hour 4" in r.json()["cli"]
    assert client.get(f"/api/firewall/company/{c1}/cli", headers=h["viewer"]).json()["cli"].count("<TOKEN>") >= 3   # never the token again
    # bad tokens / no token
    assert _push(client, "x" * 40, "status", STATUS).status_code == 401
    assert client.post("/api/integrations/fortigate/push", params={"kind": "status"}, content=STATUS.encode()).status_code == 401
    assert client.post("/api/integrations/fortigate/push", params={"kind": "status"}, content=f"cloudapps-token: {'y' * 30}\n".encode()).status_code == 401   # the query form still works
    # status in parts (the webhook body is limited to ~16 KB): each part updates only what it carries
    part_a, rest = STATUS.split("FGT60F # get vpn ipsec tunnel summary")
    part_b, part_c = rest.split("FGT60F # diagnose autoupdate versions")
    serial = "FGT60F # get system status | grep Serial-Number\nSerial-Number: FGTTEST0000001\n\n"
    assert _push(client, tok, "status", serial + "FGT60F # diagnose autoupdate versions" + part_c).json()["ok"]
    assert _push(client, tok, "status", serial + "FGT60F # get vpn ipsec tunnel summary" + part_b).json()["ok"]
    r = _push(client, tok, "status", part_a)
    assert r.status_code == 200 and r.json()["serial"] == "FGTTEST0000001"
    comp = client.get(f"/api/firewall/company/{c1}", headers=h["tab"]).json()
    dev = comp["devices"][0]
    assert dev["model"] == "FortiGate 60F" and dev["version"] == "7.2.8" and dev["online"] and dev["vpn_down"] == 1 and dev["license_next"] == "2026-01-15"
    full = client.get(f"/api/firewall/devices/{dev['id']}", headers=h["viewer"]).json()
    assert len(full["licenses"]) == 3 and full["perf"]["sessions"] == 107 and full["interfaces"][0]["name"] == "wan1"
    # configuration: stored encrypted, once per content; a change → a new version + an event
    assert _push(client, tok, "config", CONFIG, trigger="schedule").json()["changed"] is True
    assert _push(client, tok, "config", CONFIG, trigger="schedule").json()["changed"] is False
    changed = CONFIG.replace('set name "temp"', 'set name "temp2"')
    assert _push(client, tok, "config", changed, trigger="change").json()["changed"] is True
    assert _push(client, tok, "config", "FGT60F # get system status\nSerial-Number: FGTTEST0000001\nCommand fail.").json()["ok"] is False
    cut = _push(client, tok, "config", CONFIG[:CONFIG.index("config firewall vip") + 40])          # cut by the webhook limit
    assert cut.json()["ok"] is False and "חתוכה" in cut.json()["result"]

    async def stored():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(FwConfig).join(FwDevice).where(FwDevice.serial == "FGTTEST0000001").order_by(FwConfig.id))).scalars().all()
            ev = (await db.execute(select(FwEvent).where(FwEvent.kind == "config_change"))).scalars().all()
            return [(r.id, bytes(r.data_enc)) for r in rows], len(ev)
    rows, nev = client.portal.call(stored)
    assert len(rows) == 2 and nev >= 1 and b"set hostname" not in rows[0][1] and "set hostname" in decrypt(rows[0][1])
    cfgs = client.get(f"/api/firewall/devices/{dev['id']}/configs", headers=h["tab"]).json()
    assert len(cfgs) == 2 and "data_enc" not in cfgs[0] and cfgs[0]["trigger"] == "change"
    full = client.get(f"/api/firewall/devices/{dev['id']}", headers=h["viewer"]).json()
    assert any(c["key"] == "wan_admin:wan1" and c["severity"] == "high" for c in full["checks_list"])
    # backups: download / diff only with firewall.backups (and audited)
    assert client.get(f"/api/firewall/configs/{cfgs[0]['id']}/download", headers=h["tab"]).status_code == 403
    assert client.get(f"/api/firewall/configs/{cfgs[0]['id']}/download", headers=h["viewer"]).status_code == 403
    dl = client.get(f"/api/firewall/configs/{cfgs[0]['id']}/download", headers=h["admin"])
    assert dl.status_code == 200 and b'set name "temp2"' in dl.content and "attachment" in dl.headers["content-disposition"]
    d = client.get("/api/firewall/configs/diff", headers=h["admin"], params={"a": cfgs[1]["id"], "b": cfgs[0]["id"]}).json()
    assert d["added"] == 1 and d["removed"] == 1 and '+        set name "temp2"' in d["diff"]
    # the push log: status has a preview, a configuration never (secrets)
    log = client.get("/api/firewall/pushes", headers=h["tab"], params={"company": c1}).json()
    assert {p["kind"] for p in log} >= {"status", "config"} and all(p["preview"] is None for p in log if p["kind"] == "config" and p["ok"])
    assert client.get("/api/firewall/pushes", headers=h["tab"]).status_code == 403          # all companies: firewall.view only
    # an event (log line with devid)
    r = _push(client, tok, "event", 'date=2026-10-10 time=10:00:00 devname="FGT-Office" devid="FGTTEST0000001" logid="0100032001" msg="FortiGate rebooted"', event="reboot")
    assert r.json()["serial"] == "FGTTEST0000001"
    assert client.get(f"/api/firewall/company/{c1}", headers=h["viewer"]).json()["events"][0]["kind"] in ("reboot", "config_change")
    # another company's token cannot take this FortiGate
    tok2 = client.post(f"/api/firewall/company/{c2}/token", headers=h["admin"], json={}).json()["token"]
    assert _push(client, tok2, "status", STATUS).status_code == 409
    # overview / permissions
    ov = client.get("/api/firewall/overview", headers=h["viewer"]).json()
    assert any(x["serial"] == "FGTTEST0000001" for x in ov["devices"])
    assert client.get("/api/firewall/overview", headers=h["tab"]).status_code == 403
    assert client.get(f"/api/firewall/company/{c1}", headers=h["none"]).status_code == 403
    # a revoked token stops the pushes
    assert client.delete(f"/api/firewall/company/{c1}/token", headers=h["tab"]).status_code == 200
    assert _push(client, tok, "status", STATUS).status_code == 401
    assert client.delete(f"/api/firewall/devices/{dev['id']}", headers=h["tab"]).status_code == 403
    assert client.delete(f"/api/firewall/devices/{dev['id']}", headers=h["admin"]).status_code == 200


def test_sftp_receiver_upload_only(ctx):
    """The SFTP drop account: a whole configuration is stored as a backup; reading / listing / deleting / a wrong password /
    a file over the limit are refused (services/firewall/sftp.py) — a real SSH client against a local port."""
    client, h, c1, c2 = ctx
    import asyncio
    import asyncssh
    from app.models.firewall import FwSource
    from app.services.firewall import sftp

    async def setup():
        async with AsyncSessionLocal() as db:
            src = await db.get(FwSource, __import__("uuid").UUID(c2))
            user, pw = sftp.new_account()
            src.sftp_user, src.sftp_pass_hash, src.enabled = user, sftp.pass_hash(pw), True
            await db.commit()
            return user, pw
    # the FortiGate of c2 reports first (its device), then backs up by SFTP; a new token also renews the SFTP account
    tok2 = client.post(f"/api/firewall/company/{c2}/token", headers=h["admin"], json={}).json()["token"]
    user, pw = client.portal.call(setup)
    st2 = STATUS.replace("FGTTEST0000001", "FGTTEST0000002").replace("FGT-Office", "FGT-Branch")
    assert _push(client, tok2, "status", st2).json()["serial"] == "FGTTEST0000002"
    full = CONFIG.split("FGT60F # show\n")[1].replace('"FGT-Office"', '"FGT-Branch"')

    async def go():
        key = asyncssh.generate_private_key("ssh-ed25519")
        server_cls, sftp_cls = sftp._build(len(full) + 100)
        srv = await asyncssh.create_server(server_cls, "127.0.0.1", 0, server_host_keys=[key], sftp_factory=sftp_cls, allow_scp=False)
        port = srv.sockets[0].getsockname()[1]
        out = {}
        try:
            async with asyncssh.connect("127.0.0.1", port, username=user, password=pw, known_hosts=None) as conn:
                async with conn.start_sftp_client() as s:
                    async with s.open("cloudapps.conf", "wb") as f:
                        await f.write(full.encode())
                    for name, op in (("read", lambda: s.open("cloudapps.conf", "rb")), ("list", lambda: s.listdir(".")),
                                     ("remove", lambda: s.remove("cloudapps.conf")), ("mkdir", lambda: s.mkdir("x"))):
                        try:
                            r = op()
                            if asyncio.iscoroutine(r) or hasattr(r, "__aenter__"):
                                await (r if asyncio.iscoroutine(r) else r.__aenter__())
                            out[name] = "allowed"
                        except (asyncssh.SFTPError, OSError):
                            out[name] = "denied"
                    try:
                        async with s.open("big.conf", "wb") as f:
                            await f.write(b"x" * (len(full) + 500))
                        out["big"] = "allowed"
                    except asyncssh.SFTPError:
                        out["big"] = "denied"
                try:
                    await conn.run("id", check=True)
                    out["exec"] = "allowed"
                except Exception:
                    out["exec"] = "denied"
            try:
                await asyncssh.connect("127.0.0.1", port, username=user, password="wrong", known_hosts=None)
                out["wrong"] = "allowed"
            except asyncssh.PermissionDenied:
                out["wrong"] = "denied"
        finally:
            srv.close()
        return out
    out = client.portal.call(go)
    assert out == {"read": "denied", "list": "denied", "remove": "denied", "mkdir": "denied", "big": "denied", "exec": "denied", "wrong": "denied"}, out

    async def stored():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(FwConfig).join(FwDevice).where(FwDevice.serial == "FGTTEST0000002"))).scalars().all()
            return [decrypt(r.data_enc) for r in rows]
    cfgs = client.portal.call(stored)
    assert len(cfgs) == 1 and cfgs[0].startswith("#config-version=") and '"FGT-Branch"' in cfgs[0]
    log = client.get("/api/firewall/pushes", headers=h["admin"], params={"company": c2}).json()
    assert any((p["result"] or "").startswith("SFTP: גיבוי מלא חדש נשמר") for p in log)


def test_sftp_settings_and_cli(ctx):
    client, h, c1, c2 = ctx
    before = client.get("/api/firewall/settings", headers=h["admin"]).json()
    keep = {k: before[k] for k in ("sftp_enabled", "sftp_port", "sftp_public_host", "sftp_public_port", "max_mb")}
    try:
        assert client.get("/api/firewall/settings", headers=h["viewer"]).status_code == 403
        assert client.put("/api/firewall/settings", headers=h["admin"], json={"sftp_enabled": True}).status_code == 422          # no port
        assert client.put("/api/firewall/settings", headers=h["admin"], json={"sftp_enabled": True, "sftp_port": 5432}).status_code == 422   # reserved
        assert client.put("/api/firewall/settings", headers=h["admin"], json={"sftp_enabled": True, "sftp_port": 80}).status_code == 422     # < 1024
        assert client.put("/api/firewall/settings", headers=h["admin"], json={"sftp_enabled": True, "sftp_port": 22999,
                                                                             "sftp_public_host": "https://x"}).status_code == 422
        # off: the block sends the configuration by webhook (checks only)
        client.put("/api/firewall/settings", headers=h["admin"], json={**keep, "sftp_enabled": False})
        r = client.post(f"/api/firewall/company/{c1}/token", headers=h["admin"], json={}).json()
        assert not r["sftp"] and "execute backup" not in r["cli"] and "cloudapps-config-send" in r["cli"]
        # on: execute backup config sftp to the public host / port, with the company's own account (shown once)
        s = client.put("/api/firewall/settings", headers=h["admin"], json={"sftp_enabled": True, "sftp_port": 22999, "sftp_public_host": "backup.example.com",
                                                                          "sftp_public_port": 2222, "max_mb": 30}).json()
        assert s["effective_host"] == "backup.example.com" and s["effective_port"] == 2222
        r = client.post(f"/api/firewall/company/{c1}/token", headers=h["admin"], json={}).json()
        assert r["sftp"] and "execute backup config sftp cloudapps.conf backup.example.com:2222 fw" in r["cli"]
        assert "cloudapps-config-send" not in r["cli"] and "cloudapps-backup-change" in r["cli"]
        tpl = client.get(f"/api/firewall/company/{c1}/cli", headers=h["viewer"]).json()["cli"]
        assert "<SFTP_USER> <SFTP_PASSWORD>" in tpl                               # never the password again
        comp = client.get(f"/api/firewall/company/{c1}", headers=h["viewer"]).json()
        assert comp["sftp_on"] and comp["source"]["sftp_user"].startswith("fw")
    finally:
        client.put("/api/firewall/settings", headers=h["admin"], json={**keep, "sftp_port": keep["sftp_port"]})


def test_sftp_listener_follows_settings(app_client, monkeypatch):
    """Listener.tick: listens while on with a port, moves to a new port, stops when off; a busy port → an error in the state."""
    import asyncio
    import asyncssh
    import socket
    from app.services.firewall import sftp

    def free_port():
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        p = s.getsockname()[1]
        s.close()
        return p
    monkeypatch.setattr(sftp, "BIND", "127.0.0.1")
    key = asyncssh.generate_private_key("ssh-ed25519")
    lst = sftp.Listener()
    conf = {"on": True, "port": free_port()}

    async def fake_settings():
        return conf["on"], conf["port"], 20, key
    monkeypatch.setattr(lst, "_settings", fake_settings)
    monkeypatch.setattr(lst, "_owner", lambda: True)
    marks = []
    monkeypatch.setattr(sftp, "mark", lambda **kw: marks.append(kw))

    async def go():
        out = []
        await lst.tick()
        out.append((lst.server is not None, lst.port))
        first = conf["port"]
        conf["port"] = free_port()
        await lst.tick()
        out.append((lst.server is not None, lst.port != first))
        busy = socket.socket()
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        conf["port"] = busy.getsockname()[1]
        await lst.tick()
        out.append((lst.server is None, any("error" in m and m.get("error") for m in marks)))
        busy.close()
        conf["on"] = False
        await lst.tick()
        out.append(lst.server is None)
        return out
    listening, moved, busy_error, stopped = app_client.portal.call(go)
    assert listening[0] and moved == (True, True) and busy_error == (True, True) and stopped is True


CSAF = {"vulnerabilities": [
    {"cve": "CVE-2026-0001", "scores": [{"cvss_v3": {"baseScore": 9.8}}],
     "product_status": {"known_affected": ["FortiOS >=7.4.0|<=7.4.12", "FortiOS 7.2 all versions", "FortiOS-6K7K 7.4 all versions", "FortiProxy 7.4 all versions"],
                        "known_not_affected": ["FortiOS/ 7.6 all versions"]},
     "remediations": [{"category": "vendor_fix", "details": "FortiOS 7.6: Not Applicable\nFortiOS 7.4: Upgrade to 7.4.13 or above\nFortiOS 7.2: Migrate to a fixed release"}]},
]}


def test_psirt_parse_and_firmware():
    from types import SimpleNamespace as NS
    from app.services.firewall import psirt
    p = psirt.parse_csaf(CSAF)
    assert p["cves"] == ["CVE-2026-0001"] and p["cvss"] == 9.8
    assert p["affected"] == [">=7.4.0|<=7.4.12", "7.2 all versions"]                 # not FortiOS-6K7K / FortiProxy
    assert p["fixed"] == {"7.4": "7.4.13", "7.2": "migrate"}
    assert psirt.matches("7.4.12", ">=7.4.0|<=7.4.12") and not psirt.matches("7.4.13", ">=7.4.0|<=7.4.12")
    assert psirt.matches("7.2.9", "7.2 all versions") and not psirt.matches("7.4.1", "7.2 all versions")
    assert psirt.matches("7.0.5", "7.0.0 through 7.0.16") and psirt.matches("7.2.5", "7.2.5") and not psirt.matches("7.2.6", "7.2.5")
    a = NS(id="FG-IR-26-1", title="t", url="u", cvss="9.8", severity="critical", exploited=True, cves=p["cves"], affected=p["affected"],
           fixed=p["fixed"], published=None)
    b = NS(id="FG-IR-26-2", title="t2", url="u", cvss="5.0", severity="medium", exploited=False, cves=[], affected=["7.4 all versions", "7.2 all versions"],
           fixed={"7.4": "migrate", "7.2": "migrate", "7.6": "7.6.7"}, published=None)
    f = psirt.firmware("7.4.12", [a, b], ["7.4.12", "7.4.14"])
    assert f["count"] == 2 and f["exploited"] == 1 and f["upgrade_to"] == "7.4.13" and f["migrate"] and f["migrate_to"] == "7.6.7"
    assert f["latest_known"] == "7.4.14" and f["newer_known"]
    assert psirt.firmware("7.4.13", [a], [])["count"] == 0                           # fixed release
    assert psirt.firmware("7.2.9", [a], [])["migrate_to"] == "7.4.13"                  # 7.2 has no fix: the next branch that fixes it


def test_psirt_refresh_with_fake_feed(app_client):
    from app.models.firewall import FwAdvisory
    from app.services.firewall import psirt
    rss = ("<rss><channel><item><title>Test advisory</title><link>https://fortiguard.fortinet.com/psirt/FG-IR-99-001</link>"
           "<pubDate>Thu, 01 Oct 2026 00:00:00 -0700</pubDate><csaf:link>https://x/csaf_a.json</csaf:link></item>"
           "<item><title>Other product</title><link>https://fortiguard.fortinet.com/psirt/FG-IR-99-002</link>"
           "<csaf:link>https://x/csaf_b.json</csaf:link></item></channel></rss>")

    class Resp:
        def __init__(self, text=None, js=None):
            self.text, self._js = text, js

        def raise_for_status(self):
            pass

        def json(self):
            return self._js

    class Client:
        async def get(self, url):
            return {psirt.RSS: Resp(text=rss), "https://x/csaf_a.json": Resp(js=CSAF),
                    "https://x/csaf_b.json": Resp(js={"vulnerabilities": [{"cve": "CVE-X", "product_status": {"known_affected": ["FortiProxy 7.4 all versions"]}}]}),
                    psirt.KEV: Resp(js={"vulnerabilities": [{"cveID": "CVE-2026-0001", "vendorProject": "Fortinet"}]})}[url]

    async def go():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(FwAdvisory).where(FwAdvisory.id.like("FG-IR-99-%")))
            await db.commit()
            res = await psirt.refresh(db, Client())
            rows = (await db.execute(select(FwAdvisory).where(FwAdvisory.id.like("FG-IR-99-%")))).scalars().all()
            out = (res, [(r.id, r.severity, r.exploited, r.fixed) for r in rows])
            await db.execute(delete(FwAdvisory).where(FwAdvisory.id.like("FG-IR-99-%")))
            await db.commit()
            return out
    res, rows = app_client.portal.call(go)
    assert res["added"] == 1 and rows == [("FG-IR-99-001", "critical", True, {"7.4": "7.4.13", "7.2": "migrate"})]


def test_firewall_alerts_evaluate_and_dedupe(ctx, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace as NS
    from app.models.firewall import FwAlertLog, FwSettings
    from app.services.firewall import alerts
    cfg = alerts.normalize({"recipients": "noc@example.com", "config_change": {"enabled": True}})
    now = datetime.now(timezone.utc)
    d = NS(id=1, last_status_at=now - timedelta(hours=40), last_config_at=None, version="7.4.12", vpn=[{"name": "HQ", "status": "down", "remote": "1.1.1.1", "up": 0, "selectors": 1}],
           licenses=[{"name": "AV Engine", "expires": (now + timedelta(days=10)).date().isoformat()}, {"name": "IPS", "expires": (now + timedelta(days=10)).date().isoformat()}],
           checks=[], hostname="FGT", serial="S")
    adv = NS(id="FG-IR-26-9", title="x", url="u", cvss="9.1", severity="critical", exploited=False, cves=[], affected=["7.4 all versions"],
             fixed={"7.4": "7.4.13"}, published=None)
    ev = [NS(id=5, device_id=1, kind="config_change", title="שונתה", received_at=now)]
    items = alerts.evaluate(d, cfg, [adv], [], True, ev, now)
    kinds = sorted(i["kind"] for i in items)
    assert kinds == ["backup", "config_change", "license", "offline", "vpn_down", "vulns"]            # one licence row per date
    assert alerts.normalize({"offline": {"hours": "x"}})["offline"]["hours"] == 30
    # run(): one e-mail per device, then nothing new (dedupe)
    client, h, c1, c2 = ctx
    sent = []

    async def fake_send(db, to, company, dev, its, portal=""):
        sent.append((to, dev.serial, len(its), its))
        return {"ok": True, "error": None}
    monkeypatch.setattr(alerts, "_send", fake_send)
    tok = client.post(f"/api/firewall/company/{c1}/token", headers=h["admin"], json={}).json()["token"]
    _push(client, tok, "status", STATUS.replace("FGTTEST0000001", "FGTTEST0000003"))

    async def go():
        async with AsyncSessionLocal() as db:
            st = await db.get(FwSettings, 1)
            keep = dict(st.alerts or {}) if st else {}
            if st is None:
                st = FwSettings(id=1)
                db.add(st)
            st.alerts = {"recipients": "noc@example.com"}
            await db.commit()
            try:
                first = await alerts.run(db, now=now + timedelta(days=3))
                again = await alerts.run(db, now=now + timedelta(days=3))
            finally:
                st = await db.get(FwSettings, 1)
                st.alerts = keep
                await db.execute(delete(FwAlertLog).where(FwAlertLog.device_id.in_(select(FwDevice.id).where(FwDevice.serial.like("FGTTEST%")))))
                await db.commit()
            return first, again
    first, again = client.portal.call(go)
    mine = [x for x in first if x["device"] == "FGT-Office"]
    assert mine and mine[0]["ok"] and not [x for x in again if x["device"] == "FGT-Office"]
    assert any(s[1] == "FGTTEST0000003" for s in sent)
    # «לא מדווח» in the e-mail says why — the reasons of the portal's window (owner 2026-10-22), escaped
    off = next(i for s in sent if s[1] == "FGTTEST0000003" for i in s[3] if i["kind"] == "offline")
    assert isinstance(off["reasons"], list) and all(r["level"] != "success" and r["title"] for r in off["reasons"])
    page = alerts._reasons_html([{"level": "error", "title": "ה-FortiGate שולח עם טוקן ישן או לא נכון", "text": "<b>x</b>"}])
    assert "טוקן ישן" in page and "&lt;b&gt;x" in page and "<b>x</b>" not in page
    assert "לא קיבל ממנו שום בקשה" in alerts._reasons_html([])


OFFER = """FGT # diagnose test application forticldd 14
Serial-Number: FGTTEST0000004
  FGT60F-v7.6.7-build3704 Mature upgrade
  v7.4.13 build2950 (M) upgrade
  7.2.11 b1740 Feature downgrade
  gw 5.6.7.8 sig 6.00741 93.08074
"""


def test_firmware_catalog_advise_offered_and_cli():
    from types import SimpleNamespace as NS
    from app.services.firewall import catalog
    assert catalog.model_code("FGT60FTK25009700") == "FGT60F" and catalog.model_code("x") is None
    vs = [{"version": "7.4.11", "type": "M", "build": "2878"}, {"version": "7.4.12", "type": "M", "build": "2902"},
          {"version": "7.6.4", "type": "F", "build": "3596"}, {"version": "7.6.7", "type": "M", "build": "3704"},
          {"version": "8.0.1", "type": "F", "build": "0245"}]
    low = NS(id="A", title="t", url="u", cvss="5.0", severity="medium", exploited=False, cves=[], affected=["7.4 all versions"],
             fixed={"7.4": "migrate", "7.6": "7.6.5"}, published=None)
    a = catalog.advise("7.4.12", vs, [low])
    assert a["recommended"]["version"] == "7.6.7" and a["update"] and not a["branch_update"]       # 7.4 is not clean, 7.6.7 is
    assert a["latest_in_branch"]["version"] == "7.4.12" and a["newest"]["version"] == "8.0.1" and a["latest_mature"]["version"] == "7.6.7"
    a = catalog.advise("7.4.11", vs, [])
    assert a["recommended"]["version"] == "7.4.12" and a["update"] and a["branch_update"]          # clean: stay in the branch
    assert catalog.advise("7.6.7", vs, [])["update"] is False
    assert catalog.advise("7.4.12", [], [])["recommended"] is None
    # what the FortiGate itself says (layout not documented: every line with a FortiOS version; no IPs / signature numbers)
    got = parse.offered(OFFER)
    assert [(x["version"], x["build"], x["type"], x["upgrade"]) for x in got] == [
        ("7.6.7", "3704", "M", True), ("7.4.13", "2950", "M", True), ("7.2.11", "1740", "F", False)]
    # the real `diagnose fdsm image-list` (FGT60F, 7.4.12, 2026-10-10)
    real = ("FGT60E-KDEL  diagnose fdsm image-list\nLast update: 0 secs ago. Total: 90\n\n"
            "08000000FIMG0024200001\tv8.0 GA-F P1 b0245 (upgrade)\n07006000FIMG0024206007\tv7.6 MR6-GA-M P7 b3704 (upgrade)\n"
            "07004000FIMG0024204000\tv7.4 MR4-GA-F b2360 (downgrade)\n06004000FIMG0024204009\tv6.4 MR4-GA- P9 b1966 (downgrade)\n")
    assert [(x["version"], x["build"], x["type"], x["upgrade"]) for x in parse.offered(real)] == [
        ("8.0.1", "0245", "F", True), ("7.6.7", "3704", "M", True), ("7.4.0", "2360", "F", False), ("6.4.9", "1966", None, False)]
    # the block: the firmware part is read-only and the LAST action of the daily stitch (it never stops status / backup)
    block = cli.render("https://portal.example.com", "fgt_TOKEN", sftp={"host": "p", "port": 2222, "user": "u", "password": "p"})
    daily = block[block.index('edit "cloudapps-daily"', block.index("config system automation-stitch")):]
    daily = daily[:daily.index("    next\n    edit")]
    assert daily.rindex("cloudapps-firmware-send") > daily.rindex("cloudapps-backup") and 'push/status/firmware"' in block
    assert all(c.startswith(("get ", "diagnose ")) for c in cli.FIRMWARE_PART) and "fds-update" not in block
    assert 'delete "cloudapps-firmware-send"' in cli.removal()


def test_firmware_catalog_refresh_push_and_alert(ctx, monkeypatch):
    from datetime import datetime, timezone
    from app.models.firewall import FwFirmware
    from app.services.firewall import alerts, catalog
    client, h, c1, c2 = ctx
    tok = client.post(f"/api/firewall/company/{c1}/token", headers=h["admin"], json={}).json()["token"]
    st = STATUS.replace("FGTTEST0000001", "FGTTEST0000004")
    assert _push(client, tok, "status", st).status_code == 200
    r = _push(client, tok, "status/firmware", OFFER)                     # the 4th part of the daily stitch
    assert r.status_code == 200 and "3 גרסאות קושחה מוצעות" in r.json()["result"]
    calls = []

    class Resp:
        def __init__(self, js):
            self._js = js

        def raise_for_status(self):
            pass

        def json(self):
            return self._js

    class Client:
        async def get(self, url):
            calls.append(url)
            if "/models?" in url:
                return Resp([{"name": "FortiGate-Test", "value": "FGTTES"}])
            if "from=" in url:
                return Resp({"path": [{"version": "7.4.12", "type": "M", "build": "2902", "links": {"known-issues": "https://docs.fortinet.com/a", "x": "https://evil/"}},
                                      {"version": "7.6.7", "type": "M", "build": "3704", "links": {}}]})
            return Resp({"availableTo": [{"version": "7.4.12", "type": "M", "build": "2902"}, {"version": "7.6.7", "type": "M", "build": "3704"}]})

    async def go():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(FwFirmware).where(FwFirmware.model == "FGTTES"))
            await db.commit()
            return await catalog.refresh(db, Client(), serial_like="FGTTEST%")
    try:
        res = client.portal.call(go)
        assert res["models"] == 1 and res["errors"] == 0
        assert not any("FGT60F" in u for u in calls)                         # only the devices asked for
        did = [d for d in client.get("/api/firewall/overview", headers=h["viewer"]).json()["devices"] if d["serial"] == "FGTTEST0000004"][0]
        assert did["updates"]["recommended"] in ("7.4.12", "7.6.7") and did["updates"]["offered"] == 3
        dev = client.get(f"/api/firewall/devices/{did['id']}", headers=h["viewer"]).json()
        u = dev["updates"]
        assert u["model_name"] == "FortiGate-Test" and u["newest"]["version"] == "7.6.7" and u["offered"]["versions"][0]["version"] == "7.6.7"
        if u["update"]:
            assert [s["version"] for s in u["path"]] == ["7.4.12", "7.6.7"] and u["path"][0]["links"] == {"known-issues": "https://docs.fortinet.com/a"}

        async def ev():
            async with AsyncSessionLocal() as db:
                d = (await db.execute(select(FwDevice).where(FwDevice.serial == "FGTTEST0000004"))).scalars().first()
                row = await db.get(FwFirmware, "FGTTES")
                return alerts.evaluate(d, alerts.normalize({}), [], [], False, [], datetime.now(timezone.utc), {"FGTTES": row})
        items = client.portal.call(ev)
        assert [i["kind"] for i in items if i["kind"] == "firmware_update"] == ["firmware_update"]     # 7.2.8 → a newer Mature release
    finally:
        async def clean():
            async with AsyncSessionLocal() as db:
                await db.execute(delete(FwFirmware).where(FwFirmware.model == "FGTTES"))
                await db.commit()
        client.portal.call(clean)


# ---- multi-VDOM and several FortiGates per company (2026-10-14; the layouts of a FG100F on FortiOS 7.4.12, serials changed) ----

HA74 = """HA Health Status: OK
Model: FortiGate-100F
Mode: HA A-P
Group Name: Test-HA
Primary selected using:
    <2026/05/16 04:45:38> vcluster-1: FGTTEST0000101 is selected as the primary because its override priority is larger than peer member FGTTEST0000102.
Configuration Status:
    FGTTEST0000101(updated 3 seconds ago): in-sync
number of member: 2
GW1   , FGTTEST0000101, HA cluster index = 1
GW2   , FGTTEST0000102, HA cluster index = 0
number of vcluster: 1
vcluster 1: work 169.254.0.2
Primary: FGTTEST0000101, HA operating index = 0
Secondary: FGTTEST0000102, HA operating index = 1
"""
VDSTATUS = """Version: FortiGate-100F v7.4.12,build2902,260505 (GA.M)
Serial-Number: FGTTEST0000101
Hostname: GW1
Current virtual domain: root
Virtual domain configuration: multiple
Current HA mode: a-p, primary
name=root/root index=0 enabled fib_ver=1524 rpdb_ver=194 use=10987
name=Shas_VL200/Shas_VL200 index=1 enabled fib_ver=289 rpdb_ver=0 use=463
name=vsys_ha/vsys_ha index=2 enabled fib_ver=31 rpdb_ver=2 use=275
name=vsys_fgfm/vsys_fgfm index=3 enabled fib_ver=15 rpdb_ver=0 use=263
"""
VDNETWORK = """Serial-Number: FGTTEST0000101
== [onboard]
        ==[port1]
                mode: static
                ip: 10.1.1.1 255.255.255.0
                status: up
                speed: 1000Mbps (Duplex: full)
        ==[port10]
                mode: static
                ip: 172.15.140.201 255.255.255.252
                status: up
                speed: 100Mbps (Duplex: half)
Current virtual domain: root
Current HA mode: a-p, primary
'HQ' 82.80.1.1:0  selectors(total,up): 1/1  rx(pkt,err): 5/0  tx(pkt,err): 6/0
Current virtual domain: Shas_VL200
Current HA mode: a-p, primary
'Branch' 31.168.2.2:0  selectors(total,up): 2/0  rx(pkt,err): 0/0  tx(pkt,err): 0/0
"""
VDCONFIG = """#config-version=FG100F-7.04-FW-build2902-260505:opmode=0:vdom=1:user=admin
#conf_file_ver=1
#global_vdom=1
config vdom
edit root
next
edit Shas_VL200
next
end
config global
config system global
    set hostname "GW1"
    set admin-sport 443
end
config system interface
    edit "port1"
        set vdom "root"
        set allowaccess ping https
    next
    edit "port10"
        set vdom "Shas_VL200"
        set role wan
        set allowaccess ping https ssh
    next
end
config system admin
    edit "admin"
        set accprofile "super_admin"
    next
end
end
config vdom
edit root
config firewall policy
    edit 1
        set name "open"
        set action accept
        set srcaddr "all"
        set dstaddr "all"
        set service "ALL"
    next
end
next
edit Shas_VL200
config firewall vip
    edit "RDP"
        set mappedip "10.0.0.5"
        set mappedport 3389
    next
end
next
end
"""


def test_multi_vdom_cli_and_parse():
    sftp = {"host": "portal.example.com", "port": 2222, "user": "u1", "password": "p1"}
    one = cli.render("https://portal.example.com:4444", "TOK", 2, 10, "7.2", True, sftp)
    assert "config global" not in one and "config vdom" not in one                     # one VDOM: the block as before
    multi = cli.render("https://portal.example.com:4444", "TOK", 2, 10, "7.2", True, sftp, ["root", "Shas_VL200"])
    assert multi.startswith("config global\nconfig system automation-action\n") and multi.endswith("end\nend\n")
    assert 'set script "config global\nexecute backup config sftp cloudapps.conf portal.example.com:2222 u1 p1\nend"' in multi
    assert "edit Shas_VL200\nget system status | grep Current\nget vpn ipsec tunnel summary\nend" in multi
    assert "diagnose sys vd list | grep name=" in multi
    assert cli.removal(True, ["root"]).startswith("config global\n") and cli.test_commands(["root"]).startswith("config global\n")
    assert cli.clean_vdoms("root, Shas_VL200 vsys_ha bad!name") == ["root", "Shas_VL200"] and cli.clean_vdoms(None) is None
    # parsing
    h = parse.ha(HA74)
    assert h["members"] == [{"role": "primary", "name": "GW1", "serial": "FGTTEST0000101"}, {"role": "secondary", "name": "GW2", "serial": "FGTTEST0000102"}]
    assert parse.ha("Mode: HA A-P\nPrimary: FW-A, FGTTEST0000201, HA cluster index = 1\n")["members"][0] == {"role": "primary", "name": "FW-A", "serial": "FGTTEST0000201"}
    assert parse.vdom_names(VDSTATUS) == ["root", "Shas_VL200"]
    v = parse.vpn(VDNETWORK)
    assert [(t["name"], t["vdom"], t["status"]) for t in v] == [("HQ", "root", "up"), ("Branch", "Shas_VL200", "down")]
    glob, vds = parse.split_vdoms(VDCONFIG)
    assert "config system interface" in glob and set(vds) == {"root", "Shas_VL200"} and "firewall policy" in vds["root"]
    assert parse.interface_vdoms(VDCONFIG) == {"port1": "root", "port10": "Shas_VL200"}
    keys = {c["key"] for c in parse.checks(VDCONFIG)}
    assert {"wan_admin:port10", "admin_default", "admin_port", "root:any_any:1", "Shas_VL200:vips"} <= keys
    assert parse.config_complete(VDCONFIG) and parse.split_vdoms(CONFIG) is None


def test_several_fortigates_and_vdom_push(ctx):
    """One more FortiGate of a company gets its own connection: a new token for it never stops the other one; a backup
    goes to the FortiGate of the connection that sent it, never a guess between several."""
    from app.services.firewall import sftp as fw_sftp
    client, h, c1, c2 = ctx
    main = client.post(f"/api/firewall/company/{c2}/token", headers=h["tab"], json={"syntax": "7.2"}).json()["token"]
    assert client.post(f"/api/firewall/company/{c2}/links", headers=h["viewer"], json={}).status_code == 403
    assert client.post(f"/api/firewall/company/{c2}/links", headers=h["tab"], json={"vdoms": ["!!"]}).status_code == 422
    r = client.post(f"/api/firewall/company/{c2}/links", headers=h["tab"], json={"syntax": "7.2", "label": "DC", "vdoms": ["root", "Shas_VL200"]})
    assert r.status_code == 200, r.text
    link_id, ltok = r.json()["link_id"], r.json()["token"]
    assert r.json()["cli"].startswith("config global\n") and ltok in r.json()["cli"]

    # the first FortiGate on the company token, the multi-VDOM one on its own
    assert _push(client, main, "status", STATUS.replace("FGTTEST0000001", "FGTTEST0000301").replace("FGT-Office", "Office2")).status_code == 200
    assert _push(client, ltok, "status", VDSTATUS + HA74).status_code == 200
    assert _push(client, ltok, "status", VDNETWORK).status_code == 200
    comp = client.get(f"/api/firewall/company/{c2}", headers=h["viewer"]).json()
    assert {"FGTTEST0000301", "FGTTEST0000101"} <= {d["serial"] for d in comp["devices"]}     # (+ the earlier tests' one)
    n_devices = len(comp["devices"])
    link = next(x for x in comp["links"] if x["id"] == link_id)
    vd_dev = next(d for d in comp["devices"] if d["serial"] == "FGTTEST0000101")
    assert link["device_id"] == vd_dev["id"] and link["label"] == "DC" and link["options"]["vdoms"] == ["root", "Shas_VL200"]
    assert vd_dev["vdoms"]["mode"] == "multi" and vd_dev["vdoms"]["names"] == ["root", "Shas_VL200"]
    full = client.get(f"/api/firewall/devices/{vd_dev['id']}", headers=h["viewer"]).json()
    assert [(t["name"], t["vdom"]) for t in full["vpn"]] == [("HQ", "root"), ("Branch", "Shas_VL200")]
    assert full["ha"]["members"][0]["serial"] == "FGTTEST0000101"

    # a new token for the second FortiGate does not stop the first one
    r = client.post(f"/api/firewall/links/{link_id}/token", headers=h["tab"], json={"syntax": "7.2", "vdoms": ["root"]})
    assert r.status_code == 200
    assert _push(client, ltok, "status", VDNETWORK).status_code == 401                 # its old token stopped
    assert _push(client, main, "status", STATUS.replace("FGTTEST0000001", "FGTTEST0000301")).status_code == 200
    assert _push(client, r.json()["token"], "status", VDNETWORK).status_code == 200

    # SFTP: the multi-VDOM backup of the connection's FortiGate; the device's interfaces get their VDOM
    async def upload(link_id_, text_):
        return await fw_sftp.receive(c2, text_.encode(), "cloudapps.conf", "127.0.0.1", link_id_)
    res = client.portal.call(upload, link_id, VDCONFIG.replace('set hostname "GW1"', 'set hostname "other-name"'))
    assert res["ok"], res
    full = client.get(f"/api/firewall/devices/{vd_dev['id']}", headers=h["viewer"]).json()
    assert {i["name"]: i.get("vdom") for i in full["interfaces"]} == {"port1": "root", "port10": "Shas_VL200"}
    assert any(c["key"] == "root:any_any:1" for c in full["checks_list"])
    assert len(client.get(f"/api/firewall/devices/{vd_dev['id']}/configs", headers=h["viewer"]).json()) == 1
    # the company connection, two FortiGates, a hostname neither has, another model → not bound (no guess)
    res = client.portal.call(upload, None, CONFIG.replace('"FGT-Office"', '"nobody"').replace("FGT60F-7.2.8", "FG200F-7.2.8"))
    assert not res["ok"] and "כמה פיירוולים" in res["result"]

    # removing the connection stops its token; the FortiGate and its backups stay
    assert client.delete(f"/api/firewall/links/{link_id}", headers=h["tab"]).status_code == 200
    assert _push(client, r.json()["token"], "status", VDNETWORK).status_code == 401
    assert len(client.get(f"/api/firewall/company/{c2}", headers=h["viewer"]).json()["devices"]) == n_devices


def test_not_reporting_says_why(ctx):
    """«לא מדווח» → why (owner 2026-10-22): a push with a replaced token is refused as before («invalid token», nothing
    else for the sender) but remembered — serial, count, the first 8 characters only — and the diagnosis names it;
    a FortiGate of another company with this token is named too. Never the body or the whole token."""
    import redis
    from app.core.config import settings
    r = redis.from_url(settings.REDIS_URL)
    for k in r.scan_iter("fw:reject:testclient:*"):
        r.delete(k)
    client, h, c1, c2 = ctx
    serial, body = "FGTTEST0000501", STATUS.replace("FGTTEST0000001", "FGTTEST0000501").replace("FGT-Office", "FGT-Diag")
    link = client.post(f"/api/firewall/company/{c1}/links", headers=h["tab"], json={"syntax": "7.2", "label": "diag"}).json()
    assert _push(client, link["token"], "status", body).status_code == 200
    dev = next(d for d in client.get(f"/api/firewall/company/{c1}", headers=h["viewer"]).json()["devices"] if d["serial"] == serial)
    url = f"/api/firewall/devices/{dev['id']}/diagnosis"
    assert client.get(url, headers=h["none"]).status_code == 403
    dg = client.get(url, headers=h["tab"]).json()
    assert dg["online"] and dg["reasons"][0]["level"] == "success" and dg["connection"]["kind"] == "link"

    new = client.post(f"/api/firewall/links/{link['link_id']}/token", headers=h["tab"], json={"syntax": "7.2"}).json()["token"]
    dg = client.get(url, headers=h["viewer"]).json()
    assert not any(x["level"] == "error" for x in dg["reasons"])                 # nothing refused yet — and the device reported
    for _ in range(3):
        res = _push(client, link["token"], "status", body)
        assert res.status_code == 401 and res.json() == {"detail": "invalid token"}       # the sender learns nothing new

    async def rows():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(FwPushReject).where(FwPushReject.serial == serial))).scalars().all()
    got = client.portal.call(rows)
    assert len(got) == 1 and got[0].count == 3 and got[0].reason == "bad_token" and got[0].token_hint == link["token"][:8]
    assert got[0].hostname == "FGT-Diag" and link["token"] not in repr(vars(got[0]))
    dg = client.get(url, headers=h["viewer"]).json()
    bad = next(x for x in dg["reasons"] if x["title"].startswith("ה-FortiGate שולח עם טוקן ישן"))
    assert bad["level"] == "error" and "3 דיווחים נדחו" in bad["text"] and link["token"][:8] in bad["text"] and new[:8] in bad["text"]
    assert dg["rejects"][0]["count"] == 3

    # the same FortiGate with another company's token: refused (409) and named
    other = client.post(f"/api/firewall/company/{c2}/token", headers=h["tab"], json={"syntax": "7.2"}).json()["token"]
    assert _push(client, other, "status", body).status_code == 409
    dg = client.get(url, headers=h["viewer"]).json()
    assert any(x["title"] == "ה-FortiGate שולח עם טוקן של חברה אחרת" and PREFIX + " שתיים" in x["text"] for x in dg["reasons"])

    # the right token again: reporting, and the old refusals no longer count
    assert _push(client, new, "status", body).status_code == 200
    dg = client.get(url, headers=h["viewer"]).json()
    assert dg["online"] and dg["reasons"][0]["level"] == "success" and not dg["rejects"]


def test_device_alias_and_token_window_commands(ctx):
    """The team's own name for a FortiGate (owner 2026-10-27): shown instead of the reported hostname everywhere (`name`),
    kept when the device reports again, empty = back to the reported one, audited, write permission only; the commands of
    the «טוקן» window (test of each report + removal) are plain text, one per box, wrapped in `config global` for VDOMs."""
    client, h, c1, _c2 = ctx
    serial, body = "FGTTEST0000601", STATUS.replace("FGTTEST0000001", "FGTTEST0000601").replace("FGT-Office", "FGT-Alias")
    link = client.post(f"/api/firewall/company/{c1}/links", headers=h["tab"], json={"syntax": "7.2", "label": "alias"}).json()
    assert _push(client, link["token"], "status", body).status_code == 200
    dev = next(d for d in client.get(f"/api/firewall/company/{c1}", headers=h["viewer"]).json()["devices"] if d["serial"] == serial)
    assert dev["name"] == "FGT-Alias" and dev["alias"] is None
    url = f"/api/firewall/devices/{dev['id']}/alias"
    assert client.put(url, headers=h["viewer"], json={"alias": "Main office"}).status_code == 403
    assert client.put(url, headers=h["none"], json={"alias": "x"}).status_code == 403
    out = client.put(url, headers=h["tab"], json={"alias": "  Main office  "}).json()
    assert out["alias"] == "Main office" and out["name"] == "Main office" and out["hostname"] == "FGT-Alias"
    assert client.put(url, headers=h["tab"], json={"alias": "x" * 121}).status_code == 422
    # it reports again: the reported hostname moves on, the team's name stays
    assert _push(client, link["token"], "status", body.replace("FGT-Alias", "FGT-Renamed")).status_code == 200
    got = client.get(f"/api/firewall/devices/{dev['id']}", headers=h["viewer"]).json()
    assert got["name"] == "Main office" and got["hostname"] == "FGT-Renamed"
    names = [d["name"] for d in client.get(f"/api/firewall/company/{c1}", headers=h["viewer"]).json()["devices"]]
    assert "Main office" in names
    # empty = the reported name again
    assert client.put(url, headers=h["tab"], json={"alias": "   "}).json()["name"] == "FGT-Renamed"

    cmds = client.get("/api/firewall/commands", headers=h["viewer"]).json()
    assert cmds["daily"] == "diagnose automation test cloudapps-daily\n" and cmds["change"] == "diagnose automation test cloudapps-change\n"
    assert 'delete "cloudapps-daily"' in cmds["removal"] and "system automation-stitch" in cmds["removal"]
    vd = client.get("/api/firewall/commands?vdoms=root,dmz", headers=h["viewer"]).json()
    assert vd["daily"].startswith("config global\n") and vd["daily"].endswith("end\n") and "cloudapps-daily" in vd["daily"]
    assert client.get("/api/firewall/commands", headers=h["none"]).status_code == 403


def test_sftp_fail_table_is_pruned_and_capped(monkeypatch):
    """Security audit 2-L4: the failed-login table never grew back down; now quiet addresses are forgotten and the size is capped."""
    from app.services.firewall import sftp
    sftp._fails.clear()
    now = 1_000_000.0
    sftp._fails.update({"old": (3, 0, now - sftp.BAN_SECONDS - 5), "recent": (2, 0, now - 10),
                        "banned": (10, now + 100, now - sftp.BAN_SECONDS - 5), "ban_over": (10, now - 1, now - sftp.BAN_SECONDS - 5)})
    sftp._prune_fails(now)
    assert set(sftp._fails) == {"recent", "banned"}
    monkeypatch.setattr(sftp, "MAX_FAIL_ENTRIES", 3)
    sftp._fails.update({f"ip{i}": (1, 0, now - i) for i in range(10)})
    sftp._prune_fails(now)
    assert len(sftp._fails) == 3 and "banned" in sftp._fails       # an active ban survives the cap
    sftp._fails.clear()


def test_sftp_connection_limit_per_address(monkeypatch):
    """Security audit 2-L4: too many connections from one address are dropped, and the slot is freed when one closes."""
    import asyncio

    import asyncssh
    from app.services.firewall import sftp
    monkeypatch.setattr(sftp, "MAX_CONN_PER_IP", 1)
    sftp._conns.clear()

    async def go():
        key = asyncssh.generate_private_key("ssh-ed25519")
        server_cls, sftp_cls = sftp._build(1000)
        srv = await asyncssh.create_server(server_cls, "127.0.0.1", 0, server_host_keys=[key], sftp_factory=sftp_cls, allow_scp=False)
        port = srv.sockets[0].getsockname()[1]
        try:
            async def attempt():
                try:
                    c = await asyncssh.connect("127.0.0.1", port, username="nobody", password="x", known_hosts=None, login_timeout=5)
                    c.close()
                    return "connected"
                except asyncssh.PermissionDenied:
                    return "auth"                       # reached the login: not limited
                except (asyncssh.Error, OSError):
                    return "dropped"
            # hold one connection open without logging in, then a second one from the same address is dropped
            r, w = await asyncio.open_connection("127.0.0.1", port)
            await asyncio.sleep(0.3)
            assert sum(sftp._conns.values()) == 1
            second = await attempt()
            w.close()
            await asyncio.sleep(0.3)
            assert sum(sftp._conns.values()) == 0        # the slot is free again
            return second
        finally:
            srv.close()
            await srv.wait_closed()
    assert asyncio.run(go()) == "dropped"
    sftp._conns.clear()
