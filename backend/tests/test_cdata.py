"""
C-Data (services/cdata/*, routers/cdata.py, docs/cdata/README.md) against a FAKE C-Data only — the real account is live and
paid: the client refuses any call without the fake transport here (conftest cdata_never_live). Customers / users
cdtest_*, C-Data account ids 9900xxx.

The server's own copy (the cdata_* tables: the saved connection, the synced customers, the logs) is set aside for the
module and put back exactly afterwards (_stash / _restore, owner's rule: tests never change real dev data) — a run that
died before its teardown is put back by the next run first.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.cdata import CdCustomer, CdSubscription
from app.models.company import Company
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.cdata import client as cdc, sanitize, store

PREFIX = "cdtest"
RESELLER = 9900001
TENANT = "11111111-2222-3333-4444-555555555555"
OCP = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
FAULT = ('<Fault xmlns="http://schemas.microsoft.com/ws/2005/05/envelope/none"><Code><Value>Sender</Value></Code>'
         '<Reason><Text xml:lang="en-US">{}</Text></Reason></Fault>')


def iso(days):
    return (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")


class FakeCData:
    """An in-memory C-Data: two customers, a tenant + two licences, invoices, a marketplace. Writes are recorded."""

    def __init__(self):
        self.calls, self.writes = [], []
        self.token = "tok-1"
        self.expire_next = False
        self.fail_write = None
        self.credit = {"HasCreditLimit": True, "Limit": 1000, "RemainingCreditLimit": 50, "Currency": "USD"}
        self.customers = [
            {"AccountId": 9900101, "CompanyName": f"{PREFIX} Alpha Ltd", "VATID": "512345678", "Domain": ["cdtest-alpha.co.il"], "AccountState": "Active",
             "Email": "a@cdtest-alpha.co.il", "City": "Haifa", "Currency": "USD", "NumericId": 7001,
             "BankDetails": {"IBAN": "IL00SECRET"}, "AccountType": "Company"},
            {"AccountId": 9900102, "CompanyName": f"{PREFIX} Beta", "Domain": ["cdtest-beta.com"], "AccountState": "Active", "Currency": "USD"},
        ]
        self.subs = {
            9900201: {"AccountId": 9900201, "CompanyAccountId": 9900101, "ParentAccountId": 9900101, "AccountState": "Active",
                      "ServiceName": "1459885_MicrosoftOrganizationtenant_55701", "ServiceDisplayName": "Microsoft Organization tenant",
                      "ProvisioningStatus": "Completed", "BillingStartDate": iso(-400),
                      "Fields": [{"Name": "MicrosoftTenantId", "Value": TENANT}, {"Name": "Primarydomainname", "Value": "alpha.onmicrosoft.com"},
                                 {"Name": "InitialPassword", "Value": "Sup3rSecret!"}, {"Name": "ValidationCode", "Value": "999"}]},
            9900202: {"AccountId": 9900202, "CompanyAccountId": 9900101, "ParentAccountId": 9900101, "AccountState": "Active",
                      "ServiceName": "1459885_NCEMicros365BusinePremiu_17469", "ServiceDisplayName": "(NCE) Microsoft 365 Business Premium",
                      "ProvisioningStatus": "Completed", "DependencyAccountId": 9900201, "BillingStartDate": iso(-300), "ContractEndDate": iso(5),
                      "PriceProtectionEndDate": iso(5), "FullRefundEndDate": iso(-290), "AdvancePeriodEndAction": "Renew",
                      "Fields": [{"Name": "Quantity", "Value": "10"}, {"Name": "BillingType", "Value": "Monthly (with 1-year commitment) - P1Y"},
                                 {"Name": "OfferId", "Value": "CFQ7TTC0LCHC:0002:Commercial"}, {"Name": "MicrosoftTenantId", "Value": TENANT},
                                 {"Name": "OcpSubscriptionId", "Value": OCP}],
                      "PriceableItems": [{"IsUDRCField": True, "PurchasePrice": 18.15, "SalesPrice": 22.0, "SuggestedRetailPrice": 22.0, "Currency": "USD",
                                          "CommitementPeriodInMonths": 12}]},
            9900203: {"AccountId": 9900203, "CompanyAccountId": 9900101, "ParentAccountId": 9900101, "AccountState": "Active",
                      "ServiceName": "1459885_NCEExchangeOnline1_1", "ServiceDisplayName": "(NCE) Exchange Online (Plan 1)",
                      "ProvisioningStatus": "Failed", "ErrorDetails": "Tenant not found", "DependencyAccountId": 9900201, "FullRefundEndDate": iso(3),
                      "PriceProtectionEndDate": iso(10),
                      "Fields": [{"Name": "Quantity", "Value": "2"}, {"Name": "OcpSubscriptionId", "Value": "ffffffff-0000-0000-0000-000000000000"}],
                      "PriceableItems": [{"IsUDRCField": True, "PurchasePrice": 3.3, "SalesPrice": 4.0, "Currency": "USD"}]},
            9900204: {"AccountId": 9900204, "CompanyAccountId": 9900101, "ParentAccountId": 9900101, "AccountState": "Active",
                      "ServiceName": "1459885_NCEMicros365BusineBasic_1", "ServiceDisplayName": "(NCE) Microsoft 365 Business Basic",
                      "ProvisioningStatus": "Completed", "DependencyAccountId": 9900201, "ContractEndDate": iso(4), "AdvancePeriodEndAction": "Renew",
                      "Fields": [{"Name": "Quantity", "Value": "3"}, {"Name": "BillingType", "Value": "Monthly (with 1-month commitment) - P1M"}],
                      "PriceableItems": [{"IsUDRCField": True, "PurchasePrice": 6.0, "SalesPrice": 7.2, "Currency": "USD", "CommitementPeriodInMonths": 1}]},
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        body = json.loads(request.content or b"{}")
        self.calls.append(method)
        if method == "GetSessionToken":
            if body.get("password") != "good-pass":
                return httpx.Response(401, text=FAULT.format("Invalid username or password"))
            return httpx.Response(200, json=self.token)
        if request.headers.get("Authenticate") != f"CCPSessionId {self.token}" or self.expire_next:
            self.expire_next = False
            return httpx.Response(401, text=FAULT.format("Session expired!"))
        if method in cdc.WRITE_METHODS:
            self.writes.append((method, body))
            if self.fail_write:
                return httpx.Response(500, text=FAULT.format(self.fail_write))
            if method == "UpdateSubscription":
                sub = self.subs[body["subscription"]["AccountId"]]
                for f in body["subscription"]["Fields"]:
                    for x in sub["Fields"]:
                        if x["Name"] == f["name"]:
                            x["Value"] = f["value"]
                if body["subscription"].get("AdvancePeriodEndAction"):
                    sub["AdvancePeriodEndAction"] = body["subscription"]["AdvancePeriodEndAction"]
            return httpx.Response(200, text="")
        r = {
            "PingPong": None, "TerminateSessionToken": None,
            "GetReseller": [{"AccountId": RESELLER, "CompanyName": "T.A test", "Currency": "USD", "BankDetails": {"IBAN": "X"}}],
            "GetCompany": [c for c in self.customers if c["AccountId"] == body.get("accountId")] or [{"AccountId": RESELLER, "CompanyName": "T.A test"}],
            "GetCompanies": self.customers,
            "GetSubscriptions": [s for s in self.subs.values() if s["CompanyAccountId"] == body.get("parentAccountId")],
            "GetSubscription": self.subs.get(body.get("accountId")),
            "GetLatestInvoices": [{"BillingInterval": "09/2026", "CompanyAccountId": 9900101, "CompanyName": f"{PREFIX} Alpha Ltd", "InvoiceNumber": "INV1",
                                   "Charges": [{"ServiceName": "(NCE) Microsoft 365 Business Premium", "Costs": 181.5, "SalesPrice": 220.0, "Currency": "USD",
                                                "UDRCValue": 10}]}],
            "GetPreviewInvoices": [{"BillingInterval": "10/2026", "CompanyAccountId": 9900101, "Charges": [{"Costs": 181.5, "SalesPrice": 220.0, "Currency": "USD"}]}],
            "GetLatestInvoicesForPeriod": [],
            "GetCreditLimit": self.credit,
            "ListCreditCheckOrdersForApproval": [],
            "GetMarketplaces": [{"Id": 991, "Name": "Default marketplace"}],
            "GetMarketplaceServiceCharges": [{"ServiceId": "1459885_NCEMicros365BusinePremiu_17469", "DisplayName": "(NCE) Microsoft 365 Business Premium",
                                              "VendorDisplayName": "Microsoft", "Status": "Active",
                                              "Charges": [{"PriceableItemId": 1, "PurchasePrice": 18.15, "SuggestedRetailPrice": 22.0, "CustomPrice": 21.0}]}],
            "GetReports": [{"Name": "Renewal Overview", "Parameters": []}],
            "GetSecurityRoles": [], "GetUsers": [],
            "GetAccountCustomActionsWithFields": [{"ActionName": "CHANGESTATUS", "ActionDisplayName": "Change status"}],
            "GetPossibleServicesForUpgrade": {"UpgradeProducts": [{"ProductName": "E3", "DisplayName": "(NCE) Microsoft 365 E3"}]},
            "ExecuteReport": {"Columns": [{"CellIndex": 0, "Name": "Company"}], "Rows": [["=cmd()"]]},
        }
        if method not in r:
            return httpx.Response(500, text=FAULT.format(f"fake: {method} not implemented"))
        return httpx.Response(200, json=r[method]) if r[method] is not None else httpx.Response(200, text="")


TABLES = ["cdata_settings", "cdata_customers", "cdata_links", "cdata_subscriptions", "cdata_invoices", "cdata_catalog", "cdata_cache",
          "cdata_operations", "cdata_requests", "cdata_alert_log", "cdata_changes", "cdata_activity"]


async def _restore():
    """the server's C-Data copy back exactly as it was (no-op when nothing is set aside)"""
    async with AsyncSessionLocal() as db:
        if not (await db.execute(text("SELECT to_regclass('cdtest_bak_cdata_settings')"))).scalar():
            return
        await db.execute(text("TRUNCATE " + ", ".join(TABLES)))                 # one statement: links reference customers
        for t in TABLES:
            await db.execute(text(f"INSERT INTO {t} SELECT * FROM cdtest_bak_{t}"))
        for t in TABLES:
            await db.execute(text(f"DROP TABLE cdtest_bak_{t}"))
        await db.commit()


