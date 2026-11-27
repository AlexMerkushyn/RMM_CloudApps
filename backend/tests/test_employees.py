"""
Company employees: field schema (services/employee_fields.py), spreadsheet reading (services/employee_import.py)
and the API (routers/employees.py) against the configured database with temporary companies / users rbactest_emp*.
"""
import io
import json
from datetime import datetime

import openpyxl
import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import employee_fields as ef
from app.services import employee_import as ei

# ─── Schema ────────────────────────────────────────────────────────────────────
V1_REAL = {"hidden": ["username", "position", "mobile_phone", "work_phone", "full_name", "email"], "labels": {},
           "custom_fields": ["שם פרטי", "שם משפחה", "תעודת זהות", "תפקיד", "מייל", "הערות"]}


def test_v1_settings_are_converted_without_losing_data_keys():
    s = ef.normalize_settings(V1_REAL)
    keys = [f["key"] for f in s["fields"]]
    assert keys[:6] == list(ef.BUILTIN_KEYS)
    assert all(not f["visible"] for f in s["fields"][:6])
    assert keys[6:] == V1_REAL["custom_fields"]                   # extra_data keys stay the old names
    assert s["display_name_fields"] == ["שם פרטי", "שם משפחה"]    # the hidden name is built from first + last name
    s2 = ef.normalize_settings({"hidden": ["work_phone"], "labels": {"email": "מייל"}, "custom_fields": ["הערות"]})
    assert next(f for f in s2["fields"] if f["key"] == "email")["label"] == "מייל"
    # «שם מלא» = «שם פרטי» + «שם משפחה» everywhere (owner 2026-11-26): a company without them gets the two fields
    assert s2["display_name_fields"] == ["first_name", "last_name"]
    parts = [f for f in s2["fields"] if f["key"] in ("first_name", "last_name")]
    assert [f["label"] for f in parts] == ["שם פרטי", "שם משפחה"] and all(f["visible"] and not f["builtin"] for f in parts)
    assert ef.normalize_settings(None)["fields"][0]["key"] == "full_name"
    assert ef.normalize_settings(s) == s                           # v2 is stable
    # a hidden system field and an own field with the same name («תפקיד»): the settings can be saved
    saved = ef.validate_settings(s, s)
    assert next(f for f in saved["fields"] if f["key"] == "position")["label"] == "תפקיד (שדה מערכת)"


def test_validate_settings_rules():
    base = ef.normalize_settings({})
    ok = ef.validate_settings({**base, "fields": base["fields"] + [{"key": "", "label": "מחלקה", "type": "select", "options": ["א", "ב", "א"]}]}, base)
    dept = ok["fields"][-1]
    assert dept["key"].startswith("cf_") and dept["options"] == ["א", "ב"]
    with pytest.raises(ef.FieldSchemaError):
        ef.validate_settings({**base, "fields": base["fields"][1:]}, base)                    # built-in deleted
    with pytest.raises(ef.FieldSchemaError):
        ef.validate_settings({**base, "fields": base["fields"] + [{"label": "אימייל"}]}, base)  # duplicate name
    with pytest.raises(ef.FieldSchemaError):
        ef.validate_settings({**base, "fields": base["fields"] + [{"label": "רמה", "type": "select", "options": []}]}, base)
    no_last = [f for f in base["fields"] if f["key"] != "last_name"]
    with pytest.raises(ef.FieldSchemaError, match="שם משפחה"):
        ef.validate_settings({**base, "fields": no_last}, base)                                # a name part is never deleted
    hidden_first = [dict(f, visible=False) if f["key"] == "first_name" else f for f in base["fields"]]
    with pytest.raises(ef.FieldSchemaError, match="להסתיר"):
        ef.validate_settings({**base, "fields": hidden_first}, base)                           # nor hidden
    assert ef.validate_settings({**base, "display_name_fields": ["full_name"]}, base)["display_name_fields"] == ["first_name", "last_name"]


