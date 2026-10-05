"""
Excel import of companies (services/company_import.py, routers/companies.py /import*, docs/PORTFOLIO_HOME.md § Импорт):
suggestions, values, contacts, the page of each company, update mode, parents, template and remembered mapping.
Temporary companies / users: citest*. The template and the remembered mapping are restored after the module.
"""
import io
import json

import openpyxl
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import company_import as ci
from app.services import portfolio_home as ph
from tests import home_templates

PREFIX = "citest"
TEMPLATE = ph.as_template(ph.DEFAULT_TEMPLATE)


# ---------- suggestions / values ----------

def test_suggestions():
    headers = ["שם לקוח", "טלפון", "מייל", "כתובת שרת", "איש קשר", "נייד איש קשר", "מספר עמדות", "ריקה", "Threatlocker"]
    samples = [["א", "ב"], ["03-1234567", "02-7654321"], ["a@x.co", "b@y.co"], ["10.0.0.1", "10.0.0.2"], ["דנה", "רון"],
               ["0501234567", "0521234567"], [12, 3], [None, ""], ["כן", "לא"]]
    s = ci.suggest(TEMPLATE, headers, samples, {})
    got = [(x["target"], x["reason"]) for x in s]
    assert got[0] == ("name", "label")
    assert got[1] == (ci.field_key("מידע כללי", "טלפון"), "label")
    assert got[2] == (ci.field_key("מידע כללי", "אימייל מרכזי"), "alias")
    assert got[3] == (ci.field_key("רשת ואינטרנט", "כתובת IP חיצונית"), "content")
    assert got[4] == ("contact:1:name", "alias") and got[5] == ("contact:1:phone", "alias")
    assert got[6] == ("__new__", "new") and s[6]["type"] == "number" and s[6]["label"] == "מספר עמדות" and s[6]["section"] == "מידע כללי"
    assert got[7] == ("__ignore__", "empty")
    assert got[8] == (ci.field_key("שירותים בשימוש", "Threatlocker"), "label")
    # a remembered choice wins
    s = ci.suggest(TEMPLATE, ["מספר עמדות"], [[1]], {ci.norm("מספר עמדות"): {"target": "__new__", "label": "עמדות", "type": "number", "section": "IT"}})
    assert (s[0]["target"], s[0]["reason"], s[0]["label"], s[0]["section"]) == ("__new__", "saved", "עמדות", "IT")


def test_values_and_page():
    assert ci.coerce("phone", 501234567) == ("0501234567", None)
    assert ci.coerce("yesno", "V") == ("כן", None) and ci.coerce("yesno", "אולי")[1]
    assert ci.coerce("date", "31/12/2026") == ("2026-12-31", None)
    assert ci.coerce("number", "1,200") == ("1200", None)
    assert ci.coerce("email", "x")[1] and ci.coerce("text", None) == ("", None)
    page = ph.from_template(TEMPLATE)
    ci.set_field(page, "מידע כללי", "טלפון", "phone", "03-1")
    ci.set_field(page, "IT", "שרת", "text", "DC01")
    ci.set_field(page, "מידע כללי", "טלפון", "phone", "")          # empty never erases
    ci.set_contacts(page, {1: {"name": "דנה", "phone": "050"}, 2: {"name": "", "phone": ""}})
    ci.set_contacts(page, {1: {"name": "דנה", "email": "d@x.co"}})   # same person → updated
    general = next(s for s in page["sections"] if s["title"] == "מידע כללי")
    assert next(f for f in general["fields"] if f["label"] == "טלפון")["value"] == "03-1"
    assert next(s for s in page["sections"] if s["title"] == "IT")["fields"][0]["value"] == "DC01"
    contacts = next(s for s in page["sections"] if s["kind"] == "contacts")["contacts"]
    assert len(contacts) == 1 and contacts[0]["phone"] == "050" and contacts[0]["email"] == "d@x.co"
    t = ci.add_to_template(TEMPLATE, [{"section": "IT", "label": "שרת", "type": "text"}], True)
    assert next(s for s in t["sections"] if s["title"] == "IT")["fields"][0] == {**next(s for s in t["sections"] if s["title"] == "IT")["fields"][0], "label": "שרת", "value": ""}


# ---------- API ----------

@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(Company.__table__.update().where(Company.name.like(PREFIX + "%")).values(parent_id=None))
            await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            s = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            saved = (await home_templates.swap_in_builtin(db, PREFIX + " בסיס"), s.company_import_mapping)
            s.company_import_mapping = None
            db.add(Company(name=PREFIX + " Exists", slug=PREFIX + "-exists", portfolio_data={"general": [{"label": "טלפון", "value": "09-1"}]}))
            tokens = {}
            for n, perms in (("a", {"companies": "write", "portfolio.home": "read"}), ("r", {"companies": "read"})):
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            await db.commit()
            return tokens, saved

    async def restore(saved):
        async with AsyncSessionLocal() as db:
            s = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            s.company_import_mapping = saved[1]
            await db.commit()
            await home_templates.restore(db, saved[0])

    try:
        app_client.portal.call(cleanup)
        tokens, saved = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, tokens
    app_client.portal.call(cleanup)
    app_client.portal.call(restore, saved)


