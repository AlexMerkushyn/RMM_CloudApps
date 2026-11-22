"""
«ניהול» → «מודולים ואינטגרציות» (routers/system.py, services/module_status.py, docs/MODULES_HUB.md): the state of every
module, one switch at a time, who may see / switch, and what a switch-off stops (Priority sync API, the AD push).
Users of this module: «modhubtest…». Every switch it touches is put back.
"""
import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.models.user_group import UserGroup

PREFIX = "modhubtest"
KEYS = {"priority", "smtp", "mail2priority", "whatsapp", "wa_relay", "firewall", "priority_sync", "m365", "acronis", "ad", "screenconnect", "telephony", "voice_ai", "service_calls", "cdata", "documents", "domain_tracking", "internal_kms", "portfolio"}


@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            tokens = {}
            for n, perms in (("admin", {"system.modules": "write", "priority_sync.settings": "write", "system.priority": "write"}), ("m365", {"m365.settings": "read"}), ("none", {})):
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            await db.commit()
            return tokens
    try:
        app_client.portal.call(cleanup)
        tokens = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    before = app_client.get("/api/system/modules", headers=tokens["admin"]).json()
    yield app_client, tokens
    app_client.put("/api/system/modules", json=before, headers=tokens["admin"])      # every switch as it was
    app_client.portal.call(cleanup)


def test_status_and_permissions(ctx):
    client, h = ctx
    r = client.get("/api/system/modules/status", headers=h["admin"])
    assert r.status_code == 200
    mods = r.json()["modules"]
    assert set(mods) == KEYS
    for m in mods.values():
        assert m["state"] in ("off", "setup", "idle", "warn", "error", "ok") and isinstance(m["metrics"], list) and "configured" in m
    # a user with one module's settings sees the page, cannot switch; nobody else sees it
    assert client.get("/api/system/modules/status", headers=h["m365"]).status_code == 200
    assert client.patch("/api/system/modules/m365", json={"enabled": False}, headers=h["m365"]).status_code == 403
    assert client.get("/api/system/modules/status", headers=h["none"]).status_code == 403
    assert client.patch("/api/system/modules/nope", json={"enabled": True}, headers=h["admin"]).status_code == 404


def test_one_switch_at_a_time(ctx):
    client, h = ctx
    before = client.get("/api/system/modules", headers=h["admin"]).json()
    r = client.patch("/api/system/modules/internal_kms", json={"enabled": not before["internal_kms"]}, headers=h["admin"])
    after = r.json()
    assert r.status_code == 200 and after["internal_kms"] is (not before["internal_kms"])
    assert {k: v for k, v in after.items() if k != "internal_kms"} == {k: v for k, v in before.items() if k != "internal_kms"}
    st = client.get("/api/system/modules/status", headers=h["admin"]).json()["modules"]["internal_kms"]
    assert st["enabled"] is after["internal_kms"] and (st["state"] == "off") is (not after["internal_kms"])
    client.patch("/api/system/modules/internal_kms", json={"enabled": before["internal_kms"]}, headers=h["admin"])
    # a part of «תיק לקוח»
    r = client.patch("/api/system/modules/portfolio.diagram", json={"enabled": False}, headers=h["admin"]).json()
    assert r["portfolio"]["submodules"]["diagram"] is False and r["portfolio"]["enabled"] == before["portfolio"]["enabled"]
    client.patch("/api/system/modules/portfolio.diagram", json={"enabled": before["portfolio"]["submodules"]["diagram"]}, headers=h["admin"])


def test_switch_off_stops_the_module(ctx):
    client, h = ctx
    before = client.get("/api/system/modules", headers=h["admin"]).json()
    try:
        client.patch("/api/system/modules/priority_sync", json={"enabled": False}, headers=h["admin"])
        assert client.get("/api/priority-sync/settings", headers=h["admin"]).status_code == 403      # its API is closed
        client.patch("/api/system/modules/ad", json={"enabled": False}, headers=h["admin"])
        r = client.post("/api/integrations/ad/sync", json={"users": []}, headers={"Authorization": "Bearer cad_" + "x" * 40})
        assert r.status_code == 401            # never says why
    finally:
        client.patch("/api/system/modules/priority_sync", json={"enabled": before.get("priority_sync", True)}, headers=h["admin"])
        client.patch("/api/system/modules/ad", json={"enabled": before.get("ad", True)}, headers=h["admin"])
    assert client.get("/api/priority-sync/settings", headers=h["admin"]).status_code == 200


