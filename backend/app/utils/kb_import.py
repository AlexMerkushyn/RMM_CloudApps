"""
Knowledge-base document import: turns uploaded files into clean, semantic article HTML.

Supported: .docx (mammoth), .doc/.odt/.rtf (LibreOffice -> docx), .pdf (pdfplumber layout
reconstruction, see kb_pdf.py), .txt, .html/.htm, .xlsx, .xls/.ods (LibreOffice -> xlsx), .csv.

Output HTML carries no per-block `dir` attributes on purpose: the article renderer and the
editor detect direction per paragraph, so Hebrew, English and mixed lines all display correctly.
The caller must still pass the result through kb_html.prepare_article_html().
"""
import csv
import datetime as dt
import html
import io
import os
import threading
import re
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from typing import List, Optional

import bleach
import mammoth
from bs4 import BeautifulSoup

MAX_IMPORT_BYTES = 50 * 1024 * 1024
MAX_SHEET_ROWS = 5000

HEBREW_RE = re.compile(r'[\u0590-\u05ff\ufb1d-\ufb4f]')


class ImportFailed(Exception):
    """Import error with a user-facing (Hebrew) message."""


@dataclass
class ImportResult:
    title: str
    html: str
    images: int = 0
    warnings: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

EXTENSIONS = {
    'docx': 'docx', 'doc': 'office_doc', 'odt': 'office_doc', 'rtf': 'office_doc',
    'pdf': 'pdf',
    'txt': 'txt', 'md': 'txt', 'log': 'txt',
    'html': 'html', 'htm': 'html',
    'xlsx': 'xlsx', 'xlsm': 'xlsx', 'xls': 'office_sheet', 'ods': 'office_sheet',
    'csv': 'csv',
}
# Legacy ?format= values sent by older clients
LEGACY_FORMATS = {'word': 'docx', 'pdf': 'pdf', 'txt': 'txt', 'excel': 'xlsx'}

GENERIC_TITLES = {'document', 'untitled', 'new document', 'מסמך', 'מסמך חדש', 'ללא שם', 'doc', 'file'}


MAX_UNZIPPED_BYTES = 250 * 1024 * 1024
MAX_ZIP_ENTRIES = 5000


def _check_zip_bomb(data: bytes) -> None:
    """docx / xlsx are zip files: refuse one that expands to an absurd size before any library inflates it (audit 2026-11-06)."""
    import zipfile
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            total = sum(i.file_size for i in infos)
    except zipfile.BadZipFile:
        return          # the importer reports a damaged file in its own words
    if len(infos) > MAX_ZIP_ENTRIES or total > MAX_UNZIPPED_BYTES or (len(data) and total / len(data) > 200):
        raise ImportFailed("הקובץ נראה חשוד (דחיסה חריגה) — לא יובא")


# Heavy imports (PDF layout + OCR, LibreOffice) run a few at a time: one person uploading a pile of big files must not
# starve the API (security audit 2026-11-06, 2-M2). The others wait up to IMPORT_WAIT_S, then get a clear refusal.
MAX_CONCURRENT_IMPORTS = 2
IMPORT_WAIT_S = 60
_import_slots = threading.BoundedSemaphore(MAX_CONCURRENT_IMPORTS)


def import_document(filename: str, data: bytes, upload_dir: str, fmt_hint: Optional[str] = None) -> ImportResult:
    if not _import_slots.acquire(timeout=IMPORT_WAIT_S):
        raise ImportFailed("מערכת הייבוא עסוקה בקבצים אחרים — נסו שוב בעוד דקה")
    try:
        return _import_document(filename, data, upload_dir, fmt_hint)
    finally:
        _import_slots.release()


