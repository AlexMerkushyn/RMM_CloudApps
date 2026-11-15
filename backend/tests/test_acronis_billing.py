"""
Acronis billing (services/acronis/billing.py, routers/acronis_billing.py, docs/acronis/BILLING.md): the «Current usage»
CSV, the usage report of a period (partners, last day / max / average, locations, GB), the invoice → SKUs, the API.
Rows of this module: tenant paths «/BTEST…», imports of files named btest-*; removed after the module.
"""
import io
import openpyxl
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.acronis import AcronisSettings, AcrBillingImport, AcrBillingPlan, AcrInvoice, AcrTariff, AcrSyncRun, AcrUsage, AcrInvoiceLine, AcrTenant, AcrUsageHistory
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.acronis import billing, invoicing

PREFIX = "acrbilltest"
GB = 1024 ** 3


def usage_csv(day: str, local: str, london: str, ireland: str) -> bytes:
    rows = [
        "sep=,", "Tenant name,BTEST", "Report type,Current usage", "Date of report generation,x", f"Valid for,{day}", "", "",
        "Tenant name,Identifier,Type,Status,Mode,Usage calculation mode,Service name,Edition,Metric name,Location,Metric unit,Beginning of the billing period,Quota,Production usage,Trial usage,Total usage,Price",
        f"/BTEST,,Partner,Enabled,,Last day,Cyber Protection,,Local Storage used total,,GB,2026-06-01,Unlimited,{local},0.00,{local},N/A",
        f'/BTEST,,Partner,Enabled,,Last day,Cyber Protection,Per workload,"Cloud Storage (UK, London - abgw-lhr3) used - Total",Acronis Cloud,GB,2026-06-01,Unlimited,{london},0.00,{london},N/A',
        f'/BTEST,,Partner,Enabled,,Last day,Cyber Protection,Per workload,"Cloud Storage (North Europe, Ireland - ne1) used - Total",Microsoft Azure,GB,2026-06-01,Unlimited,{ireland},0.00,{ireland},N/A',
        "/BTEST,,Partner,Enabled,,Last day,Cyber Protection,Per workload,Partner Storage,,,2026-06-01,N/A,Enabled,Enabled,Enabled,N/A",
        "/BTEST,,Partner,Enabled,,Last day,Cyber Protection,Per workload,Servers protected,,,2026-06-01,Unlimited,12,0,12,N/A",
        f"/BTEST/Client A,,Customer,Enabled,Production,Last day,Cyber Protection,,Local Storage used total,,GB,2026-06-01,Unlimited,10.5,0.00,10.5,N/A",
    ]
    return ("﻿" + "\n".join(rows)).encode()


def test_parse_usage_csv():
    p = billing.parse_usage_csv(usage_csv("2026-06-29", "45810.52", "35576.44", "3096.53"))
    assert p["account"] == "BTEST" and str(p["day"]) == "2026-06-29"
    local = next(r for r in p["rows"] if r["metric"] == "Local Storage used total" and r["tenant_kind"] == "partner")
    assert local["unit"] == "bytes" and round(local["value"] / GB, 2) == 45810.52 and local["partner"] == "BTEST"
    assert not any(r["metric"] == "Partner Storage" for r in p["rows"])                    # «Enabled» is not a quantity
    assert next(r for r in p["rows"] if r["metric"].startswith("Cloud Storage (UK"))["location"] == "UK, London - abgw-lhr3"
    with pytest.raises(billing.BillingFileError):
        billing.parse_usage_csv(b"a,b\n1,2\n")
    assert billing.metric_label("storage_total", "pck_per_workload", "abgw-tlv1", "bytes") == "Cloud Storage (abgw-tlv1) used - Total"
    assert billing.metric_label("local_storage", None, None, "bytes") == "Local Storage used total"
    assert billing.combined("Cloud Storage (x) used - Total") == "Cloud Storage used - Total"


def invoice_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Aaccount", "CustomerName", "Invoice Date", "SKU", "Description", "Subscription #", "Quantity", "Duration in month",
               "Total Price", "Unit Type", "Start Date", "End Date", "Price", "DC"])
    import datetime as d
    ws.append([9999, "btest-A", d.datetime(2026, 8, 31), "SPDAMSENS", "Cloud Storage (x) used - Class 2", None, 100, 1, 2.09, "Per workload", d.datetime(2026, 8, 1), d.datetime(2026, 8, 31), 0.0209, "DIST-IL01"])
    ws.append([9999, "btest-A", d.datetime(2026, 8, 31), "SPFAMSENS", "VMs protected", None, 2, 1, 10.3, "Per workload", d.datetime(2026, 8, 1), d.datetime(2026, 8, 31), 5.15, "DIST-IL01"])
    ws.append([9999, "btest-B", d.datetime(2026, 8, 31), "SPFAMSENS", "VMs protected", None, 1, 1, 5.15, "Per workload", d.datetime(2026, 8, 1), d.datetime(2026, 8, 31), 5.15, "DIST-EU3"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AcrUsageHistory).where(AcrUsageHistory.tenant_path.like("/BTEST%") | AcrUsageHistory.tenant_path.like("BTESTROOT%")))
            await db.execute(delete(AcrInvoice).where(AcrInvoice.tenant_path.like("/BTEST%")))
            await db.execute(delete(AcrBillingPlan).where(AcrBillingPlan.tenant_path.like("/BTEST%")))
            await db.execute(delete(AcrTariff).where(AcrTariff.name.like("btest%")))
            await db.execute(delete(AcrBillingImport).where(AcrBillingImport.filename.like("%btest%")))
            await db.execute(delete(AcrTenant).where(AcrTenant.uuid.like("btest-%")))
            await db.execute(delete(AcrUsage).where(AcrUsage.tenant_uuid.like("btest-%")))
            await db.execute(delete(AcrUsageHistory).where(AcrUsageHistory.tenant_uuid.like("btest-%")))
            await db.execute(delete(AcrSyncRun).where(AcrSyncRun.connection_id == 90901))
            from app.models.acronis import AcrRemoteReport
            await db.execute(delete(AcrRemoteReport).where(AcrRemoteReport.connection_id.in_(select(AcronisSettings.id).where(AcronisSettings.name.like("btest%")))))
            await db.execute(delete(AcronisSettings).where(AcronisSettings.name.like("btest%")))
            await db.execute(delete(AcrBillingImport).where(AcrBillingImport.filename.like("btest-%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()
            await billing.rebuild_skus(db)
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            tokens = {}
            for n, lvl in (("r", "read"), ("w", "write")):
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions({"acronis.billing": lvl, "acronis.settings": lvl}))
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
    yield app_client, tokens
    app_client.portal.call(cleanup)


def _up(client, h, name, data):
    """Upload a file; the usage report reads only reports fetched from Acronis (2026-11-02), so a successful upload is registered as one."""
    r = client.post("/api/acronis/billing/import", headers=h, files={"file": (name, data)})
    if r.status_code == 200 and r.json().get("kind") == "usage":
        import datetime as dt
        from app.models.acronis import AcrRemoteReport

        async def mark():
            async with AsyncSessionLocal() as db:
                conn = (await db.execute(select(AcronisSettings).where(AcronisSettings.name == "btest synced"))).scalars().first()
                if not conn:
                    conn = AcronisSettings(name="btest synced", enabled=False, tenant_id="btest-synced", options={})
                    db.add(conn)
                    await db.flush()
                day = dt.date.fromisoformat(r.json()["period_day"])
                job = (await db.execute(select(AcrRemoteReport).where(AcrRemoteReport.connection_id == conn.id, AcrRemoteReport.kind == "usage_current",
                                                                     AcrRemoteReport.period_start == day))).scalars().first()
                if job:                                  # the same day again: the new file replaced the old one
                    job.import_id = r.json()["id"]
                else:
                    db.add(AcrRemoteReport(connection_id=conn.id, kind="usage_current", period_start=day, period_end=day, status="imported", import_id=r.json()["id"]))
                await db.commit()
        client.portal.call(mark)
    return r


def test_import_and_report(ctx):
    client, h = ctx
    assert _up(client, h["r"], "btest-1.csv", usage_csv("2026-06-15", "100", "50", "5")).status_code == 403
    r = _up(client, h["w"], "btest-1.csv", usage_csv("2026-06-15", "100", "50", "5"))
    assert r.status_code == 200, r.text
    assert _up(client, h["w"], "btest-2.csv", usage_csv("2026-06-29", "200", "40", "6")).json()["period_day"] == "2026-06-29"
    # the same account and day again replaces the previous file
    assert _up(client, h["w"], "btest-3.csv", usage_csv("2026-06-29", "300", "40", "6")).status_code == 200
    imps = client.get("/api/acronis/billing/imports", headers=h["r"]).json()["imports"]
    assert [i["filename"] for i in imps if i["filename"].startswith("btest-")] == ["btest-3.csv", "btest-1.csv"]

    cfg = {"from": "2026-06-01", "to": "2026-06-30", "tenants": ["/BTEST"]}
    rep = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": cfg}).json()
    row = rep["rows"][0]
    assert row["tenant"] == "BTEST" and row["kind"] == "partner"
    assert [c["metric"] for c in rep["columns"]][0] == "Local Storage used total"            # Local first, then Cloud · Total
    assert row["values"]["Local Storage used total"] == 300.0                                 # last day
    assert row["values"]["Cloud Storage (UK, London - abgw-lhr3) used - Total"] == 40.0 and row["total_gb"] == 346.0
    mx = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {**cfg, "calc": "max"}}).json()["rows"][0]
    assert mx["values"]["Cloud Storage (UK, London - abgw-lhr3) used - Total"] == 50.0
    avg = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {**cfg, "calc": "avg"}}).json()["rows"][0]
    assert avg["values"]["Local Storage used total"] == 200.0
    comb = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {**cfg, "combine_locations": True}}).json()
    assert comb["rows"][0]["values"]["Cloud Storage used - Total"] == 46.0
    cust = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {**cfg, "level": "customer", "tenants": []}}).json()
    assert any(r["tenant"] == "Client A" for r in cust["rows"])
    rows = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {**cfg, "layout": "rows"}}).json()
    assert all(d["unit"] == "GB" for d in rows["detail"] if "Storage" in d["metric"])
    x = client.post("/api/acronis/billing/report/export?fmt=xlsx", headers=h["r"], json={"config": cfg, "title": "btest"})
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert wb.active.sheet_view.rightToLeft and wb.active["A1"].value == "btest"
    assert client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {"from": "x"}}).status_code == 422


