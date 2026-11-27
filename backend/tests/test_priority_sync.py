"""
Employees ↔ Priority contacts (services/priority_sync/, docs/PRIORITY_SYNC.md) against an in-memory Priority — never the real one.
Companies / users of this module: «prisynctest…»; removed after the module (the settings row is restored).
"""
import asyncio
import copy
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.employee import Employee
from app.models.priority_sync import PrioritySyncCompany, PrioritySyncDeletion, PrioritySyncRun, PrioritySyncSettings
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.mail2priority.priority_client import PriorityError
from app.services.priority_sync import deletions, engine
from app.services.priority_sync import port as port_mod
from app.services.priority_sync.columns import COLUMNS, select_list
from app.services.priority_sync.settings import normalize

PREFIX = "prisynctest"


class FakePriority:
    """CUSTOMERS('P1')/CUSTPERSONNEL_SUBFORM in memory; FIRM is set by «Priority» like the real one."""
    mock = False

    def __init__(self):
        self.contacts = {"P1": []}
        self.calls = []
        self.refuse_delete = False
        self.answer_created = True        # Priority answers a POST with the new contact

    def customer(self, custname):
        return {"CUSTNAME": custname} if custname in self.contacts else None

    def read(self, custname):
        self.calls.append(("GET", custname))
        return [dict(c) for c in self.contacts.get(custname, [])]

    def read_many(self, custnames):
        self.calls.append(("GET_BATCH", tuple(custnames)))
        return {c: [dict(x) for x in self.contacts[c]] for c in custnames if c in self.contacts}

    def _find(self, custname, key):
        return next(c for c in self.contacts[custname] if c["NAME"] == key["NAME"] and c["FIRM"] == key["FIRM"])

    def create(self, custname, fields):
        assert "FIRM" not in fields
        self.calls.append(("POST", custname, dict(fields)))
        rec = {"FIRM": "F-" + custname, "PHONE": len(self.contacts[custname]) + 100, **fields}
        self.contacts[custname].append(rec)
        return dict(rec) if self.answer_created else None

    def update(self, custname, key, fields):
        self.calls.append(("PATCH", custname, dict(key), dict(fields)))
        rec = self._find(custname, key)
        # like Priority (test company 11599, 2026-11-23): NAME is the subform's key — «200», the old name stays
        rec.update({k: v for k, v in fields.items() if k != "NAME"})
        return dict(rec)

    def rename(self, custname, key, name):
        """PATCH PHONEBOOK(FIRMA, NAMEA) {NAME} — where NAME is an ordinary column."""
        self.calls.append(("RENAME", custname, dict(key), name))
        rec = self._find(custname, key)
        rec["NAME"] = name
        return dict(rec)

    def delete(self, custname, key):
        self.calls.append(("DELETE", custname, dict(key)))
        if self.refuse_delete:
            raise PriorityError("HTTP 409: יש מסמכים מקושרים", status=409)
        self.contacts[custname].remove(self._find(custname, key))

    def done(self):
        pass


def page(custname):
    return {"version": 2, "sections": [{"title": "מידע כללי", "fields": [{"label": "מספר לקוח ב-Priority", "value": custname, "type": "priority"}]}]}


@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            ids = select(Company.id).where(Company.name.like(PREFIX + "%"))
            await db.execute(delete(Employee).where(Employee.company_id.in_(ids)))
            await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
            from app.models.priority_sync import PriorityCustomer
            await db.execute(delete(PriorityCustomer).where(PriorityCustomer.custname.in_(["P1", "C100", "C101", "C102", "C103"])))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(PrioritySyncSettings).order_by(PrioritySyncSettings.id).limit(1))).scalars().first()
            saved = copy.deepcopy(row.options) if row else None
            if row is None:
                row = PrioritySyncSettings(options={})
                db.add(row)
            row.options = normalize({})            # the defaults while testing; the owner's settings come back after
            c = Company(name=PREFIX + " co", slug=PREFIX + "-co", portfolio_data=page("p1"))
            db.add(c)
            tokens = {}
            for n, perms in (("emp", {"portfolio.employees": "write", "portfolio.employee_approve": "write"}),
                             ("empw", {"portfolio.employees": "write"}),
                             ("del", {"portfolio.employees": "write", "priority_sync.delete": "write"}),
                             ("run", {"priority_sync.run": "write", "priority_sync.settings": "write", "portfolio.employees": "read"}),
                             ("home", {"portfolio.home": "write"}),
                             ("creator", None)):
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms or {}), is_superuser=perms is None)
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            await db.commit()
            return str(c.id), tokens, saved

    async def restore(saved):
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(PrioritySyncSettings).order_by(PrioritySyncSettings.id).limit(1))).scalars().first()
            if row:
                if saved is None:
                    await db.delete(row)
                else:
                    row.options = saved
                await db.commit()
    try:
        app_client.portal.call(cleanup)
        cid, tokens, saved = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, cid, tokens
    app_client.portal.call(restore, saved)
    app_client.portal.call(cleanup)


def test_columns_and_settings():
    o = normalize({})
    assert o["enabled"] is False and o["interval_hours"] == 48 and o["delete"]["delay_days"] == 7 and o["delete"]["mode"] == "delete"
    # the site password is read with the contacts (kept encrypted on the employee) but is not a column
    assert "EPIL_SITEPASS" not in COLUMNS and "EPIL_SITEPASS" in select_list() and "INACTIVE" in select_list()
    assert len(COLUMNS) == 47                                    # 49 in $metadata − the portal password − INACTIVE (the status)
    # columns Priority computes are never written, whatever the setting says
    o = normalize({"fields": {"STATDES": {"direction": "both"}, "FIRSTNAME": {"label": "  שם  ", "direction": "off"}}, "interval_hours": 0})
    assert o["fields"]["STATDES"]["direction"] == "from_priority" and o["fields"]["FIRSTNAME"] == {"label": "שם", "direction": "off"}
    assert o["interval_hours"] == 1 and o["fields"]["EPIL_SITESERV"]["direction"] == "from_priority"
    assert "direction" not in o and "conflict" not in o                       # gone 2026-10-19: a person decides
    assert engine.to_priority("POSITIONCODE", "V") == "VIP" and engine.to_priority("POSITIONCODE", " ") == ""
    err = PriorityError("HTTP 400: שורה 2- קוד תפקיד V: ערך 'V' לא קיים בעמודה 'קוד תפקיד' בטבלת 'תפקידים'")
    assert engine.refused_columns(err, {"NAME": "x", "POSITIONCODE": "V", "EMAIL": "a@b"}) == ["POSITIONCODE"]
    assert engine.refused_columns(PriorityError("HTTP 500"), {"POSITIONCODE": "V"}) == []
    assert engine.canon("CELLPHONE", "050-123 4567") == engine.canon("CELLPHONE", "+972501234567")
    assert engine.canon("MAILAPP", True) == "Y" and engine.to_priority("BIRTHDATE10", "1990-05-01") == "1990-05-01T00:00:00Z"


def _run(client, cid, fake, opts, dry=False):
    async def go():
        async with AsyncSessionLocal() as db:
            company = await db.get(Company, __import__("uuid").UUID(cid))
            rec = await engine.run(db, company, fake, opts, "check" if dry else "manual", PREFIX, dry_run=dry)
            return {"status": rec.status, "error": rec.error, "counts": rec.counts, "rows": rec.rows}
    return client.portal.call(go)


def _emps(client, cid):
    async def go():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(Employee).where(Employee.company_id == __import__("uuid").UUID(cid)))).scalars().all()
            company = await db.get(Company, __import__("uuid").UUID(cid))
            return {e.full_name: e for e in rows}, company.employee_settings
    return client.portal.call(go)


