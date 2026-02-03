import pytest
import os
import io
from app.utils.knowledge_utils import export_to_docx, export_to_pdf

def test_export_to_docx_exists():
    """Verify that docx export produces a non-empty buffer"""
    title = "Test Article שלום"
    content = "<h1>שלום עולם</h1><p>זהו מבחן בעברית.</p>"
    buffer = export_to_docx(title, content)
    assert buffer is not None
    assert buffer.getbuffer().nbytes > 0

def test_export_to_pdf_exists():
    """Verify that pdf export produces a non-empty buffer"""
    title = "Test Article שלום"
    content = "<h1>שלום עולם</h1><p>זהו מבחן בעברית.</p>"
    buffer = export_to_pdf(title, content)
    assert buffer is not None
    assert buffer.getbuffer().nbytes > 0

def test_hebrew_detection_integration():
    """Minimal integration check for RTL text processing in exports"""
    # This is more of a smoke test to ensure no crashes with Hebrew text
    title = "Mixed Title (English וגם עברית)"
    content = "<p>Text with <b>bold</b> and <i>italic</i> Hebrew: <b>שלום</b></p>"
    
    docx_buf = export_to_docx(title, content)
    assert docx_buf.getbuffer().nbytes > 1000  # Docx files are usually > 1KB
    
    pdf_buf = export_to_pdf(title, content)
    assert pdf_buf.getbuffer().nbytes > 1000
