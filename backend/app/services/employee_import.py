"""
Reading employee spreadsheets for the import wizard (routers/employees.py, docs/PROJECT_STATE.md §5.3).

- .xlsx / .xlsm through openpyxl; .xls / .ods converted to .xlsx with LibreOffice (kb_import); .csv (UTF-8 or
  Windows-1255, delimiter sniffed).
- The header row is found automatically (the first of the top rows with two or more text cells) and can be
  overridden; empty header cells keep their column (they used to shift every later column).
- Numbers formatted with leading zeros in Excel (ID numbers "015411622" shown as 000000000) get them back.
"""
import csv
import io
import re
from typing import Any, Dict, List, Optional

from app.utils import kb_import

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLUMNS = 80
HEADER_SCAN = 10


class SpreadsheetError(ValueError):
    """The file cannot be read as a table (Hebrew text)."""


def _pad_zeros(value: Any, number_format: Optional[str]) -> Any:
    """Excel number formats like 000000000 keep leading zeros on screen only: restore them."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and number_format:
        fmt = number_format.split(";")[0]
        if re.fullmatch(r"0{2,}", fmt) and float(value).is_integer():
            return str(int(value)).zfill(len(fmt))
    return value


def _xlsx_sheets(data: bytes) -> Dict[str, List[List[Any]]]:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise SpreadsheetError("הקובץ אינו קובץ Excel תקין") from exc
    sheets: Dict[str, List[List[Any]]] = {}
    try:
        for ws in wb.worksheets:
            rows: List[List[Any]] = []
            for row in ws.iter_rows():
                values = [_pad_zeros(c.value, getattr(c, "number_format", None)) for c in row[:MAX_COLUMNS]]
                rows.append(values)
                if len(rows) > MAX_ROWS + HEADER_SCAN:
                    break
            while rows and not any(v not in (None, "") for v in rows[-1]):
                rows.pop()
            sheets[ws.title] = rows
    finally:
        wb.close()
    return sheets


def _csv_sheet(data: bytes) -> Dict[str, List[List[Any]]]:
    text = kb_import.decode_text(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = [r[:MAX_COLUMNS] for r in csv.reader(io.StringIO(text), dialect)]
    return {"CSV": rows[: MAX_ROWS + HEADER_SCAN]}


def read_sheets(filename: str, data: bytes) -> Dict[str, List[List[Any]]]:
    if len(data) > MAX_BYTES:
        raise SpreadsheetError("הקובץ גדול מ-10MB")
    ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    if ext in ("xlsx", "xlsm"):
        sheets = _xlsx_sheets(data)
    elif ext in ("xls", "ods"):
        try:
            sheets = _xlsx_sheets(kb_import.convert_with_libreoffice(data, ext, "xlsx"))
        except SpreadsheetError:
            raise
        except Exception as exc:
            raise SpreadsheetError("לא ניתן להמיר את הקובץ (‎.xls) — שמרו אותו כ-‎.xlsx ונסו שוב") from exc
    elif ext == "csv":
        sheets = _csv_sheet(data)
    else:
        raise SpreadsheetError("סוג הקובץ לא נתמך — Excel (‎.xlsx, ‎.xls) או CSV")
    if not any(sheets.values()):
        raise SpreadsheetError("הקובץ ריק")
    return sheets


def detect_header_row(rows: List[List[Any]]) -> int:
    """0-based index of the header row: the first of the top rows with at least two text cells."""
    for i, row in enumerate(rows[:HEADER_SCAN]):
        texts = [v for v in row if isinstance(v, str) and v.strip()]
        if len(texts) >= 2:
            return i
    return next((i for i, row in enumerate(rows) if any(v not in (None, "") for v in row)), 0)


def table(rows: List[List[Any]], header_row: int) -> tuple[List[str], List[List[Any]]]:
    """Headers (one per column, empty kept) and the data rows below the header row (empty rows dropped)."""
    if header_row >= len(rows):
        raise SpreadsheetError("שורת הכותרות מחוץ לטבלה")
    width = max((len(r) for r in rows[header_row:]), default=0)
    headers = [str(v).strip() if v is not None else "" for v in rows[header_row]] + [""] * width
    headers = headers[:width]
    data = []
    for r in rows[header_row + 1:]:
        if any(v not in (None, "") and str(v).strip() for v in r):
            data.append(list(r) + [None] * (width - len(r)))
    if len(data) > MAX_ROWS:
        raise SpreadsheetError(f"יותר מ-{MAX_ROWS} שורות — פצלו את הקובץ")
    # trailing columns that are empty everywhere
    while headers and not headers[-1] and not any(row[len(headers) - 1] not in (None, "") for row in data):
        headers.pop()
        data = [row[:len(headers)] for row in data]
    return headers, data
