"""
Microsoft 365 of the customers (services/m365/*, routers/m365.py, docs/m365/README.md):
the read-only Graph client, dates / phones / licenses, a demo tenant synced into the copy and the employees,
the screens and reports, the admin-consent round trip, and the Priority push with a fake Priority client
(nothing is sent to a real Priority or to Microsoft). Temporary companies / users: m365test*.
"""
import asyncio
import io
import json

import openpyxl
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.employee import Employee
from app.models.m365 import M365Settings, M365Tenant
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.m365 import graph as g
from app.services.m365 import priority_push as pp
from app.services.m365 import skus
from app.services.m365.employees_sync import il_phone
from app.services.m365.sync import ts

PREFIX = "m365test"


# ---------- units ----------

def test_graph_is_read_only():
    c = g.GraphClient("11111111-2222-3333-4444-555555555555", "cid", "secret")
    with pytest.raises(g.ReadOnlyViolation):
        asyncio.run(c.request("PATCH", "/v1.0/users/x"))
    with pytest.raises(g.ReadOnlyViolation):
        asyncio.run(c._send("DELETE", "/v1.0/users/x"))
    with pytest.raises(g.ReadOnlyViolation):
        g.clean_path("https://evil.example.com/v1.0/users")
    with pytest.raises(g.ReadOnlyViolation):
        g.clean_path("/v1.0/../admin")
    assert g.clean_path("https://graph.microsoft.com/v1.0/users?$skiptoken=x") == "/v1.0/users?$skiptoken=x"
    with pytest.raises(g.GraphError):
        g.GraphClient("not a tenant!", "cid", "secret")


def test_helpers():
    import base64
    payload = base64.urlsafe_b64encode(json.dumps({"roles": ["User.Read.All", "AuditLog.Read.All"]}).encode()).decode().rstrip("=")
    assert g.token_roles(f"h.{payload}.s") == ["AuditLog.Read.All", "User.Read.All"]
    assert ts("2024-05-01T10:11:12.1234567Z").microsecond == 123456 and ts("0001-01-01T00:00:00Z") is None
    assert il_phone("+972 50 123 4567") == "050-1234567" and il_phone("03 555 1234") == "03-5551234" and il_phone("+1 212 555") == "+1 212 555"
    assert skus.name_of("SPB") == "Microsoft 365 Business Premium" and skus.name_of("SOME_NEW_SKU") == "Some New Sku"
    assert skus.is_free("FLOW_FREE") and not skus.is_free("SPB")
    assert g.AADSTS["AADSTS700016"][1] == "revoked"


# ---------- API with a demo tenant ----------

class FakePriority:
    """Records writes; serves one customer with contacts. is_mock=False so the code takes the real paths."""
    is_mock = False
    base_url = "fake"

    def __init__(self, contacts):
        self.contacts = contacts
        self.calls = []

    def get_customer(self, custname):
        return {"custname": custname, "custdes": "לקוח בדיקה", "status": "פעיל"} if custname == "C900" else None

    def _request(self, method, path, params=None, body=None, **kw):
        assert method == "GET"
        return {"value": [dict(c) for c in self.contacts]}

    @staticmethod
    def _quote_literal(v):
        return "'" + v + "'"

    def create_company_contact(self, custname, fields):
        self.calls.append(("POST", custname, dict(fields)))
        self.contacts.append({**fields, "FIRM": "לקוח בדיקה"})

    def update_company_contact(self, custname, key, fields):
        self.calls.append(("PATCH", custname, dict(key), dict(fields)))

    def invalidate_contacts_cache(self):
        pass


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
            row = await db.get(M365Settings, 1)
            saved = None if row is None else {c.name: getattr(row, c.name) for c in M365Settings.__table__.columns}
            c1 = Company(name=PREFIX + " אחת", slug=PREFIX + "-1", portfolio_data={"version": 2, "sections": [
                {"title": "מידע כללי", "fields": [{"label": "מספר לקוח ב-Priority", "value": "c900", "type": "priority"}]}]})
            c2 = Company(name=PREFIX + " שתיים", slug=PREFIX + "-2")
            db.add_all([c1, c2])
            groups = {"creator": None, "viewer": {"m365.view": "read"}, "none": {"tickets.submit": "write"},
                      "admin": {"m365.view": "read", "m365.settings": "write", "m365.priority": "write", "portfolio.home": "read", "portfolio.m365": "read"},
                      "tab": {"portfolio.m365": "read"}}
            tokens = {}
            for n, perms in groups.items():
                gr = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms or {}), is_superuser=perms is None)
                db.add(gr)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=gr.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            await db.commit()
            return tokens, str(c1.id), str(c2.id), saved

    async def restore(saved):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(M365Settings))
            if saved:
                await db.execute(M365Settings.__table__.insert().values(**saved))
            await db.commit()

    try:
        app_client.portal.call(cleanup)
        tokens, c1, c2, saved = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, tokens, c1, c2
    app_client.portal.call(cleanup)
    app_client.portal.call(restore, saved)


