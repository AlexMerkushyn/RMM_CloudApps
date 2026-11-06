import io
import re
import os
import requests
import base64
import zipfile
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, Inches
from xhtml2pdf import pisa
from bs4 import BeautifulSoup, NavigableString
from typing import List, Dict
import arabic_reshaper
from bidi.algorithm import get_display
import ipaddress
import socket
from urllib.parse import urlparse


def _uploads_root() -> str:
    return os.path.realpath(os.path.join(os.getcwd(), "data", "uploads"))


def _upload_path(src: str):
    """The file under data/uploads that an article image points to (`/static/<name>`), else None — never a path outside the
    folder (`/static/../..`), never http(s)."""
    if src.startswith(("http:", "https:", "//", "file:")):
        return None
    name = src.split('/static/')[-1] if '/static/' in src else src
    root = _uploads_root()
    path = os.path.realpath(os.path.join(root, name.lstrip('/')))
    return path if path.startswith(root + os.sep) and os.path.isfile(path) else None

def is_safe_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ('http', 'https'): return False
        hostname = parsed.hostname
        if not hostname: return False
        
        # Block literal localhost
        if hostname.lower() in ('localhost', '127.0.0.1', '::1'): return False
        
        # Resolve IP
        ip_addr = socket.gethostbyname(hostname)
        ip = ipaddress.ip_address(ip_addr)
        
        if ip.is_private or ip.is_loopback or ip.is_reserved or ip.is_link_local or ip.is_multicast:
            return False
            
        return True
    except Exception:
        return False

def reshape_hebrew_text(text: str) -> str:
    """Reshape and reorder Hebrew text for environments like xhtml2pdf."""
    if not text or not re.search('[\u0590-\u05FF]', text):
        return text
    # Reshape for ligatures
    reshaped = arabic_reshaper.reshape(text)
    # Apply Bidi algorithm
    return get_display(reshaped)

def export_to_docx(title: str, html_content: str) -> io.BytesIO:
    """
    Export HTML content to a Word Document (.docx) with RTL support.
    """
    doc = Document()
    
    # Add title
    p = doc.add_heading(title, 0)
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT # RTL align
    
    # Use BeautifulSoup to parse HTML and add to docx
    soup = BeautifulSoup(html_content, 'html.parser')
    
    def add_element_to_doc(element, doc):
        try:
            if element.name in ['p', 'div', 'section', 'article'] or (element.name is None and element.strip()):
                text = element.get_text().strip()
                if text:
                    para = doc.add_paragraph(text)
                    para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                    para.paragraph_format.rtl = True
            elif element.name in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
                level = int(element.name[1])
                text = element.get_text().strip()
                h = doc.add_heading(text, level=min(level, 9))
                h.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                h.paragraph_format.rtl = True
            elif element.name == 'ul':
                for li in element.find_all('li', recursive=False):
                    para = doc.add_paragraph(li.get_text().strip(), style='List Bullet')
                    para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                    para.paragraph_format.rtl = True
            elif element.name == 'ol':
                for li in element.find_all('li', recursive=False):
                    para = doc.add_paragraph(li.get_text().strip(), style='List Number')
                    para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                    para.paragraph_format.rtl = True
            elif element.name == 'table':
                rows = element.find_all('tr', recursive=True)
                if not rows: return
                
                max_cols = 0
                for row in rows:
                    max_cols = max(max_cols, len(row.find_all(['td', 'th'], recursive=False)))
                
                if max_cols == 0: return
                table = doc.add_table(rows=len(rows), cols=max_cols)
                table.style = 'Table Grid'
                for i, row in enumerate(rows):
                    cells = row.find_all(['td', 'th'], recursive=False)
                    for j, cell in enumerate(cells):
                        if j < max_cols:
                            table.cell(i, j).text = cell.get_text().strip()
            elif element.name == 'img':
                src = element.get('src')
                if src:
                    img_data = None
                    if src.startswith('data:image'):
                        try:
                            header, encoded = src.split(",", 1)
                            img_data = base64.b64decode(encoded)
                        except: pass
                    elif src.startswith('http'):
                        try:
                            if is_safe_url(src):
                                img_data = requests.get(src, timeout=10).content
                        except: pass
                    else:
                        path = src
                        if '/static/' in src:
                            path = src.split('/static/')[-1]
                        local_path = os.path.join(os.getcwd(), "data", "uploads", path.lstrip('/'))
                        if os.path.exists(local_path):
                            with open(local_path, 'rb') as f:
                                img_data = f.read()
                    
                    if img_data:
                        img_stream = io.BytesIO(img_data)
                        doc.add_picture(img_stream, width=Inches(5.8))
                        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            elif element.name in ['pre', 'code']:
                text = element.get_text().strip()
                if text:
                    para = doc.add_paragraph(text)
                    para.style = 'No Spacing'
                    for run in para.runs:
                        run.font.name = 'Courier New'
                        run.font.size = Pt(9)
                    para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
                    para.paragraph_format.rtl = False
            elif element.name in ['br', 'hr']:
                if element.name == 'hr':
                    doc.add_paragraph("---")
            else:
                if hasattr(element, 'children') and element.name not in ['script', 'style']:
                    for child in element.find_all(recursive=False):
                        add_element_to_doc(child, doc)
        except Exception as el_err:
            print(f"Error processing KB element {element.name}: {el_err}")

    for child in soup.find_all(recursive=False):
        add_element_to_doc(child, doc)

    target = io.BytesIO()
    doc.save(target)
    target.seek(0)
    return target