def test_invoice_and_skus(ctx):
    client, h = ctx
    r = _up(client, h["w"], "btest-inv.xlsx", invoice_xlsx())
    assert r.status_code == 200 and r.json()["kind"] == "invoice" and r.json()["rows"] == 3
    skus = {s["sku"]: s for s in client.get("/api/acronis/billing/skus", headers=h["r"]).json()}
    assert skus["SPFAMSENS"]["description"] == "VMs protected" and skus["SPFAMSENS"]["price"] == 5.15
    assert client.put("/api/acronis/billing/skus/SPFAMSENS", headers=h["w"], json={"note": "VM לחודש"}).status_code == 200
    inv = client.get(f"/api/acronis/billing/invoice/{r.json()['id']}", headers=h["r"]).json()
    assert inv["customers"][0]["customer"] == "btest-A" and inv["customers"][0]["total"] == 12.39 and inv["total"] == 17.54
    assert _up(client, h["w"], "btest-x.pdf", b"x").status_code == 400
    client.put("/api/acronis/billing/skus/SPFAMSENS", headers=h["w"], json={"note": ""})      # the real catalog keeps no test note


def test_csv_rows_link_to_api_tenants(ctx):
    """A partner of the CSV («/BTESTLINK») that the API sync knows becomes the same row as the API one."""
    client, h = ctx

    async def add():
        async with AsyncSessionLocal() as db:
            db.add(AcrTenant(uuid="btest-root", name="BTESTROOT", kind="partner", path="BTESTROOT"))
            db.add(AcrTenant(uuid="btest-link", name="BTESTLINK", kind="partner", parent_uuid="btest-root", path="BTESTROOT / BTESTLINK"))
            await db.commit()
    client.portal.call(add)
    data = usage_csv("2026-05-31", "11", "22", "33").replace(b"/BTEST", b"/BTESTLINK").replace(b"Tenant name,BTEST", b"Tenant name,BTESTLINK")
    assert _up(client, h["w"], "btest-link.csv", data).status_code == 200
    rep = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {"from": "2026-05-01", "to": "2026-05-31"}}).json()
    row = next(r for r in rep["rows"] if r["tenant"] == "BTESTLINK")
    assert row["path"] == "BTESTROOT / BTESTLINK" and row["values"]["Local Storage used total"] == 11.0


def test_connections_crud(ctx):
    client, h = ctx
    assert client.post("/api/acronis/connections", headers=h["r"], json={"name": "btest eu3"}).status_code == 403
    assert client.post("/api/acronis/connections", headers=h["w"], json={"name": ""}).status_code == 422
    r = client.post("/api/acronis/connections", headers=h["w"], json={"name": "btest eu3", "enabled": False, "datacenter_url": "https://eu3-cloud.acronis.com",
                                                                        "client_id": "abc", "client_secret": "s3cret"})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["client_secret_is_set"] and "client_secret" not in c and c["name"] == "btest eu3"
    assert client.put(f"/api/acronis/connections/{c['id']}", headers=h["w"], json={"name": "btest eu3 b", "enabled": False,
                                                                                     "datacenter_url": "http://x", "client_id": "abc"}).status_code == 422
    names = [x["name"] for x in client.get("/api/acronis/connections", headers=h["r"]).json()]
    assert "btest eu3" in names and len(names) >= 2
    assert client.delete(f"/api/acronis/connections/{c['id']}", headers=h["w"]).json()["ok"]


def test_report_creation_is_the_only_write():
    import asyncio
    from app.services.acronis.client import AcronisClient, ReadOnlyViolation
    c = AcronisClient("https://il01-cloud.acronis.com", "id", "secret")
    good = {"parameters": {"kind": "usage_summary", "tenant_id": "t", "level": "all_customers", "period": {"start": "2026-09-01", "end": "2026-09-30"},
                           "formats": ["csv"], "show_skus": True}, "schedule": {"type": "once"}, "result_action": "save"}
    for bad in ({**good, "result_action": "send"}, {**good, "schedule": {"type": "monthly"}}, {**good, "recipients": ["x"]},
                {**good, "parameters": {**good["parameters"], "kind": "anything"}}, {**good, "other": 1}):
        with pytest.raises(ReadOnlyViolation):
            asyncio.run(c.create_usage_report(bad))
    with pytest.raises(ReadOnlyViolation):
        asyncio.run(c.request("DELETE", "/api/2/reports/x"))