def test_full_name_is_first_plus_last_only_when_both():
    """Owner 2026-11-26: «שם מלא» = «שם פרטי» + «שם משפחה» (as in Priority) when both are there; otherwise the typed name stays."""
    s = ef.normalize_settings({})
    assert ef.display_name(s, {"first_name": "דנה", "last_name": "כהן", "full_name": "x"}) == "דנה כהן"
    assert ef.display_name(s, {"first_name": "דנה", "full_name": "x"}) == ""
    # an own field named «שם פרטי» (or linked to FIRSTNAME) is the part — no second field
    v1 = ef.normalize_settings({"custom_fields": ["שם פרטי", "Last name"]})
    assert v1["display_name_fields"] == ["שם פרטי", "Last name"]
    linked = {"version": 2, "fields": [{"key": "cf_1", "label": "פרטי", "priority": "FIRSTNAME"}]}
    assert ef.normalize_settings(linked)["display_name_fields"][0] == "cf_1"


def test_coerce_values():
    phone = {"type": "phone"}
    assert ef.coerce(phone, 501234567)[0] == "0501234567"         # Excel dropped the leading zero
    assert ef.coerce(phone, "050-1234567")[0] == "050-1234567"
    assert ef.coerce({"type": "number"}, "1,200")[0] == 1200
    assert ef.coerce({"type": "number"}, "abc")[1]
    assert ef.coerce({"type": "date"}, "31/12/2025")[0] == "2025-12-31"
    assert ef.coerce({"type": "date"}, datetime(2024, 5, 6))[0] == "2024-05-06"
    assert ef.coerce({"type": "checkbox"}, "כן")[0] is True and ef.coerce({"type": "checkbox"}, "לא")[0] is False
    assert ef.coerce({"type": "text"}, 5.0)[0] == "5"
    value, problem = ef.coerce({"type": "email"}, " Dana@Example.COM ")
    assert value == "dana@example.com" and problem is None
    assert ef.coerce({"type": "email"}, "not-mail")[1]
    sel = {"type": "select", "label": "כיתה", "options": ["גדולים"]}
    assert ef.coerce(sel, "גדולים") == ("גדולים", None)
    added = []
    assert ef.coerce(sel, "קטנים", add_option=lambda f, t: added.append(t))[0] == "קטנים" and added == ["קטנים"]


def test_suggest_mapping():
    s = ef.normalize_settings(V1_REAL)
    headers = ["שם פרטי", "מייל", "טלפון", "קשר", "תעודת זהות", ""]
    samples = [["דנה"], ["d@x.com"], ["0501111111"], ["0521234567", "0547654321", "0501112222"], ["015411622"], [None]]
    out = ef.suggest_mapping(s, headers, samples)
    assert out[0] == {"target": "שם פרטי", "reason": "label"}
    assert out[1] == {"target": "מייל", "reason": "label"}           # the company's own field, not the hidden built-in email
    assert out[2]["target"] == "__new__"                              # work_phone is hidden: not suggested
    # "E-mail" means email; email is hidden, so it goes to the company's own "מייל"
    assert ef.suggest_mapping(s, ["E-mail"], [["a@b.co"]])[0] == {"target": "מייל", "reason": "alias"}
    assert ef.suggest_mapping(s, ["כתובת"], [["a@b.co", "c@d.co"]])[0] == {"target": "מייל", "reason": "content"}
    assert next(f for f in s["fields"] if f["key"] == "מייל")["type"] == "email"     # old own field typed by its name
    assert ef.guess_type(["a@b.co", "c@d.co"]) == "email" and ef.guess_type([12, 3]) == "number"
    assert ef.guess_type(["01/02/2025"]) == "date" and ef.guess_type(["x"]) == "text"
    assert out[5]["target"] == "__ignore__"
    s_default = ef.normalize_settings({})
    out = ef.suggest_mapping(s_default, ["Full Name", "contact", "E-Mail", "Email address"],
                             [["דנה"], ["0521234567", "0547654321"], ["a@b.co"], ["c@d.co"]])
    assert out[0]["target"] == "full_name"                           # "Full Name" = the key full_name
    assert out[1] == {"target": "mobile_phone", "reason": "content"}  # recognized by the values
    assert out[2]["target"] == "email" and out[3]["target"] == "__new__"   # one column per field
    s_default["import_mappings"] = {"contact": "work_phone"}
    assert ef.suggest_mapping(s_default, ["Contact"], [["x"]])[0] == {"target": "work_phone", "reason": "saved"}


