"""
KB document import: Hebrew/RTL reconstruction from PDF, DOCX structure, text/table formats.

Fixtures in tests/fixtures/kb_import were produced by LibreOffice (docx -> pdf) and by
Chrome print-to-PDF (Skia), two producers that encode RTL text differently.
"""
import io
import os
from pathlib import Path

import openpyxl
import pytest
from bs4 import BeautifulSoup

from app.utils.kb_import import ImportFailed, import_document
from app.utils.knowledge_utils import export_to_pdf

FIXTURES = Path(__file__).parent / "fixtures" / "kb_import"


def _import(name: str, tmp_path, data: bytes = None):
    data = data if data is not None else (FIXTURES / name).read_bytes()
    return import_document(name, data, str(tmp_path))


def _text(html: str) -> str:
    return BeautifulSoup(html, "html.parser").get_text(" ", strip=True)


# --- PDF -------------------------------------------------------------------

def test_pdf_hebrew_words_spaces_and_punctuation(tmp_path):
    r = _import("sample_he.pdf", tmp_path)
    text = _text(r.html)
    # Logical order, word spaces kept, punctuation at the end of the sentence
    assert "מסמך זה מתאר את תהליך ההגדרה של FortiClient VPN במחשבי החברה. יש לבצע את השלבים לפי הסדר." in text
    # Two identical narrow letters must not be collapsed as "duplicate glyphs"
    assert "לצוות" in text and "במייל" in text
    assert "support@example.co.il." in text


def test_pdf_structure(tmp_path):
    r = _import("sample_he.pdf", tmp_path)
    soup = BeautifulSoup(r.html, "html.parser")
    assert soup.find("h1").get_text() == "הגדרת VPN למשתמשים חדשים"
    assert [h.get_text() for h in soup.find_all("h2")] == ["דרישות מקדימות", "שלבי ההתקנה"]
    assert [li.get_text() for li in soup.find("ul").find_all("li")][0] == "הרשאות מנהל מקומי במחשב"
    assert soup.find("ol").find_all("li")[2].get_text() == "להזין את כתובת השרת vpn.example.co.il"
    assert soup.find("pre").get_text() == 'Get-Service -Name "FortiClient*" | Restart-Service'
    # RTL table: rightmost column is the first cell
    rows = [[c.get_text() for c in tr.find_all(["td", "th"])] for tr in soup.find("table").find_all("tr")]
    assert rows[0] == ["פרמטר", "ערך", "הערות"]
    assert rows[1] == ["Server", "vpn.example.co.il", "חובה"]
    assert r.images == 1 and soup.find("img")["src"].startswith("/static/imported_pdf_")


def test_pdf_paragraph_merge_nested_lists_headers(tmp_path):
    r = _import("complex_he.pdf", tmp_path)
    soup = BeautifulSoup(r.html, "html.parser")
    text = _text(r.html)
    assert "(Backup)" in text and "(DR)" in text  # brackets not mirrored for LibreOffice PDFs
    # Wrapped lines become one paragraph
    first_p = soup.find("p").get_text()
    assert first_p.startswith("מטרת נוהל זה") and first_p.endswith("במקרה של כשל יש לפנות לאחראי המשמרת.")
    # Nested numbered list
    nested = soup.find("ol").find("ol")
    assert nested is not None and nested.find("li").get_text() == "Job יומי – שרתי קבצים"
    # Running header (on every page) and page numbers are dropped
    assert "נוהל פנימי" not in text
    # Consecutive code lines form one block
    pres = soup.find_all("pre")
    assert len(pres) == 1 and pres[0].get_text().count("\n") == 1


def test_pdf_chrome_producer(tmp_path):
    r = _import("chrome.pdf", tmp_path)
    soup = BeautifulSoup(r.html, "html.parser")
    text = _text(r.html)
    assert "(PCL6)" in text  # Skia stores mirrored brackets: must be flipped back
    assert [li.get_text() for li in soup.find("ul").find_all("li")] == ["לפתוח את לוח הבקרה", 'לבחור "התקנים ומדפסות"']
    assert soup.find("thead") is not None and soup.find("th").get_text() == "דגם"
    assert "English paragraph with some bold words and a number 42." in text


def test_pdf_own_export_roundtrip(tmp_path):
    pdf = export_to_pdf("ייצוא", "<p>זהו טקסט בעברית עם מילה English ומספר 123.</p><ul><li>פריט ראשון</li><li>פריט שני</li></ul>").read()
    r = _import("export.pdf", tmp_path, pdf)
    soup = BeautifulSoup(r.html, "html.parser")
    assert "זהו טקסט בעברית עם מילה English ומספר 123." in _text(r.html)
    assert [li.get_text() for li in soup.find("ul").find_all("li")] == ["פריט ראשון", "פריט שני"]


def test_pdf_scanned_page_becomes_image(tmp_path):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (1240, 1754), "white").save(buf, "PDF", resolution=150)
    r = _import("scan.pdf", tmp_path, buf.getvalue())
    assert r.images == 1 and r.warnings


# --- Office / text formats ---------------------------------------------------

