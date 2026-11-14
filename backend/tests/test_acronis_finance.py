"""
Acronis finance (services/acronis/finance.py, routers/acronis_finance.py, docs/acronis/FINANCE.md): the Acronis price list (tiers,
thresholds), our sale prices (the Billing report), versions per month, the cost / revenue / profit of every top-level customer and
partner, Per workload ↔ Per gigabyte, the commitment, licensed machines without a backup, the API month so far, the permission.

The price tables are global: they are set aside before the module and put back after it (never lose the server's real prices).
Rows of this module: tenant paths «FTESTROOT / …», uuids / resource ids «ftest-…», files «ftest-…», months 2031-03 / 2031-04.
"""
import datetime as dt
import io

import openpyxl
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.acronis import (AcrBillingImport, AcrDevice, AcrFinanceSettings, AcrInvoiceLine, AcrPriceItem, AcrPriceList, AcrRemoteReport,
                                AcrTenant, AcrUsageHistory, AcronisSettings)
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.acronis import finance

PREFIX = "acrfintest"
GB = 1024 ** 3
STASHED = (AcrPriceList, AcrPriceItem, AcrFinanceSettings)


def cost_xlsx() -> bytes:
    """Like Acronis's file: an invoice sheet first, then «price» with the thresholds row under the header."""
    wb = openpyxl.Workbook()
    inv = wb.active
    inv.title = "1292662"
    inv.append(["Aaccount", "CustomerName", "SKU", "Quantity", "Total Price"])
    ws = wb.create_sheet("price")
    ws.append(["SKU Name", "DC group", "SKU", "Commitment 7", "Commitment 8"])
    ws.append([None, None, None, 10000, 15000])
    ws.append(["Backup - WL - Server - Acronis Cyber Protect Cloud", "All", "SPEAMSENS", 14.61, 14.03])
    ws.append(["Backup - WL - VM - Acronis Cyber Protect Cloud", "All", "SPFAMSENS", 5.15, 4.94])
    ws.append(["Backup - WL - Workstation - Acronis Cyber Protect Cloud", "All", "SPGAMSENS", 2.4, 2.3])
    ws.append(["Backup - WL - Acronis Hosted Storage for per Workload model (per GB) - G1 - Acronis Cyber Protect Cloud", "G1", "SPDAMSENS", 0.0209, 0.0203])
    ws.append(["Backup - GB - Acronis Hosted Storage (per GB) - G1 - Acronis Cyber Protect Cloud", "G1", "SPBAMSENS", 0.0768, 0.0745])
    ws.append(["Backup - GB - Customer Storage (per GB) - Acronis Cyber Protect Cloud", "All", "SP4BMSENS", 0.0372, 0.0361])
    ws.append(["Email Security - User - Acronis Cyber Protect Cloud\xa0\xa0 ", "All", "SO4AMSENS", 1.88, 1.84])
    ws.append(["Solution-based Licensing - Acronis Hosted Storage (per GB) - G1 - Acronis Cyber Protect Cloud", "G1", "SPSAMSENS", 0.0209, 0.0203])
    ws.append([None, None, None, None, None])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def sale_xlsx(vm_price: str = "5.58") -> bytes:
    """Acronis's Billing report («expenses-report»): numbers as text with thousands separators."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Product", "SKU", "Quantity", "Unit cost", "Total cost", "MoM growth"])
    ws.append(["Email Security - User", "SO4AMSENS", "1787.00", "2.04", "3,645.48", "0.73"])
    ws.append(["Backup - WL - VM", "SPFAMSENS", "66.00", vm_price, "368.28", None])
    ws.append(["Backup - WL - Acronis Hosted Storage (per GB) - G1", "SPDAMSENS", "94420.64", "0.0232", "2,190.56", None])
    ws.append(["Backup - WL - Workstation", "SPGAMSENS", "1", "2.60", "2.60", None])
    ws.append(["Backup - GB - Acronis Hosted Storage (per GB) - G1", "SPBAMSENS", "1", "0.0833", "0.08", None])
    ws.append(["Backup - GB - Customer Storage (per GB)", "SP4BMSENS", "1", "0.0404", "0.04", None])
    ws.append(["Total for the report period", None, None, None, "7,912.79", "0.67"])
    c = wb.create_sheet("Customers")
    c.append(["Customer", "Product", "SKU", "Quantity", "Unit cost", "Total cost", "MoM growth"])
    c.append(["Aboulafia", "Backup - WL - Server", "SPEAMSENS", "1.00", "15.85", "15.85", None])
    c.append(["Aboulafia", "Total for the report period", None, None, None, "15.85", None])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parse_price_files():
    p = finance.parse_cost_list(cost_xlsx())
    assert [(t["key"], t["threshold"]) for t in p["tiers"]] == [("C7", 10000.0), ("C8", 15000.0)]
    assert p["items"]["SPFAMSENS"]["prices"] == {"C7": 5.15, "C8": 4.94} and p["items"]["SPDAMSENS"]["dc_group"] == "G1"
    assert p["items"]["SO4AMSENS"]["name"] == "Email Security - User - Acronis Cyber Protect Cloud"        # no-break spaces trimmed
    s = finance.parse_sale_list(sale_xlsx())
    assert s["items"]["SO4AMSENS"]["price"] == 2.04 and s["items"]["SPEAMSENS"]["price"] == 15.85      # «Customers» adds what «Summary» lacks
    assert "Total for the report period" not in str(s["items"]) and s["conflicts"] == 0
    with pytest.raises(finance.FinanceFileError, match="מחירון העלות"):
        finance.parse_sale_list(cost_xlsx())
    with pytest.raises(finance.FinanceFileError, match="Commitment"):
        finance.parse_cost_list(sale_xlsx())
    assert finance.month_of_filename("1292662_Acronis_10-2026.xlsx") == dt.date(2026, 10, 1)
    assert finance.month_of_filename("expenses-report-2026-11-13.xlsx") == dt.date(2026, 11, 1)
    assert finance.month_of_filename("prices.xlsx") is None
    assert finance.classify("Backup - WL - Server - Acronis Cyber Protect Cloud") == ("Backup", "WL")
    assert finance.classify("Backup - GB - Customer Storage (per GB) - Acronis Cyber Protect Cloud") == ("Backup", "GB")
    assert finance.classify("Solution-based Licensing - Disaster Recovery - Acronis Hosted Public IP address")[1] == "solution"
    assert finance.classify("BDR - WL - VM (2 TB of Acronis Hosted Storage included) - G1")[1] == "bundle"
    assert finance.path_parts("Root / P / C") == (["P", "C"], True) and finance.path_parts("/P/C") == (["P", "C"], False)


@pytest.fixture(scope="module")
def ctx(app_client):
    stash: dict = {}

    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AcrUsageHistory).where(AcrUsageHistory.tenant_path.like("FTESTROOT%")))
            await db.execute(delete(AcrInvoiceLine).where(AcrInvoiceLine.customer.like("FTEST%")))
            await db.execute(delete(AcrRemoteReport).where(AcrRemoteReport.connection_id.in_(select(AcronisSettings.id).where(AcronisSettings.name.like("ftest%")))))
            await db.execute(delete(AcronisSettings).where(AcronisSettings.name.like("ftest%")))
            await db.execute(delete(AcrBillingImport).where(AcrBillingImport.filename.like("ftest-%")))
            await db.execute(delete(AcrDevice).where(AcrDevice.resource_id.like("ftest-%")))
            await db.execute(delete(AcrTenant).where(AcrTenant.uuid.like("ftest-%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def set_aside():
        async with AsyncSessionLocal() as db:
            for m in STASHED:
                stash[m] = [{c.name: getattr(r, c.name) for c in m.__table__.columns} for r in (await db.execute(select(m))).scalars().all()]
                await db.execute(delete(m))
            await db.commit()

    async def put_back():
        async with AsyncSessionLocal() as db:
            for m in STASHED:
                await db.execute(delete(m))
                if stash.get(m):
                    await db.execute(m.__table__.insert(), stash[m])
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            tokens = {}
            for n, perms in (("billing", {"acronis.billing": "write"}), ("r", {"acronis.finance": "read"}), ("w", {"acronis.finance": "write"})):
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
        app_client.portal.call(set_aside)
        tokens = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    try:
        yield app_client, tokens
    finally:
        app_client.portal.call(cleanup)
        app_client.portal.call(put_back)


def _upload(client, h, kind, name, data, month=None, preview=False):
    form = {"kind": kind, **({"month": month} if month else {})}
    return client.post(f"/api/acronis/finance/prices/{'preview' if preview else 'import'}", headers=h, data=form, files={"file": (name, data)})


def test_permission_and_price_versions(ctx):
    client, t = ctx
    assert client.get("/api/acronis/finance/prices", headers=t["billing"]).status_code == 403      # its own permission
    assert client.get("/api/acronis/finance/prices", headers=t["r"]).status_code == 200
    assert _upload(client, t["r"], "cost", "ftest-prices.xlsx", cost_xlsx()).status_code == 403
    assert _upload(client, t["w"], "cost", "ftest-prices.txt", b"x").status_code == 400

    pv = _upload(client, t["w"], "cost", "ftest-1292662_Acronis_03-2031.xlsx", cost_xlsx(), preview=True).json()
    assert pv["month"] == "2031-03" and pv["rows"] == 8 and len(pv["new"]) == 8 and pv["current"] and not pv["replaces"]
    assert not any(r["in_cost_list"] or r["prices"] for r in client.get("/api/acronis/finance/prices", headers=t["r"]).json()["rows"])   # a preview saves nothing
    assert _upload(client, t["w"], "cost", "ftest-1292662_Acronis_03-2031.xlsx", cost_xlsx()).json()["month"] == "2031-03"
    assert _upload(client, t["w"], "sale", "ftest-expenses.xlsx", sale_xlsx(), month="2031-03").status_code == 200
    d = client.get("/api/acronis/finance/prices", headers=t["r"]).json()
    assert d["tier"] == "C7" and [x["key"] for x in d["tiers"]] == ["C7", "C8"]
    vm = next(r for r in d["rows"] if r["sku"] == "SPFAMSENS")
    assert vm["cost"] == 5.15 and vm["sale_price"] == 5.58 and vm["margin"] == round((5.58 - 5.15) / 5.58 * 100, 1) and vm["model"] == "WL"
    assert next(r for r in d["rows"] if r["sku"] == "SPEAMSENS")["sale_price"] == 15.85

    # a later sale list changes one price, keeps the others; the March version still prices March
    pv = _upload(client, t["w"], "sale", "ftest-expenses.xlsx", sale_xlsx("6.00"), month="2031-04", preview=True).json()
    assert [c["sku"] for c in pv["changed"]] == ["SPFAMSENS"] and pv["changed"][0]["old"] == 5.58
    assert _upload(client, t["w"], "sale", "ftest-expenses.xlsx", sale_xlsx("6.00"), month="2031-04").status_code == 200
    d = client.get("/api/acronis/finance/prices", headers=t["r"]).json()
    assert next(r for r in d["rows"] if r["sku"] == "SPFAMSENS")["sale_price"] == 6.0
    assert next(r for r in d["rows"] if r["sku"] == "SPEAMSENS")["sale_price"] == 15.85         # carried forward

    async def march():
        async with AsyncSessionLocal() as db:
            return (await finance.pricing_for(db, dt.date(2031, 3, 1)))["sale"]["SPFAMSENS"], (await finance.pricing_for(db, dt.date(2031, 5, 1)))["sale"]["SPFAMSENS"]
    assert client.portal.call(march) == (5.58, 6.0)

    # typed price → the newest version; deleting the newest version brings back the earlier one
    assert client.put("/api/acronis/finance/prices/SPGAMSENS", headers=t["r"], json={"sale_price": 3}).status_code == 403
    assert client.put("/api/acronis/finance/prices/SPGAMSENS", headers=t["w"], json={"sale_price": 3}).status_code == 200
    row = next(r for r in client.get("/api/acronis/finance/prices", headers=t["r"]).json()["rows"] if r["sku"] == "SPGAMSENS")
    assert row["sale_price"] == 3.0 and row["sale_source"] == "manual"
    newest = next(v for v in d["versions"] if v["kind"] == "sale" and v["month"] == "2031-04")
    assert client.delete(f"/api/acronis/finance/prices/versions/{newest['id']}", headers=t["w"]).status_code == 200
    rows = {r["sku"]: r for r in client.get("/api/acronis/finance/prices", headers=t["r"]).json()["rows"]}
    assert rows["SPFAMSENS"]["sale_price"] == 5.58 and rows["SPGAMSENS"]["sale_price"] == 2.6
    # the settings: tier and the «no backup» days
    assert client.put("/api/acronis/finance/settings", headers=t["w"], json={"tier": "C8", "no_backup_days": 10}).json()["tier"] == "C8"
    assert client.get("/api/acronis/finance/prices", headers=t["r"]).json()["rows"] and \
        next(r for r in client.get("/api/acronis/finance/prices", headers=t["r"]).json()["rows"] if r["sku"] == "SPFAMSENS")["cost"] == 4.94
    assert client.put("/api/acronis/finance/settings", headers=t["w"], json={"tier": "C7", "no_backup_days": 7}).status_code == 200
    assert client.put("/api/acronis/finance/settings", headers=t["w"], json={"tier": "bad"}).status_code == 422


def _row(day, path, kind, metric, value, edition="Per workload", sku=None, unit="quantity", source_key=None, source="csv", storage=None):
    v = value * GB if unit == "bytes" else value
    return {"day": day, "source": source, "source_key": source_key, "tenant_uuid": None, "tenant_path": path, "tenant_name": path.split(" / ")[-1],
            "tenant_kind": kind, "partner": None, "service": "Cyber Protection", "edition": edition, "metric": metric, "location": None, "unit": unit,
            "value": v, "production": v, "trial": 0.0, "sku": sku, "storage_type": storage}


def test_month_overview_models_commitment(ctx):
    client, t = ctx

    async def seed():
        async with AsyncSessionLocal() as db:
            conn = AcronisSettings(name="ftest synced", enabled=False, tenant_id="ftest-synced", options={})
            imp = AcrBillingImport(kind="usage", filename="ftest-2031-03.csv", account="FTESTROOT", period_day=dt.date(2031, 3, 31), rows=0)
            db.add_all([conn, imp])
            await db.flush()
            db.add(AcrRemoteReport(connection_id=conn.id, kind="usage_summary", period_start=dt.date(2031, 3, 1), period_end=dt.date(2031, 3, 31),
                                   status="imported", import_id=imp.id))
            sk, day = f"csv:{imp.id}", dt.date(2031, 3, 31)
            loc = "Cloud Storage (abgw-tlv1) used - "
            rows = [
                # a direct customer, Per workload
                _row(day, "FTESTROOT / FTEST-A", "customer", "VMs protected", 2, sku="SPFAMSENS", source_key=sk),
                _row(day, "FTESTROOT / FTEST-A", "customer", loc + "Class 2", 1000, sku="SPDAMSENS", unit="bytes", source_key=sk, storage="Acronis Cloud"),
                _row(day, "FTESTROOT / FTEST-A", "customer", loc + "Total", 1000, unit="bytes", source_key=sk, storage="Acronis Cloud"),
                _row(day, "FTESTROOT / FTEST-A", "customer", "Local Storage used total", 500, edition="", unit="bytes", source_key=sk),
                _row(day, "FTESTROOT / FTEST-A", "customer", "Disaster Recovery cloud servers", 3, sku="C1GAMSENS", source_key=sk),   # not billed
                # a partner: its own row is the bill; its customers' rows are not added again
                _row(day, "FTESTROOT / FTEST-P", "partner", "Workstations protected", 3, sku="SPGAMSENS", source_key=sk),
                _row(day, "FTESTROOT / FTEST-P", "partner", "Email and Collaboration Security mailboxes protected", 10, sku="SO4AMSENS", source_key=sk),
                _row(day, "FTESTROOT / FTEST-P / C1", "customer", "Workstations protected", 3, sku="SPGAMSENS", source_key=sk),
                # a customer on Per gigabyte with a lot of local storage
                _row(day, "FTESTROOT / FTEST-G", "customer", "Servers protected", 1, edition="Per gigabyte", sku="C19AMSENS", source_key=sk),
                _row(day, "FTESTROOT / FTEST-G", "customer", loc + "Class 2", 100, edition="Per gigabyte", sku="SPBAMSENS", unit="bytes", source_key=sk, storage="Acronis Cloud"),
                _row(day, "FTESTROOT / FTEST-G", "customer", "Local Storage Per gigabyte", 2000, edition="", sku="SP4BMSENS", unit="bytes", source_key=sk),
                _row(day, "FTESTROOT / FTEST-G", "customer", "Local Storage used total", 2000, edition="", unit="bytes", source_key=sk),
            ]
            await db.execute(AcrUsageHistory.__table__.insert(), rows)
            # the invoice of the month for FTEST-A (its customers' lines would be «FTEST-A/…»)
            imp2 = AcrBillingImport(kind="invoice", filename="ftest-invoice.xlsx", account="ftest", period_day=day, rows=1)
            db.add(imp2)
            await db.flush()
            db.add(AcrInvoiceLine(import_id=imp2.id, invoice_date=day, customer="FTEST-A", sku="SPFAMSENS", quantity=2, total=10.0, start=dt.date(2031, 3, 1), end=day))
            # a licensed VM of FTEST-A without a backup
            db.add(AcrTenant(uuid="ftest-t-a", name="FTEST-A", kind="customer", path="FTESTROOT / FTEST-A"))
            db.add(AcrDevice(resource_id="ftest-dev-1", tenant_uuid="ftest-t-a", name="vm1", type="resource.machine", license="pw_base_vms", last_success=None))
            db.add(AcrDevice(resource_id="ftest-dev-2", tenant_uuid="ftest-t-a", name="vm2", type="resource.machine", license="pw_base_vms",
                             last_success=dt.datetime.now(dt.timezone.utc)))
            await db.commit()
    client.portal.call(seed)
    assert client.get("/api/acronis/finance/overview?month=2031-03", headers=t["billing"]).status_code == 403
    o = client.get("/api/acronis/finance/overview?month=2031-03", headers=t["r"]).json()
    assert o["source"] == "report" and o["invoiced"] and o["pricing"]["tier"] == "C7"
    rows = {r["name"]: r for r in o["rows"]}
    assert set(rows) == {"FTEST-A", "FTEST-P", "FTEST-G"}            # a partner's customer is not a row of its own
    a, p, g = rows["FTEST-A"], rows["FTEST-P"], rows["FTEST-G"]
    assert a["kind"] == "customer" and a["cost_estimate"] == round(2 * 5.15 + 1000 * 0.0209, 2) and a["cost_invoice"] == 10.0 and a["cost"] == 10.0
    assert a["revenue"] == round(2 * 5.58 + 1000 * 0.0232, 2) and a["profit"] == round(a["revenue"] - 10.0, 2)
    assert a["missing_cost"] == [] and "C1GAMSENS" not in o["missing_prices"]                           # Acronis does not bill it
    assert a["no_backup"] == 1 and a["no_backup_cost"] == 5.15
    assert a["usage"]["workloads"] == 2 and a["usage"]["class2_gb"] == 1000 and a["usage"]["local_gb"] == 500
    assert p["kind"] == "partner" and p["cost"] == round(3 * 2.4 + 10 * 1.88, 2)                        # partner row only, not + C1
    assert p["missing_sale"] == []
    assert a["model"] == "WL" and a["best_model"] == "WL" and a["model_gain"] == 0.0
    # FTEST-G on Per gigabyte: 100 GB × 0.0768 + 2000 GB local × 0.0372 = 82.08; on Per workload: 1 server 14.61 + 100 × 0.0209 = 16.70
    assert g["model"] == "GB" and g["best_model"] == "WL" and g["model_gain"] == round(100 * 0.0768 + 2000 * 0.0372 - (14.61 + 100 * 0.0209), 2)
    c = o["commitment"]
    assert c["tier"] == "C7" and c["below_threshold"] and c["spend"] == o["totals"]["cost"]
    assert c["next"]["tier"] == "C8" and c["next"]["gap"] == round(15000 - c["spend"], 2) and c["next"]["saving"] > 0

    d = client.get("/api/acronis/finance/customer", headers=t["r"], params={"month": "2031-03", "name": "FTEST-G"}).json()
    cmp = d["comparison"]
    assert cmp["current"] == "GB" and cmp["cheaper"] == "WL"
    assert cmp["GB"]["cost"] == round(100 * 0.0768 + 2000 * 0.0372, 2) and cmp["WL"]["cost"] == round(14.61 + 100 * 0.0209, 2)
    assert cmp["WL"]["revenue"] == round(15.85 + 100 * 0.0232, 2) and cmp["GB"]["revenue"] == round(100 * 0.0833 + 2000 * 0.0404, 2)
    assert cmp["customer_cheaper"] == "WL" and not cmp["solution_based"]
    assert [h["month"] for h in d["history"]] == ["2031-03"] and d["forecast"] is None
    assert {l["sku"] for l in d["lines"]} == {"C19AMSENS", "SPBAMSENS", "SP4BMSENS"}
    assert client.get("/api/acronis/finance/customer", headers=t["r"], params={"month": "2031-03", "name": "nobody"}).status_code == 404
    assert "2031-03" in client.get("/api/acronis/finance/months", headers=t["r"]).json()


def test_exact_like_acronis_invoice_and_reconcile(ctx):
    """Owner 2026-11-14 («до последней цифры»; checked against the invoices of 08 / 10.2026 and the Billing report): Acronis invoices
    a partner's END customers apart, each line round(qty to 2 places × price, 2) — 3 × 33.3 GB cost 3 × 0.70 = 2.10, not
    99.9 × 0.0209 = 2.09; we charge the partner as one row; the revenue total is the sum of the per-SKU lines; and the report is
    checked against the invoice line by line (a customer Acronis did not invoice)."""
    client, t = ctx

    async def seed():
        async with AsyncSessionLocal() as db:
            conn = AcronisSettings(name="ftest exact", enabled=False, tenant_id="ftest-exact", options={})
            imp = AcrBillingImport(kind="usage", filename="ftest-2031-05.csv", account="FTESTROOT", period_day=dt.date(2031, 5, 31), rows=0)
            db.add_all([conn, imp])
            await db.flush()
            db.add(AcrRemoteReport(connection_id=conn.id, kind="usage_summary", period_start=dt.date(2031, 5, 1), period_end=dt.date(2031, 5, 31),
                                   status="imported", import_id=imp.id))
            sk, day, m = f"csv:{imp.id}", dt.date(2031, 5, 31), "Cloud Storage (abgw-tlv1) used - Class 2"
            rows = [_row(day, "FTESTROOT / FTEST-X", "partner", m, 99.9, sku="SPDAMSENS", unit="bytes", source_key=sk, storage="Acronis Cloud")]
            rows += [_row(day, f"FTESTROOT / FTEST-X / K{i}", "customer", m, 33.3, sku="SPDAMSENS", unit="bytes", source_key=sk, storage="Acronis Cloud") for i in (1, 2, 3)]
            rows += [_row(day, f"FTESTROOT / FTEST-D{i}", "customer", m, 10.6, sku="SPDAMSENS", unit="bytes", source_key=sk, storage="Acronis Cloud") for i in (1, 2)]
            await db.execute(AcrUsageHistory.__table__.insert(), rows)
            imp2 = AcrBillingImport(kind="invoice", filename="ftest-invoice-05.xlsx", account="ftest", period_day=day, rows=4)
            db.add(imp2)
            await db.flush()
            for cust, q, total in (("FTEST-X/K1", 33.3, 0.70), ("FTEST-X/K2", 33.3, 0.70), ("FTEST-D1", 10.6, 0.22), ("FTEST-D2", 10.6, 0.22)):
                db.add(AcrInvoiceLine(import_id=imp2.id, invoice_date=day, customer=cust, sku="SPDAMSENS", quantity=q, price=0.0209, total=total,
                                      start=dt.date(2031, 5, 1), end=day))
            await db.commit()
    client.portal.call(seed)
    o = client.get("/api/acronis/finance/overview?month=2031-05", headers=t["r"]).json()
    rows = {r["name"]: r for r in o["rows"]}
    x = rows["FTEST-X"]
    assert x["cost_estimate"] == 2.10 and x["end_customers"] == 3            # 3 lines of 0.70 — not 99.9 × 0.0209 = 2.09
    assert x["cost_invoice"] == 1.40 and x["cost"] == 1.40 and x["invoice_diff"] == -0.70
    assert x["revenue"] == 2.32                                              # the partner pays us as one row: 99.9 × 0.0232
    assert rows["FTEST-D1"]["revenue"] == 0.25 and rows["FTEST-D1"]["cost"] == 0.22 and "invoice_diff" not in rows["FTEST-D1"]
    # the Billing report's total: one line per SKU — 121.1 × 0.0232 = 2.81, not 2.32 + 0.25 + 0.25
    assert o["totals"]["revenue"] == 2.81 and o["totals"]["cost"] == 1.84 and o["totals"]["profit"] == 0.97
    sku = {s["sku"]: s for s in o["by_sku"]}["SPDAMSENS"]
    assert (sku["qty"], sku["cost"], sku["revenue"], sku["customers"]) == (121.1, 1.84, 2.81, 3)
    rec = o["reconcile"]
    assert (rec["estimate"], rec["invoice"], rec["diff"]) == (2.54, 1.84, -0.70)
    assert [(l["top"], l["customer"], l["kind"], l["report_qty"], l["diff"]) for l in rec["lines"]] == [("FTEST-X", "K3", "only_report", 33.3, -0.70)]
    assert [a["tier"] for a in o["commitment"]["at"]] == ["C7", "C8"] and o["commitment"]["at"][0]["cost"] == 2.54

    d = client.get("/api/acronis/finance/customer", headers=t["r"], params={"month": "2031-05", "name": "FTEST-X"}).json()
    assert [(c["name"], c["cost"]) for c in d["customers"]] == [("K1", 0.70), ("K2", 0.70), ("K3", 0.70)]
    line = d["lines"][0]
    assert (line["qty"], line["cost"], line["cost_estimate"], line["cost_invoice"], line["revenue"], line["profit"]) == (99.9, 1.40, 2.10, 1.40, 2.32, 0.92)
    assert d["reconcile"]["lines"][0]["customer"] == "K3" and d["usage_lines"][0]["billed"] and d["usage_lines"][0]["sku"] == "SPDAMSENS"
    # the month before the invoice change: a quantity that differs is named, not hidden

    async def other_qty():
        async with AsyncSessionLocal() as db:
            await db.execute(AcrInvoiceLine.__table__.update().where(AcrInvoiceLine.customer == "FTEST-D2").values(quantity=11.6, total=0.24))
            await db.commit()
    client.portal.call(other_qty)
    rec = client.get("/api/acronis/finance/overview?month=2031-05", headers=t["r"]).json()["reconcile"]
    assert {(l["customer"], l["kind"]) for l in rec["lines"]} == {("K3", "only_report"), ("FTEST-D2", "qty")}


def test_api_month_so_far_adds_customers_peaks(ctx):
    client, _t = ctx

    async def run():
        async with AsyncSessionLocal() as db:
            day1, day2 = dt.date(2031, 4, 3), dt.date(2031, 4, 9)
            rows = [
                _row(day1, "FTESTROOT / FTEST-P / C1", "customer", "Workstations protected", 5, source="api", source_key="api:ftest"),
                _row(day2, "FTESTROOT / FTEST-P / C1", "customer", "Workstations protected", 2, source="api", source_key="api:ftest"),
                _row(day2, "FTESTROOT / FTEST-P / C2", "customer", "Workstations protected", 1, source="api", source_key="api:ftest"),
                _row(day2, "FTESTROOT / FTEST-P", "partner", "Workstations protected", 99, source="api", source_key="api:ftest"),   # not the bill
            ]
            await db.execute(AcrUsageHistory.__table__.insert(), rows)
            await db.commit()
            return await finance.overview(db, "2031-04", "api")
    o = client.portal.call(run)
    p = next(r for r in o["rows"] if r["name"] == "FTEST-P")
    assert o["source"] == "api" and p["usage"]["counts"]["Workstations protected"] == 6       # C1's peak 5 + C2's 1
    assert p["cost"] == round(6 * 2.4, 2)                                                       # SKU learned from the March report
