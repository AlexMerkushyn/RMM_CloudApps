"""
Owner 2026-11-26: the Excel import with Microsoft 365 (services/employee_import_m365.py — opt-in, a source per field, a template
for every row, a row by hand, the link to the user) and employees ↔ ScreenConnect computers ↔ Acronis machines
(services/employee_devices.py, routers/employee_devices.py). Temporary companies / users rbactest_empdev*; ScreenConnect,
Acronis and Microsoft 365 are only local rows here — nothing is called.
"""
import io
import json
import uuid

import openpyxl
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import module_enabled, normalize_permissions
from app.db.session import AsyncSessionLocal
from app.dependencies import get_module_settings
from app.models.acronis import AcrCompanyLink, AcrDevice
from app.models.company import Company
from app.models.employee import DevicePair, Employee, EmployeeDevice, EmployeeHistory
from app.models.m365 import M365Tenant, M365User
from app.models.screenconnect import ScGroupLink, ScMachine
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import employee_import_m365 as im

PREFIX = "rbactest_empdev"
GROUP = "rbactest-empdev-group"
ACR_TENANT = "rbactest-empdev-acr"
M = [f"00000000-0000-4000-8000-0000000000{i:02d}" for i in range(1, 5)]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _xlsx(rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


async def _cleanup():
    async with AsyncSessionLocal() as db:
        ids = "SELECT id FROM companies WHERE name LIKE :p"
        await db.execute(text(f"DELETE FROM employee_history WHERE company_id IN ({ids})"), {"p": PREFIX + "%"})
        await db.execute(text(f"DELETE FROM employees WHERE company_id IN ({ids})"), {"p": PREFIX + "%"})
        await db.execute(delete(ScMachine).where(ScMachine.session_id.in_(M)))
        await db.execute(delete(ScGroupLink).where(ScGroupLink.group_key == GROUP))
        await db.execute(delete(AcrDevice).where(AcrDevice.customer_uuid == ACR_TENANT))
        await db.execute(delete(AcrCompanyLink).where(AcrCompanyLink.tenant_uuid == ACR_TENANT))
        await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


async def _setup():
    async with AsyncSessionLocal() as db:
        ms = await get_module_settings(db)
        if not all(module_enabled(ms, m) for m in ("m365", "screenconnect", "acronis")):
            return None
        c = Company(name=PREFIX, slug=PREFIX)
        gw = UserGroup(name=PREFIX + "_w", permissions=normalize_permissions({"portfolio.employees": "write"}))
        gc = UserGroup(name=PREFIX + "_c", permissions={}, is_superuser=True)
        db.add_all([c, gw, gc])
        await db.flush()
        t = M365Tenant(company_id=c.id, tenant_id="rbactest-empdev-tenant", mode="demo", status="ok")
        db.add(t)
        await db.flush()
        db.add_all([
            M365User(tenant_ref=t.id, object_id="m-dana", upn="dana@corp.co.il", mail="dana@corp.co.il", display_name="דנה לוי (M365)",
                     given_name="Dana", surname="Levi", job_title="מנהלת", mobile_phone="0501234567", kind="person", enabled=True),
            M365User(tenant_ref=t.id, object_id="m-eli", upn="eli@corp.co.il", mail="eli@corp.co.il", display_name="Eli",
                     given_name="Eli", surname="Ish", kind="person", enabled=True),
            M365User(tenant_ref=t.id, object_id="m-room", upn="room@corp.co.il", mail="room@corp.co.il", display_name="חדר", kind="room", enabled=True),
            ScGroupLink(group_key=GROUP, company_id=c.id, linked_by="test"),
            AcrCompanyLink(company_id=str(c.id), tenant_uuid=ACR_TENANT, linked_by="test"),
        ])
        for i, sid in enumerate(M[:3]):
            db.add(ScMachine(session_id=sid, name=f"pc{i}", group_key=GROUP, machine_name=f"PC-{i}", user_name=f"CORP\\user{i}",
                             serial=f"SER{i}", status="online"))
        db.add(ScMachine(session_id=M[3], name="other", group_key="rbactest-empdev-other", machine_name="OTHER"))
        db.add_all([AcrDevice(resource_id="rbactest-acr-0", customer_uuid=ACR_TENANT, name="PC-0.corp.local", type="resource.machine",
                              hardware={"serial": "SER0"}),
                    AcrDevice(resource_id="rbactest-acr-1", customer_uuid=ACR_TENANT, name="pc-1", type="resource.machine"),
                    AcrDevice(resource_id="rbactest-acr-db", customer_uuid=ACR_TENANT, name="PC-0", type="resource.mssql_database")])
        users = {}
        for n, g in (("w", gw), ("c", gc)):
            u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com",
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            users[n] = u
        await db.commit()
        return str(c.id), {k: security.create_user_token(u) for k, u in users.items()}


@pytest.fixture(scope="module")
def ctx(app_client):
    try:
        app_client.portal.call(_cleanup)
        out = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    if out is None:
        pytest.skip("the m365 / screenconnect / acronis modules are off here")
    company, tokens = out
    yield app_client, company, {k: {"Authorization": f"Bearer {t}"} for k, t in tokens.items()}
    app_client.portal.call(_cleanup)


def _employees(client, cid):
    async def go():
        async with AsyncSessionLocal() as db:
            return {e.email or e.full_name: e for e in (await db.execute(select(Employee).where(Employee.company_id == uuid.UUID(cid)))).scalars()}
    return client.portal.call(go)


def test_template_modes():
    assert im.pick("file_m365", "", "x") == "m365" and im.pick("file_m365", "a", "x") == "file" and im.pick("file_m365", "", "") == "file"
    assert im.pick("m365_file", "a", "") == "file" and im.pick("m365_file", "a", "x") == "m365"
    assert im.pick("none", "a", "x") == "none" and im.pick("m365", "a", "") == "m365" and im.pick("bad", "a", "x") == "file"


def test_import_with_m365_template_rows_and_link(ctx):
    client, cid, h = ctx
    base = f"/api/companies/{cid}/employees"
    data = _xlsx([["שם פרטי", "שם משפחה", "מייל", "טלפון נייד", "תפקיד"],
                  ["דנה", "", "dana@corp.co.il", "", "מזכירה"],
                  ["אבי", "כהן", "avi@corp.co.il", "", ""],
                  ["אלי", "ישראלי", "eli@corp.co.il", "0529999999", ""],
                  ["חדר", "ישיבות", "room@corp.co.il", "", ""]])
    files = lambda: {"file": ("staff.xlsx", data, XLSX)}  # noqa: E731
    pv = client.post(f"{base}/import/preview", headers=h["c"], files=files()).json()
    assert pv["m365"]["available"] and pv["devices"] == {"sc": True, "acronis": True}
    assert {"email", "mobile_phone", "position"} <= set(pv["m365"]["fields"]) and pv["m365"]["template"] == {}
    mapping = [{"index": c["index"], "target": c["target"]} for c in pv["columns"]]
    opts = {"mapping": mapping, "dry_run": True}

    # off by default: no Microsoft 365 at all
    r = client.post(f"{base}/import", headers=h["c"], files=files(), data={"options": json.dumps(opts)}).json()
    assert r["counts"]["create"] == 4 and not any("m365" in row for row in r["rows"])
    # a person without the M365 right cannot tick it
    w = client.post(f"{base}/import", headers=h["w"], files=files(), data={"options": json.dumps({**opts, "m365": True})})
    assert w.status_code == 403 and "Microsoft 365" in w.json()["detail"]

    # ticked: Dana and Eli match by e-mail; the room is not a person; Avi has nobody
    r = client.post(f"{base}/import", headers=h["c"], files=files(), data={"options": json.dumps({**opts, "m365": True})}).json()
    rows = {row["row"]: row for row in r["rows"]}
    assert rows[1]["m365"]["id"] == "m-dana" and rows[1]["m365"]["by"] == "מייל" and "m365" not in rows[2] and "m365" not in rows[4]
    dana = {f["key"]: f for f in rows[1]["m365"]["fields"]}
    # default «Excel, ואם ריק — M365»: the file's position stays, the empty mobile / last name come from M365
    assert dana["position"]["choice"] == "file" and dana["mobile_phone"]["choice"] == "m365" and dana["mobile_phone"]["m365"] == "050-1234567"
    last = next(k for k in dana if dana[k]["label"] == "שם משפחה")
    assert dana[last]["choice"] == "m365" and dana[last]["file"] == "" and dana[last]["m365"] == "Levi"
    assert rows[1]["name"] == "דנה Levi" and r["counts"]["m365"] == 2

    # template: the position from M365 for everybody; Dana's row by hand: no mobile at all; Eli «לא אותו אדם»
    template = {"position": "m365"}
    real = {**opts, "m365": True, "m365_template": template, "dry_run": False,
            "m365_rows": {"1": {"mobile_phone": "none"}, "3": {"__link__": "no"}}}
    r = client.post(f"{base}/import", headers=h["c"], files=files(), data={"options": json.dumps(real)})
    assert r.status_code == 200, r.text
    assert r.json()["counts"]["create"] == 4 and r.json()["counts"]["m365"] == 1
    emps = _employees(client, cid)
    d, e = emps["dana@corp.co.il"], emps["eli@corp.co.il"]
    assert d.m365_id == "m-dana" and d.m365_pending["approved"] and d.source == "excel"
    assert d.position == "מנהלת" and not d.mobile_phone and d.full_name == "דנה Levi"
    first = next(k for k in d.decisions if k != "mobile_phone")
    assert d.decisions == {"mobile_phone": {"m365": "050-1234567"}, first: {"m365": "Dana"}}   # not taken → the sync does not bring them
    assert e.m365_id is None and e.mobile_phone == "0529999999"
    s = client.get(f"{base}/settings", headers=h["c"]).json()
    assert s["import_m365"] == template                                        # remembered for the next import

    # the M365 sync: Dana is the same row (by id), the mobile she left empty stays empty
    async def sync():
        from app.services.m365 import employees_sync
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == uuid.UUID(cid)))).scalars().first()
            await employees_sync.sync_company(db, t, {})
            await db.commit()
    client.portal.call(sync)
    d2 = [x for x in _employees(client, cid).values() if x.m365_id == "m-dana"]
    assert len(d2) == 1 and not d2[0].mobile_phone and d2[0].full_name == "דנה Levi"       # «Dana» was turned down


