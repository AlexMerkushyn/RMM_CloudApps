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

    def rename_contact(self, key, name):
        self.calls.append(("RENAME", dict(key), name))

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
            if row is not None:                 # the tests start from an unconfigured app; the owner's settings come back after
                await db.delete(row)
                await db.flush()
            c1 = Company(name=PREFIX + " אחת", slug=PREFIX + "-1", portfolio_data={"version": 2, "sections": [
                {"title": "מידע כללי", "fields": [{"label": "מספר לקוח ב-Priority", "value": "c900", "type": "priority"}]}]})
            c2 = Company(name=PREFIX + " שתיים", slug=PREFIX + "-2")
            db.add_all([c1, c2])
            groups = {"creator": None, "viewer": {"m365.view": "read"}, "none": {"documents": "read"},
                      "admin": {"m365.view": "read", "m365.settings": "write", "m365.priority": "write", "portfolio.home": "read", "portfolio.m365": "read",
                                "portfolio.employee_approve": "write", "portfolio.employees": "read"},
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
    assert "מחלקה" in labels and "שם המנהל" in labels                         # the Priority column name (MANAGERNAME)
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
    # «ייצוא ל-Excel» of «משתמשים» (owner 2026-11-26): exactly the rows on the screen
    some = [u for u in users if u["kind"] == "person"][:3]
    x = client.post(f"/api/m365/users/export?fmt=xlsx&tenant={tid}", headers=h["tab"], json={"ids": [u["id"] for u in some] + [-1]})
    assert x.status_code == 200, x.text
    ws = openpyxl.load_workbook(io.BytesIO(x.content)).active
    assert ws["A1"].value == "משתמשי Microsoft 365" and ws.sheet_view.rightToLeft
    upns = {c.value for c in ws["C"][4:]}
    assert upns == {u["upn"] for u in some}
    csv_all = client.post(f"/api/m365/users/export?fmt=csv&tenant={tid}", headers=h["viewer"], json={})
    assert csv_all.status_code == 200 and csv_all.content.decode("utf-8-sig").count("\n") == 1 + len(users)
    assert client.post("/api/m365/users/export", headers=h["tab"], json={"ids": []}).status_code == 403      # never all tenants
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
    assert len(st["permissions"]) == 14 and "priority_fields" not in st["options"]       # the old push mapping is gone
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

    granted = ["User.Read.All", "Directory.Read.All"]

    async def fake_probe(db, tenant, attempts=1):
        tenant.status, tenant.display_name, tenant.granted_roles = "ok", "Contoso", list(granted)
    monkeypatch.setattr(router, "_probe", fake_probe)
    monkeypatch.setattr(router.asyncio, "sleep", lambda s: __import__("asyncio").sleep(0))
    monkeypatch.setattr(router, "_queue_sync", lambda tid: False)
    r = client.post("/api/m365/connect/start", headers=h["admin"], json={"company_id": c2}).json()
    st3 = r["url"].split("state=")[1]
    tenant_id = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    res = client.post("/api/m365/connect/finish", headers=h["admin"], json={"state": st3, "tenant": tenant_id, "admin_consent": "True"})
    assert res.status_code == 200, res.text
    assert res.json()["tenant"]["mode"] == "multi" and res.json()["tenant"]["display_name"] == "Contoso"
    assert client.post("/api/m365/connect/finish", headers=h["admin"], json={"state": st3, "tenant": tenant_id, "admin_consent": "True"}).status_code == 400  # used once
    tid = res.json()["tenant"]["id"]
    assert res.json()["refreshed"] is False and len(res.json()["tenant"]["missing_permissions"]) == 12
    # the company name opens the customer's admin center: partner access (GDAP) by default, or a plain sign-in
    assert res.json()["tenant"]["admin_url"] == f"https://admin.microsoft.com/Partner/BeginClientSession.aspx?CTID={tenant_id}&CSDEST=o365admincenter"
    client.put("/api/m365/settings", headers=h["admin"], json={**body, "client_secret": None, "options": {**body["options"], "admin_link": "direct"}})
    assert client.get(f"/api/m365/tenants/by-company/{c2}", headers=h["admin"]).json()["tenant"]["admin_url"] == "https://admin.microsoft.com/"
    client.put("/api/m365/settings", headers=h["admin"], json={**body, "client_secret": None, "options": {**body["options"], "admin_link": "partner"}})
    # «עדכון הרשאות»: the same tenant consents again after the app got new permissions — same row, data kept, the new roles reported
    async def mark():
        async with AsyncSessionLocal() as db:
            t = await db.get(M365Tenant, tid)
            t.summary = {"users": 7}
            await db.commit()
    client.portal.call(mark)
    granted[:] = [n for n, _ in __import__("app.services.m365.graph", fromlist=["PERMISSIONS"]).PERMISSIONS]
    st4 = client.post("/api/m365/connect/start", headers=h["admin"], json={"company_id": c2}).json()["url"].split("state=")[1]
    res = client.post("/api/m365/connect/finish", headers=h["admin"], json={"state": st4, "tenant": tenant_id, "admin_consent": "True"})
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["refreshed"] is True and out["tenant"]["id"] == tid and out["tenant"]["summary"] == {"users": 7}
    assert "SecurityEvents.Read.All" in out["added"] and "User.Read.All" not in out["added"] and out["tenant"]["missing_permissions"] == []
    assert client.delete(f"/api/m365/tenants/{tid}", headers=h["admin"]).json()["ok"]


class FakePort:
    """The Priority of the employees ↔ Priority sync (services/priority_sync/port.Port) in memory: customer C900."""
    mock = False

    def __init__(self, contacts):
        self.contacts = contacts
        self.calls = []

    def customer(self, custname):
        return {"CUSTNAME": custname} if custname == "C900" else None

    def read(self, custname):
        return [dict(c) for c in self.contacts] if custname == "C900" else []

    def read_many(self, custnames):
        return {c: self.read(c) for c in custnames if c == "C900"}

    def create(self, custname, fields):
        self.calls.append(("POST", custname, dict(fields)))
        rec = {**fields, "FIRM": "לקוח בדיקה", "INACTIVE": ""}
        self.contacts.append(rec)
        return dict(rec)

    def update(self, custname, key, fields):
        self.calls.append(("PATCH", custname, dict(key), dict(fields)))
        c = next(c for c in self.contacts if c["NAME"] == key["NAME"] and c["FIRM"] == key["FIRM"])
        c.update(fields)

    def delete(self, custname, key):
        raise AssertionError("never deletes here")

    def done(self):
        pass


def test_priority_plan_push_and_auto_deactivate(ctx, monkeypatch):
    """M365 → «עובדים» at once, → Priority only after an approval, through the one writer (the employees ↔ Priority sync)."""
    client, h, c1, c2 = ctx
    users = client.get("/api/m365/users", headers=h["viewer"]).json()
    mine = [u for u in users if u["company_id"] == c1 and u["kind"] == "person" and u["enabled"]]
    first, left = mine[0], mine[1]

    async def leave():               # «left» is blocked in M365 → its employee is terminated (status waits: no auto option)
        from app.models.m365 import M365User
        from app.services.m365 import employees_sync
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == c1))).scalars().first()
            u = (await db.execute(select(M365User).where(M365User.object_id == left["object_id"]))).scalars().first()
            u.enabled = False
            await employees_sync.sync_company(db, t, {})
            await db.commit()
    client.portal.call(leave)
    fake = FakePort([
        {"NAME": "שם ישן", "FIRM": "לקוח בדיקה", "EMAIL": first["mail"].upper(), "CELLPHONE": "", "INACTIVE": ""},
        {"NAME": left["name"], "FIRM": "לקוח בדיקה", "EMAIL": left["mail"], "INACTIVE": ""},
        {"NAME": "איש קשר ותיק", "FIRM": "לקוח בדיקה", "EMAIL": "old@other.co", "INACTIVE": ""},
    ])
    from app.services.priority_sync import port as port_mod

    async def factory(_db):
        return fake
    monkeypatch.setattr(port_mod, "port_for", factory)
    from app.routers import priority_sync as ps_router
    monkeypatch.setattr(ps_router, "port_for", factory)

    async def emps():
        async with AsyncSessionLocal() as db:
            return {e.email: e for e in (await db.execute(select(Employee).where(Employee.company_id == c1))).scalars().all()}
    # every M365 employee waits; the fields are the Priority-linked ones
    e0 = client.portal.call(emps)
    assert all(e.source == "m365" and e.m365_pending and e.m365_pending.get("new") for e in e0.values())
    lst = client.get(f"/api/companies/{c1}/employees/", headers=h["admin"])
    if lst.status_code == 200:
        assert all(x["m365_pending"] for x in lst.json())

    approval = f"/api/priority-sync/company/{c1}/approval?source=m365"
    assert client.get(approval, headers=h["none"]).status_code == 403
    plan = client.get(approval, headers=h["admin"]).json()
    assert plan.get("custname") == "C900", plan
    rows = {r["email"]: r for r in plan["rows"]}
    upd = rows[first["mail"].lower()]
    # a contact with the same e-mail is NOT linked by itself (owner 2026-10-19): the plan says a suggestion waits
    assert upd["action"] == "skipped" and "דומה" in " ".join(upd["warnings"]), upd
    assert plan["counts"]["create"] == 19 and not fake.calls                    # a plan writes nothing
    # a demo tenant never goes to a real Priority: approving is allowed (nothing is sent), «שליחה ל-Priority» is refused
    create_id = next(r["employee_id"] for r in plan["rows"] if r["action"] == "create")
    r = client.post(f"/api/priority-sync/company/{c1}/approve", headers=h["admin"], json={"employee_ids": [create_id]})
    assert r.status_code == 200 and r.json()["counts"] == {"approved": 1} and not fake.calls
    r = client.post(f"/api/companies/{c1}/employees/proposals/push", headers=h["admin"], json={"ids": [create_id]})
    assert r.status_code == 409 and "הדגמה" in r.json()["detail"]
    # «ביטול» on «עובדים»: back to the tab, nothing sent
    assert client.post(f"/api/companies/{c1}/employees/proposals/discard", headers=h["admin"], json={"ids": [create_id]}).json() == {"employees": 1}
    assert not next(r for r in client.get(approval, headers=h["admin"]).json()["rows"] if r["employee_id"] == create_id)["approved"]

    async def as_real():
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == c1))).scalars().first()
            t.mode = "own"
            await db.commit()
    client.portal.call(as_real)

    # the pull: nothing written; the two M365 people like contacts get suggestions
    from app.services.priority_sync import engine
    from app.services.priority_sync.settings import normalize as pnorm

    async def general_run():
        async with AsyncSessionLocal() as db:
            company = await db.get(Company, c1)
            rec = await engine.run(db, company, fake, pnorm({"enabled": True, "create_on_portal": False}), "manual", PREFIX)
            return rec.counts, [r["action"] for r in rec.rows]
    counts, acts = client.portal.call(general_run)
    assert not fake.calls and counts["suggested"] == 2, counts
    sug = {x["employee"]["id"]: x for x in client.get(f"/api/companies/{c1}/employees/suggestions", headers=h["admin"]).json()}
    assert upd["employee_id"] in sug and sug[upd["employee_id"]]["matched_by"] == "email"

    # «אישור לעובדים»: they join «עובדים» marked approved — nothing goes to Priority
    assert client.post(f"/api/priority-sync/company/{c1}/approve", headers=h["viewer"], json={"employee_ids": [create_id]}).status_code == 403
    r = client.post(f"/api/priority-sync/company/{c1}/approve", headers=h["admin"], json={"employee_ids": [upd["employee_id"], create_id]})
    assert r.status_code == 200 and r.json()["counts"] == {"approved": 2}, r.text
    assert not fake.calls
    on_list = {x["id"] for x in client.get(f"/api/companies/{c1}/employees/", headers=h["admin"]).json()}
    assert {upd["employee_id"], create_id} <= on_list
    # «שליחה ל-Priority»: the new one is created; the one with a suggestion waits for the person's decision
    r = client.post(f"/api/companies/{c1}/employees/proposals/push", headers=h["admin"], json={"ids": [upd["employee_id"], create_id]})
    assert r.status_code == 200, r.text
    assert r.json()["counts"]["create"] == 1 and not r.json()["counts"]["update"], r.json()
    assert [c[0] for c in fake.calls] == ["POST"]
    after = {r["employee_id"]: r for r in client.get(approval, headers=h["admin"]).json()["rows"]}
    assert after[create_id]["action"] == "in_employees" and after[create_id]["approved"]   # still listed on the tab, marked

    # the comparison: the names differ — Priority's is the default; merged with it, M365's name is not brought again
    sid = sug[upd["employee_id"]]["id"]
    pv = client.get(f"/api/companies/{c1}/employees/suggestions/{sid}/preview", headers=h["admin"]).json()
    name = next(f for f in pv["fields"] if f["key"] == "full_name")
    assert name["state"] == "conflict" and name["choice"] == "contact" and "בחרו" in name["explain"]
    assert client.post(f"/api/companies/{c1}/employees/suggestions/{sid}/merge", headers=h["admin"], json={"choices": {}}).status_code == 200
    e1 = {str(e.id): e for e in client.portal.call(emps).values()}
    e_upd = e1[upd["employee_id"]]
    assert e_upd.full_name == "שם ישן" and e_upd.priority_key["NAME"] == "שם ישן" and e_upd.decisions["full_name"]["m365"] == first["name"]
    assert e_upd.m365_pending is None and e1[create_id].m365_pending is None

    async def m365_again(opts=None):
        from app.services.m365 import employees_sync
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == c1))).scalars().first()
            await employees_sync.sync_company(db, t, opts or {})
            await db.commit()
    client.portal.call(m365_again)
    e2 = {str(e.id): e for e in client.portal.call(emps).values()}
    assert e2[upd["employee_id"]].full_name == "שם ישן" and "NAME" not in (e2[upd["employee_id"]].proposed or {})
    fake.calls.clear()
    client.portal.call(general_run)
    assert not [c for c in fake.calls if c[0] in ("POST", "PATCH")]            # nothing goes by itself

    # nightly: a linked employee who left M365 is deactivated without an approval (auto_deactivate) — only the status
    async def leave_first():
        from app.models.m365 import M365User
        from app.services.priority_sync import approval as appr
        async with AsyncSessionLocal() as db:
            u = (await db.execute(select(M365User).where(M365User.object_id == first["object_id"]))).scalars().first()
            u.enabled = False
            await db.commit()
        await m365_again({"auto_deactivate": True})
        async with AsyncSessionLocal() as db:
            company = await db.get(Company, c1)
            return await appr.auto_deactivate(db, company, fake, pnorm({}))
    fake.calls.clear()
    run = client.portal.call(leave_first)
    assert run is not None and run.counts["deactivate"] >= 1, run.counts
    assert any(c[0] == "PATCH" and c[3] == {"INACTIVE": "Y"} for c in fake.calls)
    assert not [c for c in fake.calls if c[0] == "POST"]                       # nothing else went
    assert len(client.get(f"/api/priority-sync/company/{c1}/approvals", headers=h["admin"]).json()) >= 1