def test_summary_csv_and_fetch(ctx, monkeypatch):
    """A «Summary for period» report (what the portal creates in Acronis): the day is the period end, SKUs are kept."""
    client, h = ctx
    summary = ("\ufeffsep=,\nTenant name,BTESTSUM\nReport type,Summary for period\nDate of report generation,2026-10-07\n"
               "Reporting period,2026-08-01 - 2026-08-31\nLevel of detail,All customers and partners\n\n\n"
               "Tenant name,Identifier,Type,Status,Mode,Service name,Edition,Metric name,Location,Metric unit,Quota,Production usage,Change in production usage,"
               "Trial usage,Change in trial usage,Total usage,Change in total usage,Price,Cost,Billing model,Storage type,Pricing tier ID,SKU\n"
               "/BTESTSUM,x,Partner,Enabled,,Cyber Protection,Per workload,\"Cloud Storage (loc) used - Class 2\",,GB,Unlimited,5,0,0,0,5,0,N/A,N/A,,acronis,3,BTESTSKU\n"
               "/BTESTSUM/Cust,x,Customer,Enabled,Production,Cyber Protection,,Local Storage used total,,GB,Unlimited,7,0,0,0,7,0,N/A,N/A,,,3,\n").encode()
    p = billing.parse_usage_csv(summary)
    assert str(p["day"]) == "2026-08-31" and p["rows"][0]["sku"] == "BTESTSKU" and p["rows"][1]["partner"] == "BTESTSUM"

    # the background job: create (fake Acronis) → stored → download → import
    from app.models.acronis import AcronisSettings, AcrRemoteReport
    from app.services.acronis import store

    class Fake:
        created = []

        async def create_usage_report(self, body):
            Fake.created.append(body)
            return {"id": "rep-1"}

        async def get(self, path, params=None, tenant_id=None):
            return {"items": [{"id": "s1", "status": "saved", "report_format": "csv"}]}

        async def get_bytes(self, path, tenant_id=None):
            return summary
    monkeypatch.setattr(store, "build_client", lambda *a, **k: Fake())

    async def run():
        async with AsyncSessionLocal() as db:
            conn = AcronisSettings(name="btest fetch", enabled=True, tenant_id="btest-tenant", options={})
            db.add(conn)
            await db.flush()
            from datetime import date
            job = AcrRemoteReport(connection_id=conn.id, period_start=date(2026, 8, 1), period_end=date(2026, 8, 31), requested_by="btest")
            db.add(job)
            await db.commit()
            await billing.fetch_report(db, job.id, poll_seconds=0, attempts=1)
            job = await db.get(AcrRemoteReport, job.id)
            out = (job.status, job.rows, job.report_id)
            imp = await db.get(AcrBillingImport, job.import_id)
            imp.filename = "btest-" + imp.filename            # cleaned up with the module
            await db.delete(job)
            await db.commit()
            return out
    assert client.portal.call(run) == ("imported", 2, "rep-1")
    body = Fake.created[0]
    assert body["schedule"] == {"type": "once"} and body["result_action"] == "save" and body["parameters"]["period"] == {"start": "2026-08-01", "end": "2026-08-31"}
    skus = {s["sku"]: s for s in client.get("/api/acronis/billing/skus", headers=h["r"]).json()}
    assert skus["BTESTSKU"]["description"] == "Cloud Storage (loc) used - Class 2" and skus["BTESTSKU"]["price"] is None
    assert client.post("/api/acronis/billing/fetch", headers=h["r"], json={"months": ["2026-08"]}).status_code == 403
    assert client.post("/api/acronis/billing/fetch", headers=h["w"], json={"months": ["2026-13"]}).status_code in (409, 422)


def test_acronis_report_columns(ctx):
    """Location / Metric unit / Beginning of the billing period / Quota / Production / Trial of Acronis's report are kept and shown."""
    client, h = ctx
    data = ("\ufeffsep=,\nTenant name,BTESTCOL\nReport type,Current usage\nValid for,2026-04-29\n\n\n"
            "Tenant name,Identifier,Type,Status,Mode,Usage calculation mode,Service name,Edition,Metric name,Location,Metric unit,Beginning of the billing period,Quota,Production usage,Trial usage,Total usage,Price\n"
            '/BTESTCOL,,Partner,Enabled,,Last day,Cyber Protection,Per workload,"Cloud Storage (UK - x) used - Total",Acronis Cloud,GB,2026-04-01,6144.00,300.50,20.00,320.50,N/A\n'
            '/BTESTCOL,,Partner,Enabled,,Last day,Cyber Protection,,Local Storage used total,,GB,2026-04-01,Unlimited,10,0,10,N/A\n').encode()
    p = billing.parse_usage_csv(data)
    cloud = p["rows"][0]
    assert cloud["storage_type"] == "Acronis Cloud" and str(cloud["period_begin"]) == "2026-04-01"
    assert round(cloud["quota"] / GB, 2) == 6144.0 and round(cloud["production"] / GB, 2) == 300.5 and round(cloud["trial"] / GB, 2) == 20.0
    assert p["rows"][1]["quota"] is None                                                       # Unlimited
    assert _up(client, h["w"], "btest-col.csv", data).status_code == 200
    cfg = {"from": "2026-04-01", "to": "2026-04-30", "tenants": ["/BTESTCOL"], "layout": "rows",
           "extra_columns": ["storage_type", "unit", "period_begin", "quota", "production", "trial", "total"]}
    rep = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": cfg}).json()
    d = next(x for x in rep["detail"] if x["metric"].startswith("Cloud"))
    assert (d["storage_type"], d["period_begin"], d["quota"], d["production"], d["trial"], d["value"]) == ("Acronis Cloud", "2026-04-01", 6144.0, 300.5, 20.0, 320.5)
    piv = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {**cfg, "layout": "pivot"}}).json()
    assert piv["rows"][0]["extra"]["Local Storage used total"]["quota"] is None
    x = client.post("/api/acronis/billing/report/export?fmt=csv", headers=h["r"], json={"config": cfg, "title": "btest"})
    head = x.content.decode("utf-8-sig").splitlines()[0]
    assert "Location,Metric unit,Beginning of the billing period,Quota,Production usage,Trial usage,Total usage" in head
    assert "Unlimited" in x.content.decode("utf-8-sig")