async def _stash():
    """sets the server's C-Data copy aside, so the module starts from empty tables"""
    await _restore()                                                           # a run that died before its teardown
    async with AsyncSessionLocal() as db:
        for t in TABLES:
            await db.execute(text(f"CREATE TABLE cdtest_bak_{t} AS TABLE {t}"))
        await db.execute(text("TRUNCATE " + ", ".join(TABLES)))
        await db.commit()


async def _cleanup():
    """the rows of other tables this module made (the cdata_* tables are handled by _stash / _restore)"""
    async with AsyncSessionLocal() as db:
        await db.execute(text("DELETE FROM m365_skus WHERE tenant_ref IN (SELECT id FROM m365_tenants WHERE tenant_id = :t)"), {"t": TENANT})
        await db.execute(text("DELETE FROM m365_subscriptions WHERE tenant_ref IN (SELECT id FROM m365_tenants WHERE tenant_id = :t)"), {"t": TENANT})
        await db.execute(text("DELETE FROM m365_tenants WHERE tenant_id = :t"), {"t": TENANT})
        await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


async def _setup():
    async with AsyncSessionLocal() as db:
        tokens = {}
        perms = {"view": {"cdata.view": "read"}, "orders": {"cdata.view": "read", "cdata.orders": "write"},
                 "admin": {"cdata.view": "read", "cdata.settings": "write", "cdata.admin": "write"}, "tab": {"portfolio.licenses": "read"},
                 "cust": {"cdata.view": "read", "cdata.customers": "write"},
                 "none": {"tickets.submit": "write"}}
        for n, p in perms.items():
            g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(p))
            db.add(g)
            await db.flush()
            u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            await db.flush()
            tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
        creator = (await db.execute(select(UserGroup).where(UserGroup.is_superuser.is_(True)))).scalars().first()
        u = User(username=f"{PREFIX}_c", email=f"{PREFIX}_c@example.com", hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=creator.id)
        db.add(u)
        co = Company(name=f"{PREFIX} Alpha portal", slug=f"{PREFIX}-alpha")
        db.add(co)
        await db.flush()
        tokens["c"] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
        await db.commit()
        return tokens, str(co.id)


