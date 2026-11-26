"""
Local Active Directory push (routers/ad_sync.py, services/ad_sync/, docs/AD_SYNC.md): the token, the script, the push → AD users →
«עובדים» (waiting for the approval) → Priority after the approval (through the employees ↔ Priority sync, an in-memory Priority).
Companies / users of this module: «adsynctest…».
"""
import uuid

import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.employee import Employee
from app.models.user import User
from app.models.user_group import UserGroup

PREFIX = "adsynctest"


def users(*extra, dept="תמיכה"):
    base = [
        {"guid": "11111111-1111-1111-1111-111111111111", "sam": "dana", "upn": "dana@corp.local", "display_name": "דנה לוי",
         "given_name": "דנה", "surname": "לוי", "mail": "Dana@Corp.co.il", "mobile": "+972 52 111 2233", "phone": "03 555 1234",
         "title": "מנהלת", "department": dept, "manager": "יוסי כהן", "enabled": True},
        {"guid": "22222222-2222-2222-2222-222222222222", "sam": "avi", "upn": "avi@corp.local", "display_name": "Avi Cohen",
         "given_name": "Avi", "surname": "Cohen", "mail": "avi@corp.co.il", "enabled": True},
        {"guid": "33333333-3333-3333-3333-333333333333", "sam": "svc_backup", "display_name": "Backup service", "enabled": True},
        {"guid": "44444444-4444-4444-4444-444444444444", "sam": "noname", "display_name": "חשבון כללי", "enabled": True},
        {"guid": "55555555-5555-5555-5555-555555555555", "sam": "old", "given_name": "עובד", "surname": "ישן", "enabled": False},
        {"guid": "bad"},
    ]
    return base + list(extra)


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
            c = Company(name=PREFIX + " co", slug=PREFIX + "-co", portfolio_data={"version": 2, "sections": [
                {"title": "מידע כללי", "fields": [{"label": "מספר לקוח ב-Priority", "value": "ad1", "type": "priority"}]}]})
            db.add(c)
            tokens = {}
            for n, perms in (("read", {"portfolio.ad": "read"}), ("write", {"portfolio.ad": "write", "priority_sync.run": "write", "portfolio.employee_approve": "write", "portfolio.employees": "read"}), ("none", {})):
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


def _free(cid):
    """The one-push-a-minute limit, cleared between the pushes of the test."""
    import redis
    from app.core.config import settings
    redis.from_url(settings.REDIS_URL).delete(f"ad:push:{cid}")


def _emps(client, cid):
    async def go():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(Employee).where(Employee.company_id == uuid.UUID(cid)))).scalars().all()
            c = await db.get(Company, uuid.UUID(cid))
            return {e.full_name: e for e in rows}, c.employee_settings
    return client.portal.call(go)