def test_report_sku_and_price(ctx, monkeypatch):
    """Owner 2026-11-14: the usage report shows each metric's SKU, our price (Acronis at our tier) and the amount; our price to
    customers and its amount only for who has acronis.finance."""
    client, h = ctx
    from app.routers import acronis_billing as rb
    from app.services.acronis import finance

    async def fake_pricing(db, month):
        return {"tier": "C7", "cost_list": None, "sale_list": None, "names": {"SPFAMSENS": "Backup - WL - VM"},
                "cost": {"SPDAMSENS": 0.0209, "SPFAMSENS": 5.15}, "sale": {"SPDAMSENS": 0.0232, "SPFAMSENS": 5.58}}
    monkeypatch.setattr(finance, "pricing_for", fake_pricing)
    data = ("\ufeffsep=,\nTenant name,BTESTSKU\nReport type,Summary for period\nReporting period,2026-03-01 - 2026-03-31\n\n\n"
            "Tenant name,Identifier,Type,Status,Mode,Usage calculation mode,Service name,Edition,Metric name,Location,Metric unit,Beginning of the billing period,Quota,Production usage,Trial usage,Total usage,SKU\n"
            '/BTESTSKU,,Partner,Enabled,,Last day,Cyber Protection,Per workload,"Cloud Storage (tlv) used - Class 2",Acronis Cloud,GB,2026-03-01,Unlimited,1000,0,1000,SPDAMSENS\n'
            "/BTESTSKU,,Partner,Enabled,,Last day,Cyber Protection,Per workload,VMs protected,,,2026-03-01,Unlimited,2,0,2,SPFAMSENS\n"
            "/BTESTSKU,,Partner,Enabled,,Last day,Cyber Protection,,Local Storage used total,,GB,2026-03-01,Unlimited,10,0,10,\n"
            # a partner with three end customers: Acronis invoices each of them, every line rounded (docs/acronis/FINANCE.md)
            '/BTESTSKU2,,Partner,Enabled,,Last day,Cyber Protection,Per workload,"Cloud Storage (tlv) used - Class 2",Acronis Cloud,GB,2026-03-01,Unlimited,99.9,0,99.9,SPDAMSENS\n'
            "/BTESTSKU2,,Partner,Enabled,,Last day,Cyber Protection,Per workload,VMs protected,,,2026-03-01,Unlimited,1,2,3,SPFAMSENS\n"
            + "".join(f'/BTESTSKU2/K{i},,Customer,Enabled,,Last day,Cyber Protection,Per workload,"Cloud Storage (tlv) used - Class 2",Acronis Cloud,GB,2026-03-01,Unlimited,33.3,0,33.3,SPDAMSENS\n'
                      for i in (1, 2, 3))).encode()
    assert _up(client, h["w"], "btest-sku.csv", data).status_code == 200
    cfg = {"from": "2026-03-01", "to": "2026-03-31", "tenants": ["/BTESTSKU"], "layout": "rows",
           "metrics": ["Cloud Storage (tlv) used - Class 2", "VMs protected", "Local Storage used total"],
           "extra_columns": ["sku", "price", "amount", "sale_price", "sale_amount"]}
    rep = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": cfg}).json()
    by = {d["metric"]: d for d in rep["detail"]}
    assert (by["VMs protected"]["sku"], by["VMs protected"]["price"], by["VMs protected"]["amount"]) == ("SPFAMSENS", 5.15, 10.3)
    assert by["Cloud Storage (tlv) used - Class 2"]["amount"] == round(1000 * 0.0209, 2)
    assert by["Local Storage used total"]["sku"] is None and by["Local Storage used total"]["price"] is None     # not billed by a SKU
    assert rep["config"]["extra_columns"] == ["sku", "price", "amount"] and "sale_price" not in by["VMs protected"]   # no acronis.finance
    assert rep["money"] == {"amount": round(10.3 + 20.9, 2)} and rep["price_tier"] == "C7"
    billed = {m["metric"]: m for m in rep["available"]["metrics"]}
    assert billed["VMs protected"]["billed"] and not billed["Local Storage used total"]["billed"]      # «מדדים לחיוב» picks the metrics with a priced SKU
    assert billed["VMs protected"]["skus"] == [{"sku": "SPFAMSENS", "edition": "Per workload", "name": "Backup - WL - VM", "price": 5.15}]
    assert billed["Local Storage used total"]["skus"] == []                                  # no SKU: information only
    # a partner's amount is the sum of its end customers' rounded lines: 3 × round(33.3 × 0.0209) = 2.10, not 99.9 × 0.0209 = 2.09;
    # only the production usage is charged (1 VM, the 2 on trial are not)
    p2 = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {**cfg, "tenants": ["/BTESTSKU2"]}}).json()
    c2 = {d["metric"]: d for d in p2["detail"]}
    cl2 = c2["Cloud Storage (tlv) used - Class 2"]
    assert cl2["amount"] == 2.10 and [(x["name"], x["qty"], x["amount"]) for x in cl2["parts"]] == [("K1", 33.3, 0.7), ("K2", 33.3, 0.7), ("K3", 33.3, 0.7)]
    assert (c2["VMs protected"]["value"], c2["VMs protected"]["production"], c2["VMs protected"]["amount"]) == (3, 1, 5.15)
    assert p2["money"] == {"amount": 7.25} and p2["money_totals"]["VMs protected"] == {"amount": 5.15}
    # «הכול»: the partner and its customers are shown, and counted once
    al = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {
        **cfg, "level": "all", "layout": "pivot", "tenants": ["/BTESTSKU2"] + [f"/BTESTSKU2/K{i}" for i in (1, 2, 3)]}}).json()
    assert [(r["tenant"], r["nested"]) for r in al["rows"]] == [("BTESTSKU2", False), ("K1", True), ("K2", True), ("K3", True)]
    assert al["totals"]["Cloud Storage (tlv) used - Class 2"] == 99.9 and al["money"] == {"amount": 7.25}
    local = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {**cfg, "metrics": ["Local Storage used total"]}}).json()
    assert local["money"] == {"amount": None}                                                 # nothing priced: «—», not $0
    piv = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {**cfg, "layout": "pivot"}}).json()
    assert piv["rows"][0]["extra"]["VMs protected"]["amount"] == 10.3
    x = client.post("/api/acronis/billing/report/export?fmt=csv", headers=h["r"], json={"config": cfg, "title": "btest"}).content.decode("utf-8-sig")
    assert "SKU,מחיר Acronis ($),סכום Acronis ($)" in x.splitlines()[0] and "מחיר ללקוח" not in x
    monkeypatch.setattr(rb, "user_can", lambda user, key, level="read": True)                 # who has acronis.finance
    rep = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": cfg}).json()
    vm = next(d for d in rep["detail"] if d["metric"] == "VMs protected")
    assert (vm["sale_price"], vm["sale_amount"]) == (5.58, 11.16) and rep["money"]["sale_amount"] == round(11.16 + 23.2, 2)
    assert rep["config"]["extra_columns"] == cfg["extra_columns"]
    p2 = client.post("/api/acronis/billing/report", headers=h["r"], json={"config": {**cfg, "tenants": ["/BTESTSKU2"]}}).json()
    assert next(d for d in p2["detail"] if d["metric"].startswith("Cloud"))["sale_amount"] == 2.32      # we charge the partner as one row: 99.9 × 0.0232
    st = client.get("/api/acronis/billing/status", headers=h["r"]).json()
    assert {"month", "reports", "invoice", "tier", "cost_list"} <= set(st)
    xl = client.post("/api/acronis/billing/report/export?fmt=xlsx", headers=h["r"], json={"config": cfg, "title": "btest"})
    ws = openpyxl.load_workbook(io.BytesIO(xl.content)).active
    assert any(r[0] == "סכום ללקוח ($)" and r[1] == rep["money"]["sale_amount"] for r in ws.iter_rows(values_only=True))