def _import_document(filename: str, data: bytes, upload_dir: str, fmt_hint: Optional[str] = None) -> ImportResult:
    if len(data) > MAX_IMPORT_BYTES:
        raise ImportFailed("הקובץ גדול מדי לייבוא (מקסימום 50MB)")
    if not data:
        raise ImportFailed("הקובץ ריק")

    ext = os.path.splitext(filename or '')[1].lower().lstrip('.')
    kind = EXTENSIONS.get(ext)
    if kind is None and fmt_hint in LEGACY_FORMATS:
        kind = LEGACY_FORMATS[fmt_hint]
    if kind is None:
        raise ImportFailed(f"פורמט קובץ לא נתמך: .{ext or '?'}")

    if kind in ('docx', 'xlsx'):
        _check_zip_bomb(data)
    if kind == 'docx':
        result = import_docx(data, upload_dir)
    elif kind == 'office_doc':
        result = import_docx(convert_with_libreoffice(data, ext, 'docx'), upload_dir)
    elif kind == 'pdf':
        from app.utils.kb_pdf import import_pdf  # lazy: kb_pdf imports helpers from this module
        result = import_pdf(data, upload_dir)
    elif kind == 'txt':
        result = import_txt(data)
    elif kind == 'html':
        result = import_html(data)
    elif kind == 'xlsx':
        result = import_xlsx(data)
    elif kind == 'office_sheet':
        result = import_xlsx(convert_with_libreoffice(data, ext, 'xlsx'))
    else:
        result = import_csv(data)

    result.title = _choose_title(filename, result)
    result.html = _drop_leading_title_heading(result.html, result.title)
    if not BeautifulSoup(result.html, 'html.parser').get_text(strip=True) and result.images == 0:
        raise ImportFailed("לא נמצא תוכן לייבוא בקובץ")
    return result


def _choose_title(filename: str, result: ImportResult) -> str:
    stem = os.path.splitext(os.path.basename(filename or ''))[0].strip()
    stem = re.sub(r'\s+', ' ', stem.replace('_', ' ')).strip()
    if stem and stem.lower() not in GENERIC_TITLES and not re.fullmatch(r'[\d\s\-_.()]+', stem):
        return stem[:255]
    return (result.title or stem or "מאמר מיובא")[:255]


def _norm_text(s: str) -> str:
    return re.sub(r'\s+', ' ', s or '').strip().lower()


def _drop_leading_title_heading(html_str: str, title: str) -> str:
    """The article title is displayed above the body; don't repeat it as the first heading."""
    soup = BeautifulSoup(html_str, 'html.parser')
    first = next((el for el in soup.children if getattr(el, 'name', None)), None)
    if first is not None and first.name in ('h1', 'h2') and _norm_text(first.get_text()) == _norm_text(title):
        first.decompose()
        return str(soup)
    return html_str


def has_hebrew(text: str) -> bool:
    return bool(HEBREW_RE.search(text or ''))


def decode_text(data: bytes) -> str:
    """UTF-8/UTF-16 with BOM, UTF-8, then Windows-1255 (common for Hebrew files), then Latin-1."""
    if data.startswith(b'\xef\xbb\xbf'):
        return data[3:].decode('utf-8', errors='replace')
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16', errors='replace')
    for enc in ('utf-8', 'cp1255'):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode('latin-1', errors='replace')


def _save_image_bytes(data: bytes, ext: str, upload_dir: str, prefix: str = 'imported') -> str:
    os.makedirs(upload_dir, exist_ok=True)
    filename = f"{prefix}_{uuid.uuid4().hex}.{ext}"
    with open(os.path.join(upload_dir, filename), 'wb') as f:
        f.write(data)
    return f"/static/{filename}"


# ---------------------------------------------------------------------------
# LibreOffice conversion (.doc/.odt/.rtf/.xls/.ods)
# ---------------------------------------------------------------------------