@pytest.fixture(scope="module")
def ctx(app_client, monkeypatch_module):
    fake = FakeCData()
    real = store.build_client

    def build(row, source, user_name=None, **kw):
        c = real(row, source, user_name, **kw)
        c.transport = httpx.MockTransport(fake.handler)
        return c
    monkeypatch_module.setattr(store, "build_client", build)
    # every operation e-mails the result (ops._notify) — never a real SMTP from the tests
    import app.services.domain_email_service as des
    fake.mails = []

    async def send(cfg, to, subject, body):
        fake.mails.append((to, subject))
        return True, None

    async def resolve(db):
        return object()
    monkeypatch_module.setattr(des, "send_html", send)
    monkeypatch_module.setattr(des, "resolve_any_smtp", resolve)
    try:
        app_client.portal.call(_stash)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    try:
        app_client.portal.call(_cleanup)
        tokens, company = app_client.portal.call(_setup)
        yield app_client, tokens, company, fake
    finally:
        app_client.portal.call(_restore)
        app_client.portal.call(_cleanup)


@pytest.fixture(scope="module")
def monkeypatch_module():
    with pytest.MonkeyPatch.context() as mp:
        yield mp


def test_client_lists_and_guards():
    import asyncio
    assert not (cdc.READ_METHODS & cdc.WRITE_METHODS)
    c = cdc.CdClient("https://example.test/rest", "u", "p")                 # no fake transport → refused in the tests
    with pytest.raises(cdc.CdError):
        asyncio.run(c.read("PingPong", {}))
    fake = FakeCData()
    c = cdc.CdClient("https://example.test/rest", "u", "good-pass", transport=httpx.MockTransport(fake.handler))
    with pytest.raises(cdc.WriteRefused):
        asyncio.run(c.read("TerminateAccount", {"accountId": 1}))              # a write is never «read»
    with pytest.raises(cdc.WriteRefused):
        asyncio.run(c.write("TerminateAccount", {"accountId": 1}, None))        # and never without ops.py's grant
    assert fake.writes == []
    fake.expire_next = True
    asyncio.run(c.read("PingPong", {}))                                        # a read signs in again after «Session expired»
    assert fake.calls.count("GetSessionToken") == 2
    bad = cdc.CdClient("https://example.test/rest", "u", "wrong", transport=httpx.MockTransport(fake.handler))
    with pytest.raises(cdc.CdError) as e:
        asyncio.run(bad.read("PingPong", {}))
    assert "Invalid username or password" in str(e.value)
    with pytest.raises(cdc.CdError):
        cdc.CdClient("http://plain.test", "u", "p")


def test_reconcile_combines_the_accounts_of_a_company():
    """Several Microsoft 365 accounts of one company (owner 2026-10-30): a SKU's units are summed over them."""
    from types import SimpleNamespace as N
    from app.services.cdata import reconcile as rc
    sku = lambda e, c: N(enabled_units=e, consumed_units=c)      # noqa: E731
    subs, merged = rc._combine([1, 2, 3], {1: ["a"], 2: ["b", "c"]}, {1: {"x": sku(10, 7)}, 2: {"x": sku(5, 1), "y": sku(3, 3)}})
    assert subs == ["a", "b", "c"]
    assert (merged["x"].enabled_units, merged["x"].consumed_units) == (15, 8) and (merged["y"].enabled_units, merged["y"].consumed_units) == (3, 3)


def test_reconcile_matching_rules():
    """Graph's ids never equal OcpSubscriptionId in our tenants (2026-10-22): the product and the purchase day decide"""
    from types import SimpleNamespace as N
    from app.services.cdata.reconcile import match_subscriptions, same_product
    d = datetime(2026, 2, 12, tzinfo=timezone.utc)
    cd = [N(account_id=1, ocp_id="aaa", display_name="(NCE) Exchange Online (Plan 1)", billing_start=d, quantity=88),
          N(account_id=2, ocp_id="bbb", display_name="(NCE) Exchange Online Archiving for Exchange Online", billing_start=d + timedelta(days=30), quantity=1),
          N(account_id=3, ocp_id="ccc", display_name="(NCE) Power BI Pro", billing_start=None, quantity=5),
          N(account_id=4, ocp_id="ddd", display_name="(NCE) Microsoft 365 Business Basic (no Teams)", billing_start=None, quantity=7),
          N(account_id=5, ocp_id="eee", display_name="(NCE) Exchange Online (Plan 2)", billing_start=None, quantity=3)]
    ms = [N(id=10, commerce_id=None, sub_id="x1", name="Exchange Online (Plan 1)", part_number="EXCHANGESTANDARD", created=d - timedelta(days=200), total=88, status="Suspended"),
          N(id=11, commerce_id=None, sub_id="x2", name="Exchange Online (Plan 1)", part_number="EXCHANGESTANDARD", created=d, total=88, status="Enabled"),
          N(id=12, commerce_id=None, sub_id="x3", name="Exchange Online Archiving", part_number="EXCHANGEARCHIVE_ADDON", created=d + timedelta(days=30), total=1, status="Enabled"),
          N(id=13, commerce_id=None, sub_id="x4", name="Power BI Pro", part_number="POWER_BI_PRO", created=None, total=5, status="Enabled"),
          N(id=14, commerce_id=None, sub_id="x5", name="Microsoft 365 Business Basic", part_number="O365_BUSINESS_ESSENTIALS", created=None, total=7, status="Enabled"),
          N(id=15, commerce_id="eee", sub_id="x6", name="Exchange Online (Plan 2)", part_number="EXCHANGEENTERPRISE", created=None, total=1, status="Enabled")]
    m = {k: (v[0].id, v[1]) for k, v in match_subscriptions(cd, ms).items()}
    assert m[1] == (11, "date")                 # the same day wins over the same quantity of an older subscription
    assert m[2] == (12, "date")                 # a name that only contains the other is accepted with the day
    assert m[3] == (13, "quantity")             # no day: the same product and quantity, one candidate
    assert 4 not in m                           # «(no Teams)» is another product: no day, no match
    assert m[5] == (15, "id")
    assert same_product("(NCE) Microsoft 365 Business Standard", "Microsoft 365 Business Standard") == "exact"