def _xlsx(rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return {"file": ("c.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}


ROWS = [["שם חברה", "חברת אם", "טלפון", "איש קשר", "מייל איש קשר", "מספר עמדות", "שם מלא"],
        [PREFIX + " Parent", "", "03-5551234", "דנה", "dana@x.co", 12, "zzz"],
        [PREFIX + " Child", PREFIX + " Parent", 35551235, "", "", "", "zzz"],
        [PREFIX + " exists", "", "09-9999999", "רון", "", 4, ""],
        ["", "", "1", "", "", "", ""],
        [PREFIX + " Orphan", "nope", "", "", "", "", ""]]


def _page(client, h, name):
    c = next(c for c in client.get("/api/companies/", headers=h).json() if c["name"] == name)
    return c, client.get(f"/api/portfolio-home/{c['id']}", headers=h).json()["data"]


def test_preview_dry_run_import(ctx):
    client, h = ctx
    assert client.post("/api/companies/import/preview", headers=h["r"], files=_xlsx(ROWS)).status_code == 403
    r = client.post("/api/companies/import/preview", headers=h["a"], files=_xlsx(ROWS))
    assert r.status_code == 200, r.text
    p = r.json()
    cols = {c["header"]: c for c in p["columns"]}
    assert p["rows"] == 5 and cols["שם חברה"]["target"] == "name" and cols["חברת אם"]["target"] == "parent"
    assert cols["מייל איש קשר"]["target"] == "contact:1:email" and cols["מספר עמדות"]["target"] == "__new__"
    assert cols["שם מלא"]["target"] == "__new__"           # "שם מלא" is not the company name
    mapping = [{"index": c["index"], **{k: c[k] for k in ("target", "label", "type", "section")}} for c in p["columns"]]
    mapping[6]["target"] = "__ignore__"
    opts = {"mapping": mapping, "mode": "update", "dry_run": True}
    r = client.post("/api/companies/import", headers=h["a"], files=_xlsx(ROWS), data={"options": json.dumps(opts)})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["dry_run"] and res["counts"] == {"create": 3, "update": 1, "skip": 0, "error": 1}
    assert res["new_fields"] == ["מספר עמדות (מידע כללי)"]
    assert not any(c["name"] == PREFIX + " Parent" for c in client.get("/api/companies/", headers=h["a"]).json())   # nothing written

    r = client.post("/api/companies/import", headers=h["a"], files=_xlsx(ROWS), data={"options": json.dumps({**opts, "dry_run": False})})
    res = r.json()
    assert res["counts"]["create"] == 3 and "לא נמצאה" in next(x for x in res["rows"] if x["name"] == PREFIX + " Orphan")["problems"][0]
    parent, page = _page(client, h["a"], PREFIX + " Parent")
    general = next(s for s in page["sections"] if s["title"] == "מידע כללי")
    vals = {f["label"]: (f["value"], f["type"]) for f in general["fields"]}
    assert vals["טלפון"] == ("03-5551234", "phone") and vals["מספר עמדות"] == ("12", "number")
    assert next(s for s in page["sections"] if s["kind"] == "contacts")["contacts"][0]["email"] == "dana@x.co"
    child, page = _page(client, h["a"], PREFIX + " Child")
    assert child["parent_id"] == parent["id"]
    assert next(f for s in page["sections"] if s["title"] == "מידע כללי" for f in s["fields"] if f["label"] == "טלפון")["value"] == "035551235"
    # the existing company: v1 page converted and filled, not replaced
    _, page = _page(client, h["a"], PREFIX + " Exists")
    general = next(s for s in page["sections"] if s["title"] == "מידע כללי")
    assert {f["label"]: f["value"] for f in general["fields"]}["טלפון"] == "09-9999999"
    # the template got the new field, the mapping is remembered
    t = client.get("/api/portfolio-home/template", headers=h["a"]).json()["template"]
    assert any(f["label"] == "מספר עמדות" for s in t["sections"] for f in s.get("fields", []))
    p = client.post("/api/companies/import/preview", headers=h["a"], files=_xlsx(ROWS)).json()
    cols = {c["header"]: c for c in p["columns"]}
    assert cols["שם מלא"]["target"] == "__ignore__" and cols["שם מלא"]["reason"] == "saved"
    assert cols["מספר עמדות"]["target"] == ci.field_key("מידע כללי", "מספר עמדות")   # now a template field


def test_import_errors_and_skip(ctx):
    client, h = ctx
    rows = [["שם חברה", "מזהה"], [PREFIX + " Parent", ""], [PREFIX + " Bad", "Bad Slug"]]
    mapping = [{"index": 0, "target": "name"}, {"index": 1, "target": "slug"}]
    res = client.post("/api/companies/import", headers=h["a"], files=_xlsx(rows), data={"options": json.dumps({"mapping": mapping, "mode": "skip"})}).json()
    assert res["counts"] == {"create": 0, "update": 0, "skip": 1, "error": 1}
    bad = {"options": json.dumps({"mapping": [{"index": 1, "target": "slug"}]})}
    r = client.post("/api/companies/import", headers=h["a"], files=_xlsx(rows), data=bad)
    assert r.status_code == 422 and "שם החברה" in r.json()["detail"]
    dup = {"options": json.dumps({"mapping": [{"index": 0, "target": "name"}, {"index": 1, "target": "name"}]})}
    assert client.post("/api/companies/import", headers=h["a"], files=_xlsx(rows), data=dup).status_code == 422
    assert client.get("/api/companies/import-template", headers=h["a"]).status_code == 200