def test_docx_code_and_table_header(tmp_path):
    r = _import("sample_he.docx", tmp_path)
    soup = BeautifulSoup(r.html, "html.parser")
    assert soup.find("pre").get_text() == 'Get-Service -Name "FortiClient*" | Restart-Service'
    assert [th.get_text() for th in soup.find("thead").find_all("th")] == ["פרמטר", "ערך", "הערות"]
    assert soup.find("td").find("p") is None  # single <p> inside cells is unwrapped
    assert r.title == "sample he"


def test_txt_windows_1255_escaped_and_linkified(tmp_path):
    data = "שורה ראשונה\r\nhttps://example.co.il/a?b=1\r\n\r\n=====\r\n<script>x</script> & ok\r\n".encode("cp1255")
    r = _import("notes.txt", tmp_path, data)
    assert "שורה ראשונה" in r.html
    assert '<a href="https://example.co.il/a?b=1"' in r.html
    assert "<hr>" in r.html
    assert "&lt;script&gt;" in r.html and "<script>" not in r.html


def test_xlsx_all_sheets_with_headers(tmp_path):
    import datetime
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "שרתים"
    ws.append(["שם", "תאריך"])
    ws.append(["FS01", datetime.date(2026, 9, 1)])
    wb.create_sheet("משתמשים").append(["שם"])
    buf = io.BytesIO()
    wb.save(buf)
    r = _import("book.xlsx", tmp_path, buf.getvalue())
    soup = BeautifulSoup(r.html, "html.parser")
    assert [h.get_text() for h in soup.find_all("h2")] == ["שרתים", "משתמשים"]
    assert "01/09/2026" in r.html


def test_unsupported_and_empty(tmp_path):
    with pytest.raises(ImportFailed):
        _import("image.png", tmp_path, b"\x89PNG")
    with pytest.raises(ImportFailed):
        _import("empty.txt", tmp_path, b"")


# --- OCR (needs `tesseract-ocr tesseract-ocr-heb`) ------------------------------

needs_ocr = pytest.mark.skipif(not __import__("shutil").which("tesseract"), reason="tesseract not installed")
PRIVATE = Path(__file__).parent / "fixtures" / "private"


@needs_ocr
def test_pdf_scanned_hebrew_page_is_ocred(tmp_path):
    from bidi.algorithm import get_display
    from PIL import Image, ImageDraw, ImageFont, features
    font = ImageFont.truetype(str(Path(__file__).parents[1] / "app" / "assets" / "fonts" / "DejaVuSans.ttf"), 44)
    img = Image.new("RGB", (1654, 2339), "white")
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(["הוראות התקנה למדפסת", "יש להפעיל מחדש את השירות Spooler", "לתמיכה פנו לצוות ה-Helpdesk"]):
        # Pillow with libraqm shapes bidi text itself; without it, it needs visual order
        text = line if features.check("raqm") else get_display(line)
        w = draw.textlength(text, font=font)
        draw.text((1654 - 150 - w, 200 + i * 90), text, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "PDF", resolution=200)
    r = _import("scan_he.pdf", tmp_path, buf.getvalue())
    text = _text(r.html)
    assert "הוראות התקנה למדפסת" in text
    assert "Spooler" in text
    assert any("OCR" in w for w in r.warnings)


@needs_ocr
@pytest.mark.skipif(not (PRIVATE / "weasyprint_broken_tounicode.pdf").exists(), reason="private fixture not present")
def test_pdf_broken_text_layer_recovered_with_ocr(tmp_path):
    """WeasyPrint PDF whose ToUnicode maps Hebrew glyphs to nothing and spaces to whole phrases."""
    data = (PRIVATE / "weasyprint_broken_tounicode.pdf").read_bytes()
    r = _import("Duo_Instructions.pdf", tmp_path, data)
    soup = BeautifulSoup(r.html, "html.parser")
    text = _text(r.html)
    assert soup.find("h1").get_text().startswith("נושא: עדכון חשוב והנחיות התקנה")
    assert "ולהזין בפורטל ה-DUO את ה-UUID של המחשבים" in text
    assert "פתחו PowerShell כמנהל (Run as Administrator)" in text
    assert "הוא DuoDesktop-7.19.0" in text
    assert [h.get_text() for h in soup.find_all("h3")][-4:] == [
        "1. התקנת התוכנה", "2. שליפת פקודה בפורטל", "3. הוצאת UUID והזנתו בפורטל", "4. המשך התקנה"]
    assert len(soup.find("ul").find_all("li")) == 3
    assert "Duo Security Update" not in text  # running header removed


