"""Customer contact import from Excel: file parsing, plan (create/update/skip), execution."""
import io
from datetime import datetime

import pytest
from openpyxl import Workbook

from app.services.mail2priority.contact_import import ImportFileError, execute_row, parse_workbook, plan_rows
from app.services.mail2priority.priority_client import PriorityError

HEADER = ["שם", "סטטוס", "טלפון", "טלפון נייד", "הגדרת תפקיד", "דואר אלקטרוני", "קוד תפקיד",
          "תאור תפקיד", "איש קשר לשרות", "תאריך לידה", "קוד שפה", "סיסמה לאתר", "עמודה לא מוכרת"]


def make_xlsx(rows, header=HEADER) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(header)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


EMPTY_DATE = datetime(1988, 1, 1)


def test_parse_maps_priority_export_columns():
    data = make_xlsx([
        ["אלכס בודק", "פעיל", "054-123456", 501234567, "טכנאי", "alex.tester@example.com", "VIP",
         "VIP", "Y", EMPTY_DATE, 0, "123456", "x"],
        [None] * len(HEADER),                                   # empty row is skipped
        ["נחמה", None, "0549876543", None, None, "nechama@example.co.il", None,
         None, "N", datetime(1990, 5, 1), None, None, None],
    ])
    rows, ignored = parse_workbook(data)
    assert ignored == ["עמודה לא מוכרת"]                        # "תאור תפקיד" is computed, not in the list
    assert [r.row_no for r in rows] == [2, 4]
    first = rows[0].fields
    assert first["NAME"] == "אלכס בודק"
    assert first["CELLPHONE"] == "0501234567"                  # Excel number: leading 0 restored
    assert first["POSITIONCODE"] == "VIP"
    assert first["SERVCALLFLAG"] == "Y"
    assert first["EPIL_SITEPASS"] == "123456"
    assert "BIRTHDATE10" not in first                          # 01/01/1988 means "empty" in Priority
    assert "LANG" not in first                                 # language code 0 means empty
    assert "POSITIONDES2" not in first
    second = rows[1].fields
    assert "SERVCALLFLAG" not in second                        # N changes nothing
    assert second["BIRTHDATE10"].startswith("1990-05-01T00:00:00+03:00")


def test_summary_never_contains_password():
    rows, _ = parse_workbook(make_xlsx([["א", None, None, None, None, None, None, None, None, None, None, "secret", None]]))
    summary = rows[0].summary()
    assert summary["has_password"] is True
    assert "secret" not in str(summary)


def test_name_fallback_and_skip_without_name():
    header = ["שם פרטי", "שם משפחה", "דואר אלקטרוני", "טלפון"]
    rows, _ = parse_workbook(make_xlsx([
        ["דנה", "כהן", None, None],
        [None, None, "moshe@example.co.il", None],
        [None, None, None, "02-1234567"],
    ], header))
    assert rows[0].fields["NAME"] == "דנה כהן"
    assert rows[1].fields["NAME"] == "moshe"
    assert rows[2].action == "skip"


def test_parse_rejects_non_excel():
    with pytest.raises(ImportFileError):
        parse_workbook(b"not an excel file")
    with pytest.raises(ImportFileError):
        parse_workbook(make_xlsx([["a"]], header=["foo", "bar"]))


def _rows(*records):
    header = ["שם", "דואר אלקטרוני", "טלפון"]
    return parse_workbook(make_xlsx([list(r) for r in records], header))[0]


def test_plan_update_create_other_company_and_duplicates():
    rows = _rows(
        ["אלכס", "Alex.Tester@Example.com", "050-1"],       # exists at this customer (different case) → update
        ["אבי", "avi@example.net", None],                    # exists at another customer → create + note
        ["אבי 2", "avi@example.net", None],                  # duplicate in the file → skip
        ["נעמי לוי", None, "02-1234567"],                     # no email, name matches → update
        ["חדש", None, None],                                  # new
    )
    company = [
        {"NAME": "אלכס בודק", "FIRM": "חברה לדוגמה", "EMAIL": "alex.tester@example.com"},
        {"NAME": "נעמי לוי", "FIRM": "חברה לדוגמה", "EMAIL": "naomi@example.co.il"},
    ]
    index = {"avi@example.net": [{"CUSTNAME": "11590", "CUSTDES": "דוגמה נט"}],
             "alex.tester@example.com": [{"CUSTNAME": "11599", "CUSTDES": "לקוח לדוגמה"}]}
    plan_rows(rows, "11599", company, index)

    assert [r.action for r in rows] == ["update", "create", "skip", "update", "create"]
    assert rows[0].key == {"NAME": "אלכס בודק", "FIRM": "חברה לדוגמה"}
    assert rows[0].other_companies == []                     # own customer does not count as "other"
    assert rows[1].other_companies == ["11590 דוגמה נט"]
    assert "שורה 3" in rows[2].message
    assert rows[3].key["NAME"] == "נעמי לוי"