def test_invoice_math():
    s = invoicing.normalize({"currency": "USD", "vat_mode": "add", "vat_percent": 17, "qty_rounding": "up_1", "discount_percent": 10,
                             "lines": [{"metric": "m", "label": "M", "unit_price": 2, "free_units": 5, "min_charge": 0}], "fixed": [{"label": "F", "amount": 10}]})
    assert invoicing.normalize({"currency": "XXX", "vat_percent": 500})["currency"] == "ILS" and invoicing.normalize({"vat_percent": 500})["vat_percent"] == 100
    data = {"settings": s, "lines": [{"qty": 10.2, "free_units": 5, "unit_price": 2, "min_charge": 0, "manual_amount": None, "enabled": True}],
            "fixed": [{"label": "F", "amount": 10, "enabled": True}]}
    t = invoicing.totals(data)
    assert t["lines"][0]["billable"] == 6 and t["lines"][0]["amount"] == 12          # (10.2 − 5) → up to 6 × 2
    assert (t["subtotal"], t["discount"], t["net"], t["vat"], t["total"]) == (22, 2.2, 19.8, 3.37, 23.17)
    # prices include VAT; a minimum per line and per invoice; whole amounts
    s2 = invoicing.normalize({**s, "vat_mode": "included", "vat_percent": 18, "discount_percent": 0, "minimum_total": 100, "money_rounding": "whole_up"})
    t2 = invoicing.totals({"settings": s2, "lines": [{"qty": 1, "free_units": 0, "unit_price": 1, "min_charge": 30, "manual_amount": None, "enabled": True}], "fixed": []})
    assert t2["lines"][0]["amount"] == 30 and t2["lines"][0]["note"] == "חיוב מינימום" and t2["minimum_topup"] == 70 and t2["total"] == 100
    assert t2["vat"] == 16 and t2["net"] == 84                                           # 100 − 100/1.18 = 15.25 → 16 (up)
    assert [invoicing.round_qty(41.2, m) for m in ("none", "up_1", "nearest_1", "down_1", "up_10", "up_100")] == [41.2, 42, 41, 41, 50, 100]


def test_tariffs_plans_invoices(ctx):
    client, h = ctx
    tariff = {"name": "btest tariff", "is_default": False, "settings": {
        "currency": "ILS", "vat_mode": "add", "vat_percent": 18, "qty_rounding": "up_1", "discount_percent": 10,
        "lines": [{"metric": "Local Storage used total", "label": "Local", "unit_price": 0.1, "free_units": 100},
                  {"metric": "Cloud Storage used - Total", "label": "Cloud", "unit_price": 0.5}],
        "fixed": [{"label": "ניהול", "amount": 50}]}}
    assert client.post("/api/acronis/billing/tariffs", headers=h["r"], json=tariff).status_code == 403
    t = client.post("/api/acronis/billing/tariffs", headers=h["w"], json=tariff)
    assert t.status_code == 200, t.text
    tid = t.json()["id"]
    assert client.post("/api/acronis/billing/tariffs", headers=h["w"], json=tariff).status_code == 409
    period = {"from": "2026-06-01", "to": "2026-06-30"}
    plans = client.get("/api/acronis/billing/plans", headers=h["r"], params=period).json()
    assert any(p["path"] == "/BTEST" for p in plans)
    assert client.put("/api/acronis/billing/plans", headers=h["w"], json={"tenant_path": "/BTEST", "tenant_name": "BTEST", "tariff_id": tid,
                                                                         "bill_to": "BTEST בע\"מ"}).status_code == 200
    # June of /BTEST (test_import_and_report): Local 300 GB, Cloud 40 + 6 = 46 GB on the last day
    pv = client.post("/api/acronis/billing/invoices/preview", headers=h["r"], json={**period, "tenants": ["/BTEST"]}).json()[0]
    lines = {l["label"]: l for l in pv["data"]["lines"]}
    assert (lines["Local"]["billable"], lines["Local"]["amount"], lines["Cloud"]["amount"]) == (200, 20, 23)
    assert (pv["data"]["subtotal"], pv["data"]["discount"], pv["net"], pv["vat"], pv["total"]) == (93, 9.3, 83.7, 15.07, 98.77)
    assert pv["data"]["bill_to"] == 'BTEST בע"מ' and pv["data"]["source"] == "btest tariff"

    assert client.post("/api/acronis/billing/invoices", headers=h["r"], json={**period, "tenants": ["/BTEST"]}).status_code == 403
    assert client.post("/api/acronis/billing/invoices", headers=h["w"], json={**period, "tenants": ["/BTEST"]}).json() == {"made": 1, "kept": 0}
    inv = next(i for i in client.get("/api/acronis/billing/invoices", headers=h["r"], params=period).json() if i["tenant_path"] == "/BTEST")
    assert inv["status"] == "draft" and inv["total"] == 98.77
    # by hand: a line with a fixed amount, no discount
    ls = inv["data"]["lines"] + [{"label": "התקנה", "qty": 1, "unit_price": 0, "manual_amount": 100}]
    e = client.put(f"/api/acronis/billing/invoices/{inv['id']}", headers=h["w"], json={"lines": ls, "settings": {"discount_percent": 0}}).json()
    assert e["net"] == 193 and e["total"] == 227.74
    assert client.put(f"/api/acronis/billing/invoices/{inv['id']}", headers=h["w"], json={"status": "approved"}).json()["status"] == "approved"
    assert client.put(f"/api/acronis/billing/invoices/{inv['id']}", headers=h["w"], json={"lines": []}).status_code == 409
    assert client.post("/api/acronis/billing/invoices", headers=h["w"], json={**period, "tenants": ["/BTEST"], "replace": True}).json() == {"made": 0, "kept": 1}
    assert client.delete(f"/api/acronis/billing/invoices/{inv['id']}", headers=h["w"]).status_code == 409
    x = client.get("/api/acronis/billing/invoices/export", headers=h["r"], params={"ids": str(inv["id"]), "fmt": "xlsx"})
    ws = openpyxl.load_workbook(io.BytesIO(x.content)).active
    assert ws.sheet_view.rightToLeft and 'BTEST בע"מ' in ws["A1"].value and any(c.value == 227.74 for row in ws.iter_rows() for c in row)
    assert "התקנה" in client.get("/api/acronis/billing/invoices/export", headers=h["r"], params={"ids": str(inv["id"]), "fmt": "csv"}).content.decode("utf-8-sig")
    # own settings of the partner win over the tariff
    own = {**tariff["settings"], "currency": "USD", "vat_mode": "none", "discount_percent": 0, "fixed": []}
    client.put("/api/acronis/billing/plans", headers=h["w"], json={"tenant_path": "/BTEST", "tenant_name": "BTEST", "tariff_id": tid, "custom": own})
    pv2 = client.post("/api/acronis/billing/invoices/preview", headers=h["r"], json={**period, "tenants": ["/BTEST"]}).json()[0]
    assert pv2["currency"] == "USD" and pv2["total"] == 43 and pv2["data"]["source"] == "custom"
    assert client.delete(f"/api/acronis/billing/tariffs/{tid}", headers=h["w"]).json()["ok"]


def test_snapshot_per_connection(ctx):
    """Two accounts whose roots have the same name (IL / EU): each connection's day is its own — no clash (2026-10-07)."""
    client, _ = ctx
    from datetime import date

    async def go():
        async with AsyncSessionLocal() as db:
            for cid in (90901, 90902):
                db.add(AcrTenant(uuid=f"btest-snap-{cid}", name="BTESTSNAP", kind="partner", path="BTESTSNAP", connection_id=cid))
                db.add(AcrUsage(tenant_uuid=f"btest-snap-{cid}", name="local_storage", usage_name="local_storage", edition="", value=GB * cid,
                                unit="bytes", connection_id=cid))
            await db.commit()
            day = date(2020, 1, 2)
            n1 = await billing.snapshot_api(db, day, 90901)
            n2 = await billing.snapshot_api(db, day, 90902)
            await billing.snapshot_api(db, day, 90901)          # the same day again replaces only its own rows
            await db.commit()
            rows = (await db.execute(select(AcrUsageHistory).where(AcrUsageHistory.tenant_uuid.like("btest-snap-%")))).scalars().all()
            return n1, n2, sorted((r.source_key, round(r.value / GB), r.tenant_kind, r.production == r.value) for r in rows)
    n1, n2, rows = client.portal.call(go)
    assert n1 == n2 == 1
    assert rows == [("api:90901", 90901, "root", True), ("api:90902", 90902, "root", True)]