@pytest.mark.skipif(not (PRIVATE / "word2016_hebrew_manual.pdf").exists(), reason="private fixture not present")
def test_pdf_word_manual_toc_boxes_and_template(tmp_path):
    """27-page Word 2016 manual: TOC leaders, numbered headings, bordered note boxes, repeated footer image."""
    r = _import("iTest_Installationguide.pdf", tmp_path, (PRIVATE / "word2016_hebrew_manual.pdf").read_bytes())
    soup = BeautifulSoup(r.html, "html.parser")
    text = _text(r.html)
    assert "....." not in text                              # dot leaders removed from the table of contents
    assert "<li>הורדת קובץ ההתקנה של iTest</li>" in r.html   # page number stripped, iTest kept in place
    assert "1. כללי" in [h.get_text() for h in soup.find_all("h2")]
    assert soup.find("table") is None                       # Word note boxes are not data tables...
    assert len(soup.select("div.kb-callout")) >= 3          # ...they become callouts
    assert '("התיקייה המשותפת").' in text                  # bracket pair split across lines
    assert r.images < 55                                    # footer band repeated on every page is skipped
    assert soup.select('ol[style*="hebrew"]')               # א. ב. numbering


def _slide_pdf() -> bytes:
    """Two PowerPoint-like pages: a white rectangle under the whole page, a logo, a band line and a footer (with a small
    icon) repeated on both pages; page 2 is a floor plan — a big picture with labels written over it."""
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    W, H = 540, 780

    def img(w, h, color):
        b = io.BytesIO()
        Image.new("RGB", (w, h), color).save(b, "PNG")
        b.seek(0)
        return ImageReader(b)
    logo, icon, device, plan = img(300, 70, "teal"), img(24, 24, "green"), img(130, 40, "gray"), img(500, 460, "lightyellow")
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    for page in (1, 2):
        c.setFillColorRGB(1, 1, 1)
        c.rect(0, 0, W, H, fill=1, stroke=0)                 # the slide's background: pdfplumber sees a page-size «table»
        c.drawImage(logo, 120, H - 80, 300, 70)
        c.setFillColorRGB(0, 0, 0)
        c.setFont("Helvetica-Oblique", 10)
        c.drawString(40, H - 100, "Wireless networks and security cameras import and installation")
        c.drawImage(icon, 14, 16, 24, 24)
        c.setFont("Helvetica", 9)
        c.drawString(60, 24, "03-1234567   www.example-integrator.com   info@example-integrator.com")
        if page == 1:
            c.setFont("Helvetica-Bold", 20)
            c.drawString(120, H - 150, "Site file - Example office")
            c.setFont("Helvetica", 12)
            for i, t in enumerate(("Fortinet fiber router of the office", "Three managed switches SW-1, SW-2, SW-3",
                                   "Controller login: local user admin22", "Access points get their address by DHCP")):
                c.drawString(40, H - 220 - 40 * i, t)
            c.drawImage(device, 380, H - 240, 130, 40)
        else:
            c.setFont("Helvetica-Bold", 16)
            c.drawString(40, H - 150, "Infrastructure layout")
            c.drawImage(plan, 20, 60, 500, 460)
            c.setFont("Helvetica", 11)
            for x, y, t in ((80, 460, "A (LR) port 37"), (80, 360, "B (Lite) port 39"), (300, 200, "D (Lite) port 43"),
                            (400, 300, "E (Pro) port 45"), (250, 380, "Office entrance")):
                c.drawString(x, y, t)
        c.showPage()
    c.save()
    return buf.getvalue()


def test_pdf_slides_background_figure_and_template(tmp_path):
    """A PowerPoint deck saved as PDF (customer file 2026-10-22): the page-size background rectangle is not a table (it
    turned the whole page into one note box and hid the pictures); a big picture with labels over it is one figure (the
    labels are not scattered into paragraphs); the logo / band repeated on every page come once; the footer goes."""
    r = _import("slides.pdf", tmp_path, _slide_pdf())
    soup = BeautifulSoup(r.html, "html.parser")
    text = _text(r.html)
    assert not soup.select("div.kb-callout")                                    # no page-size «note box»
    assert soup.find("h1") and "Site file - Example office" in soup.find("h1").get_text()
    assert "Three managed switches SW-1, SW-2, SW-3" in text
    assert "port 37" not in text and "Office entrance" not in text              # the plan's labels stay on the picture
    assert "Infrastructure layout" in text
    assert text.count("Wireless networks and security cameras") == 1            # the band — once
    assert "www.example-integrator.com" not in text                             # the running footer
    assert r.images == 3, r.html                                                # logo once, the device, the floor plan


@pytest.mark.skipif(not (PRIVATE / "powerpoint_site_file.pdf").exists(), reason="private fixture not present")
def test_pdf_powerpoint_site_file(tmp_path):
    """The customer's 2-slide site file (PowerPoint LTSC): real paragraphs, the device photos, the Wi-Fi table, the floor
    plan as one picture with its labels."""
    r = _import("site.pdf", tmp_path, (PRIVATE / "powerpoint_site_file.pdf").read_bytes())
    soup = BeautifulSoup(r.html, "html.parser")
    text = _text(r.html)
    assert not soup.select("div.kb-callout")
    assert "תיק אתר יוניפי" in soup.find("h1").get_text()
    assert "SSID" in text and "ALO guests" in text and soup.find("table")
    assert "פורט 37 במתג" not in text                                           # on the plan picture
    assert text.count("שיווק פתרונות אבטחת מתחם") == 1
    assert 6 <= r.images <= 9