def test_token_script_and_push(ctx):
    client, cid, h = ctx
    base = f"/api/ad-sync/company/{cid}"
    assert client.get(base, headers=h["none"]).status_code == 403
    assert client.get(base, headers=h["read"]).json()["configured"] is False
    assert client.post(f"{base}/token", headers=h["read"]).status_code == 403
    t = client.post(f"{base}/token", headers=h["write"]).json()
    token = t["token"]
    assert token.startswith("cad_") and t["state"]["configured"] and t["state"]["token_hint"] == token[:10] and "-Install -Token " + token in t["install"]

    # the script: no token inside, UTF-8 with a BOM, Windows line endings, ADSI (no RSAT), outbound only
    sc = client.get(f"{base}/script", headers=h["read"])
    body = sc.content.decode("utf-8")
    assert body.startswith("﻿") and token not in body and "\r\n" in body and "DirectorySearcher" in body and "Get-ADUser" not in body
    assert "/api/integrations/ad/sync" in body and "S-1-5-18" in body and "Tls12" in body

    # the push: only with the token
    url = "/api/integrations/ad/sync"
    payload = {"version": "1.0", "host": "DC01", "domain": "corp.local", "full": True, "users": users()}
    assert client.post(url, json=payload).status_code == 401
    assert client.post(url, json=payload, headers={"Authorization": "Bearer cad_" + "x" * 40}).status_code == 401
    _free(cid)
    r = client.post(url, json=payload, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["users"] == 5 and res["invalid"] == 1 and res["employees"]["created"] == 2
    assert client.post(url, json=payload, headers={"Authorization": f"Bearer {token}"}).status_code == 429     # a minute apart

    emps, settings = _emps(client, cid)
    assert set(emps) == {"דנה לוי", "Avi Cohen"}                               # no service account / nameless / disabled
    dana = emps["דנה לוי"]
    assert dana.source == "ad" and dana.email == "dana@corp.co.il" and dana.mobile_phone == "052-1112233" and dana.work_phone == "03-5551234"
    assert dana.m365_pending == {"new": True, "at": dana.m365_pending["at"]}   # Priority only after an approval
    by_col = {f["priority"]: f for f in settings["fields"] if f.get("priority")}
    assert dana.extra_data[by_col["DEPARTMENT"]["key"]] == "תמיכה" and dana.extra_data[by_col["MANAGERNAME"]["key"]] == "יוסי כהן"
    assert emps["Avi Cohen"].extra_data[by_col["ENAME"]["key"]] == "Avi Cohen"
    st = client.get(base, headers=h["read"]).json()
    assert st["last_host"] == "DC01" and st["pinned_domain"] == "corp.local" and st["users_enabled"] == 4 and st["employees_from_ad"] == 2
    lst = client.get(f"{base}/users", headers=h["read"]).json()
    assert {u["sam"]: u["person"] for u in lst}["svc_backup"] is False

    # another domain with the same token is refused (pinned)
    _free(cid)
    other = client.post(url, json={**payload, "domain": "evil.local"}, headers={"Authorization": f"Bearer {token}"})
    assert other.status_code == 409 and "corp.local" in other.json()["detail"]

    # a change and a leaver (missing from the full push): the change waits, «עזב» goes alone (auto_deactivate)
    _free(cid)
    leaver = users(dept="מכירות")
    leaver = [u for u in leaver if u.get("sam") != "avi"]
    r = client.post(url, json={**payload, "users": leaver}, headers={"Authorization": f"Bearer {token}"})
    assert r.json()["removed"] == 1 and r.json()["employees"]["terminated"] == 1
    emps, _s = _emps(client, cid)
    assert emps["Avi Cohen"].terminated_date is not None and not (emps["Avi Cohen"].m365_pending or {}).get("status")
    assert emps["דנה לוי"].extra_data[by_col["DEPARTMENT"]["key"]] == "מכירות"

    # a revoked token stops the pushes
    client.delete(f"{base}/token", headers=h["write"])
    _free(cid)
    assert client.post(url, json=payload, headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_secondary_to_m365_and_approval(ctx, monkeypatch):
    """With Microsoft 365 the owner, AD only fills empty fields of its employees and adds none; then the approval sends to Priority."""
    client, cid, h = ctx
    base = f"/api/ad-sync/company/{cid}"

    async def m365_employee():
        async with AsyncSessionLocal() as db:
            # the same directory object (M365 keeps the AD objectGUID of a synced user) — the only automatic link (2026-10-19)
            db.add(Employee(company_id=uuid.UUID(cid), full_name="רון מ-365", email="ron@corp.co.il", position="", source="m365",
                            external_id="m365-ron", m365_id="m365-ron", ad_guid="66666666-6666-6666-6666-666666666666", extra_data={}))
            await db.commit()
    client.portal.call(m365_employee)
    client.put(base, headers=h["write"], json={"enabled": True, "options": {"primary": "m365"}})
    token = client.post(f"{base}/token", headers=h["write"]).json()["token"]
    client.post(f"{base}/unpin", headers=h["write"])
    _free(cid)
    r = client.post("/api/integrations/ad/sync", headers={"Authorization": f"Bearer {token}"}, json={"domain": "corp.local", "full": False, "users": [
        {"guid": "66666666-6666-6666-6666-666666666666", "sam": "ron", "upn": "ron@corp.local", "display_name": "Ron AD", "given_name": "Ron",
         "surname": "Levi", "mail": "ron@corp.co.il", "title": "מהנדס", "enabled": True},
        {"guid": "77777777-7777-7777-7777-777777777777", "sam": "onlyad", "given_name": "רק", "surname": "בדומיין", "enabled": True}]})
    assert r.status_code == 200, r.text
    emps, _s = _emps(client, cid)
    ron = emps["Ron Levi"]          # AD filled the empty «שם פרטי» / «שם משפחה» → «שם מלא» is built from them (owner 2026-11-26)
    assert ron.source == "m365" and ron.position == "מהנדס" and "Ron AD" not in emps and "רק בדומיין" not in emps

    # the approval (generic: M365 or AD) — through the one Priority writer
    from app.routers import priority_sync as ps

    class Fake:
        mock = False

        def __init__(self):
            self.contacts, self.calls = [], []

        def customer(self, c):
            return {"CUSTNAME": c}

        def read(self, c):
            return [dict(x) for x in self.contacts]

        def create(self, c, fields):
            self.calls.append(("POST", dict(fields)))
            rec = {**fields, "FIRM": "F", "INACTIVE": ""}
            self.contacts.append(rec)
            return dict(rec)

        def update(self, c, key, fields):
            self.calls.append(("PATCH", dict(fields)))

        def done(self):
            pass
    fake = Fake()

    async def factory(_db):
        return fake
    monkeypatch.setattr(ps, "port_for", factory)
    import app.services.priority_sync.port as pm
    monkeypatch.setattr(pm, "port_for", factory)          # «עדכון ב-Priority» on «עובדים» (routers/employees.py)
    assert client.get(f"/api/priority-sync/company/{cid}/approval", headers=h["none"]).status_code == 403
    plan = client.get(f"/api/priority-sync/company/{cid}/approval", headers=h["write"]).json()
    dana = next(r for r in plan["rows"] if r["name"] == "דנה לוי")
    assert dana["action"] == "create" and not fake.calls, plan
    res = client.post(f"/api/priority-sync/company/{cid}/approve", headers=h["write"], json={"employee_ids": [dana["employee_id"]]}).json()
    assert res["counts"] == {"approved": 1} and not fake.calls                    # approved: on «עובדים», nothing sent (2026-10-17)
    res = client.post(f"/api/companies/{cid}/employees/proposals/push", headers=h["write"], json={"ids": [dana["employee_id"]]}).json()
    assert res["counts"]["create"] == 1 and [c[0] for c in fake.calls] == ["POST"] and fake.calls[0][1]["DEPARTMENT"] == "מכירות"
    emps, _s = _emps(client, cid)
    assert emps["דנה לוי"].m365_pending is None and emps["דנה לוי"].priority_key["NAME"] == "דנה לוי"


def test_disconnect_and_uninstall_script(ctx):
    client, cid, h = ctx
    base = f"/api/ad-sync/company/{cid}"
    token = client.post(f"{base}/token", headers=h["write"]).json()["token"]
    client.post(f"{base}/unpin", headers=h["write"])
    sc = client.get(f"{base}/uninstall-script", headers=h["read"]).content.decode("utf-8")
    assert sc.startswith("\ufeff") and "Unregister-ScheduledTask" in sc and "CloudApps\\ADSync" in sc and token not in sc and "\r\n" in sc
    assert client.post(f"{base}/disconnect", headers=h["read"], json={}).status_code == 403
    users_before = len(client.get(f"{base}/users", headers=h["read"]).json())
    r = client.post(f"{base}/disconnect", headers=h["write"], json={"purge_users": True}).json()
    assert r["purged_users"] == users_before and not r["state"]["configured"] and r["state"]["enabled"] is False
    assert client.get(f"{base}/users", headers=h["read"]).json() == []
    _free(cid)
    assert client.post("/api/integrations/ad/sync", headers={"Authorization": f"Bearer {token}"}, json={"users": []}).status_code == 401
    emps, _s = _emps(client, cid)
    assert emps                                                                 # the employees stay


async def _suggestions(cid):
    from app.models.employee import EmployeeLinkSuggestion
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(EmployeeLinkSuggestion).where(EmployeeLinkSuggestion.company_id == uuid.UUID(cid),
                                                                      EmployeeLinkSuggestion.status == "open"))).scalars().all()
        return [{"id": str(x.id), "kind": x.kind, "matched_by": x.matched_by, "employee_id": str(x.employee_id),
                 "other_id": str(x.other_id) if x.other_id else None} for x in rows]