def convert_with_libreoffice(data: bytes, src_ext: str, target_ext: str) -> bytes:
    soffice = shutil.which('soffice') or shutil.which('libreoffice')
    if not soffice:
        raise ImportFailed(f"ייבוא קבצי .{src_ext} דורש התקנת LibreOffice בשרת. שמרו את הקובץ כ-.{target_ext} ונסו שוב.")
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, f"input.{src_ext}")
        with open(src, 'wb') as f:
            f.write(data)
        # Private profile dir: a running LibreOffice instance would otherwise lock the default profile
        cmd = [soffice, f"-env:UserInstallation=file://{tmp}/lo_profile", '--headless',
               '--convert-to', target_ext, '--outdir', tmp, src]
        try:
            subprocess.run(cmd, capture_output=True, timeout=120, check=False)
        except subprocess.TimeoutExpired:
            raise ImportFailed("המרת הקובץ נכשלה (חריגת זמן)")
        out = os.path.join(tmp, f"input.{target_ext}")
        if not os.path.exists(out):
            raise ImportFailed(f"המרת קובץ .{src_ext} נכשלה")
        with open(out, 'rb') as f:
            return f.read()


# ---------------------------------------------------------------------------
# DOCX
# ---------------------------------------------------------------------------

MONO_FONT_RE = re.compile(r'mono|courier|consol|menlo|cascadia|code|lucida console|fixedsys|source code', re.I)
CODE_STYLE_RE = re.compile(r'code|html preformatted|preformatted|source', re.I)
KB_CODE_STYLE = 'KB Code Block'

DOCX_STYLE_MAP = f"""
p[style-name='{KB_CODE_STYLE}'] => pre:separator('\\n')
p[style-name='Title'] => h1:fresh
p[style-name='Subtitle'] => h2:fresh
p[style-name='Quote'] => blockquote:fresh
p[style-name='Intense Quote'] => blockquote:fresh
p[style-name='כותרת'] => h1:fresh
p[style-name='כותרת 1'] => h1:fresh
p[style-name='כותרת 2'] => h2:fresh
p[style-name='כותרת 3'] => h3:fresh
p[style-name='כותרת 4'] => h4:fresh
r[style-name='Code'] => code
r[style-name='HTML Code'] => code
r[style-name='Strong'] => strong
r[style-name='Emphasis'] => em
"""


def _run_font(run) -> str:
    name = run.font.name or ''
    rpr = run._r.rPr
    if not name and rpr is not None and rpr.rFonts is not None:
        from docx.oxml.ns import qn
        name = rpr.rFonts.get(qn('w:ascii')) or rpr.rFonts.get(qn('w:hAnsi')) or ''
    return name