def test_sync_rules(ctx, monkeypatch):
    """Owner 2026-10-19 (docs/EMPLOYEES_SYNC_AUDIT.md): a match is only a «הצעת קישור» (merged by a person, with the
    comparison); the pull never writes to Priority and never loses an unsent change — a contradiction waits for a person's
    choice; «שליחה ל-Priority» sends exactly the outbox (a missing password is made); a renamed contact stays linked by its
    number; a deleted one → «לא פעיל»."""
    import uuid as _uuid
    from app.services import employee_identity as ident
    from app.services import site_password as sp
    client, cid, h = ctx
    fake = FakePriority()
    fake.contacts["P1"] = [
        {"NAME": "אבי כהן", "FIRM": "F1", "PHONE": 1, "EMAIL": "avi@x.co.il", "DEPARTMENT": "IT", "FIRSTNAME": "אבי", "STATDES": "פעיל",
         "INACTIVE": None, "MAILAPP": "Y", "EPIL_SITEPASS": "secret"},
        {"NAME": "דנה לוי", "FIRM": "F1", "PHONE": 2, "EMAIL": "dana@x.co.il", "CELLPHONE": "0521112233", "INACTIVE": None},
        {"NAME": "ישן", "FIRM": "F1", "PHONE": 3, "INACTIVE": "Y"},
    ]
    cid_ = _uuid.UUID(cid)

    async def add():
        async with AsyncSessionLocal() as db:
            db.add(Employee(company_id=cid_, full_name="אבי כהן", email="AVI@x.co.il", position="מנהל", extra_data={}, source="excel"))
            db.add(Employee(company_id=cid_, full_name="חדש בפורטל", email="new@x.co.il", mobile_phone="0549998877", extra_data={}))
            db.add(Employee(company_id=cid_, full_name="עזב מזמן", extra_data={}, terminated_date=datetime.now(timezone.utc)))
            await db.commit()
    client.portal.call(add)

    async def factory(_db):
        return fake
    import app.services.priority_sync.port as pm
    monkeypatch.setattr(pm, "port_for", factory)

    async def turn_on(**kw):
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(PrioritySyncSettings).order_by(PrioritySyncSettings.id).limit(1))).scalars().first()
            row.options = normalize({"enabled": True, **kw})
            await db.commit()
    client.portal.call(turn_on)
    opts = normalize({"enabled": True})
    writes = lambda: [c for c in fake.calls if c[0] in ("POST", "PATCH", "RENAME", "DELETE")]       # noqa: E731
    base = f"/api/companies/{cid}/employees"

    # «בדיקה»: the same e-mail is only a suggestion; a contact nobody looks like → a new employee; nothing written
    r = _run(client, cid, fake, opts, dry=True)
    assert r["status"] == "ok", r
    acts = {x["name"]: x["action"] for x in r["rows"]}
    assert acts["אבי כהן"] == "suggested" and acts["דנה לוי"] == "create_portal" and acts["חדש בפורטל"] == "awaiting"
    assert "ישן" not in acts and r["counts"]["suggested"] == 1 and not writes()
    emps, s = _emps(client, cid)
    assert len(emps) == 3 and not emps["אבי כהן"].priority_key

    # the pull: Priority read only; אבי is NOT linked — a suggestion waits for a person
    r = _run(client, cid, fake, opts)
    assert r["status"] == "ok" and not writes(), r
    emps, s = _emps(client, cid)
    by_col = {f["priority"]: f for f in s["fields"] if f.get("priority")}
    assert len(by_col) == len(COLUMNS) and by_col["NAME"]["key"] == "full_name" and by_col["DEPARTMENT"]["label"] == "מחלקה"
    assert not emps["אבי כהן"].priority_key and emps["דנה לוי"].source == "priority" and emps["דנה לוי"].priority_key["id"] == "2"
    sug = client.get(f"{base}/suggestions", headers=h["emp"]).json()
    assert len(sug) == 1 and sug[0]["kind"] == "contact" and sug[0]["matched_by"] == "email" and "avi@x.co.il" in sug[0]["why"].lower()
    # the new typed employee waits — blocked for אבי (a suggestion is open), sendable for חדש בפורטל
    lst = {x["full_name"]: x for x in client.get(f"{base}/", headers=h["emp"]).json()}
    assert lst["אבי כהן"]["priority_changes"] == [] and "הצעת הקישור" in lst["אבי כהן"]["priority_blocked"][0]["blocked"]
    assert lst["אבי כהן"]["link_suggestions"] == 1 and lst["חדש בפורטל"]["priority_changes"] == ["new"]
    assert client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": [lst["אבי כהן"]["id"]]}).status_code == 422

    # the comparison: every field with both values; empty ones filled; a person merges
    pv = client.get(f"{base}/suggestions/{sug[0]['id']}/preview", headers=h["emp"]).json()
    fields = {f["label"]: f for f in pv["fields"]}
    assert fields["מחלקה"]["state"] == "filled" and fields["תפקיד"]["state"] == "filled" and fields["אימייל"]["state"] == "same"
    assert not pv["blocked"] and pv["notes"] and "secret" not in str(pv)
    # owner 2026-11-27: a writable Priority column may be left empty too — Priority keeps «IT» until «שליחה ל-Priority»
    assert fields["מחלקה"]["can_empty"] and fields["תפקיד"]["can_empty"]
    # a column only Priority sets (the contact's id, FIRM, status) cannot be emptied — the reason is shown (3rd round)
    only = [f for f in pv["fields"] if f["priority"] and not COLUMNS[f["priority"]][3] and f["state"] != "same"]
    assert only and all(f["empty_why"] == "השדה נקבע ב-Priority בלבד — אי אפשר להשאיר אותו ריק." and not f["can_empty"] for f in only), only
    r = client.post(f"{base}/suggestions/{sug[0]['id']}/merge", headers=h["emp"], json={"choices": {fields["מחלקה"]["key"]: "empty"}})
    assert r.status_code == 200 and r.json()["proposals"] == ["DEPARTMENT", "POSITIONDES"], r.text  # the portal's «מנהל» goes to Priority
    emps, _s = _emps(client, cid)
    avi = emps["אבי כהן"]
    assert avi.priority_key["NAME"] == "אבי כהן" and avi.priority_key["id"] == "1" and avi.extra_data[by_col["DEPARTMENT"]["key"]] == "IT"
    assert avi.proposed["DEPARTMENT"]["new"] is None
    assert not writes() and client.get(f"{base}/suggestions", headers=h["emp"]).json() == []

    # «שליחה ל-Priority» for both: the proposal (PATCH), a new contact with «גישה לאתר» and a made password (POST)
    ids = [str(avi.id), str(emps["חדש בפורטל"].id)]
    r = client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": ids})
    assert r.status_code == 200, r.text
    assert r.json()["counts"]["create"] == 1 and r.json()["counts"]["update"] == 1, r.json()
    patch = next(c for c in writes() if c[0] == "PATCH")
    assert patch[3] == {"POSITIONDES": "מנהל", "DEPARTMENT": ""}               # Priority has a password: none is made
    created = next(c for c in writes() if c[0] == "POST")[2]
    pw = created["EPIL_SITEPASS"]
    assert created["EPIL_SITESERV"] == "Y" and len(pw) == 8 and pw not in str(r.json())
    emps, _s = _emps(client, cid)
    assert sp.decrypt(emps["חדש בפורטל"].site_password_enc) == pw and emps["חדש בפורטל"].priority_key["FIRM"] == "F-P1"
    assert sp.decrypt(emps["אבי כהן"].site_password_enc) == "secret" and emps["אבי כהן"].position == "מנהל"
    assert all(ident.priority_changes(e) == [] for e in emps.values())
    fake.calls.clear()

    # nothing changed → nothing written
    _run(client, cid, fake, opts)
    assert not writes(), fake.calls

    # a contradiction: the portal's change waits and Priority changes the same field → marked, a person chooses
    mgr = by_col["MANAGERNAME"]["key"]
    r = client.put(f"{base}/{avi.id}", headers=h["emp"], json={"extra_data": {**avi.extra_data, mgr: "פורטל"}})
    assert r.status_code == 200 and r.json()["priority_changes"] == ["fields"], r.text
    avi_c = fake.contacts["P1"][0]
    avi_c.update({"MANAGERNAME": "פריוריטי", "DEPARTMENT": "Ops"})
    _run(client, cid, fake, opts)
    emps, _s = _emps(client, cid)
    e = emps["אבי כהן"]
    assert e.extra_data[by_col["DEPARTMENT"]["key"]] == "Ops" and e.extra_data[mgr] == "פריוריטי"     # Priority's values shown
    assert e.proposed["MANAGERNAME"]["conflict"]["priority"] == "פריוריטי" and "בזמן שהשינוי" in e.proposed["MANAGERNAME"]["conflict"]["why"]
    lst = {x["full_name"]: x for x in client.get(f"{base}/", headers=h["emp"]).json()}
    assert lst["אבי כהן"]["priority_changes"] == [] and lst["אבי כהן"]["priority_blocked"][0]["kind"] == "conflict"
    assert not writes()
    assert client.post(f"{base}/{e.id}/resolve", headers=h["emp"], json={"column": "MANAGERNAME", "keep": "portal"}).status_code == 200
    client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": [str(e.id)]})
    assert avi_c["MANAGERNAME"] == "פורטל" and _emps(client, cid)[0]["אבי כהן"].extra_data[mgr] == "פורטל"

    # the status: «לא פעיל» on the portal waits (the pull keeps it), the push sends it; Priority's own change comes
    async def leave():
        async with AsyncSessionLocal() as db:
            x = (await db.execute(select(Employee).where(Employee.company_id == cid_, Employee.full_name == "חדש בפורטל"))).scalars().first()
            x.terminated_date = datetime.now(timezone.utc)
            await db.commit()
            return str(x.id)
    nid = client.portal.call(leave)
    next(c for c in fake.contacts["P1"] if c["NAME"] == "דנה לוי")["INACTIVE"] = "Y"
    _run(client, cid, fake, opts)
    emps, _s = _emps(client, cid)
    assert emps["חדש בפורטל"].terminated_date is not None and ident.priority_changes(emps["חדש בפורטל"]) == ["status"]
    assert emps["דנה לוי"].terminated_date is not None
    client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": [nid]})
    assert next(c for c in fake.contacts["P1"] if c["NAME"] == "חדש בפורטל")["INACTIVE"] == "Y"

    # renamed in Priority: still the same contact (its number) — no «missing», the key follows
    avi_c["NAME"] = "אבי כהן-לוי"
    r = _run(client, cid, fake, opts)
    emps, _s = _emps(client, cid)
    assert "אבי כהן-לוי" in emps and emps["אבי כהן-לוי"].priority_key["NAME"] == "אבי כהן-לוי"
    assert not any(x["action"] == "missing" for x in r["rows"])

    # a contact deleted in Priority → «לא פעיל» and unlinked
    fake.contacts["P1"].remove(avi_c)
    r = _run(client, cid, fake, opts)
    emps, _s = _emps(client, cid)
    assert emps["אבי כהן-לוי"].terminated_date is not None and emps["אבי כהן-לוי"].priority_key is None
    assert any(x["action"] == "missing" for x in r["rows"])

    # no customer number / unknown customer
    fake2 = FakePriority()
    fake2.contacts = {}
    r = _run(client, cid, fake2, opts)
    assert r["status"] == "error" and "לא נמצא" in r["error"]

    async def rm():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Employee).where(Employee.company_id == cid_))
            await db.execute(text("DELETE FROM employee_link_suggestions WHERE company_id = :c"), {"c": cid_})
            row = (await db.execute(select(PrioritySyncSettings).order_by(PrioritySyncSettings.id).limit(1))).scalars().first()
            row.options = normalize({})
            await db.commit()
    client.portal.call(rm)


def test_site_password_and_service_main(ctx, monkeypatch):
    """«סיסמה לאתר»: a separate permission, every reveal audited, a new one waits for «סנכרון עם Priority»;
    «איש קשר ראשי לשירות» goes to Priority at once (owner 2026-10-13)."""
    import uuid as _uuid
    from app.routers import employee_site as site_mod
    from app.services import site_password as sp
    client, cid, h = ctx
    fake = FakePriority()
    fake.contacts["P1"] = [{"NAME": "סיסמה בדיקה", "FIRM": "F1", "PHONE": 9, "EMAIL": "pw@x.co.il", "INACTIVE": None}]

    async def add():
        async with AsyncSessionLocal() as db:
            e = Employee(company_id=_uuid.UUID(cid), full_name="סיסמה בדיקה", email="pw@x.co.il", extra_data={},
                         priority_key={"custname": "P1", "NAME": "סיסמה בדיקה", "FIRM": "F1"})
            db.add(e)
            await db.commit()
            return str(e.id)
    eid = client.portal.call(add)

    async def factory(_db):
        return fake
    import app.services.priority_sync.port as pm
    monkeypatch.setattr(pm, "port_for", factory)
    base = f"/api/companies/{cid}/employees/{eid}"
    assert client.get(base + "/password", headers=h["emp"]).status_code == 403          # employees:write is not enough
    assert client.post(base + "/password", headers=h["emp"], json={}).status_code == 403
    lst = client.get(f"/api/companies/{cid}/employees/?scope=all", headers=h["emp"]).json()
    me = next(x for x in lst if x["id"] == eid)
    assert me["has_site_password"] is False and "password" not in str(me).lower().replace("has_site_password", "").replace("site_password_dirty", "")

    r = client.post(base + "/password", headers=h["creator"], json={})
    assert r.status_code == 200 and r.json()["dirty"] is True and len(r.json()["password"]) == 8
    pw = r.json()["password"]
    assert not [c for c in fake.calls if c[0] == "PATCH"]                                 # not sent until a person asks
    assert client.get(base + "/password", headers=h["creator"]).json() == {"password": pw, "dirty": True}
    r = client.post(base + "/password/push", headers=h["creator"])
    assert r.status_code == 200 and r.json() == {"dirty": False}
    assert fake.calls[-1] == ("PATCH", "P1", {"NAME": "סיסמה בדיקה", "FIRM": "F1"}, {"EPIL_SITEPASS": pw})

    async def audits():
        async with AsyncSessionLocal() as db:
            return [a for (a,) in await db.execute(text("SELECT action FROM audit_logs WHERE target_id = :t"), {"t": eid})]
    acts = client.portal.call(audits)
    assert {"EMPLOYEE_SITE_PASSWORD_NEW", "EMPLOYEE_SITE_PASSWORD_VIEW", "EMPLOYEE_SITE_PASSWORD_PUSH"} <= set(acts)

    # a sync while the portal has no unsent change brings Priority's password
    fake.contacts["P1"][0]["EPIL_SITEPASS"] = "FromPri-1"
    async def employee():
        async with AsyncSessionLocal() as db:
            return await db.get(Employee, _uuid.UUID(eid))
    _run(client, cid, fake, normalize({"enabled": True}))
    assert sp.decrypt(client.portal.call(employee).site_password_enc) == "FromPri-1"

    # «איש קשר ראשי לשירות»
    r = client.post(base + "/service-main", headers=h["emp"], json={"value": True})
    assert r.status_code == 200, r.text
    assert fake.calls[-1][3] == {"EPIL_SITESERVMAIN": "Y"} and fake.contacts["P1"][0]["EPIL_SITESERVMAIN"] == "Y"
    e = client.portal.call(employee)
    assert e.priority_fields["_sync"]["EPIL_SITESERVMAIN"] == "Y"
    assert site_mod.router is not None