def test_demo_tenant_sync_and_screens(ctx):
    client, h, c1, c2 = ctx
    assert client.post("/api/m365/connect/demo", headers=h["admin"], json={"company_id": c1}).status_code == 403   # Creator only
    r = client.post("/api/m365/connect/demo", headers=h["creator"], json={"company_id": c1})
    assert r.status_code == 200, r.text
    t = r.json()["tenant"]
    s = t["summary"]
    assert t["status"] == "ok" and t["mode"] == "demo" and t["display_name"].startswith("חברת הדגמה")
    assert s["people"] == 23 and s["shared"] == 1 and s["rooms"] == 1 and s["guests"] == 1
    assert s["mfa_missing"] > 0 and s["admins"] == 3 and s["expiring_30"] == 3 and s["licenses_free"] == 7
    # employees: licensed people only, the blocked ones terminated, own fields added
    async def emps():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(Employee).where(Employee.company_id == c1))).scalars().all()
            comp = await db.get(Company, c1)
            return rows, comp.employee_settings
    rows, settings = client.portal.call(emps)
    # the 2 users blocked before the first import never become employees
    assert len(rows) == 21 and all(e.source == "m365" and e.external_id for e in rows) and not any(e.terminated_date for e in rows)
    labels = {f["label"]: f["key"] for f in settings["fields"]}
    assert "מחלקה" in labels and "מנהל/ת" in labels
    assert any(e.extra_data.get(labels["מחלקה"]) for e in rows)
    assert all(not e.mobile_phone or e.mobile_phone.startswith("05") for e in rows)
    # a second sync changes nothing
    tid = t["id"]
    assert client.post(f"/api/m365/tenants/{tid}/sync", headers=h["admin"]).json()["status"] in ("ok", "partial")
    rows2, _ = client.portal.call(emps)
    assert len(rows2) == 21
    # blocked in M365 → terminated on the portal; back → restored
    async def block(enabled: bool):
        from app.models.m365 import M365User
        from app.services.m365 import employees_sync
        async with AsyncSessionLocal() as db:
            t = await db.get(M365Tenant, tid)
            u = (await db.execute(select(M365User).where(M365User.tenant_ref == tid, M365User.upn.like("dana@%")))).scalars().first()
            u.enabled = enabled
            counts = await employees_sync.sync_company(db, t, {})
            await db.commit()
            return counts
    assert client.portal.call(block, False)["terminated"] == 1
    assert client.portal.call(block, True)["restored"] == 1
    # screens
    assert client.get("/api/m365/overview", headers=h["none"]).status_code == 403
    ov = client.get("/api/m365/overview", headers=h["viewer"]).json()
    assert ov["totals"]["tenants"] >= 1 and any(x["company_id"] == c1 for x in ov["tenants"])
    assert any(a["company_id"] == c1 for a in ov["admins_no_mfa"]) and any(e["company_id"] == c1 for e in ov["expiring"])
    users = client.get(f"/api/m365/users?tenant={tid}", headers=h["viewer"]).json()
    assert len(users) == 27 and any(u["kind"] == "shared" for u in users)
    u0 = next(u for u in users if u["kind"] == "person" and u["licenses"])
    assert u0["licenses"][0]["name"] and u0["mfa_status"] in ("protected", "registered", "missing") and u0["last_seen"]
    lic = client.get(f"/api/m365/licenses?tenant={tid}", headers=h["viewer"]).json()
    spb = next(x for x in lic if x["part_number"] == "SPB")
    assert spb["enabled"] == 22 and spb["used"] == 18 and len(spb["subscriptions"]) == 2 and spb["days"] <= 17
    sec = client.get(f"/api/m365/security?tenant={tid}", headers=h["viewer"]).json()[0]
    assert sec["security"]["security_defaults"] is False and len(sec["admins"]) == 3
    by = client.get(f"/api/m365/tenants/by-company/{c1}", headers=h["viewer"]).json()
    assert by["custname"] == "C900" and by["tenant"]["id"] == tid
    # reports
    cat = client.get("/api/m365/reports", headers=h["viewer"]).json()
    assert {"users", "mfa", "licenses", "renewals", "inactive", "admins", "mailboxes"} <= {c["key"] for c in cat}
    for k in [c["key"] for c in cat]:
        rep = client.get(f"/api/m365/reports/{k}?tenant={tid}", headers=h["viewer"])
        assert rep.status_code == 200, (k, rep.text)
    assert client.get(f"/api/m365/reports/renewals?tenant={tid}", headers=h["viewer"]).json()["rows"][0]["days"] <= 10
    x = client.get(f"/api/m365/reports/users/export?fmt=xlsx&tenant={tid}", headers=h["viewer"])
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert wb.active.sheet_view.rightToLeft and wb.active["A1"].value == "כל המשתמשים"
    # the home page tile
    home = client.get(f"/api/portfolio-home/{c1}", headers=h["admin"]).json()
    assert home["m365"]["connected"] and home["m365"]["people"] == 23
    # «תיק לקוח» → Microsoft 365 with portfolio.m365 only: one company's tenant, never all tenants or the module's screens
    assert client.get(f"/api/m365/tenants/by-company/{c1}", headers=h["tab"]).status_code == 200
    for path in (f"/api/m365/users?tenant={tid}", f"/api/m365/licenses?tenant={tid}", f"/api/m365/security?tenant={tid}",
                 f"/api/m365/reports/users?tenant={tid}", f"/api/m365/tenants/{tid}/runs"):
        assert client.get(path, headers=h["tab"]).status_code == 200, path
    for path in ("/api/m365/users", "/api/m365/users?tenant=0", "/api/m365/licenses", "/api/m365/reports/users", "/api/m365/overview",
                 "/api/m365/tenants", "/api/m365/settings"):
        assert client.get(path, headers=h["tab"]).status_code == 403, path
    assert client.post(f"/api/m365/tenants/{tid}/sync", headers=h["tab"]).status_code == 403          # read only