def test_sanitize_drops_secrets():
    raw = {"BankDetails": {"IBAN": "X"}, "Name": "ok", "Fields": [{"Name": "InitialPassword", "Value": "p"}, {"Name": "Quantity", "Value": "1"}],
           "nested": {"ValidationCode": "1", "password": "x", "keep": 1}}
    out = sanitize.clean(raw)
    assert "BankDetails" not in out and out["Fields"] == [{"Name": "Quantity", "Value": "1"}] and out["nested"] == {"keep": 1}
    assert sanitize.fields_dict(raw["Fields"]) == {"Quantity": "1"}


def test_settings_sync_links_reconcile(ctx):
    client, h, company, fake = ctx
    assert client.get("/api/cdata/settings", headers=h["view"]).status_code == 403
    body = {"base_url": "https://mp.example.test/SimpleAPI/SimpleAPIService.svc/rest", "username": "api@example.com", "password": "good-pass",
            "sync_enabled": False, "options": {"customers_minutes": 30, "alerts": {"renewal_days": [30, 7]}}}
    r = client.put("/api/cdata/settings", headers=h["admin"], json=body)
    assert r.status_code == 200 and r.json()["password_set"] and "good-pass" not in r.text and r.json()["writes_enabled"] is False
    assert client.post("/api/cdata/settings/check", headers=h["admin"], json={}).json()["reseller"] == "T.A test"
    # the safety switch: Creator only, with «מאשר»
    assert client.put("/api/cdata/settings/writes", headers=h["admin"], json={"enabled": True, "confirm": "מאשר"}).status_code == 403
    assert client.put("/api/cdata/settings/writes", headers=h["c"], json={"enabled": True, "confirm": "yes"}).status_code == 422

    from app.tasks import cdata_tasks as ct

    async def run():
        return await ct._run(["customers", "invoices", "catalog"], "manual", PREFIX)
    res = client.portal.call(run)
    assert all(p["ok"] for p in res.values()), res
    assert fake.writes == []                                                   # the sync never writes

    async def rows():
        async with AsyncSessionLocal() as db:
            c = await db.get(CdCustomer, 9900101)
            s = await db.get(CdSubscription, 9900202)
            t = await db.get(CdSubscription, 9900201)
            return c.tenant_id, c.data, c.credit, s.quantity, s.kind, float(s.unit_price), t.kind, t.data
    tenant, card, credit, qty, kind, price, tkind, tdata = client.portal.call(rows)
    assert tenant == TENANT and "BankDetails" not in card and credit["Limit"] == 1000
    assert qty == 10 and kind == "licence" and price == 22.0 and tkind == "tenant"
    assert "Sup3rSecret" not in json.dumps(tdata) and "ValidationCode" not in json.dumps(tdata)        # the tenant's initial password never stored
    ov = client.get("/api/cdata/overview", headers=h["view"]).json()
    assert ov["totals"]["licences"] == 15 and ov["totals"]["customers"] == 2 and ov["invoices"]["closed"]["period"] == "2026-09"
    kinds = {a["kind"] for a in ov["alerts"]}
    assert {"renewal", "refund", "provisioning", "credit", "protection"} <= kinds, kinds
    # a monthly (P1M) subscription «renews» every month — no renewal alert unless asked for
    renew = lambda: {a["account_id"] for a in client.get("/api/cdata/alerts", headers=h["view"]).json() if a["kind"] == "renewal"}  # noqa: E731
    assert renew() == {9900202}
    client.put("/api/cdata/settings", headers=h["admin"], json={**body, "password": None, "options": {**body["options"], "alerts": {"renewal_days": [30, 7], "renewal_monthly": True}}})
    assert renew() == {9900202, 9900204}
    client.put("/api/cdata/settings", headers=h["admin"], json={**body, "password": None})
    cat = client.get("/api/cdata/catalog?q=Premium", headers=h["view"]).json()
    assert cat and cat[0]["charges"][0]["CustomPrice"] == 21.0
    inv = client.get("/api/cdata/invoices?period=2026-09", headers=h["view"]).json()
    assert inv[0]["sales"] == 220.0

    # links: a suggestion by the Microsoft tenant of the company's M365 connection, then one-to-one
    async def m365():
        from app.models.m365 import M365Sku, M365Subscription, M365Tenant
        async with AsyncSessionLocal() as db:
            t = M365Tenant(company_id=uuid.UUID(company), tenant_id=TENANT, mode="multi", status="ok", domains=["cdtest-alpha.co.il"])
            db.add(t)
            await db.flush()
            db.add(M365Subscription(tenant_ref=t.id, sub_id="graph-1", commerce_id=OCP, sku_id="sku-bp", part_number="SPB", name="Business Premium", total=10))
            db.add(M365Sku(tenant_ref=t.id, sku_id="sku-bp", part_number="SPB", name="Business Premium", enabled_units=10, consumed_units=7))
            await db.commit()
    client.portal.call(m365)
    cust = {c["account_id"]: c for c in client.get("/api/cdata/customers", headers=h["view"]).json()}
    assert cust[9900101]["suggestion"]["company_id"] == company and cust[9900101]["suggestion"]["confidence"] == "high"
    assert client.put("/api/cdata/customers/9900101/link", headers=h["view"], json={"company_id": company}).status_code == 403
    assert client.put("/api/cdata/customers/9900101/link", headers=h["admin"], json={"company_id": company}).status_code == 200
    assert client.put("/api/cdata/customers/9900102/link", headers=h["admin"], json={"company_id": company}).status_code == 409
    # the company tab: subscriptions + bought vs used
    assert client.get(f"/api/cdata/company/{company}", headers=h["none"]).status_code == 403
    tab = client.get(f"/api/cdata/company/{company}", headers=h["tab"]).json()
    sku = tab["reconcile"]["skus"][0]
    assert sku["cdata"] == 10 and sku["assigned"] == 7 and sku["free"] == 3 and sku["state"] == "unused"
    assert sorted(u["name"] for u in tab["reconcile"]["unmatched"]) == ["(NCE) Exchange Online (Plan 1)", "(NCE) Microsoft 365 Business Basic"]
    # a report: an exported cell never becomes a formula
    r = client.post("/api/cdata/reports/run", headers=h["view"], json={"name": "Renewal Overview", "parameters": {}})
    assert r.json()["rows"] == [["=cmd()"]]
    assert client.post("/api/cdata/reports/run", headers=h["view"], json={"name": "Drop\r\nX-Evil: 1", "parameters": {}}).status_code == 404
    x = client.post("/api/cdata/reports/export.xlsx", headers=h["view"], json={"name": "Renewal Overview", "parameters": {}})
    from io import BytesIO
    from openpyxl import load_workbook
    assert x.status_code == 200 and load_workbook(BytesIO(x.content)).active["A2"].value == "'=cmd()"
    assert client.get("/api/cdata/invoices/export.xlsx?period=2026-09%0d%0aX&kind=closed", headers=h["view"]).status_code == 422
    assert client.get("/api/cdata/invoices/export.xlsx?period=2026-09&kind=closed", headers=h["view"]).status_code == 200