def test_priority_values_and_proposals(ctx, monkeypatch):
    """Owner 2026-10-13 «Значения Priority + отметка»: a Priority-linked employee shows Priority's values; an edit (or what
    M365 / AD / Excel bring) waits as a proposal, nothing goes by itself; «עדכון ב-Priority» sends it, «ביטול» drops it."""
    import uuid as _uuid
    client, cid, h = ctx
    fake = FakePriority()
    fake.contacts["P1"] = [{"NAME": "הצעה בדיקה", "FIRM": "F1", "PHONE": 7, "EMAIL": "prop@x.co.il", "POSITIONDES": "מנהל", "INACTIVE": None}]

    async def add():
        async with AsyncSessionLocal() as db:
            e = Employee(company_id=_uuid.UUID(cid), full_name="הצעה בדיקה", email="prop@x.co.il", position="מנהל", extra_data={},
                         priority_key={"custname": "P1", "NAME": "הצעה בדיקה", "FIRM": "F1"})       # linked (by a person)
            db.add(e)
            await db.commit()
            return str(e.id)
    eid = client.portal.call(add)
    opts = normalize({"enabled": True, "create_on_portal": False})
    _run(client, cid, fake, opts)                                               # the first comparison: the same values

    async def factory(_db):
        return fake
    import app.services.priority_sync.port as pm
    monkeypatch.setattr(pm, "port_for", factory)
    base = f"/api/companies/{cid}/employees"
    r = client.put(f"{base}/{eid}", headers=h["emp"], json={"position": "סמנכ\"ל"})
    assert r.status_code == 200 and r.json()["position"] == "מנהל", r.json()                   # Priority's value is shown
    assert r.json()["proposed"]["POSITIONDES"]["new"] == "סמנכ\"ל" and r.json()["proposed"]["POSITIONDES"]["src"] == "manual"
    assert client.get(f"{base}/waiting", headers=h["emp"]).json()["changes"] >= 1

    fake.calls.clear()
    _run(client, cid, fake, opts)                                               # the sync does not send it by itself
    assert not [c for c in fake.calls if c[0] == "PATCH"]
    assert client.post(f"{base}/proposals/push", headers=h["empw"], json={"ids": [eid]}).status_code == 403   # its own permission
    r = client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": [eid]})
    assert r.status_code == 200, r.text
    patch = next(c for c in fake.calls if c[0] == "PATCH")
    # the change, and a password — the employee had none (owner 2026-10-19: «שליחה» makes one); no site flags
    assert set(patch[3]) == {"POSITIONDES", "EPIL_SITEPASS"} and patch[3]["POSITIONDES"] == "סמנכ\"ל", patch
    emps, _s = _emps(client, cid)
    assert emps["הצעה בדיקה"].position == "סמנכ\"ל" and not emps["הצעה בדיקה"].proposed

    # «ביטול»: dismissed, and the same value from the same source is not raised again
    r = client.put(f"{base}/{eid}", headers=h["emp"], json={"position": "יועץ"})
    assert r.json()["proposed"]["POSITIONDES"]["new"] == "יועץ"
    assert client.post(f"{base}/proposals/discard", headers=h["emp"], json={"ids": [eid]}).json() == {"employees": 1}
    r = client.put(f"{base}/{eid}", headers=h["emp"], json={"position": "יועץ"})
    assert r.json()["proposed"]["POSITIONDES"].get("dismissed") is True and r.json()["position"] == "סמנכ\"ל"
    assert client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": [eid]}).status_code == 422   # nothing active

    # Priority takes the proposed value itself → the proposal is gone
    r = client.put(f"{base}/{eid}", headers=h["emp"], json={"position": "מנכ\"ל"})
    fake.contacts["P1"][0]["POSITIONDES"] = "מנכ\"ל"
    _run(client, cid, fake, opts)
    emps, _s = _emps(client, cid)
    assert emps["הצעה בדיקה"].position == "מנכ\"ל" and "POSITIONDES" not in (emps["הצעה בדיקה"].proposed or {})


def test_site_password_policy():
    from app.services import site_password as sp
    pol = sp.normalize_policy({"length": 12, "upper": 2, "lower": 2, "digits": 3, "symbols": 2, "symbol_set": "!@"})
    for _ in range(50):
        pw = sp.generate(pol)
        assert len(pw) == 12 and sum(c.isupper() for c in pw) >= 2 and sum(c.isdigit() for c in pw) >= 3
        assert sum(c in "!@" for c in pw) >= 2 and not set(pw) & set("O0Il1")
    assert len(sp.generate(sp.normalize_policy({"length": 40}))) == 16                     # Priority keeps 16 characters
    # «+», «#», «&» never appear (the customers' site rejects them at sign-in) — not by default, not from a configured or an old saved set
    assert not set(sp.DEFAULT["symbol_set"]) & set("+#&")
    old = sp.normalize_policy({"length": 16, "symbols": 6, "symbol_set": "!#+&@"})
    assert old["symbol_set"] == "!@"
    assert sp.normalize_policy({"symbol_set": "#+&"})["symbol_set"] == sp.DEFAULT["symbol_set"]          # nothing left → the default set
    assert sp.normalize_policy({"symbol_set": "!@#$%*-_+"})["symbol_set"] == "!@$%*-_"                     # the old default, saved before the fix
    for _ in range(2000):
        assert not set(sp.generate({"length": 16, "symbols": 8, "symbol_set": "#+&!"})) & set("+#&")
    assert sp.decrypt(sp.encrypt("abc")) == "abc" and sp.decrypt(None) is None


def test_delete_waits_and_can_be_cancelled(ctx, monkeypatch):
    client, cid, h = ctx
    fake = FakePriority()
    fake.contacts["P1"] = [{"NAME": "למחיקה", "FIRM": "F1", "PHONE": 9, "EMAIL": "del@x.co.il", "INACTIVE": None},
                           {"NAME": "מסורב", "FIRM": "F1", "PHONE": 10, "EMAIL": "ref@x.co.il", "INACTIVE": None}]
    sent = []

    async def fake_send(db, to, subject, body):
        sent.append((to, subject, body))
        return None
    monkeypatch.setattr(deletions, "_send", fake_send)
    _run(client, cid, fake, normalize({"enabled": True}))
    emps, _s = _emps(client, cid)
    target, refused = emps["למחיקה"], emps["מסורב"]
    url = f"/api/companies/{cid}/employees"

    # a linked employee needs priority_sync.delete
    r = client.delete(f"{url}/{target.id}", headers=h["emp"])
    assert r.status_code == 403 and "Priority" in r.json()["detail"]
    r = client.delete(f"{url}/{target.id}", headers=h["del"])
    assert r.status_code == 200, r.text
    assert r.json()["pending"] == 1 and r.json()["deleted"] == 0 and r.json()["delay_days"] == 7
    to, subject, body = sent[-1]
    assert f"{PREFIX}_creator@example.com" in to and "למחיקה" in body and f"{PREFIX}_del" in body and "ביטול" in body
    lst = {e["full_name"]: e for e in client.get(f"{url}/", headers=h["emp"]).json()}
    assert lst["למחיקה"]["delete_due_at"] and lst["למחיקה"]["priority_linked"]
    st = client.get(f"/api/priority-sync/company/{cid}", headers=h["emp"]).json()
    assert [p["name"] for p in st["pending"]] == ["למחיקה"] and st["can_cancel"] is False

    # cancel: only priority_sync.cancel / Creator
    did = st["pending"][0]["id"]
    assert client.post(f"/api/priority-sync/deletions/{did}/cancel", headers=h["del"]).status_code == 403
    assert client.post(f"/api/priority-sync/deletions/{did}/cancel", headers=h["creator"]).json()["status"] == "cancelled"
    emps, _s = _emps(client, cid)
    assert emps["למחיקה"].delete_due_at is None
    assert client.post(f"/api/priority-sync/deletions/{did}/cancel", headers=h["creator"]).status_code == 409

    # again, and the time comes: deleted in Priority, then here; a refused delete → INACTIVE
    assert client.post(f"{url}/bulk-delete/", headers=h["del"], json={"ids": [str(target.id), str(refused.id)]}).json()["pending"] == 2

    async def due():
        async with AsyncSessionLocal() as db:
            for d in (await db.execute(select(PrioritySyncDeletion).where(PrioritySyncDeletion.status == "pending",
                                                                          PrioritySyncDeletion.company_id == __import__("uuid").UUID(cid)))).scalars().all():
                d.due_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            await db.commit()
    client.portal.call(due)
    calls = []

    class Refusing(FakePriority):
        def delete(self, custname, key):
            calls.append(key["NAME"])
            if key["NAME"] == "מסורב":
                raise PriorityError("HTTP 409: מקושר למסמכים", status=409)
            return FakePriority.delete(self, custname, key)
    ref = Refusing()
    ref.contacts = fake.contacts

    async def factory(_db):
        return ref

    async def process():
        async with AsyncSessionLocal() as db:
            done = await deletions.process_due(db, factory, normalize({}))
            await deletions.notify_done(db, done, normalize({}))
            return [(d.name, d.status, d.result) for d in done]
    done = dict((n, (s, r)) for n, s, r in client.portal.call(process))
    assert done["למחיקה"][1] == "נמחק ב-Priority" and "לא פעיל" in done["מסורב"][1]
    names = [c["NAME"] for c in fake.contacts["P1"]]
    assert "למחיקה" not in names and next(c for c in fake.contacts["P1"] if c["NAME"] == "מסורב")["INACTIVE"] == "Y"
    emps, _s = _emps(client, cid)
    # hidden for good, not removed (owner 2026-10-19): the next pull does not bring «מסורב» (inactive, still there) back
    assert emps["למחיקה"].hidden_at is not None and emps["מסורב"].hidden_at is not None and emps["למחיקה"].priority_key is None
    assert "הושלמה" in sent[-1][2]
    _run(client, cid, fake, normalize({"enabled": True, "import_inactive": True}))
    emps2, _s = _emps(client, cid)
    assert len([e for e in emps2.values() if e.full_name == "מסורב"]) == 1
    assert {e["full_name"] for e in client.get(f"{url}/?scope=hidden", headers=h["emp"]).json()} >= {"למחיקה", "מסורב"}
    assert "מסורב" not in {e["full_name"] for e in client.get(f"{url}/?scope=all", headers=h["emp"]).json()}

    # an employee without a contact is deleted at once (scope «linked»)
    async def add():
        async with AsyncSessionLocal() as db:
            e = Employee(company_id=__import__("uuid").UUID(cid), full_name="ידני בלבד", extra_data={})
            db.add(e)
            await db.commit()
            return str(e.id)
    eid = client.portal.call(add)
    assert client.delete(f"{url}/{eid}", headers=h["emp"]).json() == {"deleted": 1, "pending": 0, "due_at": None, "delay_days": 7, "mail_error": None}
    assert eid in {e["id"] for e in client.get(f"{url}/?scope=hidden", headers=h["emp"]).json()}            # «מוסתרים»
    assert client.post(f"{url}/{eid}/restore", headers=h["emp"]).json()["hidden_at"] is None
    client.delete(f"{url}/{eid}", headers=h["emp"])
    assert client.delete(f"{url}/{eid}/permanent", headers=h["emp"]).json() == {"ok": True}


