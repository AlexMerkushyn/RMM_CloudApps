import os
from openpyxl import Workbook, load_workbook
from typing import Dict, List, Any
from app.utils.spreadsheet import safe_row

class ExcelService:
    EXPORT_DIR = "data/exports"

    @classmethod
    def ensure_export_dir(cls):
        os.makedirs(cls.EXPORT_DIR, exist_ok=True)

    @classmethod
    def append_to_excel(cls, filename: str, form_data: Dict[str, Any], column_mapping: List[Dict[str, str]]):
        """
        Appends a row to an Excel file based on the provided mapping.
        
        :param filename: Name of the file (e.g., 'requests.xlsx')
        :param form_data: The data submitted in the form
        :param column_mapping: List of mappings, e.g., [{"form_field": "name", "excel_header": "Employee Name"}]
        """
        cls.ensure_export_dir()
        # filename comes from the admin-editable excel_export_config: keep it inside EXPORT_DIR
        safe_name = os.path.basename(filename or "").strip()
        if not safe_name or safe_name in (".", ".."):
            raise ValueError(f"Invalid export filename: {filename!r}")
        if not safe_name.lower().endswith(".xlsx"):
            safe_name += ".xlsx"
        filepath = os.path.join(cls.EXPORT_DIR, safe_name)
        
        # Prepare row data
        headers = [m["excel_header"] for m in column_mapping]
        
        def get_nested_value(data, key):
            """Recursively find a key in a nested dictionary."""
            if key in data:
                return data[key]
            for v in data.values():
                if isinstance(v, dict):
                    res = get_nested_value(v, key)
                    if res is not None:
                        return res
            return None

        row_data = []
        for m in column_mapping:
            field_key = m["form_field"]
            val = get_nested_value(form_data, field_key)
            row_data.append(str(val if val is not None else ""))

        if not os.path.exists(filepath):
            wb = Workbook()
            ws = wb.active
            ws.append(safe_row(headers))
            ws.append(safe_row(row_data))
            wb.save(filepath)
        else:
            try:
                wb = load_workbook(filepath)
                ws = wb.active
                ws.append(safe_row(row_data))
                wb.save(filepath)
            except Exception as e:
                print(f"Error appending to Excel: {e}")