def _mark_code_paragraphs(data: bytes) -> bytes:
    """Give monospace-only paragraphs a dedicated style so mammoth turns them into <pre>."""
    try:
        from docx import Document
        from docx.enum.style import WD_STYLE_TYPE
        doc = Document(io.BytesIO(data))
    except Exception:
        return data

    def paragraphs():
        yield from doc.paragraphs
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    yield from cell.paragraphs

    code_style = None
    changed = False
    for p in paragraphs():
        text_runs = [r for r in p.runs if r.text.strip()]
        style_name = p.style.name if p.style is not None else ''
        is_code = bool(CODE_STYLE_RE.search(style_name)) or (
            text_runs and all(MONO_FONT_RE.search(_run_font(r) or '') for r in text_runs))
        if not is_code:
            continue
        if code_style is None:
            try:
                code_style = doc.styles[KB_CODE_STYLE]
            except KeyError:
                code_style = doc.styles.add_style(KB_CODE_STYLE, WD_STYLE_TYPE.PARAGRAPH)
        p.style = code_style
        changed = True
    if not changed:
        return data
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def import_docx(data: bytes, upload_dir: str) -> ImportResult:
    warnings: List[str] = []
    images = 0
    unsupported_images = 0

    def convert_image(image):
        nonlocal images, unsupported_images
        content_type = (image.content_type or '').lower()
        with image.open() as stream:
            raw = stream.read()
        ext = content_type.split('/')[-1].replace('jpeg', 'jpg')
        if ext not in ('png', 'jpg', 'gif', 'webp'):
            try:  # bmp/tiff -> png
                from PIL import Image
                buf = io.BytesIO()
                Image.open(io.BytesIO(raw)).save(buf, format='PNG')
                raw, ext = buf.getvalue(), 'png'
            except Exception:
                unsupported_images += 1  # EMF/WMF and friends: browsers cannot display them
                return {"src": "", "alt": "unsupported-image"}
        images += 1
        return {"src": _save_image_bytes(raw, ext, upload_dir), "alt": image.alt_text or ""}

    try:
        result = mammoth.convert_to_html(
            io.BytesIO(_mark_code_paragraphs(data)),
            convert_image=mammoth.images.img_element(convert_image),
            style_map=DOCX_STYLE_MAP,
        )
    except Exception as e:
        raise ImportFailed(f"לא ניתן לקרוא את קובץ ה-Word: {e}")

    soup = BeautifulSoup(result.value, 'html.parser')
    for img in soup.find_all('img'):
        if not img.get('src'):
            img.decompose()
    _tidy_tables(soup)
    for p in soup.find_all('p'):
        if not p.get_text(strip=True) and not p.find('img'):
            p.decompose()

    if unsupported_images:
        warnings.append(f"{unsupported_images} תמונות בפורמט שאינו נתמך (EMF/WMF) לא יובאו")
    first_heading = soup.find(['h1', 'h2'])
    title = first_heading.get_text(strip=True) if first_heading else ''
    return ImportResult(title=title, html=str(soup), images=images, warnings=warnings)


def _tidy_tables(soup: BeautifulSoup) -> None:
    for cell in soup.find_all(['td', 'th']):
        paragraphs = cell.find_all('p', recursive=False)
        if len(paragraphs) == 1 and len([c for c in cell.children if getattr(c, 'name', None)]) == 1:
            paragraphs[0].unwrap()
    for table in soup.find_all('table'):
        first_row = table.find('tr')
        if first_row is None or first_row.find('th'):
            continue
        cells = first_row.find_all('td', recursive=False)
        # A first row whose cells are entirely bold is a header row
        if cells and all(_is_fully_bold(c) for c in cells if c.get_text(strip=True)) and any(c.get_text(strip=True) for c in cells):
            for c in cells:
                c.name = 'th'
                for strong in c.find_all(['strong', 'b']):
                    strong.unwrap()
            thead = soup.new_tag('thead')
            first_row.wrap(thead)
            thead_parent = thead.parent
            if thead_parent is not None and thead_parent.name == 'tbody':
                thead.extract()
                thead_parent.insert_before(thead)
            elif table.find('tbody') is None:
                tbody = soup.new_tag('tbody')
                for tr in table.find_all('tr', recursive=False):
                    tbody.append(tr.extract())
                table.append(tbody)


def _is_fully_bold(cell) -> bool:
    text = cell.get_text(strip=True)
    bold = ''.join(s.get_text(strip=True) for s in cell.find_all(['strong', 'b']))
    return bool(text) and len(bold) >= len(text)


# ---------------------------------------------------------------------------
# Plain text / HTML / spreadsheets
# ---------------------------------------------------------------------------

SEPARATOR_RE = re.compile(r'^\s*([=\-_*~#])\1{4,}\s*$')


def import_txt(data: bytes) -> ImportResult:
    text = decode_text(data).replace('\r\n', '\n').replace('\r', '\n')
    blocks = re.split(r'\n\s*\n', text)
    out = []
    for block in blocks:
        lines = [l.rstrip() for l in block.split('\n') if l.strip()]
        if not lines:
            continue
        buf: List[str] = []
        for line in lines:
            if SEPARATOR_RE.match(line):
                if buf:
                    out.append('<p>' + '<br>'.join(buf) + '</p>')
                    buf = []
                out.append('<hr>')
                continue
            buf.append(bleach.linkify(html.escape(line.strip()), callbacks=[_link_target_blank]))
        if buf:
            out.append('<p>' + '<br>'.join(buf) + '</p>')
    return ImportResult(title='', html=''.join(out))


