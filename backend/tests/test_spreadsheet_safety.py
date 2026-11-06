"""Exports never carry formulas from outside data (security audit 2026-11-06, M3)."""
import csv
import io

import openpyxl

from app.utils.spreadsheet import safe_cell, safe_row


def test_formula_like_text_is_neutralised_but_numbers_and_phones_stay():
    for bad in ('=HYPERLINK("http://evil","x")', "@SUM(A1)", "+cmd|' /C calc'!A0", "-2+3+cmd", "\t=1", "\r=1"):
        assert safe_cell(bad).startswith("'"), bad
    for ok in ("+972501234567", "-5", "-", "050-123 4567", "שלום", "", None, 7, 3.5, "a=b"):
        assert safe_cell(ok) == ok, ok
    assert safe_row(["=1", 2]) == ["'=1", 2]


def test_report_exports_do_not_write_formulas():
    from app.services.acronis import reports as ar
    from app.services.m365 import reports as mr
    evil = '=HYPERLINK("http://evil","x")'
    rep = {"title": "t", "key": "x", "count": 1, "columns": [{"key": "c", "label": "c", "kind": "text"}], "rows": [{"c": evil}], "totals": {}}
    data = mr.to_csv(rep).decode("utf-8-sig")
    assert list(csv.reader(io.StringIO(data)))[1][0] == "'" + evil
    ws = openpyxl.load_workbook(io.BytesIO(mr.to_xlsx(rep, "s"))).active
    cells = [c for row in ws.iter_rows() for c in row if c.value is not None]
    assert not any(c.data_type == "f" for c in cells)
    assert any(c.value == "'" + evil for c in cells)
