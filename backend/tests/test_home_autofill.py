"""
Auto-fill of «דף הבית» from Microsoft 365 and the local AD (services/home_autofill.py, docs/PORTFOLIO_HOME.md § Автозаполнение):
a person's values are never overwritten, the domains of both sources are merged, the AD push stores the environment and
fills the page, POST /portfolio-home/{id}/autofill. Companies / users of this module: «homeautotest…».
"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.employee import Employee
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import home_autofill as ha
from app.services import portfolio_home as ph

PREFIX = "homeautotest"

ENV = {
    "domain": {"name": "corp.local", "netbios": "CORP", "forest": "corp.local", "domain_level": "7", "upn_suffixes": ["corp.co.il"],
               "unknown": "x"},
    "dcs": [{"name": "DC01.corp.local", "ip": "10.0.0.10", "os": "Windows Server 2019 Standard", "site": "TLV", "gc": True, "pdc": True}],
    "subnets": [{"name": "10.0.0.0/24", "site": "TLV", "location": "תל אביב"}],
    "servers": [{"name": "DC01", "os": "Windows Server 2019 Standard"}, {"name": "FS01", "os": "Windows Server 2022", "enabled": False}],
    "workstations": {"Windows 11 Pro": 12, "Windows 10 Pro": 3},
    "dhcp_servers": ["dc01.corp.local"],
    "exchange": None,
    "password_policy": {"min_length": 8, "max_age_days": 90, "lockout": 5, "history": 24, "complexity": True},
    "network": [{"name": "vmxnet3", "ip": ["10.0.0.10", "fe80::1"], "mask": ["255.255.255.0", "64"], "gateway": ["10.0.0.1"],
                 "dns": ["10.0.0.10", "8.8.8.8"], "dhcp": False}],
    "host": {"name": "DC01", "os": "Microsoft Windows Server 2019 Standard", "manufacturer": "VMware, Inc.", "model": "VMware7,1"},
    "secret": "dropped",
}


def _fields(page):
    return {(s["title"], f["label"]): f for s in page["sections"] if s["kind"] == "fields" for f in s["fields"]}


def test_apply_rules():
    page = ph.from_template(ph.DEFAULT_TEMPLATE)
    page, st = ha.apply(page, "m365", [("מיקום שירותים", "דומיין", "text", "a.co.il, b.co.il"), ("מידע כללי", "טלפון", "phone", "03-1234567"),
                                         (ha.M365, "רישיונות", "multiline", "E3: 5/10")])
    f = _fields(page)
    assert f[("מיקום שירותים", "דומיין")]["value"] == "a.co.il, b.co.il" and st["filled"] == 3
    assert f[(ha.M365, "רישיונות")]["type"] == "multiline" and any(s["title"] == ha.M365 and s["width"] == "half" for s in page["sections"])
    # a second source merges into the same field (no duplicates); the first one's value is kept
    page, _ = ha.apply(page, "ad", [("מיקום שירותים", "דומיין", "text", "corp.local, A.co.il")])
    assert _fields(page)[("מיקום שירותים", "דומיין")]["value"] == "a.co.il, b.co.il, corp.local"
    # a source's change updates its part; an empty fact removes only that source's part
    page, st = ha.apply(page, "m365", [("מיקום שירותים", "דומיין", "text", "a.co.il")])
    assert _fields(page)[("מיקום שירותים", "דומיין")]["value"] == "a.co.il, corp.local" and st["updated"] == 1
    page, _ = ha.apply(page, "ad", [("מיקום שירותים", "דומיין", "text", "")])
    assert _fields(page)[("מיקום שירותים", "דומיין")]["value"] == "a.co.il"
    # a person's value is never overwritten, not even when the field was auto-filled before
    for s in page["sections"]:
        for x in s.get("fields", []):
            if x["label"] == "טלפון":
                x["value"] = "050-9999999"
    page, st = ha.apply(page, "m365", [("מידע כללי", "טלפון", "phone", "03-7654321")])
    assert _fields(page)[("מידע כללי", "טלפון")]["value"] == "050-9999999" and st["kept"] == 1
    # a field filled by a person before the auto-fill: kept too
    page2 = ph.from_template(ph.DEFAULT_TEMPLATE)
    for s in page2["sections"]:
        for x in s.get("fields", []):
            if x["label"] == "כתובת IP חיצונית":
                x["value"] = "1.1.1.1"
    page2, st = ha.apply(page2, "ad", [("רשת ואינטרנט", "כתובת IP חיצונית", "ip", "2.2.2.2")])
    assert _fields(page2)[("רשת ואינטרנט", "כתובת IP חיצונית")]["value"] == "1.1.1.1" and st == {"filled": 0, "updated": 0, "kept": 1}
    # a template field moved to another section is found there (no duplicate); own sections never borrow from others
    page3 = {"version": 2, "sections": [{"title": "שלי", "kind": "fields", "fields": [{"label": "דומיין", "value": ""}]}]}
    page3, _ = ha.apply(page3, "ad", [("מיקום שירותים", "דומיין", "text", "corp.local"), (ha.AD, "דומיין", "text", "corp.local")])
    f3 = _fields(page3)
    assert f3[("שלי", "דומיין")]["value"] == "corp.local" and ("מיקום שירותים", "דומיין") not in f3 and f3[(ha.AD, "דומיין")]["value"] == "corp.local"
    # an empty fact creates nothing
    page4, st = ha.apply({"version": 2, "sections": []}, "ad", [(ha.AD, "NetBIOS", "text", "")])
    assert page4["sections"] == [] and st["filled"] == 0
    # the marks: kept only for existing fields, never in a template
    fid = next(iter(page["auto"]))
    assert page["auto"][fid]["by"] and ph.normalize({**page, "auto": {**page["auto"], "nope": {"value": "x"}}})["auto"].keys() == page["auto"].keys()
    assert ph.as_template(page)["auto"] == {}


def test_clean_env_and_facts():
    env = ha.clean_env(ENV)
    assert "secret" not in env and "unknown" not in env["domain"] and env["workstations"] == {"Windows 11 Pro": 12, "Windows 10 Pro": 3}
    assert ha.clean_env("x") is None and ha.clean_env({})["dcs"] == []
    assert ha._public("10.0.0.1") == "" and ha._public("testclient") == "" and ha._public("81.218.1.1") == "81.218.1.1"
    assert ha._cidr("10.0.0.10", "255.255.255.0") == "10.0.0.0/24"


@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            ids = select(Company.id).where(Company.name.like(PREFIX + "%"))
            await db.execute(delete(Employee).where(Employee.company_id.in_(ids)))
            await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            c = Company(name=PREFIX + " co", slug=PREFIX + "-co")
            db.add(c)
            tokens = {}
            for n, perms in (("write", {"portfolio.ad": "write", "portfolio.home": "write"}), ("read", {"portfolio.home": "read"})):
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            await db.commit()
            return str(c.id), tokens
    try:
        app_client.portal.call(cleanup)
        cid, tokens = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, cid, tokens
    app_client.portal.call(cleanup)


def test_ad_push_fills_home(ctx):
    import redis
    from app.core.config import settings
    from app.models.ad_sync import AdSyncSource
    client, cid, h = ctx
    token = client.post(f"/api/ad-sync/company/{cid}/token", headers=h["write"]).json()["token"]
    redis.from_url(settings.REDIS_URL).delete(f"ad:push:{cid}")
    user = {"guid": "11111111-1111-1111-1111-111111111111", "sam": "dana", "given_name": "דנה", "surname": "לוי", "enabled": True}
    r = client.post("/api/integrations/ad/sync", headers={"Authorization": f"Bearer {token}"},
                    json={"version": "1.1", "host": "DC01", "domain": "corp.local", "users": [user], "environment": ENV})
    assert r.status_code == 200 and r.json()["want_environment"] is False
    st = client.get(f"/api/ad-sync/company/{cid}", headers=h["write"]).json()
    assert st["environment"]["domain"]["netbios"] == "CORP" and st["environment_at"]
    page = client.get(f"/api/portfolio-home/{cid}", headers=h["write"]).json()["data"]
    f = _fields(page)
    assert f[("מיקום שירותים", "דומיין")]["value"] == "corp.local"
    assert f[("רשת ואינטרנט", "רשת פנימית")]["value"] == "10.0.0.0/24" and f[("רשת ואינטרנט", "Default Gateway")]["value"] == "10.0.0.1"
    assert f[("רשת ואינטרנט", "שרתי DNS")]["value"] == "10.0.0.10, 8.8.8.8" and f[("רשת ואינטרנט", "DHCP")]["value"] == "dc01.corp.local"
    assert f[(ha.AD, "רמת תפקוד")]["value"] == "Windows Server 2016" and "PDC" in f[(ha.AD, "בקרי תחום")]["value"]
    assert f[(ha.AD, "תחנות עבודה")]["value"] == "Windows 11 Pro: 12\nWindows 10 Pro: 3" and "מושבת" in f[(ha.AD, "שרתים")]["value"]
    assert f[(ha.AD, "מדיניות סיסמאות")]["value"].startswith("אורך מינימלי 8") and f[(ha.AD, "משתמשים פעילים")]["value"] == "1"
    assert ("רשת ואינטרנט", "כתובת IP חיצונית") in f and f[("רשת ואינטרנט", "כתובת IP חיצונית")]["value"] == ""   # testclient is no public IP

    # «בקשת מידע מחדש»: the next push is asked for the environment
    client.post(f"/api/ad-sync/company/{cid}/environment/refresh", headers=h["write"])
    redis.from_url(settings.REDIS_URL).delete(f"ad:push:{cid}")
    r = client.post("/api/integrations/ad/sync", headers={"Authorization": f"Bearer {token}"}, json={"domain": "corp.local", "users": [user]})
    assert r.json()["want_environment"] is True

    # the button: a public IP (as from a real push) fills the empty field; a read-only user may not run it
    async def set_ip():
        async with AsyncSessionLocal() as db:
            (await db.get(AdSyncSource, __import__("uuid").UUID(cid))).last_ip = "81.218.1.1"
            await db.commit()
    client.portal.call(set_ip)
    assert client.post(f"/api/portfolio-home/{cid}/autofill", headers=h["read"]).status_code == 403
    r = client.post(f"/api/portfolio-home/{cid}/autofill", headers=h["write"]).json()
    assert r["sources"] == ["ad"] and r["filled"] >= 1
    assert _fields(r["data"])[("רשת ואינטרנט", "כתובת IP חיצונית")]["value"] == "81.218.1.1"


def test_m365_facts_of_several_accounts(ctx):
    """A company with two Microsoft 365 accounts (owner 2026-10-30): the page takes data from ALL of them."""
    from app.models.m365 import M365Sku, M365Tenant
    client, cid, h = ctx

    async def go():
        async with AsyncSessionLocal() as db:
            c = await db.get(Company, __import__("uuid").UUID(cid))
            ts = []
            for n, (name, dom, users, renewal) in enumerate([("חברת האם", "corp.co.il", 7, "2099-03-01"), ("חברת הבת", "sub.co.il", 5, "2099-01-15")]):
                t = M365Tenant(company_id=c.id, tenant_id=f"00000000-0000-0000-0000-00000000000{n}", mode="multi", display_name=name, label=name,
                               default_domain=dom, domains=[dom, dom.split(".")[0] + ".onmicrosoft.com"], status="ok", summary={"enabled": users, "next_renewal": renewal},
                               security={"security_defaults": True}, organization=ha.clean_org({"street": "הברזל 1", "city": "תל אביב"} if n == 0 else {"businessPhones": ["03-7654321"]}))
                db.add(t)
                await db.flush()
                db.add(M365Sku(tenant_ref=t.id, sku_id=f"s{n}", part_number="O365_BUSINESS_PREMIUM", name="Business Standard", enabled_units=10, consumed_units=users))
                ts.append(t)
            facts = {(a, b): v for a, b, _t, v in await ha.facts_m365(db, c.id)}
            for t in ts:
                await db.delete(t)
            await db.commit()
            return facts
    f = client.portal.call(go)
    assert f[("מיקום שירותים", "דומיין")] == "corp.co.il, sub.co.il"                       # the domains of both
    assert f[(ha.M365, "משתמשים פעילים")] == "12" and f[(ha.M365, "חידוש קרוב")] == "2099-01-15"       # users summed, the nearest renewal
    assert f[("מידע כללי", "כתובת")] == "הברזל 1, תל אביב" and f[("מידע כללי", "טלפון")] == "03-7654321"   # the first account that has it
    assert "חברת האם — Business Standard: 7/10" in f[(ha.M365, "רישיונות")] and "חברת הבת — Business Standard: 5/10" in f[(ha.M365, "רישיונות")]
    assert f[(ha.M365, "שם הארגון")] == "חברת האם, חברת הבת"


def test_m365_facts(ctx):
    from app.models.m365 import M365Sku, M365Tenant
    client, cid, h = ctx

    async def go():
        async with AsyncSessionLocal() as db:
            c = await db.get(Company, __import__("uuid").UUID(cid))
            t = M365Tenant(company_id=c.id, tenant_id="00000000-0000-0000-0000-0000000000aa", mode="multi", display_name="חברה בע\"מ",
                           default_domain="corp.co.il", domains=["corp.co.il", "corp.onmicrosoft.com", "corp.mail.onmicrosoft.com"],
                           status="ok", last_sync_at=datetime.now(timezone.utc), summary={"enabled": 7},
                           security={"security_defaults": True},
                           organization=ha.clean_org({"street": "הברזל 1", "city": "תל אביב", "postalCode": "6971001", "countryLetterCode": "IL",
                                                      "businessPhones": ["03-1234567"], "onPremisesSyncEnabled": True,
                                                      "onPremisesLastSyncDateTime": "2026-10-08T05:00:00Z"}))
            db.add(t)
            await db.flush()
            db.add(M365Sku(tenant_ref=t.id, sku_id="s1", part_number="O365_BUSINESS_PREMIUM", name="Microsoft 365 Business Standard",
                           enabled_units=10, consumed_units=7))
            res = await ha.run(db, c, ("m365",))
            await db.commit()
            page = ph.normalize(c.portfolio_data)
            await db.delete(t)
            await db.commit()
            return res, page
    res, page = client.portal.call(go)
    f = _fields(page)
    assert res["sources"] == ["m365"]
    assert f[("מיקום שירותים", "דומיין")]["value"] == "corp.co.il, corp.local"      # both sources, Microsoft 365 first
    assert f[("מיקום שירותים", "דואר")]["value"] == "Microsoft 365 (Exchange Online)"
    assert f[("מידע כללי", "כתובת")]["value"] == "הברזל 1, תל אביב 6971001" and f[("מידע כללי", "טלפון")]["value"] == "03-1234567"
    assert f[(ha.M365, "רישיונות")]["value"] == "Microsoft 365 Business Standard: 7/10" and f[(ha.M365, "אבטחה")]["value"] == "Security defaults פעיל"
    assert f[(ha.M365, "סנכרון מ-AD מקומי")]["value"] == "כן (אחרון 08/10/2026)" and f[("שירותים בשימוש", "Microsoft 365")]["value"] == "כן"