# ─── Spreadsheets ──────────────────────────────────────────────────────────────
def _xlsx(rows, formats=None):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    for (cell, fmt) in (formats or {}).items():
        ws[cell].number_format = fmt
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_read_xlsx_keeps_columns_and_zeros():
    data = _xlsx([["רשימת עובדים 2026"], ["שם", None, "ת.ז", "טלפון"], ["דנה", "x", 15411622, 501234567]], {"C3": "000000000"})
    sheets = ei.read_sheets("a.xlsx", data)
    rows = next(iter(sheets.values()))
    hdr = ei.detect_header_row(rows)
    assert hdr == 1                                                   # the title row above is skipped
    headers, body = ei.table(rows, hdr)
    assert headers == ["שם", "", "ת.ז", "טלפון"]                       # the empty header keeps its column
    assert body[0][2] == "015411622"                                  # leading zero from the cell format
    assert body[0][1] == "x"


def test_read_csv_windows_1255_and_errors():
    data = "שם;טלפון\nדנה;050-1111111\n".encode("cp1255")
    headers, body = ei.table(ei.read_sheets("a.csv", data)["CSV"], 0)
    assert headers == ["שם", "טלפון"] and body == [["דנה", "050-1111111"]]
    with pytest.raises(ei.SpreadsheetError):
        ei.read_sheets("a.pdf", b"%PDF")
    with pytest.raises(ei.SpreadsheetError):
        ei.read_sheets("a.xlsx", b"not a zip")


# ─── API ───────────────────────────────────────────────────────────────────────
PREFIX = "rbactest_emp"


async def _setup():
    async with AsyncSessionLocal() as db:
        c = Company(name=PREFIX, slug=PREFIX, employee_settings=V1_REAL)
        gw = UserGroup(name=PREFIX + "_w", permissions=normalize_permissions({"portfolio.employees": "write"}))
        gr = UserGroup(name=PREFIX + "_r", permissions=normalize_permissions({"portfolio.employees": "read"}))
        gc = UserGroup(name=PREFIX + "_c", permissions={}, is_superuser=True)
        db.add_all([c, gw, gr, gc])
        await db.flush()
        users = {}
        for n, g in (("w", gw), ("r", gr), ("c", gc)):
            u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com",
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            users[n] = u
        await db.commit()
        return str(c.id), {k: security.create_user_token(u) for k, u in users.items()}


async def _cleanup():
    async with AsyncSessionLocal() as db:
        # employees.company_id has no ON DELETE CASCADE in the database (only the ORM cascades)
        await db.execute(text("DELETE FROM employees WHERE company_id IN (SELECT id FROM companies WHERE name LIKE :p)"), {"p": PREFIX + "%"})
        await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


@pytest.fixture(scope="module")
def ctx(app_client):
    try:
        app_client.portal.call(_cleanup)
        company, tokens = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, company, {k: {"Authorization": f"Bearer {t}"} for k, t in tokens.items()}
    app_client.portal.call(_cleanup)


def test_settings_api_reorder_add_remove(ctx):
    client, c, h = ctx
    base = f"/api/companies/{c}/employees"
    s = client.get(f"{base}/settings", headers=h["r"]).json()
    assert s["version"] == 2 and s["display_name_fields"] == ["שם פרטי", "שם משפחה"]
    assert client.put(f"{base}/settings", headers=h["r"], json=s).status_code == 403
    # an employee with a value in "הערות"
    r = client.post(f"{base}/", headers=h["w"], json={"extra_data": {"שם פרטי": "דנה", "שם משפחה": "כהן", "הערות": "x"}})
    assert r.status_code == 201, r.text
    assert r.json()["full_name"] == "דנה כהן"                       # built from the display-name fields
    # reorder (last name first), add a select field, remove "הערות"
    fields = [f for f in s["fields"] if f["key"] != "הערות"]
    fields.insert(0, fields.pop(next(i for i, f in enumerate(fields) if f["key"] == "שם משפחה")))
    fields.append({"key": "", "label": "כיתה", "type": "select", "options": ["גדולים", "קטנים"], "visible": True, "in_table": True})
    r = client.put(f"{base}/settings", headers=h["w"], json={**s, "fields": fields})
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved["purged_employees"] == 1
    assert saved["settings"]["fields"][0]["key"] == "שם משפחה"
    klass = next(f for f in saved["settings"]["fields"] if f["label"] == "כיתה")
    emp = client.get(f"{base}/", headers=h["r"]).json()[0]
    assert "הערות" not in emp["extra_data"]
    # typed values and required fields
    r = client.put(f"{base}/{emp['id']}", headers=h["w"], json={"extra_data": {klass["key"]: "בינוניים"}})
    assert r.status_code == 422 and "אינו אחת מהאפשרויות" in r.json()["detail"]
    req = [dict(f, required=True) if f["key"] == "תעודת זהות" else f for f in saved["settings"]["fields"]]
    assert client.put(f"{base}/settings", headers=h["w"], json={**saved["settings"], "fields": req}).status_code == 200
    r = client.post(f"{base}/", headers=h["w"], json={"extra_data": {"שם פרטי": "רון"}})
    assert r.status_code == 422 and "תעודת זהות" in r.json()["detail"]


