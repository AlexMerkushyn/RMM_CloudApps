"""Excel utilities for employee import/export"""
import io
from datetime import datetime
from typing import List, Dict, Any, Optional
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter
import csv


def parse_employee_excel(file_content: bytes, custom_fields: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """
    Parse Excel file to list of employee dictionaries
    
    Args:
        file_content: Excel file bytes
        custom_fields: List of custom field keys expected in the excel
        
    Returns:
        List of employee dictionaries ready for database insertion
    """
    workbook = openpyxl.load_workbook(io.BytesIO(file_content))
    sheet = workbook.active
    
    # Read headers from first row
    headers = []
    for cell in sheet[1]:
        if cell.value:
            headers.append(str(cell.value).strip())
    
    if not headers:
        raise ValueError("Excel file has no headers")
    
    # Map common header variations to standard fields
    header_mapping = {
        'full_name': ['שם מלא', 'name', 'full name', 'full_name', 'שם'],
        'email': ['אימייל', 'email', 'דואר אלקטרוני', 'מייל'],
        'work_phone': ['טלפון עבודה', 'work phone', 'work_phone', 'phone', 'טלפון'],
        'mobile_phone': ['טלפון נייד', 'mobile', 'mobile phone', 'mobile_phone', 'נייד', 'סלולרי'],
        'position': ['תפקיד', 'position', 'משרה', 'role'],
        'username': ['שם משתמש', 'username', 'user'],
    }
    
    employees = []
    
    # Process each row (skip header row)
    for row_idx, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if not any(row):  # Skip empty rows
            continue
            
        employee = {
            'extra_data': {}
        }
        
        # Map each cell to appropriate field
        for col_idx, value in enumerate(row):
            if col_idx >= len(headers) or value is None:
                continue
                
            header = headers[col_idx].lower().strip()
            
            # Try to match to standard field
            matched = False
            for field, variations in header_mapping.items():
                if header in [v.lower() for v in variations]:
                    employee[field] = str(value).strip() if value else None
                    matched = True
                    break
            
            # If not a standard field, add to extra_data
            if not matched and custom_fields:
                # Use original header as key for custom field
                employee['extra_data'][headers[col_idx]] = str(value).strip() if value else None
        
        # Only add if at least one field is populated
        if any(v for k, v in employee.items() if k != 'extra_data') or employee.get('extra_data'):
            employees.append(employee)
    
    return employees


def parse_domain_excel(file_content: bytes) -> List[str]:
    """
    Parse Excel file to a list of domain URLs
    
    Args:
        file_content: Excel file bytes
        
    Returns:
        List of unique domain URLs
    """
    workbook = openpyxl.load_workbook(io.BytesIO(file_content))
    sheet = workbook.active
    
    # Read headers from first row
    # keep empty cells so that indexes match the columns
    headers = [str(cell.value).strip().lower() if cell.value is not None else "" for cell in sheet[1]]

    if not any(headers):
        # Fallback: if no headers, just take first column of all rows
        urls = []
        for row in sheet.iter_rows(min_row=1, values_only=True):
            if row[0]:
                urls.append(str(row[0]).strip())
        return list(set(urls))
    
    # Map domain-related header variations
    domain_variations = ['url', 'domain', 'address', 'דומיין', 'כתובת', 'כתובת אתר']
    
    # Find matching column index
    url_col_idx = -1
    for idx, header in enumerate(headers):
        if any(v in header for v in domain_variations):
            url_col_idx = idx
            break
            
    first_row = 2
    if url_col_idx == -1:
        # No header matches: the first row is data (it used to be skipped), first column
        url_col_idx = 0
        first_row = 1

    urls = []
    for row in sheet.iter_rows(min_row=first_row, values_only=True):
        if len(row) > url_col_idx and row[url_col_idx]:
            url = str(row[url_col_idx]).strip()
            # Basic cleanup: remove http(s):// and trailing slashes
            url = url.replace("https://", "").replace("http://", "").split('/')[0]
            if url:
                urls.append(url)
                
    return list(set(urls))


def parse_company_excel(file_content: bytes) -> List[Dict[str, Any]]:
    """
    Parse Excel file to a list of company dictionaries
    
    Args:
        file_content: Excel file bytes
        
    Returns:
        List of company dictionaries ready for database insertion
    """
    workbook = openpyxl.load_workbook(io.BytesIO(file_content))
    sheet = workbook.active
    
    # Read headers from first row
    headers = []
    for cell in sheet[1]:
        if cell.value:
            headers.append(str(cell.value).strip())
    
    if not headers:
        raise ValueError("Excel file has no headers")
    
    # Map common header variations to standard fields
    header_mapping = {
        'name': ['שם חברה', 'שם', 'name', 'company_name', 'company name', 'שם ארגון', 'ארגון'],
        'slug': ['מזהה', 'סלאג', 'slug', 'identifier', 'id', 'מזהה (slug)', 'company slug'],
    }
    
    companies = []
    
    # Process each row (skip header row)
    for row in sheet.iter_rows(min_row=2, values_only=True):
        if not any(row):  # Skip empty rows
            continue
            
        company = {
            'is_active': True,
            'employee_settings': {},
            'portfolio_data': {}
        }
        
        # Map each cell to appropriate field
        for col_idx, value in enumerate(row):
            if col_idx >= len(headers) or value is None:
                continue
                
            header = headers[col_idx].lower().strip()
            
            # Try to match to standard field
            for field, variations in header_mapping.items():
                match_found = False
                for v in variations:
                    if v.lower() in header or header in v.lower():
                        match_found = True
                        break
                if match_found:
                    company[field] = str(value).strip() if value else None
                    break
        
        # Only add if name and slug are present
        if company.get('name') and company.get('slug'):
            companies.append(company)
            
    return companies


def generate_employee_excel(employees: List[Dict[str, Any]], 
                            custom_fields: Optional[List[str]] = None,
                            labels: Optional[Dict[str, str]] = None) -> bytes:
    """
    Generate Excel file from employee list
    
    Args:
        employees: List of employee dictionaries
        custom_fields: List of custom field keys to include
        labels: Dictionary mapping field keys to display labels
        
    Returns:
        Excel file as bytes
    """
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Employees"
    
    # Define standard columns
    standard_columns = ['full_name', 'email', 'work_phone', 'mobile_phone', 'position', 'username']
    
    # Define headers
    headers = []
    for col in standard_columns:
        label = labels.get(col, col) if labels else col
        headers.append(label)
    
    # Add custom field headers
    if custom_fields:
        for field in custom_fields:
            label = labels.get(field, field) if labels else field
            headers.append(label)
    
    # Add terminated_date header
    headers.append("תאריך פיטורין")
    
    # Write headers with styling
    for col_idx, header in enumerate(headers, start=1):
        cell = sheet.cell(row=1, column=col_idx, value=header)
        cell.font = Font(bold=True, size=12)
        cell.fill = PatternFill(start_color="CCE5FF", end_color="CCE5FF", fill_type="solid")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    
    # Write employee data
    for row_idx, employee in enumerate(employees, start=2):
        col_idx = 1
        
        # Write standard fields
        for field in standard_columns:
            value = employee.get(field, '')
            sheet.cell(row=row_idx, column=col_idx, value=value)
            col_idx += 1
        
        # Write custom fields
        if custom_fields:
            extra_data = employee.get('extra_data', {})
            for field in custom_fields:
                value = extra_data.get(field, '')
                sheet.cell(row=row_idx, column=col_idx, value=value)
                col_idx += 1
        
        # Write terminated_date
        terminated_date = employee.get('terminated_date')
        if terminated_date:
            # Format date if it's a datetime object
            if isinstance(terminated_date, datetime):
                value = terminated_date.strftime('%Y-%m-%d')
            else:
                value = terminated_date
            sheet.cell(row=row_idx, column=col_idx, value=value)
            # Highlight terminated row
            for c in range(1, col_idx + 1):
                cell = sheet.cell(row=row_idx, column=c)
                cell.fill = PatternFill(start_color="FFE5E5", end_color="FFE5E5", fill_type="solid")
    
    # Auto-adjust column widths
    for col_idx in range(1, len(headers) + 1):
        column_letter = get_column_letter(col_idx)
        max_length = 0
        for row in sheet[column_letter]:
            if row.value:
                max_length = max(max_length, len(str(row.value)))
        sheet.column_dimensions[column_letter].width = min(max_length + 2, 50)
    
    # Save to bytes
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return output.read()


def generate_employee_csv(employees: List[Dict[str, Any]], 
                          custom_fields: Optional[List[str]] = None,
                          labels: Optional[Dict[str, str]] = None) -> str:
    """
    Generate CSV from employee list
    
    Args:
        employees: List of employee dictionaries
        custom_fields: List of custom field keys to include
        labels: Dictionary mapping field keys to display labels
        
    Returns:
        CSV content as string
    """
    output = io.StringIO()
    
    # Define standard columns
    standard_columns = ['full_name', 'email', 'work_phone', 'mobile_phone', 'position', 'username']
    
    # Define headers
    headers = []
    for col in standard_columns:
        label = labels.get(col, col) if labels else col
        headers.append(label)
    
    # Add custom field headers
    if custom_fields:
        for field in custom_fields:
            label = labels.get(field, field) if labels else field
            headers.append(label)
    
    # Add terminated_date header
    headers.append("תאריך פיטורין")
    
    writer = csv.writer(output)
    writer.writerow(headers)
    
    # Write employee data
    for employee in employees:
        row = []
        
        # Write standard fields
        for field in standard_columns:
            value = employee.get(field, '')
            row.append(value if value else '')
        
        # Write custom fields
        if custom_fields:
            extra_data = employee.get('extra_data', {})
            for field in custom_fields:
                value = extra_data.get(field, '')
                row.append(value if value else '')
        
        # Write terminated_date
        terminated_date = employee.get('terminated_date')
        if terminated_date:
            if isinstance(terminated_date, datetime):
                value = terminated_date.strftime('%Y-%m-%d')
            else:
                value = terminated_date
            row.append(value)
        else:
            row.append('')
        
        writer.writerow(row)
    
    return output.getvalue()