def test_api_settings_companies_check(ctx, monkeypatch):
    client, cid, h = ctx
    assert client.get("/api/priority-sync/settings", headers=h["emp"]).status_code == 403
    s = client.get("/api/priority-sync/settings", headers=h["run"]).json()
    assert s["options"]["enabled"] is False and len(s["columns"]) == len(COLUMNS)
    opts = s["options"]
    opts["interval_hours"] = 24
    opts["fields"]["FIRSTNAME"]["label"] = "שם פרטי (Priority)"
    r = client.put("/api/priority-sync/settings", headers=h["run"], json={"options": opts})
    assert r.json()["options"]["interval_hours"] == 24 and r.json()["options"]["fields"]["FIRSTNAME"]["label"] == "שם פרטי (Priority)"
    comps = {c["company_id"]: c for c in client.get("/api/priority-sync/companies", headers=h["run"]).json()["companies"]}
    assert comps[cid]["custname"] == "P1" and comps[cid]["enabled"] is False
    assert client.put(f"/api/priority-sync/companies/{cid}", headers=h["emp"], json={"enabled": True}).status_code == 403
    assert client.put(f"/api/priority-sync/companies/{cid}", headers=h["run"], json={"enabled": True}).json()["ok"]
    fake = FakePriority()
    from app.routers import priority_sync as router_mod

    async def factory(_db):
        return fake
    monkeypatch.setattr(router_mod, "port_for", factory)
    r = client.post(f"/api/priority-sync/company/{cid}/check", headers=h["run"])
    assert r.status_code == 200 and r.json()["dry_run"] is True, r.text
    runs = client.get(f"/api/priority-sync/runs?company={cid}", headers=h["run"]).json()
    assert runs[0]["trigger"] == "check"
    assert client.post(f"/api/priority-sync/company/{cid}/check", headers=h["emp"]).status_code == 403

    # the tick: a company due → a run; a disabled sync runs nothing
    from app.tasks import priority_sync_tasks as t

    async def tick_due():
        async with AsyncSessionLocal() as db:
            await db.execute(PrioritySyncSettings.__table__.update().values(options={**opts, "enabled": True}))
            await db.commit()
            from app.services.priority_sync.settings import load
            _r, o = await load(db)
            st = await db.get(PrioritySyncCompany, __import__("uuid").UUID(cid))
            st.last_run_at = datetime.now(timezone.utc) - timedelta(hours=1)
            await db.commit()
            not_yet = [str(c.id) for c in await t.due_companies(db, o)]          # every 24 h — ran an hour ago
            st.last_run_at = datetime.now(timezone.utc) - timedelta(hours=25)
            await db.commit()
            due = await t.due_companies(db, o)
            assert cid not in not_yet
            await db.execute(PrioritySyncSettings.__table__.update().values(options={**opts, "enabled": False}))
            await db.commit()
            return [str(c.id) for c in due]
    assert cid in client.portal.call(tick_due)


def test_permissions_in_catalog():
    from app.core.permissions import PERMISSIONS
    assert {"priority_sync.run", "priority_sync.settings", "priority_sync.delete", "priority_sync.cancel"} <= set(PERMISSIONS)
    assert PERMISSIONS["priority_sync.delete"]["levels"] == ["none", "write"]


# ---------- companies ↔ Priority customers ----------

class FakeCustomers(FakePriority):
    def __init__(self):
        super().__init__()
        self.cust = {
            "P1": {"CUSTNAME": "P1", "CUSTDES": "prisynctest co", "STATDES": "פעיל", "INACTIVEFLAG": None, "PHONE": "03-1234567", "EMAIL": "office@p1.co.il", "CREATEDDATE": "2020-01-01T00:00:00+02:00"},
            "C100": {"CUSTNAME": "C100", "CUSTDES": "prisynctest ביתא בע\"מ", "STATDES": "פעיל", "INACTIVEFLAG": None, "PHONE": "", "EMAIL": "b@b.co.il", "ADDRESS": "הרצל 1"},
            "C101": {"CUSTNAME": "C101", "CUSTDES": "prisynctest גימל חדש", "STATDES": "פעיל", "INACTIVEFLAG": None, "PHONE": "04-7654321"},
            "C102": {"CUSTNAME": "C102", "CUSTDES": "לקוח ישן", "STATDES": "לא פעיל", "INACTIVEFLAG": "Y"},
            "C103": {"CUSTNAME": "C103", "CUSTDES": "prisynctest סניף", "STATDES": "פעיל", "INACTIVEFLAG": None, "MCUSTNAME": "C101"},
        }
        self.reads = 0
        self.contacts = {k: [] for k in self.cust}
        self.patches = []

    def customers(self, columns, custnames=None):
        self.reads += 1
        rows = [dict(c) for k, c in self.cust.items() if not custnames or k in custnames]
        return [{k: v for k, v in r.items() if k in set(columns) | {"CUSTNAME", "CUSTDES", "STATDES", "INACTIVEFLAG", "MCUSTNAME"}} for r in rows]

    def update_customer(self, custname, fields):
        assert "CUSTNAME" not in fields and "CREATEDDATE" not in fields
        self.patches.append((custname, dict(fields)))
        self.cust[custname].update(fields)


def test_customer_mapping_and_values():
    from app.services.priority_sync import customers as cu
    from app.services.priority_sync.customer_columns import CUSTOMER_COLUMNS
    assert len(CUSTOMER_COLUMNS) == 117 and len(cu.normalize_mapping(None)) == 10
    m = cu.normalize_mapping([
        {"column": "CUSTNAME", "target": "name"}, {"column": "CREATEDDATE", "target": cu.field_target("x", "נפתח"), "direction": "both"},
        {"column": "PHONE", "target": cu.field_target("x", "טלפון")}, {"column": "FAX", "target": cu.field_target("x", "טלפון")},
        {"column": "VATNUM", "target": cu.field_target("x", "מספר לקוח ב-Priority")}, {"column": "EMAIL", "target": "bad"}])
    assert [(x["column"], x["direction"]) for x in m] == [("CREATEDDATE", "from_priority"), ("PHONE", "both")]
    assert cu.canon("PHONE", "03-1234567") == cu.canon("PHONE", "+97231234567") and cu.canon("INACTIVEFLAG", "כן") == "Y"
    assert cu.norm_name('חברת "אלפא" בע"מ') == cu.norm_name("חברת אלפא")
    page = cu.set_custname(ph_normalize({}), "c9")
    assert ph_custname(page) == "C9"


def ph_normalize(d):
    from app.services import portfolio_home as ph
    return ph.normalize(d)


def ph_custname(p):
    from app.services import portfolio_home as ph
    return ph.custname_of(p)


