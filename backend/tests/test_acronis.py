"""
Acronis integration (services/acronis/client.py, routers/acronis.py): the client is read-only by construction — only GET
and the token request leave the server. No network: httpx is replaced by a fake transport.
"""
import asyncio

import httpx
import pytest

from app.services.acronis import client as ac


class Fake:
    def __init__(self):
        self.calls = []

    def handler(self, request: httpx.Request):
        self.calls.append((request.method, request.url.path, dict(request.url.params)))
        if request.url.path == "/api/2/idp/token":
            body = request.content.decode()
            if "scope=" in body:      # tenant token: the base token exchanged (jwt-bearer), docs/acronis/API.md §2
                assert "grant_type=urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Ajwt-bearer" in body and "assertion=T" in body
                assert "urn%3Aacronis.com%3Atenant-id%3At-9" in body
                return httpx.Response(200, json={"access_token": "T-scoped", "expires_on": 4102444800})
            assert "grant_type=client_credentials" in body
            return httpx.Response(200, json={"access_token": "T", "expires_in": 7200, "expires_on": 4102444800})
        if request.url.path == "/api/2/clients/cid":
            return httpx.Response(200, json={"tenant_id": "root-1", "type": "api_client"})
        if request.url.path == "/api/2/tenants/nope":
            return httpx.Response(404, json={"error": {"message": "Tenant not found"}})
        return httpx.Response(200, json={"items": [], "auth": request.headers.get("authorization")})


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    real = httpx.AsyncClient

    def factory(*a, **kw):
        kw["transport"] = httpx.MockTransport(f.handler)
        return real(*a, **kw)
    monkeypatch.setattr(ac.httpx, "AsyncClient", factory)
    return f


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def test_read_only_by_construction(fake):
    audit = []
    c = ac.AcronisClient("https://eu2-cloud.acronis.com", "cid", "secret", on_request=audit.append)
    assert run(c.get("/api/2/clients/cid"))["tenant_id"] == "root-1"
    assert run(c.get("/api/2/tenants", params={"uuids": "a,b"}))["auth"] == "Bearer T"
    assert run(c.get("/api/alert_manager/v1/alerts", tenant_id="t-9"))["auth"] == "Bearer T-scoped"
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(ac.ReadOnlyViolation):
            run(c.request(method, "/api/2/tenants/x"))
    for bad in ("https://evil.example/api/2/x", "/api/2/../../x", "/etc/passwd", "/api/2/x y"):
        with pytest.raises(ac.ReadOnlyViolation):
            run(c.get(bad))
    with pytest.raises(ac.AcronisError) as e:
        run(c.get("/api/2/tenants/nope"))
    assert e.value.status == 404 and "Tenant not found" in str(e.value)
    methods = {m for m, _, _ in fake.calls}
    assert methods <= {"GET", "POST"} and all(p == "/api/2/idp/token" for m, p, _ in fake.calls if m == "POST")
    assert sum(1 for m, p, _ in fake.calls if p == "/api/2/idp/token") == 2      # cached per scope
    assert {a["method"] for a in audit} <= {"GET", "POST"} and len(audit) == len(fake.calls)
    with pytest.raises(ac.AcronisError):
        ac.AcronisClient("http://x.acronis.com", "a", "b")


# ---------- sync helpers and reports (no network, no database) ----------
from datetime import datetime, timedelta, timezone  # noqa: E402
from types import SimpleNamespace as NS  # noqa: E402

from app.services.acronis import reports, sync  # noqa: E402


def test_sync_helpers():
    assert sync.ts("2026-10-02T18:06:35.013580294Z") == datetime(2026, 10, 2, 18, 6, 35, 13580, tzinfo=timezone.utc)
    assert sync.ts("0001-01-01T00:00:00Z") is None and sync.ts(None) is None and sync.ts("garbage") is None
    ctx = {"attributes": [{"name": "agent", "kvs": [{"key": "is_online", "value": 1}, {"key": "os_name", "value": "Win"}]},
                          {"name": "group"}, {"name": "cyberfit", "kvs": [{"key": "cyberfit_score_value", "value": "625"}]}]}
    assert sync.flat_attrs(ctx) == {"agent": {"is_online": 1, "os_name": "Win"}, "cyberfit": {"cyberfit_score_value": "625"}}
    assert sync._int('"268432012800"') == 268432012800 and sync._int(None) is None