def test_operations_are_guarded(ctx):
    client, h, company, fake = ctx
    import redis
    from app.core.config import settings
    for k in redis.from_url(settings.REDIS_URL).scan_iter("cdata:ops:*"):
        redis.from_url(settings.REDIS_URL).delete(k)
    q = {"payload": {"account_id": 9900202, "quantity": 12}, "reason": "לקוח ביקש", "confirm": True}
    # preview: what it does and costs — allowed while changes are off; nobody without the right
    assert client.post("/api/cdata/ops/quantity/preview", headers=h["view"], json=q).status_code == 403
    assert client.post("/api/cdata/ops/credit_limit/preview", headers=h["orders"], json={"payload": {"account_id": 9900101, "comment": "x"}}).status_code == 403
    p = client.post("/api/cdata/ops/quantity/preview", headers=h["orders"], json=q).json()
    assert "10 ← 12" in p["summary"] and "44.00 USD" in p["cost"] and p["writes_enabled"] is False and p["confirm"] == {"type": "check"}
    # the switch is off: refused before anything reaches C-Data
    r = client.post("/api/cdata/ops/quantity/execute", headers=h["orders"], json=q)
    assert r.status_code == 403 and "המתג" in r.json()["detail"] and fake.writes == []
    assert client.put("/api/cdata/settings/writes", headers=h["c"], json={"enabled": True, "confirm": "מאשר"}).json()["writes_enabled"] is True
    assert client.post("/api/cdata/ops/quantity/execute", headers=h["orders"], json={**q, "reason": ""}).status_code == 422
    assert client.post("/api/cdata/ops/quantity/execute", headers=h["orders"], json={**q, "confirm": False}).status_code == 422
    assert fake.writes == []
    r = client.post("/api/cdata/ops/quantity/execute", headers=h["orders"], json=q)
    assert r.status_code == 200 and r.json()["status"] == "done", r.text
    assert any("C-Data: בוצע" in subj for _, subj in fake.mails)                # a change in the live account is never silent
    assert fake.writes[-1] == ("UpdateSubscription", {"subscription": {"AccountId": 9900202, "ServiceName": "1459885_NCEMicros365BusinePremiu_17469",
                                                                       "Fields": [{"displayname": "Quantity", "name": "Quantity", "value": "12"}]}})
    sub = client.get("/api/cdata/subscriptions/9900202?live_details=false", headers=h["view"]).json()
    assert sub["quantity"] == 12 and sub["operations"][0]["status"] == "done" and sub["operations"][0]["reason"] == "לקוח ביקש"
    # a decrease after the refund window warns
    p = client.post("/api/cdata/ops/quantity/preview", headers=h["orders"], json={"payload": {"account_id": 9900202, "quantity": 5}}).json()
    assert any("חלון הביטול" in w for w in p["warnings"])
    # «לא לחדש» sends the action only — never the quantity again
    fake.writes.clear()
    r = client.post("/api/cdata/ops/end_action/execute", headers=h["orders"],
                    json={"payload": {"account_id": 9900202, "action": "Terminate"}, "reason": "סוף פרויקט", "confirm": True})
    assert r.status_code == 422                                                # «לא לחדש» needs the exact name
    r = client.post("/api/cdata/ops/end_action/execute", headers=h["orders"],
                    json={"payload": {"account_id": 9900202, "action": "Terminate"}, "reason": "סוף פרויקט", "confirm": "(NCE) Microsoft 365 Business Premium"})
    assert r.json()["status"] == "done" and fake.writes[-1][1]["subscription"]["Fields"] == []
    # terminate: the exact name, never a tick
    t = {"payload": {"account_id": 9900203}, "reason": "טעות ברכישה"}
    assert client.post("/api/cdata/ops/terminate/execute", headers=h["orders"], json={**t, "confirm": True}).status_code == 422
    # a refusal by C-Data is recorded as failed, with its message
    fake.fail_write = "Quantity can not be decreased"
    r = client.post("/api/cdata/ops/terminate/execute", headers=h["orders"], json={**t, "confirm": "(NCE) Exchange Online (Plan 1)"})
    assert r.json()["status"] == "failed" and "decreased" in r.json()["error"]
    fake.fail_write = None
    log = client.get("/api/cdata/operations", headers=h["view"]).json()
    assert [o["status"] for o in log[:3]] == ["failed", "done", "done"] and log[0]["user_name"] == PREFIX + "_orders"
    # an unknown custom action / upgrade target is refused locally
    assert client.post("/api/cdata/ops/custom_action/preview", headers=h["orders"], json={"payload": {"account_id": 9900202, "action": "DELETEALL"}}).status_code == 422
    assert client.post("/api/cdata/ops/upgrade/preview", headers=h["orders"], json={"payload": {"account_id": 9900202, "target_product": "X"}}).status_code == 422
    # a customer update lays the change over the full card (C-Data never blanks the bank details), we keep it cleaned
    fake.writes.clear()
    r = client.post("/api/cdata/ops/customer_update/execute", headers=h["admin"],
                    json={"payload": {"account_id": 9900101, "company": {"City": "Tel Aviv"}}, "reason": "כתובת חדשה", "confirm": True})
    assert r.status_code == 403                                                # cdata.customers, not admin
    # the admin's own operations
    r = client.post("/api/cdata/ops/credit_limit/execute", headers=h["admin"],
                    json={"payload": {"account_id": 9900101, "limit": 2000, "comment": "הגדלה"}, "reason": "לקוח גדל", "confirm": True})
    assert r.json()["status"] == "done" and fake.writes[-1] == ("SetCreditLimit", {"accountId": 9900101, "comment": "הגדלה", "limit": 2000.0})
    stored = client.get("/api/cdata/operations", headers=h["view"]).json()[0]
    assert "IBAN" not in json.dumps(stored)
    # closing an account: it must really be of that kind, and the name to type comes from C-Data / our copy — not the request
    pv = lambda k, pl, who="cust": client.post(f"/api/cdata/ops/{k}/preview", headers=h[who], json={"payload": pl})  # noqa: E731
    assert pv("account_terminate", {"account_id": 9900202, "account_kind": "user", "name": "x"}).status_code == 404       # a subscription is no user
    assert pv("account_terminate", {"account_id": 9900101, "account_kind": "customer"}).json()["confirm"] == {"type": "text", "value": f"{PREFIX} Alpha Ltd"}
    assert pv("account_terminate", {"account_id": 123, "account_kind": "customer"}).status_code == 404
    assert pv("marketplace_delete", {"marketplace_id": 991, "name": "x"}, "admin").json()["confirm"]["value"] == "Default marketplace"
    assert pv("marketplace_delete", {"marketplace_id": 5}, "admin").status_code == 404
    assert pv("credit_limit", {"account_id": 9900202, "comment": "x"}, "admin").status_code == 404                       # not a customer
    # the switch off again — refused at once
    client.put("/api/cdata/settings/writes", headers=h["c"], json={"enabled": False})
    assert client.post("/api/cdata/ops/quantity/execute", headers=h["orders"], json=q).status_code == 403