def test_customers_match_apply_and_two_way(ctx, monkeypatch):
    client, cid, h = ctx
    from app.services.priority_sync import customers as cu
    from app.routers import priority_sync as router_mod
    fake = FakeCustomers()

    async def wipe():                       # our copy of the customers starts empty
        from app.models.priority_sync import PriorityCustomer
        async with AsyncSessionLocal() as db:
            saved = [(c.custname, c.custdes, c.statdes, c.inactive, c.mcustname, c.data, c.fetched_at) for c in (await db.execute(select(PriorityCustomer))).scalars().all()]
            await db.execute(delete(PriorityCustomer))
            await db.commit()
            return saved
    saved_copy = client.portal.call(wipe)
    async def restore_copy():
        from app.models.priority_sync import PriorityCustomer
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PriorityCustomer))
            for cn, des, st, ina, m, data, at in saved_copy:
                db.add(PriorityCustomer(custname=cn, custdes=des, statdes=st, inactive=ina, mcustname=m, data=data, fetched_at=at))
            await db.commit()

    try:

        async def factory(_db):
            return fake
        monkeypatch.setattr(router_mod, "port_for", factory)

        async def add():
            async with AsyncSessionLocal() as db:
                for n in ("prisynctest ביתא", "prisynctest ללא התאמה"):
                    db.add(Company(name=n, slug=n.replace(" ", "-").encode("utf-8").hex()[:40]))
                await db.commit()
        client.portal.call(add)

        # who matches whom
        assert client.get("/api/priority-sync/customers/match", headers=h["emp"]).status_code == 403
        m = client.get("/api/priority-sync/customers/match", headers=h["creator"]).json()
        rows = {r["custname"]: r for r in m["customers"]}
        assert rows["P1"]["match"] == "linked" and rows["P1"]["company_id"] == cid
        assert rows["C100"]["match"] == "name" and rows["C100"]["company"] == "prisynctest ביתא"
        assert rows["C101"]["match"] in ("none", "similar") and "C102" not in rows            # inactive hidden by default
        assert "C102" in {r["custname"] for r in client.get("/api/priority-sync/customers/match?include_inactive=true", headers=h["creator"]).json()["customers"]}

        # the picker and the number of a company
        assert fake.reads == 1                                                     # one call filled our copy
        assert [x["custname"] for x in client.get("/api/priority-sync/customers?q=ביתא", headers=h["run"]).json()["items"]] == ["C100"]
        client.get("/api/priority-sync/customers/match", headers=h["creator"])
        assert fake.reads == 1                                                     # the picker / the wizard read our copy
        assert rows["C103"]["parent_custname"] == "C101"                           # «לקוח מרכז» → a suggested parent
        use = client.get("/api/priority-sync/usage", headers=h["run"]).json()
        assert use["customers_fetched_at"] and len(use["days"]) == 14
        # the company is linked already (P1): another number only after cancelling the link (owner 2026-10-21)
        r = client.put(f"/api/priority-sync/companies/{cid}/custname", headers=h["run"], json={"custname": "NOPE"})
        assert r.status_code == 409 and "בטלו" in r.json()["detail"]

        # a check: nothing written; then link C100 + create C101
        plan = [{"custname": "C100", "action": "link", "company_id": rows["C100"]["company_id"]}, {"custname": "C101", "action": "create"}]
        assert client.post("/api/priority-sync/customers/apply", headers=h["run"], json={"rows": plan, "dry_run": True}).status_code == 403
        pv = client.post("/api/priority-sync/customers/apply", headers=h["creator"], json={"rows": plan, "dry_run": True}).json()
        assert {r["custname"]: r["action"] for r in pv} == {"C100": "link", "C101": "create"} and pv[0]["pull"]["EMAIL"][1] == "b@b.co.il"

        async def names():
            async with AsyncSessionLocal() as db:
                return {c.name: (c.id, c.portfolio_data) for c in (await db.execute(select(Company).where(Company.name.like(PREFIX + "%")))).scalars().all()}
        assert "prisynctest גימל חדש" not in client.portal.call(names) and not fake.patches
        res = client.post("/api/priority-sync/customers/apply", headers=h["creator"], json={"rows": plan, "first": "fill_empty", "dry_run": False}).json()
        assert all(r["action"] != "error" for r in res), res
        # «fill empty»: a name that differs on both sides is kept — the customer in Priority is not renamed (bug found 2026-10-08)
        assert fake.cust["C100"]["CUSTDES"] == "prisynctest ביתא בע\"מ"
        assert not [p for p in fake.patches if "CUSTDES" in p[1]] and any("נשאר" in w for r in res for w in r["warnings"])
        cos = client.portal.call(names)
        # the name from Priority instead of the portal's, and «חברת אם» from the hierarchy
        r2 = client.post("/api/priority-sync/customers/apply", headers=h["creator"], json={"dry_run": False, "rows": [
            {"custname": "C103", "action": "create"}, {"custname": "C100", "action": "link", "company_id": str(cos["prisynctest ביתא"][0]), "rename": True}]}).json()
        assert any("השם הוחלף" in w for r in r2 for w in r["warnings"]), [(r["custname"], r["action"], r.get("error"), r["warnings"]) for r in r2]
        dry = client.post("/api/priority-sync/customers/parents", headers=h["creator"], json={"dry_run": True, "rows": [
            {"custname": "C103", "parent_custname": "C101"}]}).json()
        assert dry[0]["action"] == "parent" and "חברת אם" in dry[0]["warnings"][0]

        branch_id = client.portal.call(names)["prisynctest סניף"][0]

        async def parent_id():
            async with AsyncSessionLocal() as db:
                return (await db.get(Company, branch_id)).parent_id
        assert client.portal.call(parent_id) is None                               # a check writes nothing
        par = client.post("/api/priority-sync/customers/parents", headers=h["creator"], json={"rows": [
            {"custname": "C103", "parent_custname": "C101"}, {"custname": "C101", "parent_custname": "C103"}]}).json()
        assert [p["action"] for p in par] == ["parent", "error"]                  # the second would make a cycle
        assert client.post("/api/priority-sync/customers/parents", headers=h["run"], json={"rows": []}).status_code == 403
        cos = client.portal.call(names)
        assert "prisynctest ביתא בע\"מ" in cos and "prisynctest סניף" in cos

        async def parent_of():
            async with AsyncSessionLocal() as db:
                c = await db.get(Company, cos["prisynctest סניף"][0])
                p = await db.get(Company, c.parent_id)
                return p.name
        assert client.portal.call(parent_of) == "prisynctest גימל חדש"
        cos["prisynctest ביתא"] = cos["prisynctest ביתא בע\"מ"]
        beta = cos["prisynctest ביתא"][1]
        from app.services.priority_sync.customers import GENERAL, field_target, get_value
        assert ph_custname(beta) == "C100" and "prisynctest גימל חדש" in cos
        co = Company(name="x", portfolio_data=beta)
        assert get_value(co, ph_normalize(beta), field_target(GENERAL, "אימייל מרכזי")) == "b@b.co.il"
        assert get_value(co, ph_normalize(beta), field_target(GENERAL, "כתובת")) == "הרצל 1"
        assert ph_custname(cos["prisynctest גימל חדש"][1]) == "C101"
        # a customer already linked cannot be linked twice
        again = client.post("/api/priority-sync/customers/apply", headers=h["creator"], json={"rows": [{"custname": "C100", "action": "link", "company_id": cid}], "dry_run": True}).json()
        assert again[0]["action"] == "error"
        two = client.post("/api/priority-sync/customers/apply", headers=h["creator"], json={"dry_run": True, "rows": [
            {"custname": "C102", "action": "link", "company_id": str(cos["prisynctest ללא התאמה"][0])},
            {"custname": "C101", "action": "link", "company_id": str(cos["prisynctest ללא התאמה"][0])}]}).json()
        assert [r["action"] for r in two] == ["link", "error"]                     # one company, one customer
        assert client.put(f"/api/priority-sync/companies/{cid}/custname", headers=h["run"], json={"custname": "C100"}).status_code == 409

        # two ways: the portal's phone → Priority, Priority's e-mail → the portal
        async def edit():
            from sqlalchemy.orm.attributes import flag_modified
            async with AsyncSessionLocal() as db:
                c = await db.get(Company, cos["prisynctest ביתא"][0])
                p = ph_normalize(c.portfolio_data)
                from app.services.priority_sync.customers import set_value
                set_value(c, p, field_target(GENERAL, "טלפון"), "08-9990000", "PHONE")
                c.portfolio_data = p
                flag_modified(c, "portfolio_data")
                from app.models.priority_sync import PriorityCustomer
                await db.execute(PriorityCustomer.__table__.update().values(fetched_at=datetime.now(timezone.utc) - timedelta(hours=1)))   # the 10-minute refresh limit has passed
                await db.commit()
        client.portal.call(edit)
        fake.cust["C100"]["EMAIL"] = "new@b.co.il"
        chk = client.post("/api/priority-sync/customers/sync", headers=h["creator"], json={"company_ids": [str(cos["prisynctest ביתא"][0])], "dry_run": True}).json()
        assert chk[0]["push"]["PHONE"][1] == "08-9990000" and chk[0]["pull"]["EMAIL"][1] == "new@b.co.il" and not fake.patches

        async def run():
            from app.services.priority_sync.settings import normalize as n
            async with AsyncSessionLocal() as db:
                return await cu.sync_all(db, fake, n({}), "manual", PREFIX, company_ids=[str(cos["prisynctest ביתא"][0])])
        # a batch the wizard drives: answered with every company's result (progress in the UI), not queued
        r = client.post("/api/priority-sync/customers/sync", headers=h["creator"], json={"company_ids": [str(cos["prisynctest ביתא"][0])], "dry_run": False}).json()
        assert isinstance(r, list) and r[0]["action"] == "update" and fake.patches[-1] == ("C100", {"PHONE": "08-9990000"})
        beta = client.portal.call(names)['prisynctest ביתא בע"מ'][1]
        assert get_value(co, ph_normalize(beta), field_target(GENERAL, "אימייל מרכזי")) == "new@b.co.il"
        fake.patches.clear()

        async def age_copy():                       # the 10-minute refresh limit has passed
            from app.models.priority_sync import PriorityCustomer
            async with AsyncSessionLocal() as db:
                await db.execute(PriorityCustomer.__table__.update().values(fetched_at=datetime.now(timezone.utc) - timedelta(hours=1)))
                await db.commit()
        client.portal.call(age_copy)
        assert client.portal.call(run)[0]["action"] == "unchanged" and not fake.patches
    finally:
        client.portal.call(restore_copy)


def test_relink_needs_its_permission(ctx):
    """Owner 2026-10-17: cancelling / moving a company's link to a Priority customer is its own permission (Creator only by
    default) — in the wizard and on «דף הבית»; the employees lose their contact links (never marked «עזב»)."""
    import uuid as _uuid
    from app.models.priority_sync import PriorityCustomer
    from app.services import portfolio_home as ph
    client, cid, h = ctx
    cid2 = _uuid.uuid4()

    async def setup():
        async with AsyncSessionLocal() as db:
            db.add(Company(id=cid2, name=PREFIX + " second", slug=f"{PREFIX}-second"))
            for cn in ("C199", "P1"):
                if await db.get(PriorityCustomer, cn) is None:
                    db.add(PriorityCustomer(custname=cn, custdes="Relink test", fetched_at=datetime.now(timezone.utc), data={}))
            e = Employee(company_id=_uuid.UUID(cid), full_name="קישור", extra_data={}, priority_key={"custname": "P1", "NAME": "קישור", "FIRM": "F1"},
                         priority_fields={"_sync": {"NAME": "קישור"}})
            db.add(e)
            await db.commit()
            return str(e.id)
    eid = client.portal.call(setup)

    async def state():
        async with AsyncSessionLocal() as db:
            c1, c2, e = await db.get(Company, _uuid.UUID(cid)), await db.get(Company, cid2), await db.get(Employee, _uuid.UUID(eid))
            return ph.custname_of(c1.portfolio_data), ph.custname_of(c2.portfolio_data), e.priority_key
    try:
        # «דף הבית»: a filled number cannot be changed with portfolio.home alone
        home = client.get(f"/api/portfolio-home/{cid}", headers=h["creator"]).json()["data"]
        for s in home["sections"]:
            for f in s.get("fields") or []:
                if f["type"] == "priority":
                    f["value"] = "C199"
        # another number on «דף הבית»: never in one step (owner 2026-10-21) — cancel first; cancelling needs priority_sync.relink
        r = client.put(f"/api/portfolio-home/{cid}", headers=h["creator"], json={"data": home})
        assert r.status_code == 409 and "מחקו את המספר" in r.json()["detail"]
        for s_ in home["sections"]:
            for f in s_.get("fields") or []:
                if f["type"] == "priority":
                    f["value"] = ""
        assert client.put(f"/api/portfolio-home/{cid}", headers=h["home"], json={"data": home}).status_code == 403
        assert client.post("/api/priority-sync/customers/relink", headers=h["run"], json={"company_id": cid, "custname": None}).status_code == 403
        # link C199 to the second company; another one (P1) to it is refused — and P1 is the first company's anyway
        assert client.post("/api/priority-sync/customers/relink", headers=h["creator"], json={"company_id": str(cid2), "custname": "C199"}).status_code == 200
        r = client.post("/api/priority-sync/customers/relink", headers=h["creator"], json={"company_id": str(cid2), "custname": "P1"})
        assert r.status_code == 409 and "C199" in r.json()["detail"]
        assert client.post("/api/priority-sync/customers/relink", headers=h["creator"], json={"company_id": str(cid2), "custname": None}).status_code == 200
        r = client.post("/api/priority-sync/customers/relink", headers=h["creator"], json={"company_id": str(cid2), "custname": "P1"})
        assert r.status_code == 409 and PREFIX + " co" in r.json()["detail"]
        # cancel on the first company, then link P1 to the second one
        assert client.post("/api/priority-sync/customers/relink", headers=h["creator"], json={"company_id": cid, "custname": None}).status_code == 200
        assert client.post("/api/priority-sync/customers/relink", headers=h["creator"], json={"company_id": str(cid2), "custname": "P1"}).status_code == 200
        c1, c2, key = client.portal.call(state)
        assert not c1 and c2 == "P1" and key is None                         # the employee's contact link is gone, nothing «עזב»
        assert client.post("/api/priority-sync/customers/relink", headers=h["creator"], json={"company_id": str(cid2), "custname": "NOPE9"}).status_code == 404
    finally:
        async def back():
            async with AsyncSessionLocal() as db:
                c1, c2 = await db.get(Company, _uuid.UUID(cid)), await db.get(Company, cid2)
                c1.portfolio_data = page("p1")
                await db.delete(c2)
                await db.execute(delete(Employee).where(Employee.id == _uuid.UUID(eid)))
                await db.execute(delete(PriorityCustomer).where(PriorityCustomer.custname.in_(["C199", "P1"])))
                await db.commit()
        client.portal.call(back)