class FakeClient:
    def __init__(self, fail_full=None, fail_core=None):
        self.calls = []
        self.fail_full = fail_full
        self.fail_core = fail_core

    def _maybe_fail(self, fields):
        if len(self.calls) == 1 and self.fail_full:
            raise self.fail_full
        if len(self.calls) == 2 and self.fail_core:
            raise self.fail_core

    def create_company_contact(self, custname, fields):
        self.calls.append(("create", custname, dict(fields)))
        self._maybe_fail(fields)

    def update_company_contact(self, custname, key, fields):
        self.calls.append(("update", custname, key, dict(fields)))
        self._maybe_fail(fields)
        return {**key, **fields, "NAME": key["NAME"]}          # like Priority: NAME is the subform's key and stays

    keeps_name = False

    def rename_contact(self, key, name):
        self.calls.append(("rename", dict(key), name))
        return {**key, "NAME": key["NAME"] if self.keeps_name else name}


def _full_row():
    header = ["שם", "דואר אלקטרוני", "טלפון", "קוד תפקיד", "איש קשר לשרות", "סיסמה לאתר"]
    rows, _ = parse_workbook(make_xlsx([["אלכס", "a@b.co.il", "050-1111111", "XXXX", "Y", "123"]], header))
    return plan_rows(rows, "11599", [], {})[0]


def test_execute_create_ok():
    row, client = _full_row(), FakeClient()
    execute_row(client, "11599", row)
    assert row.status == "ok"
    assert client.calls[0][0] == "create" and client.calls[0][2]["SERVCALLFLAG"] == "Y"


def test_execute_retries_with_core_fields_when_priority_rejects_code_or_flag():
    err = PriorityError("HTTP 400: ללקוח מוגדר איש קשר אחר לשרות", status=400)
    row, client = _full_row(), FakeClient(fail_full=err)
    execute_row(client, "11599", row)
    assert row.status == "partial"
    assert set(client.calls[1][2]) == {"NAME", "EMAIL", "PHONENUM"}
    assert "איש קשר לשרות" in row.message and "123" not in row.message


def test_execute_transient_error_is_not_retried_partially():
    row, client = _full_row(), FakeClient(fail_full=PriorityError("timeout", transient=True))
    execute_row(client, "11599", row)
    assert row.status == "error" and len(client.calls) == 1


def test_execute_update_uses_key():
    rows = _rows(["אלכס", "a@b.co.il", "050-2222222"])
    plan_rows(rows, "11599", [{"NAME": "אלכס ישן", "FIRM": "F", "EMAIL": "a@b.co.il"}], {})
    client = FakeClient()
    execute_row(client, "11599", rows[0])
    # the other columns go to the subform; NAME is its key (Priority answers «200» and keeps the old name, owner's bug
    # 2026-11-23) — a new name goes through PHONEBOOK
    assert client.calls == [("update", "11599", {"NAME": "אלכס ישן", "FIRM": "F"}, {"EMAIL": "a@b.co.il", "PHONENUM": "050-2222222"}),
                            ("rename", {"NAME": "אלכס ישן", "FIRM": "F"}, "אלכס")]
    assert rows[0].status == "ok" and rows[0].message == "עודכן"


def test_execute_update_reports_a_name_priority_did_not_keep():
    rows = _rows(["אלכס חדש", "a@b.co.il", "050-2222222"])
    plan_rows(rows, "11599", [{"NAME": "אלכס ישן", "FIRM": "F", "EMAIL": "a@b.co.il"}], {})
    client = FakeClient()
    client.keeps_name = True
    execute_row(client, "11599", rows[0])
    assert rows[0].status == "partial" and "השם לא שונה ב-Priority" in rows[0].message and "אלכס ישן" in rows[0].message


def test_execute_update_same_name_is_not_renamed():
    rows = _rows(["אלכס  ישן", "a@b.co.il", "050-2222222"])
    plan_rows(rows, "11599", [{"NAME": "אלכס ישן", "FIRM": "F", "EMAIL": "a@b.co.il"}], {})
    client = FakeClient()
    execute_row(client, "11599", rows[0])
    assert [c[0] for c in client.calls] == ["update"] and rows[0].status == "ok"


def test_contact_key_literal():
    from app.services.mail2priority.priority_client import PriorityAPIClient
    key = PriorityAPIClient._contact_key("11599", {"NAME": "או'רי", "FIRM": 12})
    assert key == "CUSTOMERS('11599')/CUSTPERSONNEL_SUBFORM(NAME='או''רי',FIRM=12)"