def test_devices_link_share_move_pair_and_merge(ctx):
    client, cid, h = ctx
    base = f"/api/companies/{cid}/employees"
    dev = f"{base}/devices"
    a = client.post(f"{base}/", headers=h["c"], json={"full_name": "מחשב א", "email": "a@dev.co.il"}).json()
    b = client.post(f"{base}/", headers=h["c"], json={"full_name": "מחשב ב", "email": "b@dev.co.il"}).json()

    ov = client.get(dev, headers=h["c"]).json()
    assert ov["rights"] == {"sc": True, "acronis": True}
    by = {m["session_id"]: m for m in ov["machines"]}
    assert set(by) == set(M[:3])                                               # only the company's groups
    assert by[M[0]]["acronis_guess"] == "rbactest-acr-0" and by[M[1]]["acronis_guess"] == "rbactest-acr-1"   # serial / host name
    assert {x["resource_id"] for x in ov["acronis"]} == {"rbactest-acr-0", "rbactest-acr-1"}                  # computers only
    assert client.get(dev, headers=h["w"]).json() == {"rights": {"sc": False, "acronis": False}, "links": {}, "machines": [], "acronis": []}

    assert client.post(f"{dev}/link", headers=h["w"], json={"employee_id": a["id"], "session_id": M[0]}).status_code == 403
    assert client.post(f"{dev}/link", headers=h["c"], json={"employee_id": a["id"], "session_id": M[3]}).status_code == 404   # another company's
    assert client.post(f"{dev}/link", headers=h["c"], json={"employee_id": a["id"], "session_id": M[0]}).json()["ok"]
    r = client.post(f"{dev}/link", headers=h["c"], json={"employee_id": b["id"], "session_id": M[0]})
    assert r.status_code == 409 and r.json()["detail"]["employees"][0]["name"] == "מחשב א"           # the UI asks: share or move
    assert client.post(f"{dev}/link", headers=h["c"], json={"employee_id": b["id"], "session_id": M[0], "mode": "share"}).json()["moved_from"] == []
    client.post(f"{dev}/link", headers=h["c"], json={"employee_id": b["id"], "session_id": M[1]})
    r = client.post(f"{dev}/link", headers=h["c"], json={"employee_id": a["id"], "session_id": M[1], "mode": "move"}).json()
    assert r["moved_from"] == ["מחשב ב"]
    links = client.get(dev, headers=h["c"]).json()["links"]
    assert sorted(links[a["id"]]) == sorted(M[:2]) and links[b["id"]] == [M[0]]

    # Acronis: one to one — the same machine for another computer leaves the first
    assert client.put(f"{dev}/acronis", headers=h["c"], json={"session_id": M[0], "resource_id": "rbactest-acr-0"}).status_code == 200
    assert client.put(f"{dev}/acronis", headers=h["c"], json={"session_id": M[2], "resource_id": "rbactest-acr-0"}).status_code == 200
    assert client.put(f"{dev}/acronis", headers=h["c"], json={"session_id": M[2], "resource_id": "rbactest-acr-db"}).status_code == 404
    by = {m["session_id"]: m for m in client.get(dev, headers=h["c"]).json()["machines"]}
    assert by[M[0]]["acronis"] is None and by[M[2]]["acronis"]["name"] == "PC-0.corp.local"

    assert client.post(f"{dev}/unlink", headers=h["c"], json={"employee_id": b["id"], "session_id": M[2]}).status_code == 404
    # a merge keeps the computers of both (once)
    r = client.post(f"{base}/merge", headers=h["c"], json={"ids": [a["id"], b["id"]], "choices": {}})
    assert r.status_code == 200, r.text
    kept = r.json()["id"]
    assert sorted(client.get(dev, headers=h["c"]).json()["links"][kept]) == sorted(M[:2])

    async def history():
        async with AsyncSessionLocal() as db:
            return [x.note for x in (await db.execute(select(EmployeeHistory).where(EmployeeHistory.action == "device",
                                                                                    EmployeeHistory.company_id == uuid.UUID(cid)))).scalars()]
    notes = client.portal.call(history)
    assert any("PC-0" in n and "משותף" in n for n in notes) and any("הועבר" in n for n in notes)
    assert client.post(f"{dev}/unlink", headers=h["c"], json={"employee_id": kept, "session_id": M[0]}).status_code == 200