def test_import_preview_dry_run_and_modes(ctx):
    client, c, h = ctx
    base = f"/api/companies/{c}/employees"
    data = _xlsx([["שם פרטי", "שם משפחה", "תעודת זהות", "מייל", "כיתה", "תחביב", "תאריך עזיבה"],
                  ["אבי", "לוי", 123456782, "Avi@X.com", "קטנים", "שחמט", None],
                  ["רינה", "גל", "222", "rina@x.com", "חדשים", "", "01/02/2025"],
                  ["דנה", "כהן", "333", "", "", "", None]])
    files = {"file": ("staff.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    p = client.post(f"{base}/import/preview", headers=h["r"], files=files).json()
    by_header = {col["header"]: col for col in p["columns"]}
    assert by_header["מייל"]["target"] == "מייל" and by_header["כיתה"]["reason"] == "label"
    assert by_header["תחביב"]["target"] == "__new__"
    assert by_header["תאריך עזיבה"]["target"] == "terminated_date"
    mapping = [{"index": col["index"], "target": col["target"]} for col in p["columns"]]
    opts = {"mapping": mapping, "mode": "suggest", "dry_run": True}
    files = {"file": ("staff.xlsx", data, "application/octet-stream")}
    assert client.post(f"{base}/import", headers=h["r"], files=files, data={"options": json.dumps(opts)}).status_code == 403
    dry = client.post(f"{base}/import", headers=h["w"], files=files, data={"options": json.dumps(opts)}).json()
    # דנה כהן exists (matched by the built name) → a suggestion with the comparison (2026-10-20); the other two are new
    assert dry["counts"] == {"create": 2, "update": 0, "skip": 0, "error": 0, "suggest": 1, "merge": 0, "same": 0}, dry
    dana = next(r for r in dry["rows"] if r["action"] == "suggest")
    assert dana["compare"]["fields"] and len(dana["compare"]["sides"]) == 2 and not dana["compare"]["blocked"]
    assert len(client.get(f"{base}/", headers=h["r"]).json()) == 1                 # dry run wrote nothing
    real = client.post(f"{base}/import", headers=h["w"], files=files, data={"options": json.dumps({**opts, "dry_run": False})}).json()
    assert real["counts"]["create"] == 2 and real["new_fields"] == ["תחביב"] and real["added_options"] == {"כיתה": ["חדשים"]}
    # the matched row waits as a «הצעת קישור» (kind import): the comparison, then a merge with a choice
    sug = [x for x in client.get(f"{base}/suggestions", headers=h["r"]).json() if x["kind"] == "import"]
    assert len(sug) == 1 and sug[0]["other"]["label"] == "שורה מקובץ Excel"
    pv = client.get(f"{base}/suggestions/{sug[0]['id']}/preview", headers=h["r"]).json()
    assert not pv["blocked"] and any(f["key"] == "תעודת זהות" for f in pv["fields"])
    assert client.post(f"{base}/suggestions/{sug[0]['id']}/merge", headers=h["w"], json={"choices": {}}).status_code == 200
    emps = {e["full_name"]: e for e in client.get(f"{base}/", headers=h["r"]).json()}
    assert emps["דנה כהן"]["extra_data"]["תעודת זהות"] == "333" and len([e for e in emps if e == "דנה כהן"]) == 1
    hist_rows = client.get(f"{base}/{emps['דנה כהן']['id']}/history", headers=h["r"]).json()
    assert hist_rows[0]["action"] == "merge" and any(ch["new"] == "333" for ch in hist_rows[0]["changes"])
    emps = {e["full_name"]: e for e in client.get(f"{base}/", headers=h["r"]).json()}
    assert emps["אבי לוי"]["extra_data"]["תעודת זהות"] == "123456782"
    assert emps["רינה גל"]["terminated_date"].startswith("2025-02-01")
    # matched by the e-mail kept in the own field "מייל" even when the name differs
    data2 = _xlsx([["שם פרטי", "שם משפחה", "מייל"], ["אברהם", "לוי", "avi@x.com"]])
    m2 = client.post(f"{base}/import/preview", headers=h["r"], files={"file": ("b.xlsx", data2, "application/octet-stream")}).json()
    r2 = client.post(f"{base}/import", headers=h["w"], files={"file": ("b.xlsx", data2, "application/octet-stream")},
                     data={"options": json.dumps({"mapping": [{"index": c["index"], "target": c["target"]} for c in m2["columns"]], "mode": "update", "dry_run": True})}).json()
    assert r2["counts"]["suggest"] == 1, r2                                  # «update» is the old name of «suggest»
    # a choice made in the check step is applied by the import: merge the row, the file's first name chosen
    row1 = r2["rows"][0]
    side = next(sd["id"] for sd in row1["compare"]["sides"] if sd["label"].startswith("שורה"))
    r3 = client.post(f"{base}/import", headers=h["w"], files={"file": ("b.xlsx", data2, "application/octet-stream")},
                     data={"options": json.dumps({"mapping": [{"index": c["index"], "target": c["target"]} for c in m2["columns"]],
                                                  "mode": "suggest", "dry_run": False,
                                                  "decisions": {"1": {"action": "merge", "choices": {"שם פרטי": side}}}})}).json()
    assert r3["counts"]["merge"] == 1, r3
    assert "אברהם לוי" in {e["full_name"] for e in client.get(f"{base}/", headers=h["r"]).json()}
    # again with skip: nothing new; the remembered mapping is offered
    again = client.post(f"{base}/import", headers=h["w"], files=files, data={"options": json.dumps({**opts, "mode": "skip", "dry_run": False})}).json()
    assert again["counts"]["create"] == 0 and again["counts"]["skip"] == 3
    p2 = client.post(f"{base}/import/preview", headers=h["r"], files=files).json()
    assert {col["header"]: col["reason"] for col in p2["columns"]}["תחביב"] in ("saved", "label")


def test_import_compare_existing_label_and_empty_choice(ctx):
    """Owner 2026-11-27: the portal's employee is «העובד הקיים» (its source apart — «Microsoft 365» read as a lookup in M365);
    a filled field may be left empty («ריק»), not the name and not a required field."""
    client, c, h = ctx
    base = f"/api/companies/{c}/employees"
    data = _xlsx([["שם פרטי", "שם משפחה", "מייל"], ["אבי", "לוי", "avi@x.com"]])
    files = lambda: {"file": ("e.xlsx", data, "application/octet-stream")}  # noqa: E731
    cols = client.post(f"{base}/import/preview", headers=h["r"], files=files()).json()["columns"]
    opts = {"mapping": [{"index": x["index"], "target": x["target"]} for x in cols], "mode": "suggest", "dry_run": True}
    dry = client.post(f"{base}/import", headers=h["w"], files=files(), data={"options": json.dumps(opts)}).json()
    pv = dry["rows"][0]["compare"]
    existing = next(s for s in pv["sides"] if s["id"] != "file")
    assert existing["label"] == "העובד הקיים" and existing["origin"] == "Excel", pv["sides"]
    by_label = {f["label"]: f for f in pv["fields"]}
    hobby = by_label["תחביב"]
    assert hobby["state"] == "filled" and hobby["can_empty"], hobby
    assert hobby["explain"] == "ריק בצד אחד — יושלם מהעובד הקיים"
    assert not by_label["תעודת זהות"]["can_empty"]                     # required (an earlier test)
    assert all(not f["can_empty"] for f in pv["fields"] if f["key"] == "full_name")
    # owner 2026-11-27, 3rd round: where «(ריק)» is not allowed the dialog shows why (a disabled radio)
    assert hobby["empty_why"] is None
    tz = by_label["תעודת זהות"]
    assert tz["empty_why"] == ("שדה חובה — אי אפשר להשאיר אותו ריק." if tz["state"] != "same" else None), tz
    first = by_label["שם פרטי"]["key"]
    real = client.post(f"{base}/import", headers=h["w"], files=files(), data={"options": json.dumps({
        **opts, "dry_run": False, "decisions": {"1": {"action": "merge", "choices": {first: "file", hobby["key"]: "empty"}}}})}).json()
    assert real["counts"]["merge"] == 1, real
    emp = next(e for e in client.get(f"{base}/", headers=h["r"]).json() if e["email"] == "avi@x.com" or
               (e["extra_data"] or {}).get("מייל") == "avi@x.com")
    assert emp["full_name"] == "אבי לוי" and hobby["key"] not in (emp["extra_data"] or {}), emp
    assert emp["extra_data"]["תעודת זהות"] == "123456782"                # a field not chosen empty is kept


def test_template_and_export_follow_the_field_order(ctx):
    client, c, h = ctx
    base = f"/api/companies/{c}/employees"
    s = client.get(f"{base}/settings", headers=h["r"]).json()
    visible = [f["label"] for f in s["fields"] if f["visible"]]
    wb = openpyxl.load_workbook(io.BytesIO(client.get(f"{base}/import/template", headers=h["r"]).content))
    assert [c.value for c in wb.active[1]] == visible + ["תאריך פיטורין"]
    wb = openpyxl.load_workbook(io.BytesIO(client.get(f"{base}/export", headers=h["r"]).content))
    assert [c.value for c in wb.active[1]] == visible + ["סטטוס", "תאריך פיטורין"]
    assert wb.active.max_row >= 4
    csv_text = client.get(f"{base}/export?format=csv", headers=h["r"]).content.decode("utf-8-sig")
    assert csv_text.splitlines()[0].split(",")[0] == visible[0]
    # the export follows the chosen view: its columns in its order, hidden fields too; unknown keys are ignored
    by_label = {f["label"]: f for f in s["fields"]}
    hidden = next(f for f in s["fields"] if not f["visible"]) if any(not f["visible"] for f in s["fields"]) else None
    keys = [by_label[visible[1]]["key"], by_label[visible[0]]["key"]] + ([hidden["key"]] if hidden else []) + ["nope"]
    wb = openpyxl.load_workbook(io.BytesIO(client.get(f"{base}/export", params={"columns": ",".join(keys)}, headers=h["r"]).content))
    assert [c.value for c in wb.active[1]] == [visible[1], visible[0]] + ([hidden["label"]] if hidden else []) + ["סטטוס", "תאריך פיטורין"]


def test_saved_column_views(ctx):
    """Owner 2026-10-13: named column views of «עובדים», one of them the main one; the built-in «כמו ב-Priority»;
    saving the fields keeps the views, a deleted field leaves them."""
    client, c, h = ctx
    base = f"/api/companies/{c}/employees"
    s = client.get(f"{base}/settings", headers=h["r"]).json()
    assert s["views"] == [] and s["default_view"] == "" and s["priority_order"][0] == "NAME"
    keys = [f["key"] for f in s["fields"] if f["visible"] and f["key"] not in s["display_name_fields"]]   # the name parts stay
    body = {"views": [{"id": "v_0000aaaa", "name": "קצר", "columns": [keys[1], keys[0], "nope"]}], "default_view": "v_0000aaaa"}
    assert client.put(f"{base}/views", headers=h["r"], json=body).status_code == 403
    r = client.put(f"{base}/views", headers=h["w"], json=body)
    assert r.status_code == 200 and r.json()["views"] == [{"id": "v_0000aaaa", "name": "קצר", "columns": [keys[1], keys[0]]}]
    assert r.json()["default_view"] == "v_0000aaaa"
    assert client.put(f"{base}/views", headers=h["w"], json={"views": [{"id": "v_0000bbbb", "name": "", "columns": [keys[0]]}]}).status_code == 422
    two = [{"id": "v_0000aaaa", "name": "א", "columns": [keys[0]]}, {"id": "v_0000bbbb", "name": "א", "columns": [keys[1]]}]
    assert "כבר יש" in client.put(f"{base}/views", headers=h["w"], json={"views": two}).json()["detail"]
    assert client.put(f"{base}/views", headers=h["w"], json={"views": [], "default_view": "priority"}).json()["default_view"] == "priority"
    client.put(f"{base}/views", headers=h["w"], json=body)
    # saving the fields keeps the views; removing a field removes it from the views
    s = client.get(f"{base}/settings", headers=h["r"]).json()
    gone = keys[1]
    fields = [f for f in s["fields"] if f["key"] != gone] if not next(f for f in s["fields"] if f["key"] == gone)["builtin"] else s["fields"]
    r = client.put(f"{base}/settings", headers=h["w"], json={**s, "fields": fields})
    assert r.status_code == 200, r.text
    v = r.json()["settings"]["views"][0]
    assert v["id"] == "v_0000aaaa" and (gone not in v["columns"] or fields is s["fields"])


def test_view_templates_for_all_companies(ctx):
    """Owner 2026-10-13: a view saved as a template for every company — portable column references, Creator only for
    «all companies» (the API apply-to-all is not run here: it would change the real companies of this server)."""
    from app.services import employee_view_templates as vt
    client, c, h = ctx
    base = f"/api/companies/{c}/employees"
    s = client.get(f"{base}/settings", headers=h["r"]).json()
    own = next(f for f in s["fields"] if not f["builtin"])
    keys = [own["key"], "email"]

    # the references resolve in another company whose own field has another key, a Priority column by its column
    other = {"version": 2, "fields": [{**own, "key": "cf_00000001"}, {"key": "x", "label": "מחלקה", "builtin": False, "priority": "DEPARTMENT",
                                                                       "type": "text", "visible": True, "in_table": False, "required": False}]}
    refs = vt.from_columns(s, keys) + [{"p": "DEPARTMENT"}, {"p": "FAX"}]
    assert refs[:2] == [{"l": own["label"]}, {"b": "email"}]
    new, n = vt.apply(other, {"id": "t_0000abcd", "name": "בדיקה", "columns": refs}, main=True)
    v = next(x for x in new["views"] if x["id"] == "v_0000abcd")
    assert v["columns"] == ["cf_00000001", "email", "x"] and new["default_view"] == "v_0000abcd" and n == 3
    assert vt.apply({"version": 2, "fields": []}, {"id": "t_0000abcd", "name": "x", "columns": [{"p": "FAX"}]}, False)[0] is None

    # API: only Creator saves a template; a company applies it to itself; «all companies» is Creator's
    body = {"name": "rbactest_emp תבנית", "company_id": c, "columns": keys}
    assert client.post("/api/employee-view-templates", headers=h["w"], json=body).status_code == 403
    r = client.post("/api/employee-view-templates", headers=h["c"], json={**body, "main": False})
    assert r.status_code == 200, r.text
    tid = r.json()["template"]["id"]
    try:
        assert any(t["id"] == tid for t in client.get("/api/employee-view-templates", headers=h["r"]).json())
        assert client.post(f"/api/employee-view-templates/{tid}/apply", headers=h["w"], json={}).status_code == 403   # all companies
        r = client.post(f"/api/employee-view-templates/{tid}/apply", headers=h["w"], json={"company_id": c, "main": True})
        assert r.status_code == 200 and r.json()["companies"] == 1
        s2 = client.get(f"{base}/settings", headers=h["r"]).json()
        assert s2["default_view"] == "v_" + tid[2:] and next(v for v in s2["views"] if v["id"] == s2["default_view"])["columns"] == keys
    finally:
        assert client.delete(f"/api/employee-view-templates/{tid}", headers=h["c"]).status_code == 200
    assert not any(t["id"] == tid for t in client.get("/api/employee-view-templates", headers=h["r"]).json())


def test_import_vip_column_is_only_the_mark(ctx):
    """Owner 2026-10-19: the field linked to Priority «קוד תפקיד» (POSITIONCODE) is only the VIP mark — any text in the file
    becomes «VIP», an empty cell stays empty."""
    import uuid as _uuid
    client, c, h = ctx
    base = f"/api/companies/{c}/employees"

    async def link():
        async with AsyncSessionLocal() as db:
            company = await db.get(Company, _uuid.UUID(c))
            s = ef.normalize_settings(company.employee_settings)
            s["fields"].append({"key": "cf_vip00001", "label": "קוד תפקיד", "type": "text", "builtin": False, "visible": True,
                                "in_table": True, "required": False, "options": [], "priority": "POSITIONCODE"})
            company.employee_settings = s
            await db.commit()
    client.portal.call(link)
    data = _xlsx([["שם פרטי", "שם משפחה", "תעודת זהות", "קוד תפקיד"], ["ויפ", "אחד", "901", "כן"], ["ויפ", "שניים", "902", "vip"],
                  ["ויפ", "שלוש", "903", ""]])
    p = client.post(f"{base}/import/preview", headers=h["r"], files={"file": ("v.xlsx", data, "application/octet-stream")}).json()
    mapping = [{"index": col["index"], "target": col["target"]} for col in p["columns"]]
    assert {m["target"] for m in mapping} >= {"cf_vip00001"}, p["columns"]
    r = client.post(f"{base}/import", headers=h["w"], files={"file": ("v.xlsx", data, "application/octet-stream")},
                    data={"options": json.dumps({"mapping": mapping, "mode": "update", "dry_run": False})})
    assert r.status_code == 200, r.text
    emps = {next(w for w in ("אחד", "שניים", "שלוש") if w in e["full_name"]): e
            for e in client.get(f"{base}/?scope=all", headers=h["r"]).json() if any(w in e["full_name"] for w in ("אחד", "שניים", "שלוש"))}
    assert emps["אחד"]["extra_data"]["cf_vip00001"] == "VIP" and emps["שניים"]["extra_data"]["cf_vip00001"] == "VIP"
    assert "cf_vip00001" not in emps["שלוש"]["extra_data"]


def test_import_matches_by_mail_phone_name_and_shows_the_changes(ctx):
    """Owner 2026-10-19: one rule with every source — the e-mail, else a phone, else the name; a matched row shows what
    changes (field by field); a hidden employee («מוסתרים») is not brought back by a file. Merging is refused for two
    different Priority contacts, with the reason."""
    import uuid as _uuid
    from app.models.employee import Employee
    from app.services import employee_links as links
    client, c, h = ctx
    base = f"/api/companies/{c}/employees"

    async def add():
        async with AsyncSessionLocal() as db:
            rows = [Employee(company_id=_uuid.UUID(c), full_name="טלפון בלבד", mobile_phone="050-7654321", position="ישן", extra_data={}),
                    Employee(company_id=_uuid.UUID(c), full_name="מוסתר מהקובץ", email="hidden@x.co.il", extra_data={}),
                    Employee(company_id=_uuid.UUID(c), full_name="קשר א", extra_data={}, priority_key={"custname": "P", "NAME": "א", "FIRM": "1"}),
                    Employee(company_id=_uuid.UUID(c), full_name="קשר ב", extra_data={}, priority_key={"custname": "P", "NAME": "ב", "FIRM": "1"})]
            db.add_all(rows)
            await db.flush()
            await links.hide(db, rows[1], "בדיקה")
            await db.commit()
            return [str(e.id) for e in rows]
    ids = client.portal.call(add)
    s = client.get(f"{base}/settings", headers=h["r"]).json()
    assert s["priority_columns"]["NAME"]["max"] == 37                           # the form / import warn about Priority's limits
    req = next((f["label"] for f in s["fields"] if f.get("required") and f["visible"]), None)
    head = ["שם משפחה", "טלפון נייד", "תפקיד", "מייל"] + ([req] if req and req not in ("שם משפחה", "טלפון נייד", "תפקיד", "מייל") else [])
    pad = ["1"] if len(head) == 5 else []
    data = _xlsx([head, ["אחר לגמרי", "0507654321", "חדש", ""] + pad, ["מוסתר", "", "", "hidden@x.co.il"] + pad])
    p = client.post(f"{base}/import/preview", headers=h["r"], files={"file": ("m.xlsx", data, "application/octet-stream")}).json()
    mapping = [{"index": col["index"], "target": col["target"]} for col in p["columns"]]
    r = client.post(f"{base}/import", headers=h["w"], files={"file": ("m.xlsx", data, "application/octet-stream")},
                    data={"options": json.dumps({"mapping": mapping, "mode": "update", "dry_run": True})}).json()
    by_row = {x["row"]: x for x in r["rows"]}
    phone = by_row[1]
    assert phone["action"] == "suggest" and phone["match"]["by"] == "טלפון" and phone["match"]["name"] == "טלפון בלבד", phone
    assert any(ch["new"] == "חדש" for ch in phone["changes"]) and any(ch["label"] == "שם משפחה" for ch in phone["changes"]), phone
    assert by_row[2]["action"] == "skip" and "מוסתר" in by_row[2]["reason"]
    pv = client.post(f"{base}/merge/preview", headers=h["r"], json={"ids": ids[2:]}).json()
    assert pv["blocked"] and "Priority" in pv["blocked"]
    assert client.post(f"{base}/merge", headers=h["w"], json={"ids": ids[2:], "choices": {}}).status_code == 409