def test_sync_run_finishes_after_a_failed_part(ctx):
    """A part that fails rolls the session back — the run must still be closed (it stayed «running» before 2026-10-07)."""
    client, _ = ctx
    from app.services.acronis import sync
    from app.services.acronis.client import AcronisError

    class Broken:
        async def get(self, *a, **k):
            raise AcronisError("boom", 500)

    async def go():
        async with AsyncSessionLocal() as db:
            rec = await sync.run(db, Broken(), "btest-root", "manual", parts=("alerts",), conn_id=90901)
            return rec.status, rec.finished_at is not None, (rec.errors or [{}])[0].get("step")
    status, finished, step = client.portal.call(go)
    assert status in ("partial", "error") and finished and step == "alerts"


def test_portfolio_acronis_tab_permission(ctx):
    """«תיק לקוח» → Acronis with portfolio.acronis only (no acronis.view): the customer linked to a portal company, never
    another customer or the module's screens; write = linking the company (2026-10-07)."""
    client, _ = ctx
    import uuid as _uuid
    from app.models.acronis import AcrCompanyLink, AcrDevice
    from app.models.company import Company

    async def setup():
        async with AsyncSessionLocal() as db:
            comp = Company(name=f"{PREFIX}_co", slug=f"{PREFIX}-co")
            db.add(comp)
            for uid in ("btest-pa-linked", "btest-pa-other"):
                db.add(AcrTenant(uuid=uid, name=uid, kind="customer", path=uid, customer_uuid=uid))
                db.add(AcrDevice(resource_id=f"{uid}-dev", customer_uuid=uid, tenant_uuid=uid, name="pc", type="resource.machine"))
            await db.flush()
            db.add(AcrCompanyLink(company_id=str(comp.id), tenant_uuid="btest-pa-linked"))
            tokens = {}
            for n, lvl in (("pr", "read"), ("pw", "write")):
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions({"portfolio.acronis": lvl}))
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            await db.commit()
            return str(comp.id), tokens

    async def cleanup(cid):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AcrCompanyLink).where(AcrCompanyLink.company_id == cid))
            await db.execute(delete(AcrDevice).where(AcrDevice.customer_uuid.like("btest-pa-%")))
            await db.execute(delete(Company).where(Company.id == _uuid.UUID(cid)))
            await db.commit()
    cid, t = client.portal.call(setup)
    try:
        r = t["pr"]
        assert client.get(f"/api/acronis/links/company/{cid}", headers=r).json()["tenant_uuid"] == "btest-pa-linked"
        for path in ("/customers/btest-pa-linked", "/devices?customer=btest-pa-linked", "/archives?customer=btest-pa-linked",
                     "/alerts?customer=btest-pa-linked", "/trends?customer=btest-pa-linked", "/devices/btest-pa-linked-dev"):
            assert client.get("/api/acronis" + path, headers=r).status_code == 200, path
        for path in ("/customers/btest-pa-other", "/devices?customer=btest-pa-other", "/devices", "/alerts", "/archives",
                     "/devices/btest-pa-other-dev", "/overview", "/links"):
            assert client.get("/api/acronis" + path, headers=r).status_code == 403, path
        assert [c["uuid"] for c in client.get("/api/acronis/customers", headers=r).json() if c["uuid"].startswith("btest-pa")] == ["btest-pa-linked"]
        assert client.put("/api/acronis/links", headers=r, json={"company_id": cid, "tenant_uuid": "btest-pa-other"}).status_code == 403
        # write: may see every customer to choose from and link the company
        w = t["pw"]
        assert {"btest-pa-linked", "btest-pa-other"} <= {c["uuid"] for c in client.get("/api/acronis/customers", headers=w).json()}
        # a company may have several Acronis customers (owner 2026-10-30), each shown with its own tab; a customer belongs to one company only
        assert client.put("/api/acronis/links", headers=w, json={"company_id": cid, "tenant_uuid": "btest-pa-other"}).status_code == 200
        assert client.put("/api/acronis/links", headers=w, json={"company_id": cid, "tenant_uuid": "btest-pa-other"}).status_code == 200     # again: no duplicate
        info = client.get(f"/api/acronis/links/company/{cid}", headers=w).json()
        assert [x["tenant_uuid"] for x in info["tenants"]] == ["btest-pa-linked", "btest-pa-other"] and info["tenant_uuid"] == "btest-pa-linked"
        assert client.get("/api/acronis/customers/btest-pa-other", headers=w).status_code == 200      # both are the company's now
        assert client.get("/api/acronis/customers/btest-pa-linked", headers=w).status_code == 200

        async def second_company():
            async with AsyncSessionLocal() as db:
                c2 = Company(name=f"{PREFIX}_co2", slug=f"{PREFIX}-co2")
                db.add(c2)
                await db.commit()
                return str(c2.id)
        cid2 = client.portal.call(second_company)
        try:
            r3 = client.put("/api/acronis/links", headers=w, json={"company_id": cid2, "tenant_uuid": "btest-pa-other"})
            assert r3.status_code == 409 and "בטלו" in r3.json()["detail"]                                # an account is linked to one company only
            assert client.delete(f"/api/acronis/links/{cid}/btest-pa-other", headers=r).status_code == 403
            assert client.delete(f"/api/acronis/links/{cid}/btest-pa-other", headers=w).status_code == 200
            assert client.get("/api/acronis/customers/btest-pa-other", headers=w).status_code == 403      # cancelled, the other one stays
            assert client.get("/api/acronis/customers/btest-pa-linked", headers=w).status_code == 200
            assert client.put("/api/acronis/links", headers=w, json={"company_id": cid2, "tenant_uuid": "btest-pa-other"}).status_code == 200   # free again
            assert client.put("/api/acronis/links", headers=w, json={"company_id": cid2, "tenant_uuid": None}).status_code == 200
        finally:
            client.portal.call(lambda: _del_company(cid2))
        assert client.put("/api/acronis/links", headers=w, json={"company_id": cid, "tenant_uuid": None}).status_code == 200      # null = cancel all
        assert client.get("/api/acronis/customers/btest-pa-linked", headers=w).status_code == 403
    finally:
        client.portal.call(cleanup, cid)


async def _del_company(cid):
    import uuid as _uuid
    from app.models.acronis import AcrCompanyLink
    from app.models.company import Company
    async with AsyncSessionLocal() as db:
        await db.execute(delete(AcrCompanyLink).where(AcrCompanyLink.company_id == cid))
        await db.execute(delete(Company).where(Company.id == _uuid.UUID(cid)))
        await db.commit()