def test_typed_employee_waits_for_push(ctx, monkeypatch):
    """Owner 2026-10-17: a typed / Excel employee without a contact is not created by the sync — it waits on «עובדים»
    («עוד לא ב-Priority», counted in the banner) and «עדכון ב-Priority» creates it."""
    import uuid as _uuid
    client, cid, h = ctx
    fake = FakePriority()

    async def add():
        async with AsyncSessionLocal() as db:
            e = Employee(company_id=_uuid.UUID(cid), full_name="ידני לבדיקה", email="typed@x.co.il", extra_data={})
            db.add(e)
            await db.commit()
            return str(e.id)
    eid = client.portal.call(add)

    async def factory(_db):
        return fake
    import app.services.priority_sync.port as pm
    monkeypatch.setattr(pm, "port_for", factory)
    base = f"/api/companies/{cid}/employees"
    try:
        _run(client, cid, fake, normalize({"enabled": True, "create_on_portal": False}))
        assert not [c for c in fake.calls if c[0] == "POST"]
        assert client.get(f"{base}/waiting", headers=h["emp"]).json()["changes"] >= 1
        r = client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": [eid]})
        assert r.status_code == 200 and r.json()["counts"]["create"] == 1, r.text
        assert any(c[0] == "POST" and c[2]["NAME"] == "ידני לבדיקה" for c in fake.calls)
    finally:
        async def rm():
            async with AsyncSessionLocal() as db:
                await db.execute(delete(Employee).where(Employee.id == _uuid.UUID(eid)))
                await db.commit()
        client.portal.call(rm)


def test_pull_never_writes_and_never_loses_unsent(ctx, monkeypatch):
    """Owner 2026-10-18 / 2026-10-19: the schedule, «קבלת נתונים מ-Priority» and «בדיקה» only READ Priority (no write call);
    what the portal changed and did not send stays waiting (never replaced — a contradiction is a person's choice); it goes
    only by «שליחה ל-Priority» (proposals/push). «גישה לאתר הלקוחות» is written at once."""
    import uuid as _uuid
    from app.services import employee_identity as ident
    from app.services import employee_proposals as prop
    from app.services import site_password as sp
    client, cid, h = ctx
    fake = FakePriority()
    fake.contacts["P1"] = [{"NAME": "משיכה בדיקה", "FIRM": "F1", "PHONE": 31, "EMAIL": "pull@x.co.il", "POSITIONDES": "מנהלת",
                            "INACTIVE": None, "EPIL_SITEPASS": "PriPass-1"}]

    async def add():
        async with AsyncSessionLocal() as db:
            e = Employee(company_id=_uuid.UUID(cid), full_name="משיכה בדיקה", email="pull@x.co.il", position="מנהלת", extra_data={},
                         priority_key={"custname": "P1", "NAME": "משיכה בדיקה", "FIRM": "F1"},
                         priority_fields={"_sync": {"NAME": "משיכה בדיקה", "EMAIL": "pull@x.co.il", "POSITIONDES": "מנהלת", "INACTIVE": ""}})
            db.add(e)
            await db.commit()
            return str(e.id)
    eid = client.portal.call(add)

    async def change_on_portal():
        async with AsyncSessionLocal() as db:
            e = await db.get(Employee, _uuid.UUID(eid))
            prop.propose(e, "POSITIONDES", "סמנכ״לית", "manual")          # a waiting change
            e.terminated_date = datetime.now(timezone.utc)                 # «לא פעיל» on the portal
            e.site_password_enc, e.site_password_dirty = sp.encrypt("Portal-9"), True
            await db.commit()
            return ident.priority_changes(e)
    assert set(client.portal.call(change_on_portal)) == {"fields", "status", "password"}
    writes = lambda: [c for c in fake.calls if c[0] in ("POST", "PATCH", "RENAME", "DELETE")]       # noqa: E731

    async def employee():
        async with AsyncSessionLocal() as db:
            return await db.get(Employee, _uuid.UUID(eid))

    opts = normalize({"enabled": True})
    for dry in (True, False, False):                    # «בדיקה», the schedule, «קבלת נתונים מ-Priority» — all the same
        r = _run(client, cid, fake, opts, dry=dry)
        assert r["status"] == "ok" and not writes() and r["counts"]["kept"] == 1, r
    e = client.portal.call(employee)
    assert e.terminated_date is not None and e.site_password_dirty and prop.active(e) and sp.decrypt(e.site_password_enc) == "Portal-9"
    assert set(ident.priority_changes(e)) == {"fields", "status", "password"} and "PriPass" not in str(r["rows"])

    import app.services.priority_sync.port as pm

    async def factory(_db):
        return fake
    monkeypatch.setattr(pm, "port_for", factory)

    async def turn_on():
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(PrioritySyncSettings).order_by(PrioritySyncSettings.id).limit(1))).scalars().first()
            row.options = normalize({"enabled": True})
            await db.commit()
    client.portal.call(turn_on)
    lst = client.get(f"/api/companies/{cid}/employees/?scope=all", headers=h["emp"]).json()
    assert set(next(x for x in lst if x["id"] == eid)["priority_changes"]) == {"fields", "status", "password"}
    r = client.post(f"/api/companies/{cid}/employees/proposals/push", headers=h["emp"], json={"ids": [eid]})
    assert r.status_code == 200, r.text
    assert [c for c in writes() if c[0] == "PATCH"][-1][3] == {"POSITIONDES": "סמנכ״לית", "INACTIVE": "Y", "EPIL_SITEPASS": "Portal-9"}
    assert fake.contacts["P1"][0]["INACTIVE"] == "Y" and ident.priority_changes(client.portal.call(employee)) == []

    # «גישה לאתר הלקוחות»: a click writes EPIL_SITESERV to Priority at once (like «משתמש ראשי באתר הלקוחות»)
    r = client.post(f"/api/companies/{cid}/employees/{eid}/site-access", headers=h["emp"], json={"value": True})
    assert r.status_code == 200, r.text
    assert fake.calls[-1][3] == {"EPIL_SITESERV": "Y"} and client.portal.call(employee).priority_fields["_sync"]["EPIL_SITESERV"] == "Y"
    assert client.post(f"/api/companies/{cid}/employees/{eid}/site-access", headers=h["run"], json={"value": False}).status_code == 403
    assert COLUMNS["EPIL_SITESERV"][0] == "גישה לאתר הלקוחות" and COLUMNS["EPIL_SITESERVMAIN"][0] == "משתמש ראשי באתר הלקוחות"
    # for the marked ones (owner 2026-10-22): the same write per employee; already so → no Priority call
    n = len(fake.calls)
    r = client.post(f"/api/companies/{cid}/employees/site-access", headers=h["emp"], json={"ids": [eid], "value": True})
    assert r.status_code == 200 and r.json()["same"] == 1 and r.json()["done"] == 0 and len(fake.calls) == n, r.text
    r = client.post(f"/api/companies/{cid}/employees/site-access", headers=h["emp"], json={"ids": [eid], "value": False})
    assert r.json()["done"] == 1 and fake.calls[-1][3] == {"EPIL_SITESERV": ""}
    assert client.post(f"/api/companies/{cid}/employees/site-access", headers=h["run"], json={"ids": [eid], "value": True}).status_code == 403
    assert client.post(f"/api/companies/{cid}/employees/site-access", headers=h["emp"], json={"ids": [], "value": True}).status_code == 422

    async def off():
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(PrioritySyncSettings).order_by(PrioritySyncSettings.id).limit(1))).scalars().first()
            row.options = normalize({})
            await db.commit()
    client.portal.call(off)


def test_vip_and_auto_changes_of_employees_on_the_page(ctx, monkeypatch):
    """Owner 2026-10-18: «קוד תפקיד» is the VIP mark (a click writes VIP / empty to Priority at once); M365 / AD changes of
    an employee already on «עובדים» need no approval on their tab — they wait on the page for «סנכרון ... ל-Priority» and
    the bell says so (one item per company)."""
    import uuid as _uuid
    from app.models.employee import Employee as E
    from app.services import employee_identity as ident
    from app.services.m365.employees_sync import settle
    client, cid, h = ctx
    fake = FakePriority()
    fake.contacts["P1"] = [{"NAME": "VIP בדיקה", "FIRM": "F1", "PHONE": 41, "INACTIVE": None}]

    async def add():
        async with AsyncSessionLocal() as db:
            e = E(company_id=_uuid.UUID(cid), full_name="VIP בדיקה", extra_data={}, source="m365",
                  priority_key={"custname": "P1", "NAME": "VIP בדיקה", "FIRM": "F1"}, priority_fields={"_sync": {"INACTIVE": ""}})
            db.add(e)
            await db.commit()
            return str(e.id)
    eid = client.portal.call(add)
    import app.services.priority_sync.port as pm

    async def factory(_db):
        return fake
    monkeypatch.setattr(pm, "port_for", factory)
    r = client.post(f"/api/companies/{cid}/employees/{eid}/vip", headers=h["emp"], json={"value": True})
    assert r.status_code == 200, r.text
    assert fake.calls[-1][3] == {"POSITIONCODE": "VIP"} and fake.contacts["P1"][0]["POSITIONCODE"] == "VIP"
    client.post(f"/api/companies/{cid}/employees/{eid}/vip", headers=h["emp"], json={"value": False})
    assert fake.calls[-1][3] == {"POSITIONCODE": ""}

    # settle(): not on the page yet → the approval on the tab; on the page → waits there, no approval, marked for the bell
    fresh = E(full_name="x", source="m365", extra_data={})
    assert settle(fresh, False, "m365", ["EMAIL"], False, False) is False and fresh.m365_pending["fields"] == ["EMAIL"]
    typed = E(full_name="y", source="m365", extra_data={})
    assert settle(typed, True, "m365", ["EMAIL"], False, False) and ident.approved(typed) and "fields" not in typed.m365_pending
    assert typed.priority_fields["_auto"]["src"] == "m365"

    async def changed_by_m365():
        async with AsyncSessionLocal() as db:
            e = await db.get(E, _uuid.UUID(eid))
            e.terminated_date = datetime.now(timezone.utc)                      # M365 says: left
            assert settle(e, True, "m365", [], True, False) and not e.m365_pending
            await db.commit()
            return ident.priority_changes(e)
    assert client.portal.call(changed_by_m365) == ["status"]
    items = client.get("/api/notifications", headers=h["creator"]).json()
    items = items.get("items", items) if isinstance(items, dict) else items
    mine = [i for i in items if i["kind"] == "employees" and i["link"] == f"/portfolio/{cid}/employees"]
    assert mine and "Microsoft 365" in mine[0]["title"] and "1 עובדים" in mine[0]["text"]
    assert not [i for i in (lambda x: x.get("items", x) if isinstance(x, dict) else x)(client.get("/api/notifications", headers=h["home"]).json())
                if i["kind"] == "employees"]                                    # without portfolio.employees: nothing


