import os
from openpyxl import Workbook, load_workbook
from typing import Dict, List, Any

class ExcelService:
    EXPORT_DIR = "data/exports"

    @classmethod
    def ensure_export_dir(cls):
        if not os.path.exists(cls.EXPORT_DIR):
            os.makedirs(cls.EXPORT_DIR)

    @classmethod
    def append_to_excel(cls, filename: str, form_data: Dict[str, Any], column_mapping: List[Dict[str, str]]):
        """
        Appends a row to an Excel file based on the provided mapping.
        
        :param filename: Name of the file (e.g., 'requests.xlsx')
        :param form_data: The data submitted in the form
        :param column_mapping: List of mappings, e.g., [{"form_field": "name", "excel_header": "Employee Name"}]
        """
        cls.ensure_export_dir()
        filepath = os.path.join(cls.EXPORT_DIR, filename)
        
        # Prepare row data
        # We need to ensure columns are consistent.
        # Strategy:
        # 1. If file doesn't exist, create it with headers from mapping.
        # 2. If file exists, read headers. If headers match mapping, append. 
        #    If headers are missing some new fields, strictly following mapping might misalign if order changes.
        #    For this MVP, we will rely on the order of 'column_mapping' config.
        #    Ideally, we should map by header name, but that requires reading the header row and finding indices.
        
        # Simpler MVP approach: Always write headers if new. If exists, just append based on mapping order.
        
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
            ws.append(headers)
            ws.append(row_data)
            wb.save(filepath)
        else:
            try:
                wb = load_workbook(filepath)
                ws = wb.active
                # Optional: Verify headers? 
                # existing_headers = [cell.value for cell in ws[1]]
                # ... skipping verification for MVP speed, verify manual alignment.
                
                ws.append(row_data)
                wb.save(filepath)
            except Exception as e:
                print(f"Error appending to Excel: {e}")
                # Fallback or log error
