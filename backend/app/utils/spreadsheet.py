"""Cells written to CSV / XLSX exports (security audit 2026-11-06, M3).

Names, labels and notes come from outside (Microsoft 365, Acronis, files the staff uploaded): a value that starts with = + - @ (or a
tab / CR) is a formula for Excel — `=HYPERLINK(...)` in a company name would run on whoever opens the file. Such text gets a leading
apostrophe. Plain numbers and phone numbers («+972…», «-5») are left as they are.
"""
import re
from typing import Any, Iterable

_DANGER = ("=", "+", "-", "@", "\t", "\r")
_NUMBERISH = re.compile(r"^[+-][\d\s().,-]*$")


def safe_cell(v: Any) -> Any:
    if isinstance(v, str) and v.startswith(_DANGER) and not (v[0] in "+-" and _NUMBERISH.match(v)):
        return "'" + v
    return v


def safe_row(row: Iterable[Any]) -> list:
    return [safe_cell(v) for v in row]


def safe_rows(rows: Iterable[Iterable[Any]]) -> list:
    return [safe_row(r) for r in rows]