class StrictPriority(FakePriority):
    """Like Priority: a PATCH by a key it does not have is «HTTP 400: A record with the specified key was not found»."""
    def _find(self, custname, key):
        for c in self.contacts[custname]:
            if c["NAME"] == key["NAME"] and c["FIRM"] == key["FIRM"]:
                return c
        raise PriorityError("HTTP 400: A record with the specified key was not found", status=400)


def test_one_click_write_finds_a_stale_contact_key(ctx, monkeypatch):
    """Owner 2026-10-18: «קוד תפקיד» / «גישה לאתר» / «משתמש ראשי» failed for some employees with «A record with the
    specified key was not found» — a contact renamed in Priority, or spaces at the ends of its name (the stored key was
    trimmed). The exact key is kept (`addr`); a stale one is found again by Priority's contact number and written once more."""
    import uuid as _uuid
    from app.models.employee import Employee as E
    from app.services.priority_sync.port import address, key_of
    client, cid, h = ctx
    fake = StrictPriority()
    fake.contacts["P1"] = [{"NAME": "רווח בסוף ", "FIRM": "F1", "PHONE": 51, "EMAIL": "space@x.co.il", "INACTIVE": None},
                           {"NAME": "שם חדש", "FIRM": "F1", "PHONE": 52, "EMAIL": "", "INACTIVE": None}]
    assert key_of("P1", fake.contacts["P1"][0])["addr"] == {"NAME": "רווח בסוף ", "FIRM": "F1"}
    assert address({"NAME": "a", "FIRM": "F"}) == {"NAME": "a", "FIRM": "F"}

    async def add():
        async with AsyncSessionLocal() as db:
            out = []
            for name, email, phone in (("רווח בסוף", "space@x.co.il", 51), ("שם ישן", "", 52)):   # keys as stored before
                e = E(company_id=_uuid.UUID(cid), full_name=name, email=email or None, extra_data={},
                      priority_key={"custname": "P1", "NAME": name, "FIRM": "F1"}, priority_fields={"_sync": {"PHONE": str(phone)}})
                db.add(e)
                await db.flush()
                out.append(str(e.id))
            await db.commit()
            return out
    spaced, renamed = client.portal.call(add)
    import app.services.priority_sync.port as pm

    async def factory(_db):
        return fake
    monkeypatch.setattr(pm, "port_for", factory)
    for eid, name in ((spaced, "רווח בסוף "), (renamed, "שם חדש")):
        r = client.post(f"/api/companies/{cid}/employees/{eid}/vip", headers=h["emp"], json={"value": True})
        assert r.status_code == 200, r.text
        assert fake.calls[-1][2] == {"NAME": name, "FIRM": "F1"} and fake.calls[-1][3] == {"POSITIONCODE": "VIP"}

    async def key(eid):
        async with AsyncSessionLocal() as db:
            return (await db.get(E, _uuid.UUID(eid))).priority_key
    assert client.portal.call(key, spaced)["addr"]["NAME"] == "רווח בסוף " and client.portal.call(key, renamed)["NAME"] == "שם חדש"
    reads = len([c for c in fake.calls if c[0] == "GET"])
    client.post(f"/api/companies/{cid}/employees/{spaced}/site-access", headers=h["emp"], json={"value": True})
    assert len([c for c in fake.calls if c[0] == "GET"]) == reads             # the fixed key: no extra read next time
    # nowhere to be found → a clear message, nothing written
    fake.contacts["P1"] = []
    r = client.post(f"/api/companies/{cid}/employees/{renamed}/service-main", headers=h["emp"], json={"value": True})
    assert r.status_code == 409 and "לא נמצא ב-Priority" in r.json()["detail"]


def test_rename_goes_through_phonebook_and_priority_answer_is_checked(ctx, monkeypatch):
    """Owner's bug 2026-11-23 (test company 11599, «אלכס בודק» → «אלכס בודק 2»): the portal PATCHed the new name into the
    subform's key, Priority answered «200» and kept the old name, and the portal said it was sent. A new name goes through
    PHONEBOOK (NAME is an ordinary column there), the other columns through the subform; what Priority answers is checked —
    a value it did not keep waits, marked, and is never reported as sent; a name «sent» that way before is a person's choice."""
    import uuid as _uuid
    from app.models.employee import EmployeeHistory
    client, cid, h = ctx
    fake = FakePriority()
    fake.contacts["P1"] = [{"NAME": "אלכס בודק", "FIRM": "F1", "PHONE": 61, "EMAIL": "rn@x.co.il", "POSITIONDES": "מנהל",
                            "INACTIVE": None, "EPIL_SITEPASS": "Pri-1"},
                           {"NAME": "ישן בפריוריטי", "FIRM": "F1", "PHONE": 62, "EMAIL": "old@x.co.il", "INACTIVE": None,
                            "EPIL_SITEPASS": "Pri-2"}]
    cid_ = _uuid.UUID(cid)

    async def add():
        async with AsyncSessionLocal() as db:
            out = []
            for name, mail, phone, pos in (("אלכס בודק", "rn@x.co.il", 61, "מנהל"), ("חדש שלא נשמר", "old@x.co.il", 62, None)):
                e = Employee(company_id=cid_, full_name=name, email=mail, position=pos, extra_data={},
                             site_password_enc=__import__("app.services.site_password", fromlist=["x"]).encrypt(f"Pri-{phone - 60}"),
                             priority_key={"custname": "P1", "NAME": name, "FIRM": "F1", "id": str(phone)},
                             priority_fields={"_sync": {"NAME": engine.canon("NAME", name), "EMAIL": mail, "POSITIONDES": pos or "",
                                                        "INACTIVE": "", "PHONE": str(phone)}})
                db.add(e)
                await db.flush()
                out.append(e.id)
            # the second one: «sent» before the fix — the history says the portal pushed this name, Priority kept its own
            db.add(EmployeeHistory(company_id=cid_, employee_id=out[1], source="manual", action="push",
                                   changes=[{"field": "NAME", "label": "שם מלא", "old": "ישן בפריוריטי", "new": "חדש שלא נשמר"}]))
            await db.commit()
            return [str(x) for x in out]
    eid, legacy = client.portal.call(add)

    async def factory(_db):
        return fake
    import app.services.priority_sync.port as pm
    monkeypatch.setattr(pm, "port_for", factory)

    async def turn_on():
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(PrioritySyncSettings).order_by(PrioritySyncSettings.id).limit(1))).scalars().first()
            row.options = normalize({"enabled": True, "create_on_portal": False})
            await db.commit()
    client.portal.call(turn_on)
    opts = normalize({"enabled": True, "create_on_portal": False})
    base = f"/api/companies/{cid}/employees"

    async def emp(x):
        async with AsyncSessionLocal() as db:
            return await db.get(Employee, _uuid.UUID(x))
    try:
        # 0. the name «sent» before the fix: the pull does not take Priority's name silently — a person chooses
        r = _run(client, cid, fake, opts)
        assert r["status"] == "ok", r
        e = client.portal.call(emp, legacy)
        assert e.full_name == "ישן בפריוריטי" and e.priority_key["NAME"] == "ישן בפריוריטי"
        assert e.proposed["NAME"]["new"] == "חדש שלא נשמר" and "Priority לא שמרה אותו" in e.proposed["NAME"]["conflict"]["why"]
        assert not [c for c in fake.calls if c[0] in ("POST", "PATCH", "RENAME")]                # the pull writes nothing
        assert client.portal.call(emp, eid).priority_fields["_sync"]["NAME"] == engine.canon("NAME", "אלכס בודק")

        # 1. a new name and a position: the position in the subform PATCH (by the old key), the name through PHONEBOOK
        r = client.put(f"{base}/{eid}", headers=h["emp"], json={"full_name": "אלכס בודק 2", "position": "יועץ"})
        assert r.status_code == 200, r.text
        r = client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": [eid]})
        assert r.status_code == 200 and r.json()["counts"]["update"] == 1, r.text
        patch = next(c for c in fake.calls if c[0] == "PATCH")
        assert patch[2] == {"NAME": "אלכס בודק", "FIRM": "F1"} and "NAME" not in patch[3] and patch[3]["POSITIONDES"] == "יועץ"
        assert ("RENAME", "P1", {"NAME": "אלכס בודק", "FIRM": "F1"}, "אלכס בודק 2") in fake.calls
        assert fake.contacts["P1"][0]["NAME"] == "אלכס בודק 2"
        e = client.portal.call(emp, eid)
        assert e.full_name == "אלכס בודק 2" and e.position == "יועץ" and not e.proposed and e.priority_key["NAME"] == "אלכס בודק 2"

        # 2. Priority answers with another name (it did not keep ours): not reported as sent — it waits, marked
        fake.rename = lambda custname, key, name: (fake.calls.append(("RENAME", custname, dict(key), name)), dict(fake._find(custname, key)))[1]
        r = client.put(f"{base}/{eid}", headers=h["emp"], json={"full_name": "אלכס בודק 3"})
        assert r.status_code == 200, r.text
        r = client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": [eid]})
        assert r.status_code == 200, r.text
        e = client.portal.call(emp, eid)
        assert e.priority_key["NAME"] == "אלכס בודק 2" and e.full_name == "אלכס בודק 2", (e.full_name, e.priority_key)
        assert e.proposed["NAME"]["new"] == "אלכס בודק 3" and "לא נשמר" in e.proposed["NAME"]["refused"], e.proposed
        async def last_push():
            async with AsyncSessionLocal() as db:
                return (await db.execute(select(EmployeeHistory).where(EmployeeHistory.employee_id == _uuid.UUID(eid),
                                                                       EmployeeHistory.action == "push")
                                         .order_by(EmployeeHistory.id.desc()).limit(1))).scalars().first()
        hp = client.portal.call(last_push)
        assert "לא נשמר: שם מלא" in hp.note and not [x for x in (hp.changes or []) if x["field"] == "NAME"], (hp.note, hp.changes)

    finally:
        async def rm():
            async with AsyncSessionLocal() as db:
                await db.execute(delete(EmployeeHistory).where(EmployeeHistory.company_id == cid_))
                await db.execute(delete(Employee).where(Employee.company_id == cid_))
                await db.commit()
        client.portal.call(rm)