def test_redirect_base_is_only_the_address_and_never_doubled():
    """Owner 2026-10-19 (production): «כתובת הפורטל לחזרה מ-Microsoft» held the full Redirect URI, the portal added
    /m365/consent again → Microsoft returned to /m365/consent/m365/consent, the consent never finished, no error."""
    import asyncio
    import pytest as _pt
    from app.models.m365 import M365Settings
    from app.services.m365 import store
    assert store.clean_redirect_base("https://portal.cloudapps.co.il:4444/m365/consent") == "https://portal.cloudapps.co.il:4444"
    assert store.clean_redirect_base(" https://portal.cloudapps.co.il:4444/ ") == "https://portal.cloudapps.co.il:4444"
    assert store.clean_redirect_base("") == ""
    for bad in ("http://portal.x", "https://portal.x/other", "https://portal.x/?a=1", "portal.x"):
        with _pt.raises(ValueError):
            store.clean_redirect_base(bad)

    class _Db:          # no remote access / portal URL needed: the configured address is used for a direct request
        async def execute(self, _q):
            class R:
                def scalar(self):
                    return None
            return R()
    row = M365Settings(options={"redirect_base": "https://portal.x:4444/m365/consent"})        # saved before the check
    assert asyncio.run(store.redirect_uri(_Db(), row, None)) == "https://portal.x:4444/m365/consent"
    assert asyncio.run(store.redirect_uris(_Db(), row, None))[0] == "https://portal.x:4444/m365/consent"