def test_one_person_one_row_and_the_core_list(ctx):
    """Owner 2026-10-13: AD first, then Microsoft 365 — the same person stays ONE row (the AD objectGUID M365 keeps for a
    synced user, else the e-mail); old pairs are merged; «עובדים» shows only the company's employees, what M365 / AD
    brought waits on its tab until approved (a company without Priority: approval adds it at once)."""
    import base64
    from datetime import datetime, timezone
    from app.models.ad_sync import AdUser
    from app.models.m365 import M365Tenant, M365User
    from app.services import employee_identity as ident
    from app.services.ad_sync import push, settings as ads
    from app.services.m365 import employees_sync
    client, _cid, h = ctx
    g1, g2 = "aaaaaaaa-1111-4222-8333-444444444444", "bbbbbbbb-1111-4222-8333-444444444444"
    imm = base64.b64encode(uuid.UUID(g1).bytes_le).decode()
    assert ident.guid_from_immutable(imm) == g1 and ident.guid_from_immutable("bad") is None

    async def scenario():
        async with AsyncSessionLocal() as db:
            c = Company(name=PREFIX + " dup", slug=PREFIX + "-dup", portfolio_data={})       # no Priority customer: local approval
            db.add(c)
            await db.flush()
            db.add(Employee(company_id=c.id, full_name="ידני", email="manual@dup.co.il", extra_data={}))
            db.add_all([AdUser(company_id=c.id, object_guid=g1, sam="dana", upn="dana@dup.local", display_name="Dana AD", given_name="Dana",
                               surname="AD", mail="dana@dup.co.il", enabled=True, seen_at=datetime.now(timezone.utc)),
                        AdUser(company_id=c.id, object_guid=g2, sam="eli", upn="eli@dup.local", display_name="Eli AD", given_name="Eli",
                               surname="AD", mail="eli@dup.co.il", enabled=True, seen_at=datetime.now(timezone.utc))])
            await db.flush()
            await push.apply_employees(db, c, ads.normalize({}))                       # AD first: AD owns, 2 rows waiting
            t = M365Tenant(company_id=c.id, tenant_id="dup-tenant", mode="demo", status="ok")
            db.add(t)
            await db.flush()
            # Dana: synced from AD (the GUID in onPremisesImmutableId), a different e-mail in M365; Eli: cloud-only, same e-mail
            db.add_all([M365User(tenant_ref=t.id, object_id="m-dana", upn="dana.levi@dup.onmicrosoft.com", mail="dana.l@dup.co.il",
                                 display_name="Dana Levi", kind="person", enabled=True, on_prem_guid=ident.guid_from_immutable(imm)),
                        M365User(tenant_ref=t.id, object_id="m-eli", upn="eli@dup.co.il", mail="eli@dup.co.il", display_name="Eli Cohen",
                                 kind="person", enabled=True)])
            await db.flush()
            await employees_sync.sync_company(db, t, {})
            await db.commit()
            rows = (await db.execute(select(Employee).where(Employee.company_id == c.id))).scalars().all()
            return str(c.id), [(e.full_name, e.source, e.m365_id, e.ad_guid) for e in rows]
    cid, rows = client.portal.call(scenario)
    # Dana: the same directory object (GUID) → one row; Eli: only the same e-mail → two rows and a «הצעת קישור» (2026-10-19)
    assert len(rows) == 4, rows
    by_m = {r[2]: r for r in rows if r[2]}
    assert by_m["m-dana"][3] == g1 and by_m["m-eli"][3] is None
    sug = client.portal.call(_suggestions, cid)
    assert [(s_["kind"], s_["matched_by"]) for s_ in sug] == [("employee", "email")]

    async def old_pair():                                                       # a pair from before: merged
        async with AsyncSessionLocal() as db:
            c = await db.get(Company, uuid.UUID(cid))
            db.add_all([Employee(company_id=c.id, full_name="Old M365", email="old@dup.co.il", source="m365", m365_id="m-old",
                                 external_id="m-old", extra_data={"x": "1"}),
                        Employee(company_id=c.id, full_name="Old AD", email="old@dup.co.il", source="ad", ad_guid="cccccccc-0000-0000-0000-000000000000",
                                 external_id="cccccccc-0000-0000-0000-000000000000", position="מנהל", extra_data={}, m365_pending={"new": True})])
            await db.flush()
            res = await ident.merge_duplicates(db, c)
            await db.commit()
            left = (await db.execute(select(Employee).where(Employee.company_id == c.id, Employee.email == "old@dup.co.il"))).scalars().all()
            return res, [(e.m365_id, e.ad_guid, e.position, (e.extra_data or {}).get("x")) for e in left]
    res, left = client.portal.call(old_pair)
    # only the e-mail is shared: not merged by itself — a suggestion
    assert res["merged"] == 0 and len(left) == 2
    assert len(client.portal.call(_suggestions, cid)) == 2

    # «עובדים»: only the manual employee; the imported ones wait on their tabs
    hw = {**h["write"]}

    async def grant():
        async with AsyncSessionLocal() as db:
            g = (await db.execute(select(UserGroup).where(UserGroup.name == f"{PREFIX}_write"))).scalars().first()
            g.permissions = normalize_permissions({**(g.permissions or {}), "portfolio.employees": "read", "priority_sync.run": "write",
                                                   "portfolio.employee_approve": "write"})
            await db.commit()
    client.portal.call(grant)
    names = [e["full_name"] for e in client.get(f"/api/companies/{cid}/employees/", headers=hw).json()]
    assert "ידני" in names and not any(n.startswith(("Dana", "Eli")) for n in names), names
    assert len(client.get(f"/api/companies/{cid}/employees/?scope=all", headers=hw).json()) >= 4
    w = client.get(f"/api/companies/{cid}/employees/waiting", headers=hw).json()
    assert w["uses_priority"] is False and w["m365"] + w["ad"] >= 2
    plan = client.get(f"/api/priority-sync/company/{cid}/approval?source=m365", headers=hw).json()
    assert plan["local"] is True and plan["rows"] and all(r["source"] == "m365" for r in plan["rows"])
    one = plan["rows"][0]
    r = client.post(f"/api/priority-sync/company/{cid}/approve", headers=hw, json={"employee_ids": [one["employee_id"]]})
    assert r.status_code == 200 and r.json()["counts"]["add_local"] == 1
    names = [e["full_name"] for e in client.get(f"/api/companies/{cid}/employees/", headers=hw).json()]
    assert one["name"] in names                                                 # approved → on «עובדים»

    # a person merges Eli's two rows from the suggestion: one row with both ids; the name differs — a choice, explained
    eli = next(x for x in client.portal.call(_suggestions, cid) if x["kind"] == "employee" and x["other_id"])
    base = f"/api/companies/{cid}/employees"
    pv = client.post(f"{base}/merge/preview", headers=hw, json={"ids": [eli["employee_id"], eli["other_id"]]}).json()
    name = next(f for f in pv["fields"] if f["key"] == "full_name")
    assert name["state"] == "conflict" and {v["value"] for v in name["values"]} >= {"Eli AD", "Eli Cohen"} and "בחרו" in name["explain"]
    m365_side = next(sd["id"] for sd in pv["sides"] if sd["label"] == "Microsoft 365")
    r = client.post(f"{base}/merge", headers=hw, json={"ids": [eli["employee_id"], eli["other_id"]], "choices": {"full_name": m365_side}})
    # «שם פרטי» Eli + «שם משפחה» AD (only AD has them) → «שם מלא» is built from them (owner 2026-11-26), whatever was chosen
    assert r.status_code == 200 and r.json()["name"] == "Eli AD", r.text

    async def eli_rows():
        async with AsyncSessionLocal() as db:
            return [(e.full_name, e.m365_id, e.ad_guid, e.decisions) for e in (await db.execute(select(Employee).where(
                Employee.company_id == uuid.UUID(cid), Employee.email == "eli@dup.co.il"))).scalars().all()]
    rows = client.portal.call(eli_rows)
    assert len(rows) == 1 and rows[0][:3] == ("Eli AD", "m-eli", g2) and rows[0][3]["full_name"]["ad"] == "Eli AD", rows