def test_excel_employees_push_says_what_really_happened(ctx, monkeypatch):
    """Owner 2026-10-19: Excel employees → «סנכרון כל השינויים ל-Priority» said «15 updated» while nothing reached Priority
    and the button stayed lit. A pushed employee is created / linked, or the answer says why not; with creating new
    contacts off, people without a contact are not counted as waiting at all."""
    import uuid as _uuid
    client, cid, h = ctx
    fake = FakePriority()
    fake.contacts["P1"] = [{"NAME": "קיים אקסל", "FIRM": "F1", "PHONE": 61, "EMAIL": "exists@x.co.il", "INACTIVE": None}]
    base = f"/api/companies/{cid}/employees"

    async def add(*names):
        async with AsyncSessionLocal() as db:
            out = []
            for name, email in names:
                e = Employee(company_id=_uuid.UUID(cid), full_name=name, email=email, extra_data={}, source="excel")
                db.add(e)
                await db.flush()
                out.append(str(e.id))
            await db.commit()
            return out

    async def options(kw=None):
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(PrioritySyncSettings).order_by(PrioritySyncSettings.id).limit(1))).scalars().first()
            row.options = normalize({"enabled": True, **(kw or {})})
            await db.commit()

    async def factory(_db):
        return fake
    import app.services.priority_sync.port as pm
    monkeypatch.setattr(pm, "port_for", factory)
    ids = client.portal.call(add, ("חדש אקסל", "new-xl@x.co.il"), ("קיים אקסל", "exists@x.co.il"))
    try:
        client.portal.call(options)
        changes = lambda: {x["id"]: x["priority_changes"] for x in client.get(f"{base}/?scope=all", headers=h["emp"]).json()}  # noqa: E731
        assert all(changes()[i] == ["new"] for i in ids)
        r = client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": ids})
        assert r.status_code == 200, r.text
        # the new one is created; the one like an existing contact is NOT linked by itself — a suggestion, said in the answer
        assert r.json()["counts"]["create"] == 1 and r.json()["counts"]["skipped"] == 1, r.json()
        assert "הצעות קישור" in next(x for x in r.json()["rows"] if x["status"] == "skipped")["message"]
        assert len(fake.contacts["P1"]) == 2                                     # not doubled
        assert changes()[ids[0]] == [] and changes()[ids[1]] == []               # blocked (the suggestion) — the button goes off
        sug = client.get(f"{base}/suggestions", headers=h["emp"]).json()
        assert len(sug) == 1 and sug[0]["employee"]["id"] == ids[1]
        assert client.post(f"{base}/suggestions/{sug[0]['id']}/merge", headers=h["emp"], json={"choices": {}}).status_code == 200
        assert changes()[ids[1]] == []                                           # linked, nothing differs

        # creating new contacts is off: the person without a contact is not «waiting», and a push says why
        client.portal.call(options, {"create_in_priority": False})
        [off] = client.portal.call(add, ("בלי יצירה", "off@x.co.il"))
        assert changes()[off] == []
        assert client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": [off]}).status_code == 422

        async def push_anyway():
            async with AsyncSessionLocal() as db:
                company = await db.get(Company, _uuid.UUID(cid))
                rec = await engine.run(db, company, fake, normalize({"enabled": True, "create_in_priority": False}), "manual", PREFIX,
                                       approve={off}, only=[off], mode="push")
                return rec.counts, rec.rows
        counts, rows = client.portal.call(push_anyway)
        me = next(x for x in rows if x["employee_id"] == off)
        assert me["action"] == "skipped" and counts["skipped"] == 1 and "כבויה" in me["warnings"][0]
        assert len(fake.contacts["P1"]) == 2
    finally:
        async def rm():
            async with AsyncSessionLocal() as db:
                await db.execute(delete(Employee).where(Employee.company_id == _uuid.UUID(cid), Employee.source == "excel"))
                await db.commit()
        client.portal.call(rm)
        client.portal.call(options)


def test_name_order_bulk_passwords_history_and_push_job(ctx, monkeypatch):
    """Owner 2026-10-20: Priority keeps a contact's NAME as «last first» — the portal shows «first last» and the order is not a
    change; «סיסמה חדשה למסומנים»; every change is in the employee's history; «שליחה ל-Priority» runs as a Celery job and
    the page asks for a result that took longer."""
    import uuid as _uuid
    from app.services import site_password as sp
    from app.services.priority_sync.engine import canon, portal_name
    client, cid, h = ctx
    assert portal_name({"NAME": "Engel  Avigail", "FIRSTNAME": "Avigail", "LASTNAME": "Engel"}) == "Avigail Engel"
    assert portal_name({"NAME": "Engel Avigail"}) == "Engel Avigail" and canon("NAME", "Engel Avigail") == canon("NAME", "Avigail Engel")
    fake = FakePriority()
    fake.contacts["P1"] = [{"NAME": "Engel Avigail", "FIRM": "F1", "PHONE": 71, "FIRSTNAME": "Avigail", "LASTNAME": "Engel", "INACTIVE": None},
                           {"NAME": "Furth Nati", "FIRM": "F1", "PHONE": 72, "FIRSTNAME": "Nati", "LASTNAME": "Furth", "INACTIVE": None}]

    async def add():
        async with AsyncSessionLocal() as db:
            e = Employee(company_id=_uuid.UUID(cid), full_name="Furth Nati", extra_data={},                 # copied reversed before
                         priority_key={"custname": "P1", "NAME": "Furth Nati", "FIRM": "F1"})
            db.add(e)
            await db.commit()
            return str(e.id)
    nati = client.portal.call(add)
    r = _run(client, cid, fake, normalize({"enabled": True}))
    assert r["status"] == "ok" and not [c for c in fake.calls if c[0] in ("POST", "PATCH")]
    emps, _s = _emps(client, cid)
    assert "Avigail Engel" in emps and emps["Avigail Engel"].source == "priority"               # a new one: «first last»
    assert "Nati Furth" in emps and not emps["Nati Furth"].proposed                             # the old one repaired, no change
    base = f"/api/companies/{cid}/employees"

    # «סיסמה חדשה למסומנים»: Creator (passwords permission); not without it; they wait for «שליחה ל-Priority»
    ids = [str(emps["Avigail Engel"].id), nati]
    assert client.post(f"{base}/passwords", headers=h["emp"], json={"ids": ids}).status_code == 403
    r = client.post(f"{base}/passwords", headers=h["creator"], json={"ids": ids})
    assert r.status_code == 200 and r.json()["count"] == 2, r.text
    emps, _s = _emps(client, cid)
    assert all(emps[n].site_password_dirty and len(sp.decrypt(emps[n].site_password_enc)) == 8 for n in ("Avigail Engel", "Nati Furth"))
    hist = client.get(f"{base}/{nati}/history", headers=h["emp"]).json()
    assert hist[0]["action"] == "password" and "PriPass" not in str(hist) and sp.decrypt(emps["Nati Furth"].site_password_enc) not in str(hist)

    # the job: a result that takes longer than the request → 202, then the status endpoint answers
    import app.services.priority_sync.port as pm

    async def factory(_db):
        return fake
    monkeypatch.setattr(pm, "port_for", factory)
    from app.routers import employees as er
    from app.tasks import priority_sync_tasks as pst
    monkeypatch.setattr(er, "PUSH_WAIT", 0)
    queued = []
    monkeypatch.setattr(pst.priority_sync_push, "delay", lambda *a: queued.append(a))
    r = client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": ids})
    assert r.status_code == 202 and r.json()["status"] == "running", r.text
    job = r.json()["job"]
    assert client.get(f"{base}/proposals/push/{job}", headers=h["emp"]).status_code == 202
    client.portal.call(pst._push_job, *queued[0])
    r = client.get(f"{base}/proposals/push/{job}", headers=h["emp"])
    assert r.status_code == 200 and r.json()["counts"]["update"] == 2, r.text
    assert sum(1 for c in fake.calls if c[0] == "PATCH" and "EPIL_SITEPASS" in c[3]) == 2
    hist = client.get(f"{base}/{nati}/history", headers=h["emp"]).json()
    assert hist[0]["action"] == "push" and any(ch["label"] == "סיסמה לאתר" for ch in hist[0]["changes"])
    assert client.get(f"/api/companies/{_uuid.uuid4()}/employees/proposals/push/{job}", headers=h["creator"]).status_code in (403, 404)

    async def rm():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Employee).where(Employee.company_id == _uuid.UUID(cid)))
            await db.commit()
    client.portal.call(rm)


def test_a_second_push_while_one_runs_is_refused(ctx, monkeypatch):
    """2026-10-20 (owner on dev): two quick «שליחה ל-Priority» — the first sent the passwords, the second found nothing and the
    page said «nothing sent». While a company's sending runs, another one is refused with the reason."""
    import uuid as _uuid
    from app.routers import employees as er
    from app.tasks import priority_sync_tasks as pst
    client, cid, h = ctx

    async def add():
        async with AsyncSessionLocal() as db:
            e = Employee(company_id=_uuid.UUID(cid), full_name="פעמיים", extra_data={})
            db.add(e)
            await db.commit()
            return str(e.id)
    eid = client.portal.call(add)
    monkeypatch.setattr(er, "PUSH_WAIT", 0)
    queued = []
    monkeypatch.setattr(pst.priority_sync_push, "delay", lambda *a: queued.append(a))
    base = f"/api/companies/{cid}/employees"
    assert client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": [eid]}).status_code == 202
    r = client.post(f"{base}/proposals/push", headers=h["emp"], json={"ids": [eid]})
    assert r.status_code == 409 and "עדיין רצה" in r.json()["detail"] and len(queued) == 1
    fake = FakePriority()

    async def factory(_db):
        return fake
    import app.services.priority_sync.port as pm
    monkeypatch.setattr(pm, "port_for", factory)
    client.portal.call(pst._push_job, *queued[0])                      # the first one ends → the company is free again
    assert pst.push_running(cid) is None

    async def rm():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Employee).where(Employee.id == _uuid.UUID(eid)))
            await db.commit()
    client.portal.call(rm)


def test_manual_refresh_is_throttled_and_can_be_switched_off(monkeypatch):
    """Security audit 2-L7: a person cannot burn the paid Priority API; the interval is a setting, 0 = off, and an empty copy always loads."""
    from app.services.priority_sync import customers as cu
    opts = normalize({"customers": {"refresh_min_minutes": 10}})
    assert opts["customers"]["refresh_min_minutes"] == 10 and normalize({})["customers"]["refresh_min_minutes"] == 10
    assert normalize({"customers": {"refresh_min_minutes": 0}})["customers"]["refresh_min_minutes"] == 0
    now = datetime.now(timezone.utc)

    def age(minutes):
        async def f(db):
            return None if minutes is None else now - timedelta(minutes=minutes)
        return f
    monkeypatch.setattr(cu, "copy_age", age(4))
    assert 5 * 60 - 5 <= asyncio.run(cu.refresh_wait(None, opts)) <= 6 * 60
    monkeypatch.setattr(cu, "copy_age", age(11))
    assert asyncio.run(cu.refresh_wait(None, opts)) == 0
    monkeypatch.setattr(cu, "copy_age", age(None))                 # no copy yet — must load
    assert asyncio.run(cu.refresh_wait(None, opts)) == 0
    monkeypatch.setattr(cu, "copy_age", age(1))
    off = normalize({"customers": {"refresh_min_minutes": 0}})
    assert asyncio.run(cu.refresh_wait(None, off)) == 0            # the limit is off
