"""Excel utilities for employee import/export"""
import io
from datetime import datetime
from typing import List, Dict, Any, Optional
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter
import csv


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


