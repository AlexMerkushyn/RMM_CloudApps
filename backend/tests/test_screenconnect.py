"""
ScreenConnect — read-only (services/screenconnect/*, routers/screenconnect.py, docs/screenconnect/README.md).
Never the real server: a fake ScreenConnect (httpx.MockTransport) answers with the masked samples of our server's real
answer (tests/fixtures/screenconnect_samples.json). Rows of this test: session ids 5c7e57…, groups «sctest…»,
company / users «sctest…» — all removed at the end; the settings row is put back as it was.
"""
import asyncio
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.screenconnect import ScGroupLink, ScMachine, ScRequest, ScSettings
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.screenconnect import client as scc, parse, store, sync
from app.services.screenconnect.client import ReadOnlyViolation, ScClient, ScError

PREFIX = "sctest"
SAMPLES = json.loads((Path(__file__).parent / "fixtures" / "screenconnect_samples.json").read_text(encoding="utf-8"))
ONLINE, OFFLINE, NEVER = SAMPLES["sessions_from_GetSessionsByFilter"]
WRITE_METHODS = ["CreateSession", "SendCommandToSession", "SendMessageToSession", "SendToolboxItemToSession",
                 "UpdateSessionCustomProperties", "UpdateSessionName", "AddNoteToSession", "NoSuchMethod"]


def sid(n: int) -> str:
    return f"5c7e5700-0000-4000-8000-{n:012d}"


def session(n: int, group: str = "SCTEST Alpha", online: bool = True, name: str = None, site: str = "") -> dict:
    s = copy.deepcopy(ONLINE if online else OFFLINE)
    s["SessionID"] = sid(n)
    s["Name"] = name or f"PC-{n}"
    s["GuestInfo"]["MachineName"] = f"SCTEST-PC-{n}"
    s["CustomPropertyValues"] = [group, site] + [""] * 6
    s["CustomProperties"]["CustomProperty1"], s["CustomProperties"]["CustomProperty2"] = group, site
    return s


class FakeSC:
    """The extension: answers by filter; records every request (and fails the test on a write method)."""
    def __init__(self, sessions=None):
        self.sessions = list(sessions or [])
        self.requests = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        method = request.url.path.rsplit("/", 1)[-1]
        assert method in scc.READ_METHODS, f"a write method reached the server: {method}"
        if request.headers.get("CTRLAuthHeader") != "s3cret-test":
            return httpx.Response(401, json={"errorType": "HttpException", "message": "Unauthorized"})
        params = json.loads(request.content)
        if method == "GetSessionsByFilter":
            f = params[0]
            if f == sync.CHECK_FILTER:
                return httpx.Response(200, json=[])
            return httpx.Response(200, json=self.sessions)
        if method == "GetSessionBySessionID":
            return httpx.Response(200, json=[s for s in self.sessions if s["SessionID"] == params[0]])
        return httpx.Response(500, json={"errorType": "ArgumentException", "message": "Web method does not exist"})

    def client(self, **kw) -> ScClient:
        return ScClient("https://sc.example.test", kw.pop("secret", "s3cret-test"), transport=httpx.MockTransport(self.handler), **kw)


# ---------- the client: read-only by construction ----------