def export_to_pdf(title: str, html_content: str) -> io.BytesIO:
    """
    Export HTML content to a PDF document with Hebrew support.
    """
    import os

    # Bundled DejaVu Sans (Hebrew + Latin + Cyrillic) so export does not depend on OS fonts.
    # xhtml2pdf only picks up fonts declared via @font-face in the CSS below.
    fonts_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts")
    font_regular = os.path.join(fonts_dir, "DejaVuSans.ttf").replace("\\", "/")
    font_bold = os.path.join(fonts_dir, "DejaVuSans-Bold.ttf").replace("\\", "/")

    soup = BeautifulSoup(html_content, 'html.parser')
    
    def process_node_for_bidi(node):
        if isinstance(node, NavigableString):
            if node.parent and node.parent.name in ['pre', 'code', 'style', 'script']:
                return
            new_text = reshape_hebrew_text(str(node))
            node.replace_with(new_text)
        elif hasattr(node, 'children'):
            for child in list(node.children):
                process_node_for_bidi(child)

    process_node_for_bidi(soup)
    
    # Fix image sources for xhtml2pdf before converting to string
    for img in soup.find_all('img'):
        src = img.get('src')
        if src and not src.startswith('data:'):
            local_path = _upload_path(src)
            if local_path:
                img['src'] = local_path.replace("\\", "/")
            else:
                img.decompose()       # external or unsafe address: the server does not fetch it for the PDF (audit 2026-11-06, L5)

    sanitized_html = str(soup)

    full_html = f"""
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            @font-face {{ font-family: 'HebrewSans'; src: url('{font_regular}'); }}
            @font-face {{ font-family: 'HebrewSans'; src: url('{font_bold}'); font-weight: bold; }}
            body {{
                font-family: 'HebrewSans';
                text-align: right;
            }}
            h1 {{ color: #333; border-bottom: 1px solid #ccc; text-align: right; }}
            .content {{ margin-top: 20px; }}
            table {{ border-collapse: collapse; width: 100%; }}
            th, td {{ border: 1px solid #ccc; padding: 8px; text-align: right; }}
            pre, code {{
                font-family: 'Courier', monospace;
                text-align: left;
                background-color: #f5f5f5;
                padding: 10px;
                display: block;
            }}
            img {{ max-width: 500px; display: block; margin: 10px auto; }}
        </style>
    </head>
    <body>
        <h1 align="right">{reshape_hebrew_text(title)}</h1>
        <div class="content" align="right">
            {sanitized_html}
        </div>
    </body>
    </html>
    """
    
    result = io.BytesIO()
    
    def link_callback(uri, rel):
        # only the portal's own uploads and fonts are read; nothing from the network, nothing outside those folders
        if uri.startswith('data:'):
            return uri
        for root in (_uploads_root(), os.path.realpath(fonts_dir)):
            real = os.path.realpath(uri)
            if real == root or real.startswith(root + os.sep):
                return real
        return _upload_path(uri) or ""

    try:
        pisa_status = pisa.CreatePDF(
            io.BytesIO(full_html.encode("utf-8")),
            dest=result,
            encoding='utf-8',
            link_callback=link_callback
        )
        if pisa_status.err:
            raise Exception(f"Pisa error: {pisa_status.err}")
    except Exception as e:
        raise Exception(f"PDF library crash: {str(e)}")
    
    result.seek(0)
    return result

# Document import lives in app/utils/kb_import.py

def create_batch_export_zip(articles_data: List[Dict]) -> io.BytesIO:
    """
    Create a ZIP file containing exported documents for multiple articles.
    articles_data: List of dicts with {'title': str, 'content': str, 'format': 'word'|'pdf'}
    """
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        for article in articles_data:
            title = article.get('title', 'Article')
            content = article.get('content', '')
            fmt = article.get('format', 'word')
            
            # Clean filename
            safe_title = re.sub(r'[\\/*?:"<>|]', "", title)
            if not safe_title: safe_title = "Article"
            
            if fmt == 'pdf':
                file_data = export_to_pdf(title, content)
                filename = f"{safe_title}.pdf"
            else:
                file_data = export_to_docx(title, content)
                filename = f"{safe_title}.docx"
            
            zf.writestr(f"articles/{filename}", file_data.getvalue())
            
    zip_buffer.seek(0)
    return zip_buffer