def _data():
    now = datetime.now(timezone.utc)
    tenants = {"c1": NS(uuid="c1", name="Alpha", path="P / Alpha", kind="customer"), "c2": NS(uuid="c2", name="Beta", path="P / Beta", kind="customer")}
    dev = lambda rid, cust, status, days, plan="Plan", typ="resource.machine", online=True: NS(  # noqa: E731
        resource_id=rid, customer_uuid=cust, tenant_name=None, name=rid.upper(), type=typ, os_name="Windows", ip=None, online=online,
        agent_version="26", status=status, plan_names=plan, last_backup=now - timedelta(days=days) if days is not None else None,
        last_success=now - timedelta(days=days) if days is not None else None, next_backup=None, cyberfit=600, license=None,
        hardware={"cpu": "x", "memory": 8 * reports.GB})
    devices = [dev("d1", "c1", "idle", 0), dev("d2", "c1", "critical", 9), dev("d3", "c2", "warning", 3, online=False),
               dev("d4", "c2", "no_policies_applied", None, plan=None), dev("db", "c1", "idle", 0, typ="resource.mssql_database")]
    vaults = {"v1": NS(id="v1", name="Cloud", storage_type="online"), "v2": NS(id="v2", name="NAS", storage_type="network_share")}
    arch = lambda aid, rid, cust, vault, size, count, days: NS(  # noqa: E731
        id=aid, resource_id=rid, customer_uuid=cust, vault_id=vault, size=size, original_size=size * 2, data_size=size, backup_count=count,
        first_backup=now - timedelta(days=100), last_backup=now - timedelta(days=days), last_backup_size=size // 10, plan_name="Plan",
        resource_name=rid.upper(), agent_name=None, name=f"{rid}-{vault}", type="image", encrypted=vault == "v1", malware_found=False)
    archives = [arch("a1", "d1", "c1", "v1", 10 * reports.GB, 30, 0), arch("a2", "d2", "c1", "v2", 50 * reports.GB, 5, 9),
                arch("a3", "d3", "c2", "v1", 5 * reports.GB, 12, 3)]
    alerts = [("c1", "d2", "critical"), ("c1", "d2", "warning"), ("c2", None, "information")]
    return {"tenants": tenants, "devices": devices, "archives": archives, "vaults": vaults, "alerts": alerts, "usage": {"c1": 99}}


def test_report_device_level_filters_and_totals():
    r = reports.build(_data(), {"level": "device", "device_types": ["machine"], "filters": {}, "sort": {"by": "device", "dir": "asc"}})
    assert [x["device"] for x in r["rows"]] == ["D1", "D2", "D3", "D4"]          # the SQL database is another workload type
    d2 = next(x for x in r["rows"] if x["device"] == "D2")
    assert d2["storage_size"] == 50 * reports.GB and d2["backups"] == 5 and d2["alerts_7d"] == 2 and d2["status"] == "קריטי"
    assert d2["days_since_success"] == 9 and d2["storage_types"] == "תיקיית רשת"
    stale = reports.build(_data(), {"level": "device", "device_types": ["machine"], "filters": {"no_success_days": 2, "has_plan": "yes"}})
    assert {x["device"] for x in stale["rows"]} == {"D2", "D3"}
    cloud = reports.build(_data(), {"level": "device", "device_types": ["machine"], "filters": {"storage_types": ["online"]}})
    assert {x["device"] for x in cloud["rows"]} == {"D1", "D3"}
    off = reports.build(_data(), {"level": "device", "device_types": ["machine"], "filters": {"online": "offline"}, "customers": ["c2"]})
    assert [x["device"] for x in off["rows"]] == ["D3"]
    full = reports.build(_data(), {"level": "device", "device_types": ["machine"], "columns": ["customer", "device", "storage_size", "backups"]})
    assert full["totals"] == {"storage_size": 65 * reports.GB, "backups": 47} and [c["key"] for c in full["columns"]] == ["customer", "device", "storage_size", "backups"]


def test_report_archive_and_customer_levels_and_export():
    a = reports.build(_data(), {"level": "archive", "filters": {"min_size_gb": 8}, "sort": {"by": "size", "dir": "desc"}})
    assert [x["archive"] for x in a["rows"]] == ["d2-v2", "d1-v1"] and a["rows"][0]["ratio"] == 50.0
    c = reports.build(_data(), {"level": "customer", "device_types": ["machine"], "filters": {"no_success_days": 2}})
    alpha = next(x for x in c["rows"] if x["customer"] == "Alpha")
    assert (alpha["devices"], alpha["ok"], alpha["critical"], alpha["stale"]) == (2, 1, 1, 1)
    assert alpha["storage_size"] == 60 * reports.GB and alpha["cloud_usage"] == 99 and alpha["critical_alerts_7d"] == 1
    beta = next(x for x in c["rows"] if x["customer"] == "Beta")
    assert beta["warning"] == 1 and beta["offline"] == 1 and beta["protected"] == 1
    rep = reports.build(_data(), {"level": "device", "device_types": ["machine"], "group_by": "customer"})
    csv = reports.to_csv(rep).decode("utf-8")
    assert csv.startswith("﻿לקוח") and "(GB)" in csv
    import io
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(reports.to_xlsx(rep, "בדיקה")))
    ws = wb.active
    assert ws.sheet_view.rightToLeft and ws["A1"].value == "בדיקה"
    assert any(row[0].value == "Alpha" for row in ws.iter_rows(min_row=5)) and ws.cell(ws.max_row, 1).value == 'סה"כ'