def test_import_ties_computers_to_new_rows(ctx):
    client, cid, h = ctx
    base = f"/api/companies/{cid}/employees"
    data = _xlsx([["שם פרטי", "שם משפחה", "מייל"], ["רון", "גל", "ron@dev.co.il"]])
    files = lambda: {"file": ("x.xlsx", data, XLSX)}  # noqa: E731
    pv = client.post(f"{base}/import/preview", headers=h["c"], files=files()).json()
    opts = {"mapping": [{"index": c["index"], "target": c["target"]} for c in pv["columns"]], "dry_run": True}
    r = client.post(f"{base}/import", headers=h["c"], files=files(), data={"options": json.dumps(opts)}).json()
    assert r["rows"][0]["who"] == {"email": "ron@dev.co.il", "username": ""}
    w = client.post(f"{base}/import", headers=h["w"], files=files(),
                    data={"options": json.dumps({**opts, "devices": {"1": [{"session_id": M[2]}]}})})
    assert w.status_code == 403
    real = {**opts, "dry_run": False, "devices": {"1": [{"session_id": M[2], "mode": "share"}]}, "pairs": {M[2]: "rbactest-acr-1"}}
    assert client.post(f"{base}/import", headers=h["c"], files=files(), data={"options": json.dumps(real)}).status_code == 200
    ron = _employees(client, cid)["ron@dev.co.il"]
    ov = client.get(f"{base}/devices", headers=h["c"]).json()
    assert ov["links"][str(ron.id)] == [M[2]]
    assert next(m for m in ov["machines"] if m["session_id"] == M[2])["acronis"]["resource_id"] == "rbactest-acr-1"

    async def pairs():
        async with AsyncSessionLocal() as db:
            return [(p.sc_session_id, p.acr_resource_id) for p in (await db.execute(select(DevicePair).where(
                DevicePair.company_id == uuid.UUID(cid)))).scalars()]
    assert client.portal.call(pairs) == [(M[2], "rbactest-acr-1")]

    async def rows():
        async with AsyncSessionLocal() as db:
            return len((await db.execute(select(EmployeeDevice).where(EmployeeDevice.employee_id == ron.id))).scalars().all())
    assert client.portal.call(rows) == 1