def _link_target_blank(attrs, new=False):
    attrs[(None, 'target')] = '_blank'
    attrs[(None, 'rel')] = 'noopener noreferrer'
    return attrs


def import_html(data: bytes) -> ImportResult:
    raw = data.decode('utf-8', errors='strict') if _is_utf8(data) else decode_text(data)
    soup = BeautifulSoup(raw, 'html.parser')
    for tag in soup.find_all(['script', 'style', 'head', 'meta', 'link', 'noscript', 'iframe', 'object', 'embed']):
        tag.decompose()
    # MS Office HTML: drop o:p and similar namespaced tags, keep their text
    for tag in soup.find_all(lambda t: ':' in (t.name or '')):
        tag.unwrap()
    title_tag = BeautifulSoup(raw, 'html.parser').find('title')
    body = soup.find('body') or soup
    content = ''.join(str(c) for c in body.contents)
    first_heading = soup.find(['h1', 'h2'])
    title = (first_heading.get_text(strip=True) if first_heading else '') or (title_tag.get_text(strip=True) if title_tag else '')
    return ImportResult(title=title, html=content)


def _is_utf8(data: bytes) -> bool:
    try:
        data.decode('utf-8')
        return True
    except UnicodeDecodeError:
        return False


def _cell_text(value) -> str:
    if value is None:
        return ''
    if isinstance(value, dt.datetime):
        return value.strftime('%d/%m/%Y %H:%M') if (value.hour or value.minute) else value.strftime('%d/%m/%Y')
    if isinstance(value, dt.date):
        return value.strftime('%d/%m/%Y')
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _rows_to_table(rows: List[List[str]]) -> str:
    # Trim empty trailing columns
    width = max((i + 1 for r in rows for i, v in enumerate(r) if v.strip()), default=0)
    rows = [r[:width] + [''] * (width - len(r[:width])) for r in rows if any(v.strip() for v in r)]
    if not rows:
        return ''

    def cell(tag, v):
        return f'<{tag}>' + '<br>'.join(html.escape(p) for p in v.split('\n')) + f'</{tag}>'

    head = '<thead><tr>' + ''.join(cell('th', v) for v in rows[0]) + '</tr></thead>'
    body = ''.join('<tr>' + ''.join(cell('td', v) for v in r) + '</tr>' for r in rows[1:])
    return f'<table>{head}<tbody>{body}</tbody></table>'


def import_xlsx(data: bytes) -> ImportResult:
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception:
        raise ImportFailed("לא ניתן לקרוא את קובץ ה-Excel")
    warnings = []
    parts = []
    sheets = [ws for ws in wb.worksheets if getattr(ws, 'sheet_state', 'visible') == 'visible']
    for ws in sheets:
        rows = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= MAX_SHEET_ROWS:
                warnings.append(f"בגיליון '{ws.title}' יובאו רק {MAX_SHEET_ROWS} השורות הראשונות")
                break
            rows.append([_cell_text(v) for v in row])
        table = _rows_to_table(rows)
        if not table:
            continue
        if len(sheets) > 1:
            parts.append(f'<h2>{html.escape(ws.title)}</h2>')
        parts.append(table)
    return ImportResult(title='', html=''.join(parts), warnings=warnings)


def import_csv(data: bytes) -> ImportResult:
    text = decode_text(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=',;\t|')
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    warnings = []
    if len(rows) > MAX_SHEET_ROWS:
        rows = rows[:MAX_SHEET_ROWS]
        warnings.append(f"יובאו רק {MAX_SHEET_ROWS} השורות הראשונות")
    return ImportResult(title='', html=_rows_to_table(rows), warnings=warnings)