def test_report_schedule_due():
    from zoneinfo import ZoneInfo
    from app.services.acronis.mailing import is_due, next_run
    tz = ZoneInfo("Asia/Jerusalem")
    base = {"enabled": True, "recipients": "ops@example.com", "hour": 7}
    sun_0630 = datetime(2026, 10, 4, 6, 30, tzinfo=tz)      # 2026-10-04 is a Sunday
    # weekly on Sunday 07:00
    weekly = {**base, "frequency": "weekly", "weekday": 6}
    assert next_run(weekly, sun_0630) == datetime(2026, 10, 4, 7, 0, tzinfo=tz)
    assert not is_due({**weekly, "last_sent_at": datetime(2026, 9, 27, 7, 0, tzinfo=tz).isoformat()}, sun_0630)
    assert is_due({**weekly, "last_sent_at": datetime(2026, 9, 27, 7, 0, tzinfo=tz).isoformat()}, sun_0630.replace(hour=7, minute=1))
    # sent at 07:00 today → not again the same day
    assert not is_due({**weekly, "last_sent_at": datetime(2026, 10, 4, 7, 0, 30, tzinfo=tz).isoformat()}, sun_0630.replace(hour=9))
    daily = {**base, "frequency": "daily"}
    assert next_run(daily, sun_0630.replace(hour=8)) == datetime(2026, 10, 5, 7, 0, tzinfo=tz)
    monthly = {**base, "frequency": "monthly", "monthday": 1}
    assert next_run(monthly, sun_0630) == datetime(2026, 11, 1, 7, 0, tzinfo=tz)
    assert not is_due({**daily, "enabled": False}, sun_0630) and not is_due({**daily, "recipients": ""}, sun_0630)


def test_report_usage_level():
    data = _data()
    data["usages"] = [NS(tenant_uuid="c1", usage_name="storage", name="pw_base_storage", unit="bytes", value=5 * reports.GB, quota=10 * reports.GB,
                         edition="x", range_start=None),
                      NS(tenant_uuid="c2", usage_name="workstations", name="ws", unit="quantity", value=3, quota=None, edition=None, range_start=None)]
    data["tenants"]["c1"].customer_uuid = "c1"
    data["tenants"]["c2"].customer_uuid = "c2"
    r = reports.build(data, {"level": "usage", "sort": {"by": "customer", "dir": "asc"}})
    assert [(x["customer"], x["service"], x["value"], x["unit"], x["pct"]) for x in r["rows"]] == \
        [("Alpha", "אחסון בענן", 5.0, "GB", 50.0), ("Beta", "תחנות עבודה", 3, "יח׳", None)]


def test_report_alert_and_plan_levels_and_summary():
    data = _data()
    now = datetime.now(timezone.utc)
    data["alert_rows"] = [
        NS(customer_uuid="c1", tenant_uuid="c1", resource_id="d2", severity="critical", category="Backup", title="Backup failed", description="x",
           resource_name="D2", plan_name="Plan", created_at=now, updated_at=now),
        NS(customer_uuid="c2", tenant_uuid="c2", resource_id=None, severity="information", category="Email Security", title="Spam", description=None,
           resource_name=None, plan_name=None, created_at=now, updated_at=now)]
    a = reports.build(data, {"level": "alert", "filters": {"severity": ["critical", "error"]}})
    assert [(r["customer"], r["severity"], r["title"]) for r in a["rows"]] == [("Alpha", "קריטי", "Backup failed")]
    assert {s["label"]: s["value"] for s in a["summary"]}["קריטי / שגיאה"] == 1
    cat = reports.build(data, {"level": "alert", "filters": {"category": "email"}})
    assert [r["title"] for r in cat["rows"]] == ["Spam"]
    p = reports.build(data, {"level": "plan", "device_types": ["machine"], "filters": {"no_success_days": 2}, "sort": {"by": "customer", "dir": "asc"}})
    alpha = next(r for r in p["rows"] if r["customer"] == "Alpha")
    assert (alpha["plan"], alpha["devices"], alpha["ok"], alpha["critical"], alpha["stale"]) == ("Plan", 2, 1, 1, 1)
    assert alpha["storage_size"] == 60 * reports.GB and alpha["_status"] == "critical"
    # device filters: nothing scheduled next / low CyberFit
    nn = reports.build(data, {"level": "device", "device_types": ["machine"], "filters": {"no_next": True}})
    assert {r["device"] for r in nn["rows"]} == {"D1", "D2", "D3"}      # protected, next_backup empty in the fixture
    d = reports.build(data, {"level": "device", "device_types": ["machine"]})
    s = {x["label"]: x["value"] for x in d["summary"]}
    assert s["מכשירים"] == 4 and s["קריטי / שגיאה"] == 1 and s["אזהרה"] == 1 and s["לקוחות"] == 2