def test_consent_round_trip(ctx, monkeypatch):
    client, h, c1, c2 = ctx
    from app.routers import m365 as router
    r = client.post("/api/m365/connect/start", headers=h["admin"], json={"company_id": c2})
    assert r.status_code == 409          # the portal app is not set up yet
    body = {"enabled": True, "client_id": "11111111-2222-3333-4444-555555555555", "client_secret": "s3cret",
            "options": {"redirect_base": "https://portal.example.com:4444", "sync_hour": 3}}
    assert client.put("/api/m365/settings", headers=h["viewer"], json=body).status_code == 403
    st = client.put("/api/m365/settings", headers=h["admin"], json=body).json()
    assert st["secret_set"] and "client_secret" not in st and st["redirect_uri"] == "https://portal.example.com:4444/m365/consent"
    assert len(st["permissions"]) == 7 and st["options"]["priority_fields"][0]["field"] == "NAME"
    r = client.post("/api/m365/connect/start", headers=h["admin"], json={"company_id": c2}).json()
    assert r["url"].startswith("https://login.microsoftonline.com/organizations/v2.0/adminconsent?client_id=11111111")
    state = r["url"].split("state=")[1]
    # someone else / a wrong state cannot finish it
    assert client.post("/api/m365/connect/finish", headers=h["creator"], json={"state": state, "tenant": "x"}).status_code == 400
    assert client.post("/api/m365/connect/finish", headers=h["admin"], json={"state": "nope"}).status_code == 400
    r = client.post("/api/m365/connect/start", headers=h["admin"], json={"company_id": c2}).json()
    st2 = r["url"].split("state=")[1]
    res = client.post("/api/m365/connect/finish", headers=h["admin"], json={"state": st2, "error": "access_denied"})
    assert res.status_code == 400 and "בוטל" in res.json()["detail"]

    async def fake_probe(db, tenant, attempts=1):
        tenant.status, tenant.display_name = "ok", "Contoso"
    monkeypatch.setattr(router, "_probe", fake_probe)
    monkeypatch.setattr(router, "_queue_sync", lambda tid: False)
    r = client.post("/api/m365/connect/start", headers=h["admin"], json={"company_id": c2}).json()
    st3 = r["url"].split("state=")[1]
    tenant_id = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    res = client.post("/api/m365/connect/finish", headers=h["admin"], json={"state": st3, "tenant": tenant_id, "admin_consent": "True"})
    assert res.status_code == 200, res.text
    assert res.json()["tenant"]["mode"] == "multi" and res.json()["tenant"]["display_name"] == "Contoso"
    assert client.post("/api/m365/connect/finish", headers=h["admin"], json={"state": st3, "tenant": tenant_id, "admin_consent": "True"}).status_code == 400  # used once
    tid = res.json()["tenant"]["id"]
    assert client.delete(f"/api/m365/tenants/{tid}", headers=h["admin"]).json()["ok"]