def test_users_waiting_for_approval_are_not_existing(ctx):
    """Owner 2026-11-27: an M365 user waiting on «אישור לעובדים» is not on «עובדים» — the import does not compare a row with
    it; without the M365 tick the row is new with a note, with it the waiting row is approved with the chosen values."""
    client, cid, h = ctx

    async def add_waiting():
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(M365Tenant).where(M365Tenant.company_id == uuid.UUID(cid)))).scalars().first()
            db.add(M365User(tenant_ref=t.id, object_id="m-wait", upn="wait@corp.co.il", mail="wait@corp.co.il", display_name="Aaron T",
                            given_name="Aaron", surname="T", kind="person", enabled=True))
            db.add(Employee(company_id=uuid.UUID(cid), full_name="Aaron T", email="wait@corp.co.il", source="m365", m365_id="m-wait",
                            m365_pending={"new": True}, extra_data={}))
            await db.commit()
    client.portal.call(add_waiting)
    base = f"/api/companies/{cid}/employees"
    data = _xlsx([["שם פרטי", "שם משפחה", "מייל"], ["אהרון", "טייטלבאום", "wait@corp.co.il"]])
    files = lambda: {"file": ("w.xlsx", data, XLSX)}  # noqa: E731
    pv = client.post(f"{base}/import/preview", headers=h["c"], files=files()).json()
    opts = {"mapping": [{"index": c["index"], "target": c["target"]} for c in pv["columns"]], "dry_run": True, "mode": "suggest"}

    r = client.post(f"{base}/import", headers=h["c"], files=files(), data={"options": json.dumps(opts)}).json()
    row = r["rows"][0]
    assert row["action"] == "create" and "compare" not in row and "match" not in row, row
    assert any("ממתין ב«אישור לעובדים»" in p and "לבדוק התאמה מול Microsoft 365" in p for p in row["problems"]), row["problems"]

    r = client.post(f"{base}/import", headers=h["c"], files=files(), data={"options": json.dumps({**opts, "m365": True})}).json()
    row = r["rows"][0]
    assert row["m365"]["id"] == "m-wait" and row["m365"]["waiting"] and not row["problems"], row

    real = {**opts, "m365": True, "dry_run": False}
    assert client.post(f"{base}/import", headers=h["c"], files=files(), data={"options": json.dumps(real)}).status_code == 200
    mine = [e for e in _employees(client, cid).values() if e.m365_id == "m-wait"]
    assert len(mine) == 1 and mine[0].m365_pending.get("approved") and mine[0].full_name == "אהרון טייטלבאום", mine