def test_shrink_guard_bell_rate_and_mail(ctx, monkeypatch):
    client, h, company, fake = ctx
    from app.services.cdata import alerts, ops
    from app.tasks import cdata_tasks as ct
    saved = list(fake.customers)
    fake.customers = []                                                        # a broken / empty list marks nothing the first time

    async def run():
        return await ct._run(["customers"], "manual", PREFIX)

    async def removed():
        async with AsyncSessionLocal() as db:
            return [c.account_id for c in (await db.execute(select(CdCustomer).where(CdCustomer.removed_at.isnot(None)))).scalars()]
    assert client.portal.call(run)["customers"]["counts"]["guard"] is True and client.portal.call(removed) == []
    client.portal.call(run)                                                    # the same short list again — it is real
    assert sorted(client.portal.call(removed)) == [9900101, 9900102]
    fake.customers = saved
    client.portal.call(run)
    assert client.portal.call(removed) == []                                   # back in the list = back
    # the bell: one item per alert kind, only with cdata.view
    bell = client.get("/api/notifications", headers=h["view"]).json()
    items = bell["items"] if isinstance(bell, dict) else bell
    assert {i["title"].split(" (")[0] for i in items if i["kind"] == "cdata"} >= {"מנויי C-Data מתחדשים בקרוב", "אספקה שלא הושלמה ב-C-Data"}
    none = client.get("/api/notifications", headers=h["none"]).json()
    assert not [i for i in (none["items"] if isinstance(none, dict) else none) if i["kind"] == "cdata"]
    # the e-mail: each item once
    sent = []

    async def fake_send(cfg, to, subject, body):
        sent.append((to, subject, body))
        return True, None

    async def fake_resolve(db):
        return object()
    import app.services.domain_email_service as des
    monkeypatch.setattr(des, "send_html", fake_send)
    monkeypatch.setattr(des, "resolve_any_smtp", fake_resolve)

    async def recip(db):
        return ["ops@example.com"]
    monkeypatch.setattr(alerts, "recipients", recip)

    async def mail():
        async with AsyncSessionLocal() as db:
            return await alerts.send_new(db)
    first = client.portal.call(mail)
    assert first["sent"] and first["new"] >= 4 and sent[0][0] == ["ops@example.com"]
    assert client.portal.call(mail)["new"] == 0 and len(sent) == 1
    # the rate: no counter (Redis down) = no change
    monkeypatch.setattr(ops, "_rate_ok", lambda uid: False)
    client.put("/api/cdata/settings/writes", headers=h["c"], json={"enabled": True, "confirm": "מאשר"})
    r = client.post("/api/cdata/ops/quantity/execute", headers=h["orders"],
                    json={"payload": {"account_id": 9900202, "quantity": 11}, "reason": "בדיקה", "confirm": True})
    client.put("/api/cdata/settings/writes", headers=h["c"], json={"enabled": False})
    assert r.status_code == 429
    # the requests log: settings permission only, and it never holds bodies
    assert client.get("/api/cdata/requests", headers=h["view"]).status_code == 403
    log = client.get("/api/cdata/requests", headers=h["admin"]).json()
    rows = log["items"] if isinstance(log, dict) else log
    assert rows and "good-pass" not in json.dumps(log) and {"GetSessionToken", "GetCompanies"} <= {r["method"] for r in rows}