def test_several_accounts_of_one_company(ctx, monkeypatch):
    """A company may have several Microsoft 365 accounts (owner 2026-10-30): each its own row, name and data; the same
    tenant twice is one row; a tenant of another company is refused; the list shows all of them."""
    client, h, c1, c2 = ctx
    from app.routers import m365 as router
    body = {"enabled": True, "client_id": "11111111-2222-3333-4444-555555555555", "client_secret": "s3cret",
            "options": {"redirect_base": "https://portal.example.com:4444"}}
    assert client.put("/api/m365/settings", headers=h["admin"], json=body).status_code == 200

    async def fake_probe(db, tenant, attempts=1):
        tenant.status, tenant.display_name, tenant.granted_roles = "ok", "Tenant " + tenant.tenant_id[:2], ["User.Read.All"]
    monkeypatch.setattr(router, "_probe", fake_probe)
    monkeypatch.setattr(router, "_queue_sync", lambda tid: False)

    def connect(company, tenant):
        st = client.post("/api/m365/connect/start", headers=h["admin"], json={"company_id": company}).json()["url"].split("state=")[1]
        return client.post("/api/m365/connect/finish", headers=h["admin"], json={"state": st, "tenant": tenant, "admin_consent": "True"})

    ta, tb = "aaaaaaaa-0000-0000-0000-000000000001", "bbbbbbbb-0000-0000-0000-000000000002"
    a, b = connect(c2, ta), connect(c2, tb)
    assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
    assert a.json()["tenant"]["id"] != b.json()["tenant"]["id"] and b.json()["refreshed"] is False      # a second account, not a replacement
    again = connect(c2, ta)                                                                             # the same tenant = «עדכון הרשאות»
    assert again.json()["refreshed"] is True and again.json()["tenant"]["id"] == a.json()["tenant"]["id"]
    assert connect(c1, ta).status_code == 409                                                            # a tenant belongs to one company
    row = client.get(f"/api/m365/tenants/by-company/{c2}", headers=h["admin"]).json()
    assert [t["tenant_id"] for t in row["tenants"]] == [ta, tb] and row["tenant"]["tenant_id"] == ta
    ida, idb = a.json()["tenant"]["id"], b.json()["tenant"]["id"]
    # the account's own name: only in the portal, shown after the company's name in the lists
    assert client.put(f"/api/m365/tenants/{idb}/label", headers=h["viewer"], json={"label": "x"}).status_code == 403
    r = client.put(f"/api/m365/tenants/{idb}/label", headers=h["admin"], json={"label": "  חברת הבת "})
    assert r.status_code == 200 and r.json()["label"] == "חברת הבת"
    lst = [x for x in client.get("/api/m365/tenants", headers=h["admin"]).json() if x["company_id"] == c2][0]
    assert len(lst["tenants"]) == 2 and lst["tenants"][1]["label"] == "חברת הבת"
    # the tile on the company's «בית» sums the accounts (counts, the nearest renewal)
    async def sums():
        async with AsyncSessionLocal() as db:
            (await db.get(M365Tenant, ida)).summary = {"enabled": 7, "mfa_missing": 1, "next_renewal": "2099-03-01"}
            (await db.get(M365Tenant, idb)).summary = {"enabled": 5, "mfa_missing": 2, "next_renewal": "2099-01-15"}
            await db.commit()
    client.portal.call(sums)
    tile = client.get(f"/api/portfolio-home/{c2}", headers=h["admin"]).json()["m365"]
    assert tile["accounts"] == 2 and tile["enabled"] == 12 and tile["mfa_missing"] == 3 and tile["next_renewal"] == "2099-01-15" and tile["name"] == "2 חשבונות"
    # disconnecting one leaves the other
    assert client.delete(f"/api/m365/tenants/{ida}", headers=h["admin"]).json()["ok"]
    left = client.get(f"/api/m365/tenants/by-company/{c2}", headers=h["admin"]).json()
    assert [t["id"] for t in left["tenants"]] == [idb]
    assert client.delete(f"/api/m365/tenants/{idb}", headers=h["admin"]).json()["ok"]