def test_customer_consoles_link_to_its_data_centers(ctx):
    """The customer's name opens the Acronis management portal of the data center(s) its data comes from (2026-10-10):
    the tenant's connection plus the connections of its devices; one link per connection (nothing is called in Acronis)."""
    client, _ = ctx
    from app.models.acronis import AcronisSettings, AcrDevice
    from app.routers.acronis_data import _consoles

    async def go():
        async with AsyncSessionLocal() as db:
            a = AcronisSettings(name=f"{PREFIX} IL", datacenter_url="https://il01-cloud.acronis.com/")
            b = AcronisSettings(name=f"{PREFIX} UK", datacenter_url="https://uk01-cloud.acronis.com")
            db.add_all([a, b])
            await db.flush()
            t = AcrTenant(uuid="btest-console", name="c", kind="customer", path="c", customer_uuid="btest-console", connection_id=a.id)
            db.add(t)
            await db.flush()
            one = await _consoles(db, t, [])
            db.add(AcrDevice(resource_id="btest-console-dev", customer_uuid="btest-console", tenant_uuid="btest-console", name="pc",
                             type="resource.machine", connection_id=b.id))
            await db.flush()
            two = await _consoles(db, t, [])
            await db.rollback()
            return one, two
    one, two = client.portal.call(go)
    assert [c["url"] for c in one] == ["https://il01-cloud.acronis.com/mc/app;group=btest-console"]
    assert [c["name"] for c in two] == [f"{PREFIX} IL", f"{PREFIX} UK"] and two[1]["url"].startswith("https://uk01-cloud.acronis.com/mc/")


def test_slow_report_waits_and_acronis_file_beats_api_snapshot(ctx, monkeypatch):
    """Owner 2026-11-02: the EU data centre makes a report in up to an hour (not an error); a report from Acronis wins over our API snapshot."""
    from datetime import date, datetime, timezone
    from app.models.acronis import AcrRemoteReport
    from app.services.acronis import store

    assert billing.last_closed_day(datetime(2026, 11, 2, 2, 0, tzinfo=timezone.utc)) == date(2026, 11, 1)   # 04:00 in Israel: yesterday by the Israeli date
    assert billing.last_closed_day(datetime(2026, 11, 1, 22, 30, tzinfo=timezone.utc)) == date(2026, 11, 1)  # already Nov 2 in Israel

    class Slow:
        async def create_usage_report(self, body):
            return {"id": "rep-slow"}

        async def get(self, path, params=None, tenant_id=None):
            return {"items": [{"id": "s1", "status": "pending", "report_format": "csv"}]}
    monkeypatch.setattr(store, "build_client", lambda *a, **k: Slow())

    async def run():
        async with AsyncSessionLocal() as db:
            conn = AcronisSettings(name="btest slow", enabled=True, tenant_id="btest-slow", options={})
            db.add(conn)
            await db.flush()
            job = AcrRemoteReport(connection_id=conn.id, period_start=date(2026, 10, 1), period_end=date(2026, 10, 31), requested_by="btest")
            db.add(job)
            await db.commit()
            pending = await billing.fetch_report(db, job.id, poll_seconds=0, attempts=1, give_up=False)
            job = await db.get(AcrRemoteReport, job.id)
            waiting = (pending, job.status, job.error)
            gave_up = (await billing.fetch_report(db, job.id, poll_seconds=0, attempts=1), (await db.get(AcrRemoteReport, job.id)).status)
            await db.delete(await db.get(AcrRemoteReport, job.id))
            await db.delete(await db.get(AcronisSettings, conn.id))
            await db.commit()
            return waiting, gave_up
    assert client_call(ctx, run) == ((True, "waiting", None), (False, "error"))

    async def precedence():
        async with AsyncSessionLocal() as db:
            base = dict(day=date(2026, 10, 31), tenant_path="/BTESTPREC", tenant_name="BTESTPREC", tenant_kind="partner", edition="", metric="Local Storage used total", unit="bytes")
            db.add(AcrUsageHistory(source="csv", source_key="csv:btest", value=7041.09 * GB, **base))
            await db.flush()
            db.add(AcrUsageHistory(source="api", source_key="api:btest", value=7034.56 * GB, **base))      # newer id
            await db.commit()
            from app.services.acronis import invoicing
            q = await invoicing.quantities(db, "/BTESTPREC", date(2026, 10, 31), date(2026, 10, 31), "last")
            await db.execute(delete(AcrUsageHistory).where(AcrUsageHistory.tenant_path == "/BTESTPREC"))
            await db.commit()
            return round(q["Local Storage used total"]["qty"], 2)
    assert client_call(ctx, precedence) == 7041.09


def test_report_removed_in_acronis_is_made_again_once_a_day(ctx, monkeypatch):
    """Owner's bug 2026-11-14: «לטעון מחדש» of a month loaded on 7.10 reused that report; Acronis had removed it (404) and the job
    waited 4 hours on «ממתין לדוח» — and the month left the usage report meanwhile. Owner «да сделай»: a removed report is made
    again — once a day at most; a second removal the same day ends the wait (a loaded month back to «נטען» with its data and a
    note, an unloaded one an error). A report made minutes ago keeps waiting."""
    from datetime import date, datetime, timedelta, timezone
    from app.models.acronis import AcrRemoteReport
    from app.services.acronis import store
    from app.services.acronis.client import AcronisError
    made = []

    class Gone:
        async def create_usage_report(self, body):
            made.append(body)
            return {"id": "rep-new"}

        async def get(self, path, params=None, tenant_id=None):
            raise AcronisError("HTTP 404: report with id None was not found", 404)
    monkeypatch.setattr(store, "build_client", lambda *a, **k: Gone())

    async def run():
        async with AsyncSessionLocal() as db:
            conn = AcronisSettings(name="btest gone", enabled=True, tenant_id="btest-gone", options={})
            imp = AcrBillingImport(kind="usage", filename="btest-gone.csv", account="btest gone", period_day=date(2026, 8, 31), rows=1)
            db.add_all([conn, imp])
            await db.flush()
            old = datetime.now(timezone.utc) - timedelta(days=38)
            loaded = AcrRemoteReport(connection_id=conn.id, period_start=date(2026, 8, 1), period_end=date(2026, 8, 31), requested_by="btest",
                                     report_id="rep-old", status="queued", import_id=imp.id, created_at=old)
            # made again 2 hours ago (its new report is gone too): no third one today
            again = AcrRemoteReport(connection_id=conn.id, period_start=date(2026, 5, 1), period_end=date(2026, 5, 31), requested_by="btest",
                                    report_id="rep-again", status="queued", import_id=imp.id, created_at=datetime.now(timezone.utc) - timedelta(hours=2),
                                    remakes=1, remade_at=datetime.now(timezone.utc) - timedelta(hours=2))
            never = AcrRemoteReport(connection_id=conn.id, period_start=date(2026, 7, 1), period_end=date(2026, 7, 31), requested_by="btest",
                                    report_id="rep-old2", status="queued", created_at=old, remakes=1,
                                    remade_at=datetime.now(timezone.utc) - timedelta(hours=3))
            fresh = AcrRemoteReport(connection_id=conn.id, period_start=date(2026, 6, 1), period_end=date(2026, 6, 30), requested_by="btest",
                                    report_id="rep-fresh", status="queued", created_at=datetime.now(timezone.utc) - timedelta(minutes=5))
            db.add_all([loaded, again, never, fresh])
            await db.commit()
            out = []
            for j in (loaded, again, never, fresh):
                pending = await billing.fetch_report(db, j.id, poll_seconds=0, attempts=2, give_up=False)
                row = await db.get(AcrRemoteReport, j.id)
                await db.refresh(row)
                out.append((pending, row.status, bool(row.error), row.report_id, row.remakes))
            note = (await db.get(AcrRemoteReport, again.id)).error
            for j in (loaded, again, never, fresh):
                await db.delete(await db.get(AcrRemoteReport, j.id))
            await db.delete(await db.get(AcrBillingImport, imp.id))
            await db.delete(await db.get(AcronisSettings, conn.id))
            await db.commit()
            return out, note
    out, note = client_call(ctx, run)
    assert out == [(True, "waiting", False, "rep-new", 1),          # removed → made again, waits for the new one (404 now = on its way)
                   (False, "imported", True, "rep-again", 1),       # made again today already → back to «נטען», data kept
                   (False, "error", True, "rep-old2", 1),           # never loaded, made again today already → error
                   (True, "waiting", False, "rep-fresh", 0)]        # made minutes ago → keeps waiting
    assert "נשארו" in note and len(made) == 1 and made[0]["schedule"] == {"type": "once"} and made[0]["result_action"] == "save"