def test_shared_priority_connection(ctx):
    """«חיבור ל-Priority» — one page for the connection Mail2Priority / WhatsApp / the sync share. The owner's real
    connection on dev is saved first and written back as it was."""
    from app.models.mail2priority import Mail2PrioritySettings
    from app.services.mail2priority.settings_store import get_or_create_settings
    client, h = ctx

    async def snap():
        async with AsyncSessionLocal() as db:
            r = await get_or_create_settings(db)
            await db.commit()
            return r.priority_base_url, r.priority_api_user, r.priority_api_pass_enc, r.is_mock_mode

    async def restore(v):
        async with AsyncSessionLocal() as db:
            r = await db.get(Mail2PrioritySettings, 1)
            r.priority_base_url, r.priority_api_user, r.priority_api_pass_enc, r.is_mock_mode = v
            await db.commit()
    saved = client.portal.call(snap)
    try:
        assert client.get("/api/priority-connection", headers=h["m365"]).status_code == 403
        g = client.get("/api/priority-connection", headers=h["admin"]).json()
        # every module that calls Priority through the connection (service calls and the voice assistant too — 2026-11-22)
        assert {u["key"] for u in g["used_by"]} == {"mail2priority", "whatsapp", "priority_sync", "service_calls", "voice_ai"} and "api_pass" not in g
        assert client.get("/api/priority-connection/usage", headers=h["m365"]).status_code == 403
        days = client.get("/api/priority-connection/usage", headers=h["admin"]).json()["days"]
        assert len(days) == 14 and all(sum(d["modules"].values()) == d["total"] for d in days)
        r = client.put("/api/priority-connection", headers=h["admin"],
                       json={"base_url": "https://prio.example.com/odata/Priority/tabula.ini/demo", "api_user": "api", "api_pass": "p", "is_mock_mode": True})
        assert r.status_code == 200 and r.json()["base_url"].endswith("/demo/") and r.json()["configured"] and r.json()["is_mock_mode"]
        assert client.put("/api/priority-connection", headers=h["admin"], json={"base_url": "ftp://x", "api_user": "a"}).status_code == 422
        st = client.get("/api/system/modules/status", headers=h["admin"]).json()["modules"]
        assert st["priority"]["state"] == "warn" and st["priority"]["enabled"] is True          # MOCK, and no switch
        assert all(n["key"] == "priority" for n in st["priority_sync"]["needs"])
    finally:
        client.portal.call(restore, saved)


def test_priority_calls_counted_per_module():
    """2026-11-22: every HTTP request of the shared Priority client is a paid call — Mail2Priority («m2p»), WhatsApp («wa»),
    «עוזר קולי» («voice») and the connection test count through `on_call` (retries too); MOCK sends and counts nothing."""
    import httpx
    from app.routers.priority_connection import module_of
    from app.services.mail2priority.priority_client import PriorityAPIClient, PriorityError
    from app.services.voice_ai.actions import priority_client
    from app.services.whatsapp.priority_ops import client_from
    assert [module_of(o) for o in ("svc_list", "m2p", "wa", "voice", "check", "contacts_batch")] == \
        ["service_calls", "mail2priority", "whatsapp", "voice_ai", "check", "priority_sync"]
    calls = []
    c = PriorityAPIClient("https://prio.example.com/odata/", "u", "p", is_mock=False)
    c.on_call = lambda: calls.append(1)
    answers = iter([httpx.Response(503, text="busy"), httpx.Response(200, json={"value": []})])
    c._http = httpx.Client(transport=httpx.MockTransport(lambda req: next(answers)))
    import app.services.mail2priority.priority_client as pc
    sleep, pc.time.sleep = pc.time.sleep, lambda s: None
    try:
        assert c._request("GET", "PHONEBOOK", retries=2) == {"value": []}
    finally:
        pc.time.sleep = sleep
    assert len(calls) == 2                       # the 503 and the retry — both reached Priority
    c.on_call = lambda: (_ for _ in ()).throw(RuntimeError("redis down"))
    c._http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(400, text="bad")))
    try:
        c._request("GET", "PHONEBOOK", retries=1)
        raise AssertionError("expected PriorityError")
    except PriorityError:
        pass                                     # a failing counter never fails / changes the call
    # the modules' clients carry their own counter
    wa = client_from({"is_mock": True})
    assert wa.on_call is not None
    from types import SimpleNamespace
    voice = priority_client(SimpleNamespace(priority_base_url="", priority_api_user="", priority_api_pass_enc=None, is_mock_mode=True))
    assert voice is not None and voice.on_call is not None
