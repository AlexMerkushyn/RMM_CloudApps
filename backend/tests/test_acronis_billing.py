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
from app.models.acronis import AcronisSettings, AcrBillingImport, AcrInvoiceLine, AcrTenant, AcrUsageHistory
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.acronis import billing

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
            await db.execute(delete(AcrBillingImport).where(AcrBillingImport.filename.like("%btest%")))
            await db.execute(delete(AcrTenant).where(AcrTenant.uuid.like("btest-%")))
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
    return client.post("/api/acronis/billing/import", headers=h, files={"file": (name, data)})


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