def test_client_read_only_target_and_errors():
    fake = FakeSC([session(1)])
    audit = []
    c = fake.client(on_request=audit.append)
    for m in WRITE_METHODS:
        with pytest.raises(ReadOnlyViolation):
            asyncio.run(c.call(m, sid(1), "ipconfig"))
    assert fake.requests == []                                     # nothing left the server
    data = asyncio.run(c.sessions(sync.FULL_FILTER))
    req = fake.requests[-1]
    assert len(data) == 1 and req.method == "POST" and req.url.path == f"/App_Extensions/{scc.EXTENSION_ID}/Service.ashx/GetSessionsByFilter"
    assert json.loads(req.content) == ["SessionType = 'Access'"] and req.headers["CTRLAuthHeader"] == "s3cret-test"
    assert audit[-1]["method"] == "GetSessionsByFilter" and audit[-1]["items"] == 1 and "s3cret" not in json.dumps(audit)
    # a LAN address: connect to the IP, keep the name for SNI / Host (the certificate is checked against the name)
    c2 = fake.client(connect_ip="172.18.100.52")
    asyncio.run(c2.sessions(sync.CHECK_FILTER))
    req = fake.requests[-1]
    assert req.url.host == "172.18.100.52" and req.headers["host"] == "sc.example.test" and req.extensions.get("sni_hostname") == "sc.example.test"
    # errors in Hebrew, with the status
    with pytest.raises(ScError) as e:
        asyncio.run(fake.client(secret="wrong").sessions(sync.FULL_FILTER))
    assert e.value.status == 401 and "RESTfulAuthenticationSecret" in str(e.value)
    for status, body, word in ((404, "<html/>", "RESTful API Manager"), (500, '{"message":"Web method does not exist"}', "לא קיימת")):
        c3 = ScClient("https://sc.example.test", "x", transport=httpx.MockTransport(lambda r, s=status, b=body: httpx.Response(s, text=b)))
        with pytest.raises(ScError) as e:
            asyncio.run(c3.sessions(sync.FULL_FILTER))
        assert word in str(e.value)
    c4 = ScClient("https://sc.example.test", "x", transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html>")))
    with pytest.raises(ScError):
        asyncio.run(c4.sessions(sync.FULL_FILTER))
    # the address and the filter language
    for bad in ("http://9119.co.il", "https://9119.co.il/Host", "9119.co.il", "https://u:p@9119.co.il"):
        with pytest.raises(ScError):
            scc.clean_base(bad)
    assert scc.clean_base("https://9119.co.il/") == "https://9119.co.il" and scc.clean_base("https://sc.x:8443") == "https://sc.x:8443"
    with pytest.raises(ScError):
        scc.clean_ip("172.18.100")
    assert scc.quote("O'Brien") == "'O''Brien'"
    assert "LastEventTime > '2026-10-17 18:00:00'" in sync.delta_filter(datetime(2026, 10, 17, 18, 0, tzinfo=timezone.utc))


def test_connection_errors_say_why_and_diagnose_steps():
    """A failed connection names the reason (owner 2026-10-18: a wrong IP showed only «ConnectError»), and «בדיקת חיבור»
    checks DNS → TCP → TLS step by step — here against a closed local port, never a real server."""
    def fail(exc):
        def handler(request):
            raise exc
        return ScClient("https://sc.example.test", "x", transport=httpx.MockTransport(handler))
    cases = (
        (httpx.ConnectError("[Errno 111] Connection refused"), "החיבור נדחה"),
        (httpx.ConnectTimeout("timed out"), "אין תשובה"),
        (httpx.ConnectError("[Errno -2] Name or service not known"), "DNS"),
        (httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: IP address mismatch, certificate is not valid for '172.18.100.52'"), "השם"),
        (httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate (_ssl.c:1006)"), "לא אומתה"),
    )
    for exc, word in cases:
        with pytest.raises(ScError) as e:
            asyncio.run(fail(exc).sessions(sync.FULL_FILTER))
        assert word in str(e.value) and "sc.example.test:443" in str(e.value) and e.value.status is None, str(e.value)
    assert scc.host_is_ip("https://172.18.100.52") and not scc.host_is_ip("https://9119.co.il")
    steps = asyncio.run(ScClient("https://localhost:1", "x").diagnose(timeout=3))
    assert steps[0]["step"] == "dns" and steps[0]["ok"] and steps[-1]["step"] == "tcp" and not steps[-1]["ok"]
    assert "נדחה" in steps[-1]["text"] or "אין" in steps[-1]["text"]
    steps = asyncio.run(ScClient("https://localhost:1", "x", connect_ip="127.0.0.1").diagnose(timeout=3))
    assert "127.0.0.1" in steps[0]["text"] and not steps[-1]["ok"]


# ---------- the answer → a row ----------

def test_parse_samples_and_what_is_never_kept():
    on, off, never = parse.machine(ONLINE), parse.machine(OFFLINE), parse.machine(NEVER)
    assert (on["status"], off["status"], never["status"]) == ("online", "offline", "never")
    assert on["group_key"] == "group a" and on["props"][0] == "group_a" and len(on["props"]) == 8
    assert on["machine_name"] == "PC-0001" and on["domain"] == "corp.example" and on["is_server"] is True
    assert on["private_ip"] == "192.168.1.10" and on["public_ip"] == "203.0.113.10" and on["mac"] == "00-11-22-33-44-55"
    assert on["cpu_cores"] == 4 and on["ram_mb"] == 8191 and on["client_version"] == "25.9.5.9483"
    assert on["online_since"] == datetime(2026, 10, 17, 16, 51, 10, 479066, tzinfo=timezone.utc)
    assert on["user_name"] == "CORP\\user1"                       # from the logon sessions when nobody is at the console
    assert off["os_name"] == "Microsoft Windows 11 Pro Education"  # the invisible U+200F marks are gone
    assert off["user_name"] == "CORP\\user1" and off["last_activity_at"].year == 2026
    assert never["machine_name"] is None and never["last_connected_at"] is None and never["os_version"] is None
    for row in (on, off, never):
        dump = json.dumps(row["data"], ensure_ascii=False, default=str)
        for word in ("WakeToken", "GuestPublicKey", "Notes", "AddedNoteEvents", "QueuedEvent", "ClientMachineCookie",
                     "ScreenshotContentHash", "<free text", "LastAlteredVersion"):
            assert word not in dump, word
    assert on["data"]["guest"]["ProcessorName"].startswith("Intel") and on["data"]["session"]["SessionType"] == "Access"
    assert on["data"]["session"]["LastHostConnectedEventTime"] is None          # «never» → empty
    # times, placeholders, groups
    assert parse.when("0001-01-01T00:00:00") is None and parse.when("0001-01-01T00:00:00.0000001Z") is None
    assert parse.when("2026-09-29T05:53:51.9518129Z") == datetime(2026, 9, 29, 5, 53, 51, 951812, tzinfo=timezone.utc)
    assert parse.when("2026-10-17T16:27:15") == datetime(2026, 10, 17, 16, 27, 15, tzinfo=timezone.utc)
    for ph in ("Default string", "   ", "System Serial Number", "To Be Filled By O.E.M.", "0000000", None):
        assert parse.hw(ph) is None
    assert parse.hw(" PF3ABC12 ") == "PF3ABC12"
    assert {parse.group_key(x) for x in ("North-Star", "North_star", "north_star", "NORTH  STAR")} == {"north star"}
    assert parse.group_key("blue- sky") == parse.group_key("Blue-Sky") == "blue sky" and parse.group_key("‏ACME ") == "acme"
    assert parse.version_tuple("26.6.6.9747") > parse.version_tuple("25.9.5.9483") > parse.version_tuple("0.0")


# ---------- the database: sync, groups, screens, permissions ----------

@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(ScMachine).where(ScMachine.session_id.like("5c7e5700-%")))
            await db.execute(delete(ScGroupLink).where(ScGroupLink.group_key.like(PREFIX + "%")))
            await db.execute(delete(ScRequest).where(ScRequest.user_name.like(PREFIX + "%")))
            await db.execute(delete(Company).where(Company.slug.like(PREFIX + "%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            foreign = (await db.execute(select(ScMachine.session_id).where(ScMachine.session_id.notlike("5c7e5700-%")).limit(1))).first()
            row = await db.get(ScSettings, 1)
            saved = None if row is None else {c.name: getattr(row, c.name) for c in ScSettings.__table__.columns}
            tokens, ids = {}, {}
            for n, perms in (("admin", {"screenconnect.settings": "write", "screenconnect.view": "read", "system.modules": "write"}),
                             ("viewer", {"screenconnect.view": "read"}), ("portfolio", {"portfolio.screenconnect": "read", "screenconnect.view": "read"}),
                             ("portfolio_ro", {"portfolio.screenconnect": "read"}), ("none", {})):
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            for n in ("one", "two"):
                c = Company(name=f"SCTEST {n}", slug=f"{PREFIX}-{n}")
                db.add(c)
                await db.flush()
                ids[n] = str(c.id)
            await db.commit()
            return tokens, ids, saved, bool(foreign)

    try:
        app_client.portal.call(cleanup)
        tokens, ids, saved, foreign = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    modules = app_client.get("/api/system/modules", headers=tokens["admin"]).json()
    yield app_client, tokens, ids, foreign
    app_client.patch("/api/system/modules/screenconnect", json={"enabled": modules.get("screenconnect", True)}, headers=tokens["admin"])

    async def restore():
        async with AsyncSessionLocal() as db:
            row = await db.get(ScSettings, 1)
            if saved is None:
                if row is not None:
                    await db.delete(row)
            elif row is not None:
                for k, v in saved.items():
                    setattr(row, k, v)
            await db.commit()
    app_client.portal.call(restore)
    app_client.portal.call(cleanup)


def test_sync_full_delta_removal_and_guard(ctx):
    client, _h, _ids, foreign = ctx
    if foreign:
        pytest.skip("sc_machines has real computers — a full sync test would mark them missing")
    fake = FakeSC([session(n, online=n % 2 == 0) for n in range(1, 31)])

    async def flow():
        async with AsyncSessionLocal() as db:
            c = fake.client()
            r = await sync.run_full(db, c)
            assert r["added"] == 30 and r["removed"] == 0 and not r["guard"]
            m = await db.get(ScMachine, sid(2))
            assert m.status == "online" and m.group_key == "sctest alpha" and m.machine_name == "SCTEST-PC-2"
            # gone from ScreenConnect: removed only after two full lists without it
            fake.sessions = [s for s in fake.sessions if s["SessionID"] != sid(30)]
            r = await sync.run_full(db, c)
            assert r["missing"] == 1 and r["removed"] == 0
            r = await sync.run_full(db, c)
            assert r["removed"] == 1
            await db.refresh(m := await db.get(ScMachine, sid(30)))
            assert m.removed_at is not None
            fake.sessions.append(session(30))
            r = await sync.run_full(db, c)
            assert r["restored"] == 1
            await db.refresh(m)
            assert m.removed_at is None and m.missing_count == 0
            # a much shorter list (an error in ScreenConnect) touches nothing; the same size twice is real
            full = fake.sessions
            fake.sessions = full[:5]
            r = await sync.run_full(db, c)
            assert r["guard"] and r["removed"] == 0
            assert all(x.missing_count == 0 for x in (await db.execute(select(ScMachine).where(ScMachine.session_id.like("5c7e5700-%")))).scalars())
            r = await sync.run_full(db, c, prev_guard_total=5)
            assert not r["guard"] and r["missing"] == 25 and r["removed"] == 0
            fake.sessions = full
            await sync.run_full(db, c)
            # delta: only what changed, never removes
            changed = session(4, online=False)
            fake.sessions = [changed]
            r = await sync.run_delta(db, c, datetime.now(timezone.utc) - timedelta(minutes=5))
            assert r["total"] == 1 and "LastEventTime >" in json.loads(fake.requests[-1].content)[0]
            m4 = await db.get(ScMachine, sid(4))
            await db.refresh(m4)
            assert m4.status == "offline"
            assert (await db.get(ScMachine, sid(6))).removed_at is None
            # the schedule
            row = ScSettings(id=999, full_minutes=60, delta_minutes=5)
            now = datetime.now(timezone.utc)
            assert sync.due(row, now) == ("full", None)
            row.last_full_at = now - timedelta(minutes=10)
            assert sync.due(row, now) == ("delta", row.last_full_at)
            row.last_delta_at = now - timedelta(minutes=2)
            assert sync.due(row, now) is None
            row.last_full_at = now - timedelta(minutes=61)
            assert sync.due(row, now) == ("full", None)
            # 0 = only by hand: full 0 → never a full list by itself, the changes go on from the last manual one
            row.full_minutes = 0
            assert sync.due(row, now) is None                                   # the last changes 2 minutes ago
            row.last_delta_at = now - timedelta(minutes=6)
            assert sync.due(row, now) == ("delta", row.last_delta_at)
            row.last_delta_at = now - timedelta(hours=7)
            assert sync.due(row, now) == ("delta", row.last_full_at)
            row.last_full_at = row.last_delta_at = None
            assert sync.due(row, now) is None                                   # no base yet — wait for «סנכרון עכשיו»
            row.full_minutes, row.delta_minutes, row.last_full_at = 0, 0, now - timedelta(days=3)
            assert sync.due(row, now) is None
            row.full_minutes = 60
            assert sync.due(row, now) == ("full", None)                         # changes off, full lists still on schedule
            await db.execute(delete(ScMachine).where(ScMachine.session_id.like("5c7e5700-%")))
            await db.commit()
    client.portal.call(flow)


def test_screens_groups_links_and_permissions(ctx, monkeypatch):
    client, h, ids, _foreign = ctx
    tagged = session(105, "SCTEST Gamma")
    tagged["CustomPropertyValues"][7] = tagged["CustomProperties"]["CustomProperty8"] = "Lab"          # a customer split by Tag (CustomProperty8)
    fake = FakeSC([session(101, "SCTEST Gamma", site="סניף צפון"), session(102, "sctest_gamma", online=False), tagged, session(103, "SCTEST-Beta"),
                   session(104, "sctest one")])

    async def seed():
        async with AsyncSessionLocal() as db:
            await sync._upsert(db, fake.sessions, datetime.now(timezone.utc))
            await db.commit()
    client.portal.call(seed)
    real_build = store.build_client

    def build(row, source, user_name=None, **kw):          # the routers' client talks to the fake
        c = real_build(row, source, user_name, **kw)
        c.transport = httpx.MockTransport(fake.handler)
        return c
    monkeypatch.setattr(store, "build_client", build)

    # settings: the secret is stored encrypted and never returned
    assert client.get("/api/screenconnect/settings", headers=h["viewer"]).status_code == 403
    body = {"enabled": False, "base_url": "https://sc.example.test/", "connect_ip": "", "secret": "s3cret-test", "verify_tls": True,
            "host_group": "All Machines", "full_minutes": 60, "delta_minutes": 5}
    r = client.put("/api/screenconnect/settings", json=body, headers=h["admin"])
    assert r.status_code == 200 and r.json()["secret_is_set"] and r.json()["base_url"] == "https://sc.example.test" and "s3cret" not in r.text
    assert client.put("/api/screenconnect/settings", json={**body, "base_url": "http://x"}, headers=h["admin"]).status_code == 422
    assert client.put("/api/screenconnect/settings", json={**body, "connect_ip": "nope"}, headers=h["admin"]).status_code == 422
    # 0 = only by «סנכרון עכשיו»; a full list more often than every 15 minutes stays refused
    assert client.put("/api/screenconnect/settings", json={**body, "full_minutes": 10}, headers=h["admin"]).status_code == 422
    r = client.put("/api/screenconnect/settings", json={**body, "full_minutes": 0, "delta_minutes": 0}, headers=h["admin"])
    assert r.status_code == 200 and (r.json()["full_minutes"], r.json()["delta_minutes"]) == (0, 0)
    r = client.put("/api/screenconnect/settings", json={**body, "base_url": "https://172.18.100.52"}, headers=h["admin"])
    assert r.status_code == 422 and "כתובת IP פנימית" in r.json()["detail"]              # the certificate is for the name
    r = client.put("/api/screenconnect/settings", json={**body, "secret": ""}, headers=h["admin"])      # empty = keep
    assert r.json()["secret_is_set"]
    assert "s3cret" not in client.get("/api/screenconnect/settings", headers=h["admin"]).text
    r = client.post("/api/screenconnect/settings/check", json={"base_url": "https://sc.example.test", "verify_tls": True}, headers=h["admin"])
    assert r.status_code == 200 and r.json()["ok"] is True
    r = client.post("/api/screenconnect/settings/check", json={"base_url": "https://sc.example.test", "secret": "wrong", "verify_tls": True}, headers=h["admin"])
    assert r.json()["ok"] is False and "RESTfulAuthenticationSecret" in r.json()["error"]
    assert client.get("/api/screenconnect/settings", headers=h["admin"]).json()["last_check_ok"] is True     # a form check is not saved
    # another address with an empty secret never gets the stored one (audit 2026-11-06, M1)
    r = client.post("/api/screenconnect/settings/check", json={"base_url": "https://evil.example.test", "verify_tls": True}, headers=h["admin"])
    assert r.status_code == 400 and "הסיסמה" in r.json()["detail"]
    queued = []
    import app.tasks.screenconnect_tasks as tasks
    monkeypatch.setattr(tasks.screenconnect_sync_now, "delay", lambda *a: queued.append(a))
    monkeypatch.setattr(tasks, "is_running", lambda: False)
    assert client.post("/api/screenconnect/sync", headers=h["admin"]).status_code == 200 and queued == [("sctest_admin",)]
    assert client.post("/api/screenconnect/sync", headers=h["viewer"]).status_code == 403

    # every computer: screenconnect.view only
    r = client.get("/api/screenconnect/machines", headers=h["viewer"])
    mine = [m for m in r.json() if m["session_id"].startswith("5c7e5700-0000-4000-8000-0000000001")]
    assert r.status_code == 200 and len(mine) == 5 and "data" not in mine[0]
    for who in ("portfolio_ro", "none"):
        assert client.get("/api/screenconnect/machines", headers=h[who]).status_code == 403
    assert client.get("/api/screenconnect/overview", headers=h["viewer"]).json()["totals"]["machines"] >= 4

    # groups: the spellings of one customer are one group; suggestions; a person links
    gs = {g["group_key"]: g for g in client.get("/api/screenconnect/groups", headers=h["viewer"]).json()}
    assert gs["sctest gamma"]["machines"] == 3 and set(gs["sctest gamma"]["spellings"]) == {"SCTEST Gamma", "sctest_gamma"}
    # subgroups: Site (CustomProperty2) and Tag (CustomProperty8); «no_site» = neither
    assert gs["sctest gamma"]["sites"] == [["סניף צפון", 1]] and gs["sctest gamma"]["tags"] == [["Lab", 1]] and gs["sctest gamma"]["no_site"] == 1
    assert gs["sctest one"]["suggestion"]["company_id"] == ids["one"] and gs["sctest one"]["suggestion"]["score"] == 100
    assert gs["sctest one"]["company_id"] is None                     # suggested, never linked by itself
    assert client.put("/api/screenconnect/groups/link", json={"group_key": "sctest gamma", "company_id": ids["one"]}, headers=h["viewer"]).status_code == 403
    assert client.put("/api/screenconnect/groups/link", json={"group_key": "sctest gamma", "company_id": ids["one"]}, headers=h["portfolio_ro"]).status_code == 403
    # linking only on the module page (screenconnect.settings) — never from «תיק לקוח» (owner 2026-10-18)
    assert client.put("/api/screenconnect/groups/link", json={"group_key": "SCTEST_Gamma", "company_id": ids["one"]}, headers=h["portfolio"]).status_code == 403
    assert client.put("/api/screenconnect/groups/link", json={"group_key": "SCTEST_Gamma", "company_id": ids["one"]}, headers=h["admin"]).status_code == 200
    assert client.put("/api/screenconnect/groups/link", json={"group_key": "sctest nothing", "company_id": ids["one"]}, headers=h["admin"]).status_code == 404
    assert client.put("/api/screenconnect/groups/link", json={"group_key": "  ", "company_id": ids["one"]}, headers=h["admin"]).status_code == 422
    gs = {g["group_key"]: g for g in client.get("/api/screenconnect/groups", headers=h["admin"]).json()}
    assert gs["sctest gamma"]["company_id"] == ids["one"] and gs["sctest gamma"]["linked_by"] == "sctest_admin"
    # one group ↔ one company (owner 2026-10-21): neither moved nor a second group, before cancelling
    r = client.put("/api/screenconnect/groups/link", json={"group_key": "sctest gamma", "company_id": ids["two"]}, headers=h["admin"])
    assert r.status_code == 409 and "בטלו" in r.json()["detail"]
    r = client.put("/api/screenconnect/groups/link", json={"group_key": "sctest one", "company_id": ids["one"]}, headers=h["admin"])
    assert r.status_code == 409 and "sctest gamma" in r.json()["detail"]

    # «תיק לקוח»: only the company's groups; a portfolio user opens only computers of linked groups
    r = client.get(f"/api/screenconnect/company/{ids['one']}", headers=h["portfolio_ro"]).json()
    assert {m["session_id"] for m in r["machines"]} == {sid(101), sid(102), sid(105)} and "available" not in r and "can_link" not in r
    assert r["groups"] == [{"group_key": "sctest gamma", "label": "SCTEST Gamma", "machines": 3}]
    assert client.get(f"/api/screenconnect/company/{ids['two']}", headers=h["portfolio"]).json()["machines"] == []
    d = client.get(f"/api/screenconnect/machines/{sid(101)}", headers=h["portfolio_ro"]).json()
    assert d["company_id"] == ids["one"] and d["links"]["join"] == f"https://sc.example.test/Host#Access/All%20Machines//{sid(101)}/Join"
    assert "WakeToken" not in json.dumps(d) and d["data"]["guest"]["MachineName"] == "SCTEST-PC-101"
    # «פתיחה ב-ScreenConnect» is a template (the Host page route depends on the server's session groups) — values URL-encoded
    tpl = {**body, "secret": "", "link_template": "/Host#Access/{company}/{site}/{session_id}"}
    assert client.put("/api/screenconnect/settings", json=tpl, headers=h["admin"]).json()["link_template"] == tpl["link_template"]
    d = client.get(f"/api/screenconnect/machines/{sid(101)}", headers=h["viewer"]).json()
    assert d["links"]["open"] == f"https://sc.example.test/Host#Access/SCTEST%20Gamma/%D7%A1%D7%A0%D7%99%D7%A3%20%D7%A6%D7%A4%D7%95%D7%9F/{sid(101)}"
    assert d["links"]["join"].endswith(f"/{sid(101)}/Join")
    for bad in ("https://evil.example/{session_id}", "/Host#Access/{nope}/{session_id}", "/Host#Access/All Machines"):
        assert client.put("/api/screenconnect/settings", json={**tpl, "link_template": bad}, headers=h["admin"]).status_code == 422, bad
    client.put("/api/screenconnect/settings", json={**tpl, "link_template": ""}, headers=h["admin"])
    assert client.get(f"/api/screenconnect/machines/{sid(103)}", headers=h["portfolio_ro"]).status_code == 403    # not linked
    assert client.get(f"/api/screenconnect/machines/{sid(103)}", headers=h["viewer"]).status_code == 200
    assert client.get(f"/api/screenconnect/machines/{sid(103)}", headers=h["none"]).status_code == 403
    # «רענון»: one read of this computer
    fake.sessions[0]["GuestInfo"].update(LoggedOnUserName="fresh.user", LoggedOnUserDomain="CORP")
    r = client.post(f"/api/screenconnect/machines/{sid(101)}/refresh", headers=h["portfolio_ro"])
    assert r.status_code == 200 and r.json()["user_name"] == "CORP\\fresh.user"
    assert fake.requests[-1].url.path.endswith("/GetSessionBySessionID")
    # unlink
    assert client.put("/api/screenconnect/groups/link", json={"group_key": "sctest gamma", "company_id": None}, headers=h["admin"]).status_code == 200
    assert client.get(f"/api/screenconnect/company/{ids['one']}", headers=h["portfolio_ro"]).json()["machines"] == []
    # the requests are logged, without the secret
    logged = client.get("/api/screenconnect/sync/status", headers=h["admin"]).json()["requests"]
    assert any(x["source"] == "check" for x in logged) and "s3cret" not in json.dumps(logged)
    # the module switch closes the API
    assert client.patch("/api/system/modules/screenconnect", json={"enabled": False}, headers=h["admin"]).status_code == 200
    assert client.get("/api/screenconnect/machines", headers=h["viewer"]).status_code == 403
    assert client.get("/api/system/modules/status", headers=h["admin"]).json()["modules"]["screenconnect"]["state"] == "off"
    client.patch("/api/system/modules/screenconnect", json={"enabled": True}, headers=h["admin"])
    st = client.get("/api/system/modules/status", headers=h["admin"]).json()["modules"]["screenconnect"]
    assert st["configured"] and st["state"] in ("idle", "ok", "warn", "error")


def test_scheduled_run_records_the_result(ctx, monkeypatch):
    client, h, _ids, foreign = ctx
    if foreign:
        pytest.skip("sc_machines has real computers — a full sync test would mark them missing")
    import app.tasks.screenconnect_tasks as tasks
    fake = FakeSC([session(201, "SCTEST Delta"), session(202, "SCTEST Delta", online=False)])
    real_build = store.build_client
    state = {"secret": None}

    def build(row, source, user_name=None, **kw):
        c = real_build(row, source, user_name, **kw)
        c.transport = httpx.MockTransport(fake.handler)
        if state["secret"]:
            c.secret = state["secret"]
        return c
    monkeypatch.setattr(store, "build_client", build)
    body = {"enabled": True, "base_url": "https://sc.example.test", "connect_ip": "", "secret": "s3cret-test", "verify_tls": True,
            "host_group": "All Machines", "full_minutes": 60, "delta_minutes": 5}
    assert client.put("/api/screenconnect/settings", json=body, headers=h["admin"]).status_code == 200

    async def reset_times():
        async with AsyncSessionLocal() as db:
            row = await db.get(ScSettings, 1)
            row.last_full_at = row.last_delta_at = None
            row.last_sync = {}
            await db.commit()
    client.portal.call(reset_times)
    assert client.portal.call(tasks._run, "schedule", False).startswith("full:")
    s = client.get("/api/screenconnect/settings", headers=h["admin"]).json()
    assert s["last_sync"]["ok"] and s["last_sync"]["counts"]["added"] == 2 and s["last_full_at"]
    assert client.portal.call(tasks._run, "schedule", False) == "not due"
    state["secret"] = "wrong"
    assert "failed" in client.portal.call(tasks._run, "manual", True, "sctest_admin")
    s = client.get("/api/screenconnect/settings", headers=h["admin"]).json()
    assert s["last_sync"]["ok"] is False and "RESTfulAuthenticationSecret" in s["last_sync"]["error"]
    assert client.get("/api/system/modules/status", headers=h["admin"]).json()["modules"]["screenconnect"]["state"] == "error"
    client.put("/api/screenconnect/settings", json={**body, "enabled": False, "secret": ""}, headers=h["admin"])
    assert client.portal.call(tasks._run, "schedule", False) == "automatic sync off"

    async def drop():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(ScMachine).where(ScMachine.session_id.like("5c7e5700-%")))
            await db.commit()
    client.portal.call(drop)