def client_call(ctx, fn):
    return ctx[0].portal.call(fn)


def test_auto_fetch_schedule_and_report_only_from_synced_reports(ctx):
    """Owner 2026-11-02: the 1st at 05:00 → the previous month; EU: a Saturday 1st → Friday (month so far) and the 1st (whole month);
    the usage report is built only from reports fetched from Acronis and says what is missing."""
    from datetime import date
    ap = billing.auto_period
    assert ap(date(2026, 10, 1)) == (date(2026, 9, 1), date(2026, 9, 30))
    assert ap(date(2026, 1, 1)) == (date(2025, 12, 1), date(2025, 12, 31)) and ap(date(2026, 10, 2)) == (date(2026, 9, 1), date(2026, 9, 30))  # retry days
    assert ap(date(2026, 10, 15)) is None and ap(date(2026, 10, 30), True) is None            # Nov 1 2026 is a Sunday: no shift
    assert ap(date(2026, 7, 31), True) == (date(2026, 7, 1), date(2026, 7, 30)) and ap(date(2026, 7, 31)) is None   # 1 Aug 2026 is a Saturday: EU asks on Friday
    assert ap(date(2026, 8, 1), True) == (date(2026, 7, 1), date(2026, 7, 31))                                # ...and again on the 1st for the whole month
    # EU «סוף החודש» (owner 2026-11-02): the last day asks for the month so far; a Saturday last day → Friday too
    me = lambda d: ap(d, False, "month_end")
    assert me(date(2026, 10, 31)) == (date(2026, 10, 1), date(2026, 10, 30))                  # Saturday: the last day itself...
    assert me(date(2026, 10, 30)) == (date(2026, 10, 1), date(2026, 10, 29))                  # ...and the Friday before it
    assert me(date(2026, 11, 30)) == (date(2026, 11, 1), date(2026, 11, 29)) and me(date(2026, 11, 29)) is None   # Monday: only the last day
    assert me(date(2026, 11, 1)) is None and me(date(2026, 10, 15)) is None and me(date(2026, 10, 29)) is None   # never on the 1st
    assert me(date(2028, 2, 29)) == (date(2028, 2, 1), date(2028, 2, 28))                       # leap year
    # the usage report: only the imports of reports fetched from Acronis; what is missing is listed for «סנכרון עכשיו»
    from app.models.acronis import AcronisSettings, AcrRemoteReport

    async def only_synced():
        async with AsyncSessionLocal() as db:
            conn = AcronisSettings(name="btest auto", enabled=True, tenant_id="btest-auto", options={})
            db.add(conn)
            await db.flush()
            base = dict(day=date(2026, 9, 30), tenant_path="/BTESTAUTO", tenant_name="BTESTAUTO", tenant_kind="partner", edition="", metric="Local Storage used total", unit="bytes")
            imp = AcrBillingImport(kind="usage", filename="btest-auto.csv", account="btest auto", period_day=date(2026, 9, 30), rows=1)
            db.add(imp)
            await db.flush()
            db.add(AcrUsageHistory(source="csv", source_key=f"csv:{imp.id}", value=5 * GB, **base))
            db.add(AcrUsageHistory(source="csv", source_key="csv:hand-uploaded", **{**base, "day": date(2026, 9, 29)}, value=99 * GB))   # a file by hand
            db.add(AcrUsageHistory(source="api", source_key="api:btest", **base, value=77 * GB))
            await db.commit()
            cfg = {"from": "2026-09-01", "to": "2026-09-30", "level": "all", "metrics": ["Local Storage used total"], "tenants": ["/BTESTAUTO"]}
            before = await billing.report(db, cfg)
            job = AcrRemoteReport(connection_id=conn.id, period_start=date(2026, 9, 1), period_end=date(2026, 9, 30), status="imported", import_id=imp.id)
            db.add(job)
            await db.commit()
            after = await billing.report(db, cfg)
            await db.delete(job)
            await db.execute(delete(AcrUsageHistory).where(AcrUsageHistory.tenant_path == "/BTESTAUTO"))
            await db.delete(imp)
            await db.delete(await db.get(AcronisSettings, conn.id))
            await db.commit()
            return before["no_data"], [m for m in before["missing"] if m["connection"] == "btest auto"], after["rows"][0]["values"], [m for m in after["missing"] if m["connection"] == "btest auto"]
    nd, miss, vals, miss2 = client_call(ctx, only_synced)
    assert nd and miss == [{"month": "2026-09", "connection_id": miss[0]["connection_id"], "connection": "btest auto"}]
    assert vals == {"Local Storage used total": 5.0} and miss2 == []          # neither the hand-uploaded file nor the API snapshot


def test_auto_mode_is_saved_per_connection_and_read_by_the_schedule(ctx):
    """The «מועד» of a connection (owner 2026-11-02): saved by PUT /billing/auto/{id}, listed by GET, an unknown value is refused, and
    the schedule reads it through `billing.auto_request` (an unknown stored value falls back to the 1st, logged)."""
    from datetime import date
    client, h = ctx

    async def mk():
        async with AsyncSessionLocal() as db:
            c = AcronisSettings(name="btest automode", enabled=True, tenant_id="btest-automode", options={})
            db.add(c)
            await db.commit()
            return c.id
    cid = client.portal.call(mk)
    url = f"/api/acronis/billing/auto/{cid}"
    mine = lambda: next(x for x in client.get("/api/acronis/billing/auto", headers=h["r"]).json() if x["connection_id"] == cid)
    assert mine()["mode"] == "prev_month" and not mine()["enabled"]                              # the default: as before
    assert client.put(url, headers=h["r"], json={"enabled": True, "mode": "month_end"}).status_code == 403   # read only
    assert client.put(url, headers=h["w"], json={"enabled": True, "mode": "weekly"}).status_code == 422
    assert client.put(url, headers=h["w"], json={"enabled": True, "mode": "month_end"}).status_code == 200
    assert mine()["mode"] == "month_end" and mine()["enabled"]

    async def options():
        async with AsyncSessionLocal() as db:
            return dict((await db.get(AcronisSettings, cid)).options)
    o = client.portal.call(options)
    assert billing.auto_request(o, date(2026, 11, 30)) == (date(2026, 11, 1), date(2026, 11, 29))    # month end: the last day
    assert billing.auto_request(o, date(2026, 11, 1)) is None                                           # ...and not the 1st
    assert billing.auto_request({"auto_fetch": True}, date(2026, 11, 1)) == (date(2026, 10, 1), date(2026, 10, 31))   # default mode
    assert billing.auto_request({"auto_mode": "bogus"}, date(2026, 11, 1)) == (date(2026, 10, 1), date(2026, 10, 31))
    assert billing.auto_request(None, date(2026, 11, 15)) is None