def test_existing_priority_contact_is_completed_not_duplicated(ctx, monkeypatch):
    """Owner 2026-10-13: an AD / M365 employee whose e-mail is already a contact of the company's Priority customer is
    linked to it (no new contact); Priority's filled values stay untouched and stay on later runs, only its empty ones are filled.
    A person already in Priority under another source keeps its values when AD brings them (AD only fills empty fields)."""
    from app.routers import priority_sync as ps
    client, cid, h = ctx

    class Fake:
        mock = False

        def __init__(self):
            self.contacts = [{"NAME": "Noa Existing", "FIRM": "F1", "EMAIL": "noa@corp.co.il", "CELLPHONE": "0529999999",
                              "POSITIONDES": "", "INACTIVE": ""}]
            self.calls = []

        def customer(self, c):
            return {"CUSTNAME": c}

        def read(self, c):
            return [dict(x) for x in self.contacts]

        def create(self, c, fields):
            self.calls.append(("POST", dict(fields)))
            return {**fields, "FIRM": "F2"}

        def update(self, c, key, fields):
            self.calls.append(("PATCH", dict(key), dict(fields)))

        def done(self):
            pass
    fake = Fake()

    async def factory(_db):
        return fake
    monkeypatch.setattr(ps, "port_for", factory)
    import app.services.priority_sync.port as pm
    monkeypatch.setattr(pm, "port_for", factory)

    async def add():
        async with AsyncSessionLocal() as db:
            e = Employee(company_id=uuid.UUID(cid), full_name="נועה מ-AD", email="Noa@corp.co.il", mobile_phone="0501111111",
                         position="מנהלת חשבונות", source="ad", ad_guid="99999999-9999-9999-9999-999999999999",
                         external_id="99999999-9999-9999-9999-999999999999", extra_data={}, m365_pending={"new": True})
            db.add(e)
            await db.commit()
            return str(e.id)
    eid = client.portal.call(add)
    plan = client.get(f"/api/priority-sync/company/{cid}/approval?source=ad&fresh=true", headers=h["write"]).json()
    row = next(r for r in plan["rows"] if r["employee_id"] == eid)
    # the same e-mail as a contact: NOT linked by itself (owner 2026-10-19) — the plan says a suggestion decides
    assert row["action"] == "skipped" and "דומה" in " ".join(row["warnings"]), row
    client.post(f"/api/priority-sync/company/{cid}/approve", headers=h["write"], json={"employee_ids": [eid]})
    assert not [c for c in fake.calls if c[0] in ("POST", "PATCH")]                     # approving sends nothing
    assert row.get("suggestion")                                                    # the tab's plan recorded it: «השוואה» on the row
    r = client.post(f"/api/companies/{cid}/employees/proposals/push", headers=h["write"], json={"ids": [eid]})
    assert r.status_code == 422 and "הצעת הקישור" in r.json()["detail"], r.text     # nothing to send until a person decides
    assert not [c for c in fake.calls if c[0] in ("POST", "PATCH")]
    base = f"/api/companies/{cid}/employees"
    sug = [x for x in client.get(f"{base}/suggestions", headers=h["write"]).json() if x["employee"]["id"] == eid]
    assert len(sug) == 1 and sug[0]["kind"] == "contact" and sug[0]["other"]["name"] == "Noa Existing"
    pv = client.get(f"{base}/suggestions/{sug[0]['id']}/preview", headers=h["write"]).json()
    states = {f["key"]: f["state"] for f in pv["fields"]}
    assert states["full_name"] == "conflict" and states["mobile_phone"] == "conflict" and states["position"] == "filled"
    # merged with the defaults (Priority's values where both have one): Priority's empty field gets the portal's value
    assert client.post(f"{base}/suggestions/{sug[0]['id']}/merge", headers=h["write"], json={"choices": {}}).status_code == 200
    r = client.post(f"{base}/proposals/push", headers=h["write"], json={"ids": [eid]})
    assert r.status_code == 200, r.text
    assert not [c for c in fake.calls if c[0] == "POST"]
    patch = [c for c in fake.calls if c[0] == "PATCH"]
    assert patch and patch[0][1]["NAME"] == "Noa Existing" and "CELLPHONE" not in patch[0][2] and "NAME" not in patch[0][2]
    assert patch[0][2].get("POSITIONDES") == "מנהלת חשבונות"                     # Priority's empty field is filled

    async def read():
        async with AsyncSessionLocal() as db:
            e = await db.get(Employee, uuid.UUID(eid))
            return e.priority_key, e.mobile_phone, e.full_name, e.m365_pending, e.decisions
    key, mobile, name, pend, decisions = client.portal.call(read)
    assert key["NAME"] == "Noa Existing" and pend is None and name == "Noa Existing" and mobile == "0529999999"
    assert decisions["full_name"]["ad"] == "נועה מ-AD"                           # AD does not bring its name again
    # the next run (nothing changed on either side) leaves Priority's values alone — no ping-pong
    fake.calls.clear()
    from app.services.priority_sync import engine
    from app.services.priority_sync.settings import normalize as pnorm

    async def again():
        async with AsyncSessionLocal() as db:
            company = await db.get(Company, uuid.UUID(cid))
            fake.contacts[0]["POSITIONDES"] = "מנהלת חשבונות"
            await engine.run(db, company, fake, pnorm({"enabled": True, "create_on_portal": False}), "manual", PREFIX, only={eid})
            await db.commit()
    client.portal.call(again)
    assert not [c for c in fake.calls if c[0] == "PATCH"], fake.calls


