import io
import re
import os
import requests
import base64
import mammoth
import zipfile
import uuid
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, Inches
from xhtml2pdf import pisa
from pypdf import PdfReader
from bs4 import BeautifulSoup, NavigableString
from typing import Tuple, Optional, List, Dict
import arabic_reshaper
import openpyxl
from bidi.algorithm import get_display
import ipaddress
import socket
from urllib.parse import urlparse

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
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    
    font_path = os.path.normpath("C:/Windows/Fonts/arial.ttf")
    if not os.path.exists(font_path):
        font_path = os.path.normpath("C:/Windows/Fonts/times.ttf")

    try:
        pdfmetrics.registerFont(TTFont('Arial', font_path))
    except: pass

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
        if src and not src.startswith('data:') and not src.startswith('http'):
            path = src
            if '/static/' in src:
                path = src.split('/static/')[-1]
            local_path = os.path.join(os.getcwd(), "data", "uploads", path.lstrip('/'))
            if os.path.exists(local_path):
                img['src'] = local_path.replace("\\", "/")

    sanitized_html = str(soup)

    full_html = f"""
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{
                font-family: 'Arial', sans-serif;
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
        if os.path.exists(uri): return uri
        if '/static/' in uri:
            path = uri.split('/static/')[-1]
            return os.path.join(os.getcwd(), "data", "uploads", path.lstrip('/'))
        return uri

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

def import_from_docx(file_bytes: bytes, upload_dir: str = "data/uploads") -> Tuple[str, str, int]:
    """
    Import a Word Document, convert to HTML, and extract images.
    Returns: (suggested_title, html_content, image_count)
    """
    images_extracted = 0
    
    def convert_image(image):
        nonlocal images_extracted
        with image.open() as image_bytes:
            ext = image.content_type.split("/")[-1]
            if ext == 'jpeg': ext = 'jpg'
            filename = f"imported_{uuid.uuid4().hex}.{ext}"
            
            if not os.path.exists(upload_dir):
                os.makedirs(upload_dir, exist_ok=True)
                
            filepath = os.path.join(upload_dir, filename)
            with open(filepath, "wb") as f:
                f.write(image_bytes.read())
            
            images_extracted += 1
            return {
                "src": f"/static/{filename}"
            }

    result = mammoth.convert_to_html(
        io.BytesIO(file_bytes),
        convert_image=mammoth.images.img_element(convert_image)
    )
    html = result.value
    suggested_title = "Imported Article"
    
    # Try to extract title from first heading
    try:
        soup = BeautifulSoup(html, 'html.parser')
        first_h = soup.find(['h1', 'h2'])
        if first_h:
            suggested_title = first_h.get_text().strip()
    except: pass
    
    return suggested_title, html, images_extracted

def import_from_pdf(file_bytes: bytes, upload_dir: str = "data/uploads") -> Tuple[str, str, int]:
    """Extract text and images from a PDF file and wrap in basic HTML."""
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        html_parts = []
        images_extracted = 0
        
        if not os.path.exists(upload_dir):
            os.makedirs(upload_dir, exist_ok=True)

        for page_idx, page in enumerate(reader.pages):
            # Extract text
            t = page.extract_text()
            if t:
                # Basic RTL detection for PDF lines
                lines = t.split("\n")
                for line in lines:
                    if line.strip():
                        if re.search('[\u0590-\u05FF]', line):
                            html_parts.append(f'<p dir="rtl" style="text-align: right;">{line.strip()}</p>')
                        else:
                            html_parts.append(f'<p>{line.strip()}</p>')
            
            # Extract images
            for img_idx, image in enumerate(page.images):
                try:
                    ext = image.name.split('.')[-1] if '.' in image.name else 'png'
                    if ext.lower() not in ['jpg', 'jpeg', 'png', 'gif']: ext = 'png'
                    
                    filename = f"imported_pdf_{uuid.uuid4().hex}_{page_idx}_{img_idx}.{ext}"
                    filepath = os.path.join(upload_dir, filename)
                    
                    with open(filepath, "wb") as f:
                        f.write(image.data)
                    
                    images_extracted += 1
                    html_parts.append(f'<div style="text-align:center; margin:10px 0;"><img src="/static/{filename}" style="max-width:100%; border-radius:8px;" /></div>')
                except Exception as img_err:
                    print(f"Error extracting image from PDF page {page_idx}: {img_err}")
                            
        html = "".join(html_parts)
        return "Imported PDF Article", html, images_extracted
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise Exception(f"PDF Parsing error: {str(e)}")

def import_from_txt(file_bytes: bytes) -> Tuple[str, str, int]:
    """Import a plain text file and wrap in basic HTML."""
    try:
        content = file_bytes.decode('utf-8', errors='replace')
        # Basic conversion: replace newlines with <p> tags
        lines = content.split('\n')
        html_parts = []
        for line in lines:
            if line.strip():
                if re.search('[\u0590-\u05FF]', line):
                    html_parts.append(f'<p dir="rtl" style="text-align: right;">{line.strip()}</p>')
                else:
                    html_parts.append(f'<p>{line.strip()}</p>')
        
        return "Imported Text Article", "".join(html_parts), 0
    except Exception as e:
        raise Exception(f"Text parsing failed: {str(e)}")

def import_from_excel(file_bytes: bytes) -> Tuple[str, str, int]:
    """
    Import an Excel file as a single article with an HTML table.
    """
    try:
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
        sheet = wb.active
        
        html_table = '<div class="table-container"><table style="border-collapse: collapse; width: 100%;" border="1">'
        
        for row in sheet.iter_rows(values_only=True):
            if not any(row): continue # Skip empty rows
            html_table += '<tr>'
            for cell in row:
                val = str(cell) if cell is not None else ""
                # Basic RTL detection for cells
                dir_attr = 'dir="rtl" style="text-align: right; border: 1px solid #ccc; padding: 8px;"' if re.search('[\u0590-\u05FF]', val) else 'style="border: 1px solid #ccc; padding: 8px;"'
                html_table += f'<td {dir_attr}>{val}</td>'
            html_table += '</tr>'
        
        html_table += '</table></div>'
        
        return "Imported Excel Table", html_table, 0
    except Exception as e:
        raise Exception(f"Excel parsing failed: {str(e)}")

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
