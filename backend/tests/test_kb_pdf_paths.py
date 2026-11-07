"""Article images in the PDF export are read only from data/uploads (security audit 2026-11-06, L5)."""
import os

from app.utils import knowledge_utils as ku


def test_upload_path_stays_inside_uploads(tmp_path, monkeypatch):
    up = tmp_path / "data" / "uploads"
    up.mkdir(parents=True)
    (up / "a.png").write_bytes(b"x")
    (tmp_path / "secret.txt").write_text("s")
    monkeypatch.chdir(tmp_path)
    assert ku._upload_path("/static/a.png") == os.path.realpath(up / "a.png")
    assert ku._upload_path("/static/../../secret.txt") is None
    assert ku._upload_path("../../secret.txt") is None
    assert ku._upload_path("/static//etc/passwd") is None
    assert ku._upload_path("http://169.254.169.254/x.png") is None
    assert ku._upload_path("//evil/x.png") is None
    assert ku._upload_path("/static/missing.png") is None


def test_zip_bomb_is_refused_before_import():
    import io
    import zipfile

    import pytest

    from app.utils import kb_import
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (60 * 1024 * 1024))
    assert len(buf.getvalue()) < 1024 * 1024
    with pytest.raises(kb_import.ImportFailed):
        kb_import._check_zip_bomb(buf.getvalue())


def _tiny_pdf(pages: int = 1) -> bytes:
    import io

    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i in range(pages):
        c.drawString(72, 700, f"page {i}")
        c.showPage()
    c.save()
    return buf.getvalue()


def test_pdf_page_limit_is_refused(monkeypatch):
    import pytest

    from app.utils import kb_import, kb_pdf
    monkeypatch.setattr(kb_pdf, "MAX_PDF_PAGES", 2)
    with pytest.raises(kb_import.ImportFailed, match="ארוך מדי"):
        kb_pdf.import_pdf(_tiny_pdf(3), "/tmp")
    assert kb_pdf.import_pdf(_tiny_pdf(2), "/tmp").html


def test_ocr_budget_keeps_later_pages_as_pictures(monkeypatch, tmp_path):
    from app.utils import kb_ocr, kb_pdf
    calls = []
    monkeypatch.setattr(kb_pdf, "MAX_OCR_PAGES", 1)
    monkeypatch.setattr(kb_pdf, "_text_layer_broken", lambda chars: True)
    monkeypatch.setattr(kb_ocr, "ocr_page_words", lambda page: calls.append(1) or None)
    res = kb_pdf.import_pdf(_tiny_pdf(4), str(tmp_path))
    assert len(calls) == 1                                   # the 2nd-4th pages never reached Tesseract
    assert any("OCR" in w for w in res.warnings)


def test_concurrent_imports_are_limited(monkeypatch):
    import threading

    import pytest

    from app.utils import kb_import
    monkeypatch.setattr(kb_import, "_import_slots", threading.BoundedSemaphore(1))
    monkeypatch.setattr(kb_import, "IMPORT_WAIT_S", 0.05)
    kb_import._import_slots.acquire()                        # another import holds the only slot
    with pytest.raises(kb_import.ImportFailed, match="עסוקה"):
        kb_import.import_document("a.txt", b"hello", "/tmp")
    kb_import._import_slots.release()
    assert kb_import.import_document("a.txt", b"hello", "/tmp").html