def test_change_history_outside_and_unused(ctx):
    """every difference between two reads is kept; what no portal operation explains is «outside» (the bell, an e-mail
    right after the read) until a person marks it checked; free licences of linked companies are a saving"""
    client, h, company, fake = ctx
    from app.models.cdata import CdOperation
    from app.tasks import cdata_tasks as ct

    def changes(**params):
        return client.get("/api/cdata/changes", headers=h["view"], params=params).json()
    assert changes(account_id=9900201)["items"] == []                         # the first read is the starting point
    # the portal's own operations (test_operations_are_guarded) were recorded by the refresh after them
    portal = changes(source="portal", account_id=9900202)["items"]
    q = next(c for c in portal if c["changes"][0]["field"] == "quantity")
    assert q["changes"][0]["old"] == 10 and q["changes"][0]["new"] == 12 and q["operation_id"] and q["detected_by"] == "operation"
    assert any(c["changes"][0]["field"] == "end_action" for c in portal)

    # someone changes the account elsewhere: a quantity, a customer's name, a new and a vanished subscription, and a renewal
    fake.subs[9900204]["Fields"][0]["Value"] = "5"
    fake.customers[1]["CompanyName"] = f"{PREFIX} Beta Renamed"
    fake.subs[9900205] = {"AccountId": 9900205, "CompanyAccountId": 9900102, "ParentAccountId": 9900102, "AccountState": "Active",
                          "ServiceName": "1459885_NCEPowerBIPro_1", "ServiceDisplayName": "(NCE) Power BI Pro", "ProvisioningStatus": "Completed",
                          "Fields": [{"Name": "Quantity", "Value": "4"}], "PriceableItems": [{"IsUDRCField": True, "SalesPrice": 14.0, "Currency": "USD"}]}
    gone = fake.subs.pop(9900203)
    fake.subs[9900202]["ContractEndDate"] = iso(370)                          # renewed — the renewal settings brought 8
    fake.subs[9900202]["Fields"][0]["Value"] = "8"
    fake.subs[9900202]["PriceableItems"][0]["PurchasePrice"] = 18.1501         # C-Data's price wobbles in the 4th decimal — no change
    fake.mails.clear()

    async def run(part="customers"):
        return await ct._run([part], "manual", PREFIX)
    res = client.portal.call(run)["customers"]
    assert res["ok"] and res["counts"]["outside"] == 4, res
    out = {(c["account_id"], c["event"]): c for c in changes(source="outside")["items"]}
    assert out[(9900204, "changed")]["changes"][0] == {"field": "quantity", "old": 3, "new": 5, "how": "outside"}
    assert out[(9900102, "changed")]["changes"][0]["new"] == f"{PREFIX} Beta Renamed"
    assert (9900205, "new") in out and (9900203, "removed") in out
    renewal = changes(account_id=9900202, source="auto")["items"][0]
    assert {c["field"] for c in renewal["changes"]} == {"quantity", "contract_end"} and {c["how"] for c in renewal["changes"]} == {"auto"}
    assert any("שינויים שלא נעשו מהפורטל" in subj for _, subj in fake.mails)      # e-mailed right after the read
    assert "כמות: 3 → 5" in out[(9900204, "changed")]["text"]
    # the bell and the alerts: until a person marks them checked
    al = [a for a in client.get("/api/cdata/alerts", headers=h["view"]).json() if a["kind"] == "outside"]
    assert {a["change_id"] for a in al} >= {out[(9900204, "changed")]["id"], out[(9900205, "new")]["id"]}
    bell = client.get("/api/notifications", headers=h["view"]).json()
    assert any(i["title"].startswith("שינויים ב-C-Data שלא נעשו מהפורטל") for i in (bell["items"] if isinstance(bell, dict) else bell))
    ids = [c["id"] for c in changes(unreviewed=True)["items"]]
    assert client.post("/api/cdata/changes/review", headers=h["view"], json={"ids": ids}).status_code == 403
    r = client.post("/api/cdata/changes/review", headers=h["orders"], json={"ids": ids, "note": "עשינו באתר של C-Data"})
    assert r.json()["reviewed"] == len(ids) and changes()["unreviewed"] == 0
    assert not [a for a in client.get("/api/cdata/alerts", headers=h["view"]).json() if a["kind"] == "outside"]
    assert changes(account_id=9900204)["items"][0]["reviewed_by"] == PREFIX + "_orders"
    # a change the portal made just before the read is the portal's, not «outside»

    async def op():
        async with AsyncSessionLocal() as db:
            db.add(CdOperation(kind="quantity", method="UpdateSubscription", target_id=9900204, customer_id=9900101, summary="t", status="done",
                               finished_at=datetime.now(timezone.utc)))
            await db.commit()
    client.portal.call(op)
    fake.subs[9900204]["Fields"][0]["Value"] = "6"
    assert client.portal.call(run)["customers"]["counts"]["outside"] == 0
    assert changes(account_id=9900204)["items"][0]["source"] == "portal"
    # a credit limit changed elsewhere (read with the invoices)
    fake.credit["Limit"] = 5000
    # Alpha's limit was set by the portal's credit-limit operation (test_operations_are_guarded) since the last read — the portal's
    assert client.portal.call(run, "invoices")["invoices"]["counts"]["outside"] == 1
    c = changes(entity="customer", source="outside", customer_id=9900102)["items"][0]
    assert c["changes"][0] == {"field": "credit_limit", "old": 1000, "new": 5000, "how": "outside"}
    assert changes(entity="customer", source="portal", customer_id=9900101)["items"][0]["changes"][0]["field"] == "credit_limit"
    fake.credit["Limit"] = 1000
    fake.subs[9900203] = gone

    # free licences of a linked company: 10 in the tenant, 7 assigned → 3 can go down at the renewal
    u = client.get("/api/cdata/unused", headers=h["view"]).json()
    row = u["rows"][0]
    assert u["licences"] == 3 and row["company_id"] == company and row["licences"] == 3 and row["monthly"] == 66.0
    assert row["reduce"]["when"] == "renewal" and row["reduce"]["account_id"] == 9900202
    assert client.get("/api/cdata/overview", headers=h["view"]).json()["unused"]["licences"] == 3
    tab = client.get(f"/api/cdata/company/{company}", headers=h["tab"]).json()
    assert tab["reconcile"]["skus"][0]["saving"]["licences"] == 3
    unused = [a for a in client.get("/api/cdata/alerts", headers=h["view"]).json() if a["kind"] == "unused"]
    assert [a["key"] for a in unused] == ["unused:9900101:sku-bp:3"]
    assert client.get("/api/cdata/unused", headers=h["none"]).status_code == 403


