"""
OCR helpers for PDF import (Tesseract CLI, Hebrew + English).

Used by kb_pdf.py for two cases:
  - scanned pages (no text layer): the whole page text comes from OCR
  - pages whose text layer is broken (e.g. WeasyPrint writes empty ToUnicode entries for Hebrew
    glyph clusters): glyph positions/fonts come from the PDF, only the Hebrew text from OCR

Tesseract is an optional system dependency: `apt install tesseract-ocr tesseract-ocr-heb`.
"""
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from typing import List, Optional

OCR_DPI = 300
OCR_LANGS = 'heb+eng'
_BIDI_MARKS_RE = re.compile('[\u200e\u200f\u202a-\u202e\u2066-\u2069]')


@dataclass
class OcrWord:
    x0: float  # PDF points, same coordinate system as pdfplumber chars
    top: float
    x1: float
    bottom: float
    text: str
    conf: float
    line_key: tuple  # (block, paragraph, line) from Tesseract


def tesseract_available() -> bool:
    return shutil.which('tesseract') is not None


def _run_tesseract(image, psm: int, langs: str = OCR_LANGS, tsv: bool = True) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'page.png')
        image.save(path)
        cmd = ['tesseract', path, 'stdout', '-l', langs, '--psm', str(psm)]
        if tsv:
            cmd.append('tsv')
        proc = subprocess.run(cmd, capture_output=True, timeout=180, check=False)
        return proc.stdout.decode('utf-8', errors='replace')


def ocr_page_words(page) -> Optional[List[OcrWord]]:
    """Word boxes for a pdfplumber page, or None if Tesseract is not installed / failed."""
    if not tesseract_available():
        return None
    try:
        image = page.to_image(resolution=OCR_DPI).original.convert('RGB')
        out = _run_tesseract(image, psm=3)
    except Exception:
        return None
    scale = 72.0 / OCR_DPI
    words = []
    for row in out.splitlines()[1:]:
        cols = row.split('\t')
        if len(cols) < 12 or cols[0] != '5':
            continue
        text = _BIDI_MARKS_RE.sub('', cols[11]).strip()
        if not text:
            continue
        left, top, w, h = (int(v) for v in cols[6:10])
        words.append(OcrWord(
            x0=left * scale, top=top * scale, x1=(left + w) * scale, bottom=(top + h) * scale,
            text=text, conf=float(cols[10]), line_key=(cols[2], cols[3], cols[4]),
        ))
    return words


def ocr_region_text(page, bbox, langs: str = 'heb') -> str:
    """OCR of a small region (a single word/fragment) as a last resort."""
    if not tesseract_available():
        return ''
    x0, top, x1, bottom = bbox
    pad = 3
    region = (max(0, x0 - pad), max(0, top - pad), min(float(page.width), x1 + pad), min(float(page.height), bottom + pad))
    try:
        image = page.crop(region).to_image(resolution=400).original.convert('RGB')
        return _BIDI_MARKS_RE.sub('', _run_tesseract(image, psm=8, langs=langs, tsv=False)).strip()
    except Exception:
        return ''