def test_priority_plan_push_and_auto_deactivate(ctx, monkeypatch):
    client, h, c1, c2 = ctx
    users = client.get("/api/m365/users", headers=h["viewer"]).json()
    mine = [u for u in users if u["company_id"] == c1 and u["kind"] == "person" and u["enabled"]]
    first, left = mine[0], mine[1]

    async def leave():               # «left» is blocked in M365 → its employee is terminated
        from app.models.m365 import M365User
        from app.services.m365 import employees_sync
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == c1))).scalars().first()
            u = (await db.execute(select(M365User).where(M365User.object_id == left["object_id"]))).scalars().first()
            u.enabled = False
            await employees_sync.sync_company(db, t, {})
            await db.commit()
    client.portal.call(leave)
    fake = FakePriority([
        {"NAME": "שם ישן", "FIRM": "לקוח בדיקה", "EMAIL": first["mail"].upper(), "CELLPHONE": "", "INACTIVE": ""},
        {"NAME": left["name"], "FIRM": "לקוח בדיקה", "EMAIL": left["mail"], "INACTIVE": ""},
        {"NAME": "איש קשר ותיק", "FIRM": "לקוח בדיקה", "EMAIL": "old@other.co", "INACTIVE": ""},
    ])

    async def fake_client(db):
        return fake
    monkeypatch.setattr(pp, "priority_client", fake_client)
    assert client.get(f"/api/m365/priority/{c1}/plan", headers=h["none"]).status_code == 403
    plan = client.get(f"/api/m365/priority/{c1}/plan", headers=h["admin"]).json()
    assert plan["custname"] == "C900" and plan["customer"]["custdes"] == "לקוח בדיקה" and plan["demo"] is True
    rows = {r["email"]: r for r in plan["rows"]}
    upd = rows[first["mail"].lower()]
    assert upd["action"] == "update" and upd["match"] == "email" and any(c["field"] == "NAME" and c["old"] == "שם ישן" for c in upd["changes"])
    assert rows[left["mail"].lower()]["action"] == "deactivate"
    assert plan["counts"]["create"] == 19 and plan["only_in_priority"][0]["EMAIL"] == "old@other.co"
    # a demo tenant never goes to a real Priority
    r = client.post(f"/api/m365/priority/{c1}/push", headers=h["admin"], json={"employee_ids": [upd["employee_id"]]})
    assert r.status_code == 409 and "הדגמה" in r.json()["detail"]

    async def as_real():
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == c1))).scalars().first()
            t.mode = "own"
            await db.commit()
    client.portal.call(as_real)
    assert client.post(f"/api/m365/priority/{c1}/push", headers=h["viewer"], json={"employee_ids": [upd["employee_id"]]}).status_code == 403
    create_id = next(r["employee_id"] for r in plan["rows"] if r["action"] == "create")
    r = client.post(f"/api/m365/priority/{c1}/push", headers=h["admin"], json={"employee_ids": [upd["employee_id"], create_id]})
    assert r.status_code == 200, r.text
    assert r.json()["counts"] == {"create": 1, "update": 1, "deactivate": 0, "error": 0}
    kinds = [c[0] for c in fake.calls]
    assert kinds.count("POST") == 1 and kinds.count("PATCH") == 1
    patch = next(c for c in fake.calls if c[0] == "PATCH")
    assert patch[2] == {"NAME": "שם ישן", "FIRM": "לקוח בדיקה"} and "EPIL_SITEPASS" not in patch[3]
    post = next(c for c in fake.calls if c[0] == "POST")
    assert set(post[2]) <= set(pp.PRIORITY_FIELDS) and post[2]["NAME"]
    assert len(client.get(f"/api/m365/priority/{c1}/runs", headers=h["admin"]).json()) == 1

    # nightly: the employee who left is deactivated without an approval (matched by e-mail, from M365)
    async def auto():
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == c1))).scalars().first()
            return await pp.auto_deactivate(db, t, fake, {"priority_fields": None})
    run = client.portal.call(auto)
    assert run is not None and run.counts["deactivate"] >= 1
    deact = [c for c in fake.calls if c[0] == "PATCH" and c[3] == {"INACTIVE": "Y"}]
    assert any(c[2]["NAME"] == left["name"] for c in deact)