PLANS_CSV = "\ufeffProduct_Display_Name,String_Id,GUID,Service_Plan_Name,Service_Plan_Id,Service_Plans_Included_Friendly_Names\n" + "".join(
    f"Filler product {i},FILLER_{i},g,PLAN_{i},p,Filler plan {i}\n" for i in range(60)) + (
    "Microsoft 365 Business Premium,SPB,g,EXCHANGE_S_STANDARD,p,Exchange Online (Plan 1)\n"
    "Microsoft 365 Business Premium,SPB,g,TEAMS1,p,Microsoft Teams\n"
    "Microsoft 365 Business Premium,SPB,g,MDE_SMB,p,Microsoft Defender for Business\n"
    "Microsoft 365 Business Premium,SPB,g,SWAY,p,Sway\n"
    "Microsoft 365 Business Premium,SPB,g,OLD,p,RETIRED - Outlook Customer Manager\n"
    "Microsoft 365 Business Standard,O365_BUSINESS_PREMIUM,g,OFFICE_BUSINESS,p,Microsoft 365 Apps for business\n"
    "Microsoft Copilot for Microsoft 365,Microsoft_365_Copilot,g,M365_COPILOT_APPS,p,Microsoft 365 Copilot in Productivity Apps\n"
    "Microsoft 365 Copilot (Education Faculty),Microsoft_365_Copilot_EDU,g,EDU_X,p,Education thing\n")


def test_product_contents_and_activity_log(ctx):
    """what a licence includes (Microsoft's list, never downloaded in the tests) and «יומן פעולות»: every request of the
    module with who / what / on what / the result, refusals and the system's own steps, a screen once a minute"""
    client, h, company, fake = ctx
    from app.services.cdata import client as cdc, plans
    assert cdc.NETWORK_ALLOWED is False

    async def load(text=PLANS_CSV):
        async with AsyncSessionLocal() as db:
            n = await plans.refresh(db, text)
            await db.commit()
            return n
    with pytest.raises(RuntimeError):
        client.portal.call(load, "Product_Display_Name,String_Id\nA,B\n")         # a broken list never replaces the last one
    assert client.portal.call(load) == 64

    def tip(**params):
        return client.get("/api/cdata/plans", headers=h["tab"], params=params).json()
    bp = tip(name="(NCE) Microsoft 365 Business Premium")
    assert bp["found"] and [k["en"] for k in bp["key"]] == ["Exchange Online (Plan 1)", "Microsoft Teams", "Microsoft Defender for Business"]
    assert bp["other"] == ["Sway"]                                              # RETIRED plans are left out
    assert tip(part="SPB")["product"] == "Microsoft 365 Business Premium"
    nonprofit = tip(name="(NCE) Microsoft 365 Business Standard (Non-Profit Pricing)")
    assert nonprofit["product"] == "Microsoft 365 Business Standard" and nonprofit["key"][0]["en"] == "Microsoft 365 Apps for business"
    copilot = tip(name="(NCE) Microsoft 365 Copilot")                         # the alias, not the education product
    assert copilot["string_ids"] == ["Microsoft_365_Copilot"] and any("Copilot" in k["he"] for k in copilot["key"])
    with_copilot = tip(name="(NCE) Microsoft 365 Business Standard with Copilot")
    assert with_copilot["string_ids"] == ["O365_BUSINESS_PREMIUM", "Microsoft_365_Copilot"]
    tenant = tip(name="Microsoft Organization tenant")
    assert not tenant["found"] and tenant["loaded"] and "onmicrosoft" in tenant["note"]
    assert client.get("/api/cdata/plans?name=x", headers=h["none"]).status_code == 403
    # the catalog sync never downloads in the tests — it says so and keeps the list
    st = client.get("/api/cdata/settings", headers=h["admin"]).json()
    assert "network disabled" in st["last_sync"]["catalog"]["counts"].get("ms_products_error", "")

    # «יומן פעולות»
    for _ in range(2):
        client.get("/api/cdata/overview", headers=h["view"])                  # the same screen twice in a minute — once
    client.get("/api/cdata/subscriptions/9900202?live_details=false", headers=h["view"])
    assert client.get("/api/cdata/settings", headers=h["view"]).status_code == 403
    assert client.get("/api/cdata/activity", headers=h["view"]).status_code == 403   # who did what: the settings permission
    log = client.get("/api/cdata/activity", headers=h["admin"], params={"days": 1}).json()
    mine = [a for a in log["items"] if a["user_name"] == PREFIX + "_view"]
    assert sum(1 for a in mine if a["action"] == "פתיחת «סקירה»") == 1
    sub = next(a for a in mine if a["action"] == "פתיחת מנוי")
    assert sub["target"].startswith("(NCE) Microsoft 365 Business Premium · ") and sub["category"] == "view" and sub["ip"]
    refused = next(a for a in mine if a["action"] == "צפייה בהגדרות")
    assert refused["status"] == 403
    ex = [a for a in log["items"] if a["category"] == "change" and a["status"] == 200 and a["user_name"] == PREFIX + "_orders"]
    assert any(a["action"] == "ביצוע: שינוי כמות רישיונות" and "10 ← 12" in a["detail"] and "בוצע" in a["detail"] and "סיבה: לקוח ביקש" in a["detail"] for a in ex), ex[:3]
    blocked = [a for a in log["items"] if a["category"] == "change" and a["status"] == 403]
    assert blocked and "המתג" in blocked[-1]["detail"]                           # a refusal by the safety switch is written too
    assert any(a["category"] == "settings" and a["action"] == "מתג הבטיחות" and "הופעל" in (a["detail"] or "") and a["user_name"] == PREFIX + "_c"
               for a in log["items"])
    system = [a for a in log["items"] if a["category"] == "system"]
    assert any(a["action"].startswith("סנכרון: ") and a["user_name"].startswith("מערכת (הופעל ע״י") for a in system)
    assert any(a["action"] == "מייל על פעולה" for a in system)
    assert client.get("/api/cdata/activity", headers=h["admin"], params={"days": 1, "failed": True}).json()["items"][0]["status"] >= 400
    assert all(a["category"] == "link" for a in client.get("/api/cdata/activity", headers=h["admin"], params={"days": 1, "category": "link"}).json()["items"])
    assert "good-pass" not in json.dumps(log)                                  # never a body / a password
    assert not [a for a in log["items"] if a["action"].startswith("GET ") or a["action"].startswith("POST ")]   # every route has its label