def test_import_only_fills_a_person_already_in_priority(ctx):
    from datetime import datetime, timezone
    from app.models.ad_sync import AdUser
    from app.services.ad_sync import push, settings as ads
    client, _cid, _h = ctx

    async def go():
        async with AsyncSessionLocal() as db:
            c = Company(name=PREFIX + " filled", slug=PREFIX + "-filled", portfolio_data={})
            db.add(c)
            await db.flush()
            db.add(Employee(company_id=c.id, full_name="משה מ-Priority", email="moshe@f.co.il", position="", mobile_phone="0507777777",
                            source="priority", priority_key={"custname": "x", "NAME": "משה מ-Priority", "FIRM": "1"}, extra_data={}))
            db.add(AdUser(company_id=c.id, object_guid="12121212-1212-1212-1212-121212121212", sam="moshe", upn="moshe@f.local",
                          display_name="Moshe AD", given_name="Moshe", surname="AD", mail="moshe@f.co.il", title="רכש",
                          mobile="0521234567", enabled=True, seen_at=datetime.now(timezone.utc)))
            await db.flush()
            await push.apply_employees(db, c, ads.normalize({"primary": "ad", "create_when_secondary": True}))
            await db.commit()
            rows = (await db.execute(select(Employee).where(Employee.company_id == c.id))).scalars().all()
            return [(e.full_name, e.source, e.position, e.mobile_phone, e.ad_guid, e.proposed) for e in rows]
    rows = client.portal.call(go)
    # the same e-mail as a person already in Priority: a new AD row and a «הצעת קישור» — never filled by itself (2026-10-19)
    assert len(rows) == 2, rows

    async def merge():
        from app.models.employee import EmployeeLinkSuggestion
        from app.services import employee_links as links
        async with AsyncSessionLocal() as db:
            c = (await db.execute(select(Company).where(Company.slug == PREFIX + "-filled"))).scalars().first()
            s_ = (await db.execute(select(EmployeeLinkSuggestion).where(EmployeeLinkSuggestion.company_id == c.id))).scalars().one()
            rows_ = (await db.execute(select(Employee).where(Employee.company_id == c.id))).scalars().all()
            await links.merge(db, c, sorted(rows_, key=lambda e: e.source != "priority"), {}, "בדיקה")
            await db.commit()
            rows_ = (await db.execute(select(Employee).where(Employee.company_id == c.id))).scalars().all()
            return s_.matched_by, [(e.full_name, e.source, e.position, e.mobile_phone, e.ad_guid, e.proposed) for e in rows_]
    how, rows = client.portal.call(merge)
    assert how == "email" and len(rows) == 1, rows
    name, source, position, mobile, guid, proposed = rows[0]
    assert name == "משה מ-Priority" and source == "priority" and mobile == "0507777777"   # its values stay (the defaults)
    assert guid == "12121212-1212-1212-1212-121212121212"                                  # the AD id kept
    # Priority is the main list: even an empty Priority field is filled only by «שליחה ל-Priority»
    assert position == "" and proposed["POSITIONDES"]["new"] == "רכש" and proposed["POSITIONDES"]["src"] == "merge"
    assert not {"NAME", "CELLPHONE", "EMAIL"} & set(proposed), proposed


def test_ad_tab_counts_only_what_ad_brought(ctx):
    """Owner 2026-10-19: a company with Microsoft 365 connected and AD never synced showed «52 ממתינים לאישור» on the AD
    tab — the M365 people were counted. Only AD's own, not approved, not being deleted."""
    import uuid as _uuid
    client, cid, h = ctx

    async def add():
        async with AsyncSessionLocal() as db:
            c = _uuid.UUID(cid)
            db.add(Employee(company_id=c, full_name="ממ365", source="m365", extra_data={}, m365_pending={"new": True}))
            db.add(Employee(company_id=c, full_name="מ-AD", source="ad", extra_data={}, m365_pending={"new": True}))
            db.add(Employee(company_id=c, full_name="מ-AD מאושר", source="ad", extra_data={}, m365_pending={"new": True, "approved": {"by": "x"}}))
            await db.commit()
    before = client.get(f"/api/ad-sync/company/{cid}", headers=h["read"]).json()["pending_priority"]
    client.portal.call(add)
    assert client.get(f"/api/ad-sync/company/{cid}", headers=h["read"]).json()["pending_priority"] == before + 1