def test_approved_before_priority_stay_on_employees(ctx, monkeypatch):
    """Owner's bug 2026-10-31: M365 people approved while the company had no Priority fell out of «עובדים» when Priority was
    connected, and the M365 tab could not offer them again. They now keep an «approved» mark; the old ones (no mark) are offered."""
    client, h, c1, c2 = ctx
    assert client.post("/api/m365/connect/demo", headers=h["creator"], json={"company_id": c2}).status_code == 200
    lst = lambda scope="core": client.get(f"/api/companies/{c2}/employees/?scope={scope}", headers=h["creator"]).json()   # noqa: E731
    ids = [x["id"] for x in lst("all")]
    assert len(ids) > 5 and lst() == []                                             # nothing is on «עובדים» before the approval
    r = client.post(f"/api/priority-sync/company/{c2}/approve", headers=h["creator"], json={"employee_ids": ids})
    assert r.status_code == 200 and len(lst()) == len(ids)

    async def connect_priority():
        async with AsyncSessionLocal() as db:
            c = await db.get(Company, __import__("uuid").UUID(c2))
            c.portfolio_data = {"version": 2, "sections": [{"title": "מידע כללי", "fields": [{"label": "מספר לקוח ב-Priority", "value": "c900", "type": "priority"}]}]}
            await db.commit()
    client.portal.call(connect_priority)
    fake = FakePort([{"NAME": "איש קשר ותיק", "FIRM": "לקוח בדיקה", "EMAIL": "old@other.co", "INACTIVE": ""}])
    from app.routers import priority_sync as ps_router
    from app.services.priority_sync import port as port_mod

    async def factory(_db):
        return fake
    monkeypatch.setattr(port_mod, "port_for", factory)
    monkeypatch.setattr(ps_router, "port_for", factory)
    assert len(lst()) == len(ids)                                                   # still on «עובדים», now waiting for «עדכון ב-Priority»
    plan = client.get(f"/api/priority-sync/company/{c2}/approval?source=m365", headers=h["creator"]).json()
    assert plan["counts"]["approved"] == len(ids) and all(r["approved"] for r in plan["rows"])

    # the rows of the old bug (no mark at all, not on «עובדים» with Priority): the tab offers them, approving brings them back
    async def strip():
        async with AsyncSessionLocal() as db:
            for e in (await db.execute(select(Employee).where(Employee.company_id == __import__("uuid").UUID(c2)))).scalars():
                e.m365_pending = None
            await db.commit()
    client.portal.call(strip)
    assert lst() == []
    plan = client.get(f"/api/priority-sync/company/{c2}/approval?source=m365", headers=h["creator"]).json()
    assert plan["counts"]["create"] == len(ids) and not any(r["approved"] for r in plan["rows"]), plan["counts"]
    r = client.post(f"/api/priority-sync/company/{c2}/approve", headers=h["creator"], json={"employee_ids": ids})
    assert r.status_code == 200 and r.json()["counts"]["approved"] == len(ids)
    assert len(lst()) == len(ids) and not fake.calls                                # back on «עובדים»; nothing sent to Priority
