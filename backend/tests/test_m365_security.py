"""
Microsoft 365 security, findings and e-mail alerts (services/m365/security.py, findings.py, alerts.py, docs/m365/SECURITY.md).
The sign-in analysis is tested on its own; the rest runs on a demo tenant (DemoGraph — nothing leaves the server) and
e-mails go to a fake send_html. Companies / users m365sec*; the alert rules and sends the test creates are removed.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select, text

from app.core import security as sec_core
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.employee import Employee
from app.models.m365 import M365AlertLog, M365AlertRule, M365AlertSend, M365Event, M365Sku, M365Tenant, M365User
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.m365 import alerts as al
from app.services.m365.security import analyze_signins

PREFIX = "m365sec"


def _iso(h):
    return (datetime.now(timezone.utc) - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_analyze_signins():
    ok = {"errorCode": 0}
    rows = [
        {"id": "1", "createdDateTime": _iso(5), "userPrincipalName": "a@x.com", "status": ok, "location": {"countryOrRegion": "IL"}, "ipAddress": "1.1.1.1"},
        {"id": "2", "createdDateTime": _iso(4), "userPrincipalName": "a@x.com", "status": ok, "location": {"countryOrRegion": "NG", "city": "Lagos"}, "ipAddress": "9.9.9.9"},
        {"id": "3", "createdDateTime": _iso(30), "userPrincipalName": "admin@x.com", "status": ok, "location": {"countryOrRegion": "US"}, "ipAddress": "8.8.8.8"},
        {"id": "4", "createdDateTime": _iso(3), "userPrincipalName": "b@x.com", "status": ok, "clientAppUsed": "IMAP4", "location": {"countryOrRegion": "IL"}},
        {"id": "5", "createdDateTime": _iso(2), "userPrincipalName": "c@x.com", "status": {"errorCode": 50074}, "location": {"countryOrRegion": "IL"}},   # an MFA prompt
        {"id": "6", "createdDateTime": _iso(2), "userPrincipalName": "d@x.com", "status": ok, "riskLevelDuringSignIn": "high", "location": {"countryOrRegion": "IL"}},
    ] + [{"id": f"f{i}", "createdDateTime": _iso(10 + i), "userPrincipalName": f"u{i % 6}@x.com", "ipAddress": "6.6.6.6",
          "status": {"errorCode": 50126}, "location": {"countryOrRegion": "RU"}} for i in range(12)]
    stats, events = analyze_signins(rows, 7, {"IL"}, {"admin@x.com"}, {"failed_per_user": 2, "spray_users": 5, "travel_hours": 3})
    kinds = {e["kind"] for e in events}
    assert stats["total"] == 18 and stats["success"] == 5 and stats["failed"] == 12        # the MFA prompt is not a failure
    assert stats["foreign_success"] == 2 and stats["legacy"] == 1
    assert {"signin_foreign", "signin_travel", "signin_failed", "signin_spray", "signin_legacy", "signin_risky"} <= kinds
    admin_foreign = next(e for e in events if e["kind"] == "signin_foreign" and e["user_upn"] == "admin@x.com")
    assert admin_foreign["severity"] == "high"                                             # an admin abroad is worse
    travel = next(e for e in events if e["kind"] == "signin_travel")
    assert travel["user_upn"] == "a@x.com" and "NG" in travel["title"]
    keys = [e["key"] for e in events]
    assert len(keys) == len(set(keys))                                                    # stable, unique keys (dedupe)
    ru = next(c for c in stats["countries"] if c["country"] == "RU")
    assert ru["failed"] == 12 and not ru["allowed"]


@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            ids = select(Company.id).where(Company.name.like(PREFIX + "%"))
            await db.execute(delete(Employee).where(Employee.company_id.in_(ids)))
            await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
            await db.execute(delete(M365AlertRule).where(M365AlertRule.name.like(PREFIX + "%")))
            await db.execute(delete(M365AlertSend).where(M365AlertSend.rule_name.like(PREFIX + "%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            c = Company(name=PREFIX + " בדיקה", slug=PREFIX + "-1")
            db.add(c)
            tokens = {}
            for n, perms in {"creator": None, "admin": {"m365.view": "read", "m365.settings": "write"}, "viewer": {"m365.view": "read"},
                             "tab": {"portfolio.m365": "read"}}.items():
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms or {}), is_superuser=perms is None)
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", hashed_password=sec_core.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {sec_core.create_user_token(u)}"}
            await db.commit()
            return tokens, str(c.id)
    try:
        app_client.portal.call(cleanup)
        tokens, cid = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    r = app_client.post("/api/m365/connect/demo", headers=tokens["creator"], json={"company_id": cid})
    assert r.status_code == 200, r.text
    yield app_client, tokens, cid, r.json()["tenant"]["id"]
    app_client.portal.call(cleanup)


def test_demo_security_parts_and_findings(ctx):
    client, h, cid, tid = ctx
    d = client.get("/api/m365/insights", headers=h["viewer"], params={"tenant": tid}).json()
    sec, caps = d["security"], d["capabilities"]
    assert caps["secure_score"] and caps["sign_ins"] and caps["defender"] and caps["mail_rules"] and caps["devices"]
    assert sec["secure_score"]["pct"] > 0 and sec["secure_score"]["actions"][0]["gain"] > 0
    assert sec["signins"]["foreign_success"] >= 1 and sec["signins"]["legacy"] == 1
    assert sec["defender"]["open"] == 1 and len(sec["risky_users"]) == 1
    assert sorted(r["kind"] for r in sec["mail_rules"]) == ["forward", "hide"]
    assert [a["name"] for a in sec["apps"]] == ["PDF Converter Pro"]                         # Microsoft's own apps are skipped
    assert any(a["activity"] == "Add member to role" for a in sec["audit"])
    keys = {f["key"] for f in d["findings"]}
    assert {"admins_no_mfa", "users_no_mfa", "mfa_not_enforced", "forward", "defender", "risky_users", "renewals", "grace", "foreign", "legacy", "apps"} <= keys
    assert d["health"]["score"] < 60 and d["health"]["grade"] in ("D", "F")
    assert len(d["history"]) == 1 and d["history"][0]["mfa_pct"] is not None
    ev = client.get("/api/m365/events", headers=h["viewer"], params={"tenant": tid, "severity": "high"}).json()
    assert ev and all(e["severity"] == "high" for e in ev) and any(e["kind"] == "mail_forward" for e in ev)
    dev = client.get("/api/m365/devices", headers=h["viewer"], params={"tenant": tid}).json()
    assert len(dev) == 12 and len([x for x in dev if x["compliance"] == "noncompliant"]) == 2
    # a second sync keeps the events (by key) and updates them; the summary carries the score
    n1 = len(client.get("/api/m365/events", headers=h["viewer"], params={"tenant": tid}).json())
    assert client.post(f"/api/m365/tenants/{tid}/sync", headers=h["creator"]).status_code == 200
    assert len(client.get("/api/m365/events", headers=h["viewer"], params={"tenant": tid}).json()) == n1
    all_ = client.get("/api/m365/insights", headers=h["viewer"]).json()
    assert any(x["tenant_ref"] == tid and x["health"]["score"] == d["health"]["score"] for x in all_)
    # «תיק לקוח» only: one tenant, never all
    assert client.get("/api/m365/insights", headers=h["tab"]).status_code == 403
    assert client.get("/api/m365/events", headers=h["tab"]).status_code == 403
    assert client.get("/api/m365/insights", headers=h["tab"], params={"tenant": tid}).status_code == 200


def test_licences_unreadable_keep_kinds_and_skip_employees(ctx):
    """One failed /subscribedSkus must not turn everyone into «unlicensed» / «left» (portal and Priority)."""
    client, h, cid, tid = ctx
    from app.services.m365 import sync
    from app.services.m365.demo import DemoGraph
    from app.services.m365.graph import GraphError

    class NoSkus(DemoGraph):
        async def get_all(self, path, params=None, headers=None, limit=20000):
            if path.startswith("/v1.0/subscribedSkus"):
                raise GraphError("HTTP 503", 503)
            return await super().get_all(path, params, headers, limit)

    async def go():
        async with AsyncSessionLocal() as db:
            t = await db.get(M365Tenant, tid)
            rec = await sync.run(db, t, NoSkus(t.tenant_id), "manual", {"fill_home": False})
            people = (await db.execute(select(M365User).where(M365User.tenant_ref == tid, M365User.kind == "person"))).scalars().all()
            emps = (await db.execute(select(Employee).where(Employee.company_id == t.company_id, Employee.terminated_date.isnot(None)))).scalars().all()
            caps = (await db.get(M365Tenant, tid)).capabilities
            return rec, len(people), len(emps), caps
    rec, people, terminated, caps = client.portal.call(go)
    assert rec.status == "partial" and caps["licenses"] is False
    assert people >= 20 and terminated == 0 and rec.counts["employees"].get("skipped")
    assert client.post(f"/api/m365/tenants/{tid}/sync", headers=h["creator"]).status_code == 200      # back to normal


def test_alert_rules_preview_dedupe_and_send(ctx, monkeypatch):
    client, h, cid, tid = ctx
    sent = []

    async def fake_send(smtp, to, subject, body, attachments=None, reply_to=None):
        sent.append((to, subject, body))
        return True, None

    async def fake_smtp(db):
        return object()
    monkeypatch.setattr("app.services.domain_email_service.send_html", fake_send)
    monkeypatch.setattr("app.services.domain_email_service.resolve_any_smtp", fake_smtp)
    page = client.get("/api/m365/alerts", headers=h["admin"]).json()
    assert {"license_expiring", "suspicious_signins", "mail_forwarding", "app_secret"} <= {k["kind"] for k in page["catalog"]}
    assert client.get("/api/m365/alerts", headers=h["viewer"]).status_code == 403
    body = {"name": PREFIX + " רישיונות", "kind": "license_expiring", "params": {"days": 400}, "tenants": [tid],
            "recipients": "it@example.com", "enabled": True, "repeat_days": None}
    assert client.post("/api/m365/alerts/rules", headers=h["viewer"], json=body).status_code == 403
    assert client.post("/api/m365/alerts/rules", headers=h["admin"], json={**body, "kind": "nope"}).status_code == 422
    assert client.post("/api/m365/alerts/rules", headers=h["admin"], json={**body, "recipients": "not an address"}).status_code == 422
    rule = client.post("/api/m365/alerts/rules", headers=h["admin"], json=body).json()
    assert rule["params"]["days"] == 365                                                     # clamped
    pv = client.post("/api/m365/alerts/preview", headers=h["admin"], params={"rule_id": rule["id"]}, json=body).json()
    found = next(t for t in pv["tenants"] if t["tenant_ref"] == tid)
    assert len(found["items"]) == 4 and found["demo"] and pv["recipients"] == ["it@example.com"]

    # demo tenants never send; as a real tenant the rule sends once, then nothing (dedupe), and the log keeps it
    async def as_real(mode):
        async with AsyncSessionLocal() as db:
            t = await db.get(M365Tenant, tid)
            t.mode = mode
            await db.commit()

    async def run():
        async with AsyncSessionLocal() as db:
            return await al.run_for_tenant(db, tid)
    assert client.portal.call(run) == []
    client.portal.call(as_real, "own")
    try:
        first = client.portal.call(run)
        mine = [x for x in first if x["rule"] == rule["name"]]
        assert mine and mine[0]["status"] == "sent" and mine[0]["items"] == 4
        mail = next(s for s in sent if PREFIX in s[1])
        assert mail[0] == ["it@example.com"] and 'dir="rtl"' in mail[2] and "(4)" in mail[1]
        again = [x for x in client.portal.call(run) if x["rule"] == rule["name"]]
        assert again == []

        async def log_rows():
            async with AsyncSessionLocal() as db:
                return (await db.execute(select(M365AlertLog).where(M365AlertLog.rule_id == rule["id"]))).scalars().all()
        assert len(client.portal.call(log_rows)) == 4
    finally:
        client.portal.call(as_real, "demo")
    # a test e-mail does not mark anything; the history lists it
    t = client.post(f"/api/m365/alerts/rules/{rule['id']}/test", headers=h["admin"]).json()
    assert t["status"] == "test"
    hist = client.get("/api/m365/alerts", headers=h["admin"]).json()["sends"]
    assert {x["status"] for x in hist if x["rule"] == rule["name"]} >= {"sent", "test"}
    # event-based rule: suspicious sign-ins of the last days (min severity high)
    ev_rule = {"name": PREFIX + " כניסות", "kind": "suspicious_signins", "params": {"min_severity": "high", "max_age_days": 3}, "tenants": [tid],
               "recipients": None, "enabled": True, "repeat_days": None}
    pv = client.post("/api/m365/alerts/preview", headers=h["admin"], json=ev_rule).json()
    items = next(t for t in pv["tenants"] if t["tenant_ref"] == tid)["items"]
    assert items and all(i["severity"] == "high" for i in items)
    # settings: thresholds and recipients, validated
    assert client.put("/api/m365/alerts/settings", headers=h["admin"], json={"alert_recipients": "bad", "allowed_countries": ["IL"]}).status_code == 422
    r = client.put("/api/m365/alerts/settings", headers=h["admin"], json={"alert_recipients": "", "allowed_countries": ["il", "CY", "x"], "signin_days": 7,
                                                                          "failed_per_user": 10, "spray_users": 5, "travel_hours": 3}).json()
    assert r["allowed_countries"] == ["CY", "IL"]
    client.put("/api/m365/alerts/settings", headers=h["admin"], json={"alert_recipients": "", "allowed_countries": ["IL"]})
    assert client.delete(f"/api/m365/alerts/rules/{rule['id']}", headers=h["admin"]).status_code == 200


def test_global_app_secret_rule():
    from app.models.m365 import M365Settings
    rule = M365AlertRule(id=0, name="x", kind="app_secret", params={"days": 30}, enabled=True)
    row = M365Settings(secret_expires=datetime.now(timezone.utc) + timedelta(days=10))
    items = al.global_items(rule, row, datetime.now(timezone.utc))
    assert len(items) == 1 and ("בעוד 9 " in items[0]["detail"] or "בעוד 10 " in items[0]["detail"])
    row.secret_expires = datetime.now(timezone.utc) + timedelta(days=90)
    assert al.global_items(rule, row, datetime.now(timezone.utc)) == []
