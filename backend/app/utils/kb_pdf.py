"""
PDF import for the knowledge base: character-level layout reconstruction.

PDF text is stored as positioned glyphs in *visual* order. For Hebrew that means naive extraction
(pypdf) yields reversed words, lost spaces and punctuation at the wrong end. We take every glyph with
its coordinates (pdfplumber), rebuild visual lines, convert them to logical order with a simplified
bidi pass, then rebuild paragraphs, headings, lists (incl. nesting), code blocks, tables and images.

Producer differences handled here (see tests/test_kb_import.py fixtures):
  - LibreOffice/Word keep logical code points for mirrored brackets, Chrome/Skia stores visual ones
  - Chrome draws list bullets as vector shapes, LibreOffice as glyphs, xhtml2pdf at the far edge
"""
import contextvars
import html
import io
import time
import re
import statistics
import unicodedata
from dataclasses import dataclass
from typing import List, Optional

from bs4 import BeautifulSoup

from app.utils import kb_ocr
from app.utils.kb_import import (
    HEBREW_RE, MONO_FONT_RE, ImportFailed, ImportResult, _norm_text, _save_image_bytes,
)

# Marks a glyph whose text-layer entry is broken; its text is recovered from OCR
PLACEHOLDER = '\ufffc'

BOLD_FONT_RE = re.compile(r'bold|black|heavy|semibold|demi', re.I)
ITALIC_FONT_RE = re.compile(r'italic|oblique', re.I)
BULLET_RE = re.compile(r'^\s*([\u2022\u25cf\u25cb\u25e6\u25a0\u25a1\u25aa\u25ab\u2023\u2219·*\-\u2013\u2014\uf0b7\uf0a7\uf076\uf0d8\uf0fc\uf0a8\uf06e\u25aa\u25cf\u2022])\s+')
NUMBER_RE = re.compile(r'^\s*(\d{1,3}|[א-ת]|[a-zA-Z])[.)]\s+')
PAGE_NUMBER_RE = re.compile(r'^\s*(\d+|\d*\s*/\s*\d+|עמוד\s+\d+(\s+מתוך\s+\d+)?|page\s+\d+(\s+of\s+\d+)?|-\s*\d+\s*-)\s*$', re.I)
PUA_RE = re.compile(r'[\ue000-\uf8ff]')
BRACKETS = set('()[]{}<>')
LEADER_CHARS = set('.\u00b7\u2026_')
# Document-level decision for lines with a single bracket (see _detect_bracket_mirroring)
_MIRROR_SINGLE_BRACKETS = contextvars.ContextVar('mirror_single_brackets', default=False)
MIRROR = str.maketrans('()[]{}<>', ')(][}{><')


def _char_class(ch: str) -> str:
    if HEBREW_RE.match(ch):
        return 'R'
    if ch.isalnum():
        return 'L'
    return 'N'


def _clean_glyph(ch: str) -> str:
    # Hebrew presentation forms and Latin ligatures (U+FB00-FB4F) -> canonical letters
    if '\ufb00' <= ch <= '\ufb4f':
        return unicodedata.normalize('NFKC', ch)
    return ch


@dataclass
class _Glyph:
    ch: str
    x0: float
    x1: float
    top: float
    bottom: float
    size: float
    bold: bool
    italic: bool
    mono: bool
    bad: bool = False  # text layer broken for this glyph (see PLACEHOLDER)
    font: str = ''


@dataclass
class _Line:
    glyphs: List[_Glyph]
    rtl: bool = False
    text: str = ''
    html: str = ''
    x0: float = 0
    x1: float = 0
    top: float = 0
    bottom: float = 0
    size: float = 0
    bold: bool = False
    mono: bool = False
    page: int = 0
    ocr: bool = False       # built from OCR word boxes (tighter than font boxes)
    marker: str = ''        # list label ("1.", "•") detected at the line's start edge
    marker_edge: float = 0  # x of the label's outer edge (list indentation level)
    lm: float = 0  # text-area left/right edges of the page (or table cell)
    rm: float = 0


def _to_glyphs(chars, broken: bool = False) -> List[_Glyph]:
    """
    PDF chars -> glyphs. With broken=True (damaged ToUnicode, e.g. WeasyPrint + Hebrew) a glyph
    without text becomes a PLACEHOLDER keeping its position/font, and a narrow glyph "carrying"
    a whole phrase (how the broken mapping shows up for spaces) becomes a space.
    """
    glyphs = []
    for c in chars:
        if not c.get('upright', True):
            continue
        text = c.get('text') or ''
        font = c.get('fontname') or ''
        size = round(float(c.get('size') or 0), 1)
        style = dict(size=size, bold=bool(BOLD_FONT_RE.search(font)),
                     italic=bool(ITALIC_FONT_RE.search(font)), mono=bool(MONO_FONT_RE.search(font)))
        box = dict(x0=c['x0'], x1=c['x1'], top=c['top'], bottom=c['bottom'], font=font)
        if broken and (not text or len(text) >= 4):
            if text and (c['x1'] - c['x0']) < 0.5 * max(size, 1):
                glyphs.append(_Glyph(ch=' ', **box, **style))
            else:
                glyphs.append(_Glyph(ch=PLACEHOLDER, **box, **style, bad=True))
            continue
        if not text:
            continue
        for ch in text:
            glyphs.append(_Glyph(ch=_clean_glyph(ch), **box, **style))
    return glyphs


def _text_layer_broken(chars) -> bool:
    upright = [c for c in chars if c.get('upright', True)]
    if len(upright) < 20:
        return False
    empty = sum(1 for c in upright if not c.get('text'))
    phrase = sum(1 for c in upright if len(c.get('text') or '') >= 4)
    return empty > 0.05 * len(upright) or phrase > 0.02 * len(upright)


def _latin_fonts(layer: List[_Glyph]) -> set:
    """Fonts that render Latin on this page (intact Latin glyphs seen in them)."""
    return {g.font for g in layer if not g.bad and re.match(r'[A-Za-z]', g.ch)}


def _union_box(glyphs: List[_Glyph]):
    return (min(g.x0 for g in glyphs), min(g.top for g in glyphs), max(g.x1 for g in glyphs), max(g.bottom for g in glyphs))


def _is_subsequence(needle: str, hay: str) -> bool:
    it = iter(hay)
    return all(ch in it for ch in needle)


def _word_text(w, inside: List[_Glyph], page, latin_fonts: set, base_rtl: bool = False) -> str:
    """Best text for one OCR word, cross-checked with the (possibly broken) text layer under it."""
    ocr = w.text
    if not inside:
        return ocr
    ordered = sorted(inside, key=lambda g: g.x0)
    if all(not g.bad for g in inside):
        rtl = any(HEBREW_RE.match(g.ch) for g in inside)
        return ''.join(g.ch for g in _to_logical(ordered, rtl))

    # Which glyphs are Hebrew? Broken glyphs are classified by font: Latin text uses fonts
    # that also have intact Latin glyphs, Hebrew falls back to another font (e.g. DejaVu)
    heb = [g for g in inside if (g.bad and g.font not in latin_fonts) or HEBREW_RE.match(g.ch)]
    lat = [g for g in inside if g not in heb and (g.bad or g.ch.isalnum())]
    has_heb_text = bool(HEBREW_RE.search(ocr))

    # Confident OCR that agrees with the layer is taken as is: every intact character appears in
    # it, and Hebrew-font glyphs are really read as Hebrew (not "nnn" for "תחת")
    known = ''.join(g.ch for g in ordered if not g.bad and g.ch.strip())
    agrees = _is_subsequence(known, ocr) or _is_subsequence(known[::-1], ocr)
    neutral = bool(re.fullmatch(r'[\d\W_]+', ocr))  # digits/punctuation are drawn with either font
    need_latin = len([g for g in lat if g.bad]) >= 2  # a single "Latin" glyph is usually a bracket or dot
    scripts_ok = neutral or ((has_heb_text or not heb) and (re.search(r'[A-Za-z0-9]', ocr) or not need_latin))
    if w.conf >= 70 and agrees and scripts_ok:
        return ocr

    if heb and not lat:
        if not has_heb_text or w.conf < 60:
            retry = kb_ocr.ocr_region_text(page, (w.x0, w.top, w.x1, w.bottom), langs='heb')
            if HEBREW_RE.search(retry):
                return retry
            if not has_heb_text and len(inside) <= 2:
                # One or two unreadable glyphs: keep digits/punctuation, drop OCR guesses like "Mm"
                return ocr if re.fullmatch(r'[\d\W_]+', ocr) else ''
        return ocr
    if lat and not heb:
        if has_heb_text or w.conf < 75:
            retry = kb_ocr.ocr_region_text(page, (w.x0, w.top, w.x1, w.bottom), langs='eng')
            if retry and not HEBREW_RE.search(retry):
                return retry
        return ocr

    # Mixed word such as "ה-UUID": recognize each script separately and join in reading order
    heb_text = kb_ocr.ocr_region_text(page, _union_box(heb), langs='heb').strip('-־ ')
    if all(not g.bad for g in lat):
        lat_text = ''.join(g.ch for g in sorted(lat, key=lambda g: g.x0))
    else:
        lat_text = kb_ocr.ocr_region_text(page, _union_box(lat), langs='eng').strip('-־ ')
        # OCR likes to add a trailing dot/comma from the neighbouring glyphs
        if len(lat_text) > len(lat) and lat_text[-1] in '.,;:':
            lat_text = lat_text[:-1]
    if not HEBREW_RE.search(heb_text) or not lat_text:
        return ocr
    joiner = '-' if '-' in ocr or '־' in ocr else ''
    heb_first = max(g.x1 for g in heb) > max(g.x1 for g in lat)  # rightmost part is read first
    return f"{heb_text}{joiner}{lat_text}" if heb_first else f"{lat_text}{joiner}{heb_text}"


def _ocr_segments(words, page, layer: Optional[List[_Glyph]], page_no: int) -> List['_Line']:
    """
    Lines built directly from OCR words (scanned pages, or pages with a broken text layer).

    Tesseract already returns words in logical reading order, so no bidi pass is needed here.
    Each word's text is cross-checked with the text layer (`layer`, broken mode) by _word_text,
    styles/font size come from the layer. OCR words with no PDF glyph under them are icons or
    borders and are dropped. A line is split into segments at wide gaps (table cells, columns).
    """
    latin_fonts = _latin_fonts(layer or [])
    layer_words = _layer_words(layer) if layer else []
    used_layer_words = set()
    by_line = {}
    for w in words:
        by_line.setdefault(w.line_key, []).append(w)
    segments: List[_Line] = []
    for line_words in by_line.values():
        heights = [w.bottom - w.top for w in line_words]
        entries = []
        for w in line_words:
            inside = [g for g in (layer or []) if _inside((w.x0, w.top, w.x1, w.bottom), g) and g.ch.strip()]
            if layer is not None and not inside:
                continue  # nothing drawn as text here in the PDF: icon, border, background
            if layer is None and w.conf < 30 and not re.search(r'[\u0590-\u05FFA-Za-z0-9]{2,}', w.text):
                continue  # scanned page noise
            # Whole words that are intact in the text layer beat OCR (code chips, versions, English)
            hits = [i for i, lw in enumerate(layer_words) if lw['clean'] and _boxes_overlap(lw['box'], (w.x0, w.top, w.x1, w.bottom))]
            if hits and all(not g.bad for g in inside) and all(
                    any(_inside(layer_words[i]['box'], g) for i in hits) for g in inside):
                fresh = [i for i in hits if i not in used_layer_words]
                if not fresh:
                    continue  # another OCR fragment of the same layer word was already emitted
                used_layer_words.update(hits)
                inside = [g for i in hits for g in layer_words[i]['glyphs']]
                bx = [layer_words[i]['box'] for i in hits] + [(w.x0, w.top, w.x1, w.bottom)]
                w = kb_ocr.OcrWord(min(b[0] for b in bx), min(b[1] for b in bx), max(b[2] for b in bx), max(b[3] for b in bx),
                                   w.text, 100.0, w.line_key)
                text = ' '.join(layer_words[i]['text'] for i in sorted(hits, key=lambda i: layer_words[i]['box'][0]))
            else:
                text = _word_text(w, inside, page, latin_fonts) if layer is not None else w.text
            if not text:
                continue
            if inside:
                style = (statistics.median(g.size for g in inside),
                         sum(g.bold for g in inside) > len(inside) / 2,
                         sum(g.italic for g in inside) > len(inside) / 2,
                         sum(g.mono for g in inside) > len(inside) / 2)
            else:
                style = (round(statistics.median(heights) * 0.72, 1), False, False, False)
            entries.append((w, text, style))

        if not entries:
            continue
        # Split at wide horizontal gaps (table cells, columns). Gaps are measured geometrically:
        # reading order jumps around inside mixed RTL/LTR lines.
        by_x = sorted(entries, key=lambda e: e[0].x0)
        cuts = [by_x[k][0].x1 for k in range(len(by_x) - 1)
                if by_x[k + 1][0].x0 - by_x[k][0].x1 > 2.5 * by_x[k][2][0]]
        groups = {}
        for e in entries:  # keeps reading order within each group
            centre = (e[0].x0 + e[0].x1) / 2
            groups.setdefault(sum(1 for c in cuts if centre > c), []).append(e)
        for key in sorted(groups):
            segments.append(_segment_line(_reading_order(groups[key]), page_no))
    return _merge_same_line(segments, page_no)


def _reading_order(entries):
    """
    Order OCR words of one line geometrically with a word-level bidi pass: Hebrew words form RTL
    runs, English/number words LTR runs. Tesseract's own order is unreliable in mixed lines and
    words recovered by re-OCR have no meaningful position in it.
    """
    visual = sorted(entries, key=lambda e: e[0].x0)
    probes = []
    for _, text, style in visual:
        cls = 'R' if HEBREW_RE.search(text) else ('L' if re.search(r'[A-Za-z0-9]', text) else 'N')
        probes.append(_Glyph({'R': '\u05d0', 'L': 'a', 'N': '.'}[cls], 0, 0, 0, 0, style[0], False, False, False))
    heb = sum(1 for p in probes if p.ch == '\u05d0')
    lat = sum(1 for p in probes if p.ch == 'a')
    rtl = heb >= 0.3 * max(1, heb + lat)
    ordered = [visual[i] for i in _bidi_order(probes, rtl)]
    if rtl:
        # An English run between Hebrew words: its trailing comma/colon is drawn on its left
        # (visually first) but belongs after it ("של Duo," / "(Device Description):")
        k = 0
        while k < len(ordered):
            if HEBREW_RE.search(ordered[k][1]) or not re.search(r'[A-Za-z0-9]', ordered[k][1]):
                k += 1
                continue
            j = k
            while j + 1 < len(ordered) and not HEBREW_RE.search(ordered[j + 1][1]):
                j += 1
            w, text, style = ordered[k]
            m = re.match(r'^([.,;:!?]+)(.+)$', text)
            if m:
                ordered[k] = (w, m.group(2), style)
                lw, ltext, lstyle = ordered[j]
                ordered[j] = (lw, ltext + m.group(1), lstyle)
            k = j + 1
    return ordered


def _merge_same_line(segments: List['_Line'], page_no: int) -> List['_Line']:
    """
    Tesseract sometimes puts a bold/English word of a visual line into its own "line".
    Re-join segments that sit on the same baseline without a column gap, in reading order.
    """
    merged: List[List[_Line]] = []
    for sg in sorted(segments, key=lambda s: s.top):
        for group in merged:
            ref = group[0]
            v_overlap = min(ref.bottom, sg.bottom) - max(ref.top, sg.top)
            h_gap = min(abs(sg.x0 - g.x1) if sg.x0 >= g.x1 else abs(g.x0 - sg.x1) if g.x0 >= sg.x1 else 0 for g in group)
            if v_overlap > 0.5 * min(ref.bottom - ref.top, sg.bottom - sg.top) and h_gap < 2.5 * max(sg.size, ref.size):
                group.append(sg)
                break
        else:
            merged.append([sg])
    out = []
    for group in merged:
        if len(group) == 1:
            out.append(group[0])
            continue
        text = ' '.join(g.text for g in group)
        heb_n, lat_n = len(HEBREW_RE.findall(text)), len(re.findall(r'[A-Za-z]', text))
        rtl = heb_n >= 0.3 * max(1, heb_n + lat_n)
        group.sort(key=lambda g: -g.x1 if rtl else g.x0)
        glyphs: List[_Glyph] = []
        for g in group:
            if glyphs:
                glyphs.append(_Glyph(' ', g.x1, g.x1, g.top, g.bottom, g.size, False, False, False))
            glyphs.extend(g.glyphs)
        visible = [x for x in glyphs if x.ch.strip()]
        out.append(_Line(
            glyphs=glyphs, rtl=rtl, text=''.join(x.ch for x in glyphs), html=_glyphs_html(glyphs),
            x0=min(g.x0 for g in group), x1=max(g.x1 for g in group), top=min(g.top for g in group),
            bottom=max(g.bottom for g in group), size=statistics.median(g.size for g in group),
            bold=all(x.bold for x in visible), mono=all(x.mono for x in visible), page=page_no, ocr=True,
        ))
    return out


def _boxes_overlap(a, b) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > 0 and min(a[3], b[3]) - max(a[1], b[1]) > 0


def _layer_words(layer: List[_Glyph]) -> List[dict]:
    """Words of the (broken) text layer: glyph runs between spaces/gaps, with an 'all glyphs intact' flag."""
    words = []
    for line in _group_lines([g for g in layer]):
        cur: List[_Glyph] = []
        for g in sorted(line, key=lambda g: g.x0):
            gap = (g.x0 - cur[-1].x1) if cur else 0
            if g.ch == ' ' or (cur and gap > 0.22 * max(g.size, 1)):
                if cur:
                    words.append(cur)
                cur = [] if g.ch == ' ' else [g]
                continue
            cur.append(g)
        if cur:
            words.append(cur)
    out = []
    for glyphs in words:
        clean = all(not g.bad for g in glyphs)
        rtl = any(HEBREW_RE.match(g.ch) for g in glyphs)
        text = ''.join(g.ch for g in _to_logical(glyphs, rtl)) if clean else ''
        out.append({'glyphs': glyphs, 'clean': clean, 'text': text, 'box': _union_box(glyphs)})
    return out


def _segment_line(entries, page_no: int) -> '_Line':
    glyphs: List[_Glyph] = []
    for n, (w, text, (size, bold, italic, mono)) in enumerate(entries):
        if n:
            glyphs.append(_Glyph(' ', w.x1, w.x1, w.top, w.bottom, size, bold, italic, mono))
        rtl_word = bool(HEBREW_RE.search(text))
        step = (w.x1 - w.x0) / max(len(text), 1)
        for k, ch in enumerate(text):  # logical order; x runs right-to-left for Hebrew words
            x0 = (w.x1 - (k + 1) * step) if rtl_word else (w.x0 + k * step)
            glyphs.append(_Glyph(ch, x0, x0 + step, w.top, w.bottom, size, bold, italic, mono))
    text = ''.join(g.ch for g in glyphs)
    heb_n = len(HEBREW_RE.findall(text))
    lat_n = len(re.findall(r'[A-Za-z]', text))
    visible = [g for g in glyphs if g.ch.strip()]
    ws = [e[0] for e in entries]
    return _Line(
        glyphs=glyphs, rtl=heb_n >= 0.3 * max(1, heb_n + lat_n), text=text, html=_glyphs_html(glyphs),
        x0=min(w.x0 for w in ws), x1=max(w.x1 for w in ws), top=min(w.top for w in ws), bottom=max(w.bottom for w in ws),
        size=statistics.median(e[2][0] for e in entries),
        bold=bool(visible) and all(g.bold for g in visible), mono=bool(visible) and all(g.mono for g in visible),
        page=page_no, ocr=True,
    )


class _PageText:
    """
    Text source for one page: 'normal' (text layer glyphs), 'broken' (OCR words cross-checked
    with the damaged layer) or 'scanned' (OCR only). lines() returns _Line objects for a region.
    """

    def __init__(self, page, mode: str, page_no: int, words=None):
        self.page = page
        self.mode = mode
        self.words = words or []
        if mode == 'normal':
            self.glyphs = _to_glyphs(page.chars)
            self.segments: List[_Line] = []
        else:
            self.layer = _to_glyphs(page.chars, broken=True) if mode == 'broken' else []
            self.segments = _ocr_segments(self.words, page, self.layer if mode == 'broken' else None, page_no)
            self.glyphs = [g for seg in self.segments for g in seg.glyphs]  # for document statistics

    def lines(self, keep, doc_rtl: bool, page_no: int, shapes=None, margins=None) -> List['_Line']:
        """Lines whose centre satisfies keep(bbox-like dict); margins default to the lines' own extent."""
        if self.mode == 'normal':
            glyph_lines = _group_lines([g for g in self.glyphs if keep(g)])
            xs0 = [min(g.x0 for g in ln) for ln in glyph_lines if ln]
            xs1 = [max(g.x1 for g in ln) for ln in glyph_lines if ln]
            lm, rm = margins or ((min(xs0) if xs0 else 0), (max(xs1) if xs1 else float(self.page.width)))
            return _build_lines(glyph_lines, doc_rtl, lm, rm, page_no, shapes)

        segs = [sg for sg in self.segments if keep(sg)]
        if not segs:
            return []
        lm, rm = margins or (min(sg.x0 for sg in segs), max(sg.x1 for sg in segs))
        bullets = [(g.x0, g.top, g.x1, g.bottom) for g in self.layer
                   if not g.bad and BULLET_ONLY_RE.match(g.ch)] + list(shapes or [])
        out = []
        for sg in segs:
            sg.lm, sg.rm = lm, rm
            if not sg.rtl and doc_rtl and not HEBREW_RE.search(sg.text):
                sg.rtl = sg.x1 >= rm - 2 * sg.size and sg.x0 > lm + 2 * sg.size
            sg.marker_edge = sg.x1 if sg.rtl else sg.x0
            m = BULLET_RE.match(sg.text) or NUMBER_RE.match(sg.text)
            if m:
                sg.marker = m.group(0).strip()
                sg.glyphs = sg.glyphs[len(m.group(0)):]
                sg.text = ''.join(g.ch for g in sg.glyphs)
                sg.html = _glyphs_html(sg.glyphs)
            else:
                cy = (sg.top + sg.bottom) / 2
                for b in bullets:
                    dist = (b[0] - sg.x1) if sg.rtl else (sg.x0 - b[2])
                    if b[1] - 2 <= cy <= b[3] + 2 and 0 <= dist <= 3 * sg.size:
                        sg.marker, sg.marker_edge = '\u2022', (b[2] if sg.rtl else b[0])
                        break
            out.append(sg)
        return out


def _group_lines(glyphs: List[_Glyph]) -> List[List[_Glyph]]:
    lines: List[List[_Glyph]] = []
    mids: List[float] = []
    for g in sorted(glyphs, key=lambda g: (g.top + g.bottom) / 2):
        mid = (g.top + g.bottom) / 2
        tol = max(g.size, 4) * 0.45
        if lines and abs(mid - mids[-1]) <= tol:
            lines[-1].append(g)
        else:
            lines.append([g])
            mids.append(mid)
    return lines


def _visual_sequence(line: List[_Glyph]) -> List[_Glyph]:
    """Glyphs left-to-right with duplicates removed and missing spaces inserted."""
    seq: List[_Glyph] = []
    mono_line = all(g.mono for g in line if g.ch.strip())
    for g in sorted(line, key=lambda g: g.x0):
        if seq:
            prev = seq[-1]
            prev_w = max(prev.x1 - prev.x0, 0.1)
            if g.ch == prev.ch and abs(g.x0 - prev.x0) < 0.35 * prev_w:
                continue  # overprinted duplicate (fake bold, shadow) - not two real identical letters
            gap = g.x0 - prev.x1
            if g.ch != ' ' and prev.ch != ' ' and gap > 0.22 * max(g.size, 1):
                n = max(1, round(gap / (0.6 * g.size))) if mono_line else 1
                for _ in range(n):
                    seq.append(_Glyph(' ', prev.x1, g.x0, prev.top, prev.bottom, prev.size,
                                      prev.bold and g.bold, False, prev.mono and g.mono))
            if g.ch == ' ' and prev.ch == ' ' and not mono_line:
                continue
        seq.append(g)
    while seq and seq[0].ch == ' ':
        seq.pop(0)
    while seq and seq[-1].ch == ' ':
        seq.pop()
    return seq


def _is_rtl_line(seq: List[_Glyph], doc_rtl: bool, right_aligned: bool) -> bool:
    heb = sum(1 for g in seq if _char_class(g.ch) == 'R')
    strong = [g for g in seq if _char_class(g.ch) != 'N']
    if heb:
        return heb >= 0.2 * len(strong) or _char_class(strong[-1].ch) == 'R'
    # No Hebrew at all: a continuation line of an RTL paragraph is right-aligned
    return doc_rtl and right_aligned


def _bidi_order(seq: List[_Glyph], base_rtl: bool) -> List[int]:
    """
    Simplified UBA reordering: resolve neutrals, reverse RTL runs (and the run order for an RTL base).
    Returns input indices in output order. The operation is its own inverse, so it maps
    visual->logical (PDF text layer) as well as logical->visual (OCR words).
    """
    n = len(seq)
    cls = [_char_class(g.ch) for g in seq]
    res = cls[:]
    i = 0
    while i < n:
        if cls[i] != 'N':
            i += 1
            continue
        j = i
        while j < n and cls[j] == 'N':
            j += 1
        left = cls[i - 1] if i > 0 else None
        right = cls[j] if j < n else None
        leader = sum(1 for k in range(i, j) if seq[k].ch in LEADER_CHARS) >= 3
        if left == right and left is not None and not leader:
            d = left
        else:
            # A dot leader (table of contents "Title ....... 12") separates segments like a tab
            d = 'R' if base_rtl else 'L'
        for k in range(i, j):
            res[k] = d
        i = j

    runs: List[List[int]] = []
    for idx in range(n):
        if runs and res[runs[-1][0]] == res[idx]:
            runs[-1].append(idx)
        else:
            runs.append([idx])
    if base_rtl:
        runs.reverse()
    order: List[int] = []
    for run in runs:
        order.extend(reversed(run) if res[run[0]] == 'R' else run)
    return order


def _detect_bracket_mirroring(pages) -> bool:
    """Vote over lines that contain both an opening and a closing bracket in RTL text."""
    mirror = keep = 0
    for page in pages[:15]:
        for raw in _group_lines(_to_glyphs(page.chars)):
            seq = _visual_sequence(raw)
            if not any(g.ch in BRACKETS for g in seq) or not any(HEBREW_RE.match(g.ch) for g in seq):
                continue
            order = _bidi_order(seq, True)
            chars = ''.join(seq[i].ch for i in order if seq[i].ch in BRACKETS)
            if any(c in chars for c in '([{<') and any(c in chars for c in ')]}>'):
                first_open = min(chars.find(c) for c in '([{<' if c in chars)
                first_close = min(chars.find(c) for c in ')]}>' if c in chars)
                if first_close < first_open:
                    mirror += 1
                else:
                    keep += 1
    return mirror > keep


def _to_logical(seq: List[_Glyph], base_rtl: bool) -> List[_Glyph]:
    """Visual (PDF) order -> logical order, with producer-dependent bracket mirroring."""
    order = _bidi_order(seq, base_rtl)
    out = [seq[i] for i in order]
    rtl = {i for i in range(len(seq)) if _char_class(seq[i].ch) == 'R'}
    # Brackets that ended up inside RTL text (neighbours are Hebrew or the base is RTL)
    rtl_brackets = [pos for pos, i in enumerate(order) if seq[i].ch in BRACKETS and (base_rtl or i - 1 in rtl or i + 1 in rtl)]

    # Producers differ: LibreOffice/Word keep the logical code point for mirrored glyphs,
    # Chrome/Skia stores the visual one. If brackets in RTL text come out closing-first, mirror them.
    if rtl_brackets:
        chars = ''.join(out[p].ch for p in rtl_brackets)
        has_open = any(c in chars for c in '([{<')
        has_close = any(c in chars for c in ')]}>')
        if has_open and has_close:
            first_open = min(chars.find(c) for c in '([{<' if c in chars)
            first_close = min(chars.find(c) for c in ')]}>' if c in chars)
            mirror = first_close < first_open
        else:
            # A lone bracket (the pair is split across lines) gives no evidence: follow the document
            mirror = _MIRROR_SINGLE_BRACKETS.get()
        if mirror:
            for p in rtl_brackets:
                g = out[p]
                out[p] = _Glyph(g.ch.translate(MIRROR), g.x0, g.x1, g.top, g.bottom, g.size, g.bold, g.italic, g.mono)
    return out


def _glyphs_html(glyphs: List[_Glyph]) -> str:
    """Inline HTML with <strong>/<em>/<code> for style runs."""
    parts = []
    run_style = None
    buf = ''

    def flush():
        if not buf:
            return
        text = html.escape(buf)
        bold, italic, mono = run_style
        if mono:
            text = f'<code>{text}</code>'
        if italic:
            text = f'<em>{text}</em>'
        if bold:
            text = f'<strong>{text}</strong>'
        parts.append(text)

    for g in glyphs:
        style = (g.bold, g.italic, g.mono)
        if g.ch == ' ' and run_style is not None:
            style = run_style  # spaces never split a styled run
        if style != run_style:
            flush()
            buf, run_style = '', style
        buf += g.ch
    flush()
    return ''.join(parts)


def _strip_toc_leader(seq: List[_Glyph], doc_rtl: bool) -> List[_Glyph]:
    """
    Table-of-contents lines ("Intro ........ 3"): drop the dot leader and the page number.
    Works on the visual sequence: the page number is at the left edge in RTL documents and at
    the right edge in LTR ones, whatever the bidi order of the rest of the line.
    """
    n = len(seq)
    best = None
    i = 0
    while i < n:
        if seq[i].ch in LEADER_CHARS:
            j = i
            while j < n and (seq[j].ch in LEADER_CHARS or (seq[j].ch == ' ' and j + 1 < n and seq[j + 1].ch in LEADER_CHARS)):
                j += 1
            count = sum(1 for k in range(i, j) if seq[k].ch in LEADER_CHARS)
            if count >= 3 and (best is None or count > best[2]):
                best = (i, j, count)
            i = j
        else:
            i += 1
    if best is None:
        return seq
    start, end, count = best
    left, right = seq[:start], seq[end:]
    number_side = left if doc_rtl else right
    number = ''.join(g.ch for g in number_side).strip()
    if re.fullmatch(r'\d{1,4}', number):
        kept = right if doc_rtl else left
    elif count >= 4:
        kept = left + right  # leader without a page number next to it
    else:
        return seq  # a plain "..." in text
    while kept and kept[0].ch == ' ':
        kept = kept[1:]
    while kept and kept[-1].ch == ' ':
        kept = kept[:-1]
    return kept


def _build_lines(glyph_lines: List[List[_Glyph]], doc_rtl: bool, left_margin: float, right_margin: float, page_no: int,
                 bullet_shapes=None) -> List[_Line]:
    lines = []
    bullet_shapes = bullet_shapes or []
    prev = None  # (rtl, text start edge, bottom) of the previous line, for continuation lines
    for raw in glyph_lines:
        seq = _visual_sequence(raw)
        seq = [g for g in seq if not g.bad]
        if not seq or not any(g.ch.strip() for g in seq):
            continue
        x0 = min(g.x0 for g in seq)
        x1 = max(g.x1 for g in seq)
        size = statistics.median(g.size for g in seq)
        right_aligned = x1 >= right_margin - 2 * size and x0 > left_margin + 2 * size
        rtl = _is_rtl_line(seq, doc_rtl, right_aligned)
        # A mostly-English line that continues the RTL line above it (same right edge, stops short
        # of the left margin, e.g. an indented list item wrapping to "2003.") belongs to that RTL
        # paragraph. Full-width or left-aligned English paragraphs do not match (x0 check).
        if (not rtl and doc_rtl and prev and prev[0]
                and abs(x1 - prev[1]) <= 1.5 * size and min(g.top for g in seq) - prev[2] < 1.2 * size
                and x0 > left_margin + 0.1 * max(right_margin - left_margin, 1)):
            rtl = True
        seq = _strip_toc_leader(seq, doc_rtl)
        if not any(g.ch.strip() for g in seq):
            continue
        marker, seq = _split_marker(seq, rtl)
        if not seq:
            continue
        marker_edge = x1 if rtl else x0
        prev = (rtl, max(g.x1 for g in seq) if rtl else min(g.x0 for g in seq), max(g.bottom for g in seq))
        if not marker:
            shape = _find_bullet_shape(bullet_shapes, seq, rtl, size)
            if shape is not None:
                marker, marker_edge = '\u2022', (shape[2] if rtl else shape[0])
        logical = _to_logical(seq, rtl)
        logical = [g for g in logical if not PUA_RE.match(g.ch) or g is logical[0]]
        text = ''.join(g.ch for g in logical)
        visible = [g for g in seq if g.ch.strip()]
        lines.append(_Line(
            glyphs=logical, rtl=rtl, text=text, html=_glyphs_html(logical),
            x0=x0, x1=x1, top=min(g.top for g in seq), bottom=max(g.bottom for g in seq),
            size=size, bold=bool(visible) and all(g.bold for g in visible),
            mono=bool(visible) and all(g.mono for g in visible), page=page_no,
            lm=left_margin, rm=right_margin,
            marker=marker, marker_edge=marker_edge,
        ))
    return lines


def _page_bullet_shapes(page):
    """Small filled vector shapes (Chrome/Skia draws list bullets as curves, not glyphs)."""
    shapes = []
    for obj in list(getattr(page, 'curves', [])) + list(getattr(page, 'rects', [])):
        w, h = obj['x1'] - obj['x0'], obj['bottom'] - obj['top']
        if 1.5 <= w <= 8 and 1.5 <= h <= 8 and abs(w - h) <= 1.5 and obj.get('fill', True):
            shapes.append((obj['x0'], obj['top'], obj['x1'], obj['bottom']))
    return shapes


def _find_bullet_shape(shapes, seq: List[_Glyph], rtl: bool, size: float):
    top = min(g.top for g in seq)
    bottom = max(g.bottom for g in seq)
    edge = max(g.x1 for g in seq) if rtl else min(g.x0 for g in seq)
    for sh in shapes:
        cy = (sh[1] + sh[3]) / 2
        if not (top <= cy <= bottom):
            continue
        dist = (sh[0] - edge) if rtl else (edge - sh[2])
        if 0 <= dist <= 3 * size:
            return sh
    return None


MARKER_RE = re.compile(r'^((\d{1,3}|[א-ת]|[a-zA-Z])[.)]|[\u2022\u25cf\u25cb\u25e6\u25a0\u25a1\u25aa\u25ab\u2023\u2219·*\-\u2013\u2014\u25aa\u25cf\u2022\ue000-\uf8ff])$')


BULLET_ONLY_RE = re.compile(r'^[\u2022\u25cf\u25cb\u25e6\u25aa\u25a0\u2219\ue000-\uf8ff]$')


# Hebrew letter numbering order (final forms excluded), used for <ol start> of "ב." lists
HEBREW_NUMERALS = '\u05d0\u05d1\u05d2\u05d3\u05d4\u05d5\u05d6\u05d7\u05d8\u05d9\u05db\u05dc\u05de\u05e0\u05e1\u05e2\u05e4\u05e6\u05e7\u05e8\u05e9\u05ea'
WINGDING_BULLETS = set('\u00a7\u00d8\u00fcvqn\u00a8')


def _split_marker(seq: List[_Glyph], rtl: bool):
    """Detach a list label drawn at the start edge (right edge for RTL) and separated by a gap."""
    if len(seq) < 3:
        return '', seq
    ordered = seq[::-1] if rtl else seq
    cluster = []
    for g in ordered:
        if g.ch == ' ':
            break
        cluster.append(g)
        if len(cluster) > 4:
            return '', seq
    if not cluster or len(cluster) == len(seq):
        return '', seq
    label = ''.join(g.ch for g in (cluster if rtl else cluster))
    # RTL: glyphs were collected right-to-left, which is already logical order ("1." / "א.")
    if len(cluster) == 1 and ((label == 'o' and cluster[0].mono) or
                              (label in WINGDING_BULLETS and re.search(r'wingding|symbol', cluster[0].font, re.I))):
        label = '\u25e6'  # Word draws sub-bullets as "o" in Courier New or as Wingdings glyphs
    if not MARKER_RE.match(label):
        # Some producers (xhtml2pdf) draw RTL bullets at the far edge: accept a lone bullet glyph there
        far = seq[0] if rtl else seq[-1]
        near = seq[1] if rtl else seq[-2]
        if near.ch == ' ' and BULLET_ONLY_RE.match(far.ch):
            rest = seq[2:] if rtl else seq[:-2]
            return far.ch, rest
        return '', seq
    rest = ordered[len(cluster):]
    while rest and rest[0].ch == ' ':
        rest = rest[1:]
    rest = rest[::-1] if rtl else rest
    return label, rest


def _inside(bbox, g_or_c) -> bool:
    x0, top, x1, bottom = bbox
    if isinstance(g_or_c, dict):
        cx = (g_or_c['x0'] + g_or_c['x1']) / 2
        cy = (g_or_c['top'] + g_or_c['bottom']) / 2
    else:
        cx = (g_or_c.x0 + g_or_c.x1) / 2
        cy = (g_or_c.top + g_or_c.bottom) / 2
    return x0 - 1 <= cx <= x1 + 1 and top - 1 <= cy <= bottom + 1


def _strip_marker(line: _Line, regex) -> str:
    """Line HTML without the leading list marker."""
    m = regex.match(line.text)
    return _glyphs_html(line.glyphs[len(m.group(0)):]) if m else line.html


MAX_PDF_PAGES = 300        # a longer file is refused (a book is split first) — security audit 2026-11-06, 2-M2
MAX_OCR_PAGES = 40         # pages that may go to OCR in one import (Tesseract takes seconds to minutes per page)
OCR_BUDGET_S = 600         # …and the total time they may take; later pages are kept as pictures


def import_pdf(data: bytes, upload_dir: str) -> ImportResult:
    try:
        import pdfplumber
    except ImportError:
        raise ImportFailed("ספריית pdfplumber אינה מותקנת בשרת")

    warnings: List[str] = []
    images = 0
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception:
        raise ImportFailed("לא ניתן לקרוא את קובץ ה-PDF (ייתכן שהוא פגום או מוגן בסיסמה)")

    with pdf:
        n_pages = max(1, len(pdf.pages))
        if n_pages > MAX_PDF_PAGES:
            raise ImportFailed(f"קובץ ה-PDF ארוך מדי לייבוא ({n_pages} עמודים, מקסימום {MAX_PDF_PAGES}) — יש לפצל אותו")
        ocr_state = {"pages": 0, "deadline": time.monotonic() + OCR_BUDGET_S}

        def ocr_words(page):
            """OCR of a page within the import's page / time budget; None = not available (the page stays a picture)."""
            if ocr_state["pages"] >= MAX_OCR_PAGES or time.monotonic() > ocr_state["deadline"]:
                if not ocr_state.get("warned"):
                    ocr_state["warned"] = True
                    warnings.append(f"זיהוי הטקסט (OCR) הוגבל ל-{MAX_OCR_PAGES} עמודים / {OCR_BUDGET_S // 60} דקות — שאר העמודים נשארו כתמונות")
                return None
            ocr_state["pages"] += 1
            return kb_ocr.ocr_page_words(page)
        broken_pages = scanned_pages = unreadable_pages = image_only_pages = 0

        # Pass 1: choose a text source per page (text layer / repaired layer / OCR)
        sources: List[Optional[_PageText]] = []
        for page_no, page in enumerate(pdf.pages):
            chars = page.chars
            visible = [c for c in chars if (c.get('text') or '').strip()]
            if _text_layer_broken(chars):
                words = ocr_words(page)
                if words is None:
                    sources.append(None)  # no OCR available: page is kept as an image
                    unreadable_pages += 1
                    continue
                sources.append(_PageText(page, 'broken', page_no, words))
                broken_pages += 1
            elif len(visible) < 15 and page.images:
                big = [im for im in page.images
                       if (im['x1'] - im['x0']) * (im['bottom'] - im['top']) > 0.4 * float(page.width) * float(page.height)]
                words = ocr_words(page) if big else None
                if big and words is not None and sum(len(w.text) for w in words) >= 20:
                    sources.append(_PageText(page, 'scanned', page_no, words))
                    scanned_pages += 1
                elif big:
                    sources.append(None)
                    if words is None:
                        unreadable_pages += 1   # no OCR engine
                    else:
                        image_only_pages += 1   # OCR found no text (photo, diagram)
                else:
                    sources.append(_PageText(page, 'normal', page_no))
            else:
                sources.append(_PageText(page, 'normal', page_no))

        # Document-level direction and body font size (placeholders in broken pages are Hebrew glyphs)
        heb_count = latin_count = 0
        size_hist = {}
        for src in sources:
            if src is None:
                continue
            for g in src.glyphs:
                if not g.ch.strip():
                    continue
                if g.bad or HEBREW_RE.match(g.ch):
                    heb_count += 1
                elif g.ch.isalpha():
                    latin_count += 1
                sz = round(g.size * 2) / 2
                size_hist[sz] = size_hist.get(sz, 0) + 1
        doc_rtl = heb_count >= 0.3 * max(1, heb_count + latin_count)
        body_size = max(size_hist, key=size_hist.get) if size_hist else 11

        items = []  # (page, top, kind, payload)
        edge_texts = {}

        # Logos / bands repeated at the same place on most pages belong to the page template
        image_sig_pages = {}
        for page_no, page in enumerate(pdf.pages):
            for im in page.images:
                sig = (round(im['x0'] / 3), round(im['top'] / 3), round((im['x1'] - im['x0']) / 3), round((im['bottom'] - im['top']) / 3))
                image_sig_pages.setdefault(sig, set()).add(page_no)
        repeated_images = {sig for sig, pages in image_sig_pages.items() if len(pages) >= max(3, 0.5 * n_pages)}
        # the same picture at the same place on every page of a short document (a slide's logo / footer icons): kept once,
        # on its first page (2026-10-22)
        template_images = {sig for sig, pages in image_sig_pages.items() if n_pages >= 2 and len(pages) == n_pages}
        _MIRROR_SINGLE_BRACKETS.set(_detect_bracket_mirroring(pdf.pages))

        for page_no, (page, text) in enumerate(zip(pdf.pages, sources)):
            width, height = float(page.width), float(page.height)

            if text is None:
                src = _render_region(page, (0, 0, width, height), upload_dir, resolution=150)
                if src:
                    items.append((page_no, 0, 'img', src))
                    images += 1
                continue

            # Tables (ruled; also found on scanned pages when the lines are vector graphics)
            table_boxes = []
            try:
                tables = page.find_tables() if text.mode != 'scanned' else []
            except Exception:
                tables = []
            # A «table» as big as the page is its background / frame (PowerPoint slides: a white rectangle under everything)
            # — as a table it swallowed the whole page into one note box and hid its pictures (customer PDF 2026-10-22)
            tables = [t for t in tables if (t.bbox[2] - t.bbox[0]) * (t.bbox[3] - t.bbox[1]) < PAGE_FRAME * width * height]

            # A big picture with text laid over it (a floor plan with labels, arrows, boxes) is one figure: rendered whole,
            # its labels are not cut into paragraphs (they mean something only on the picture)
            figures = _figure_regions(page, text, tables, width, height) if text.mode == 'normal' else []
            for fb in figures:
                src = _render_region(page, fb, upload_dir, resolution=150)
                if src:
                    items.append((page_no, fb[1], 'img', src))
                    images += 1
            in_figure = lambda g: any(_inside(fb, g) for fb in figures)  # noqa: E731
            tables = [t for t in tables if not any(_overlap(fb, t.bbox) for fb in figures)]
            for table in tables:
                table_boxes.append(table.bbox)
                html_table = _pdf_table_html(page, table, doc_rtl, page_no, text)
                if html_table:
                    items.append((page_no, table.bbox[1], 'table', html_table))

            # Images (skip icons/decorations, anything inside tables, and the page scan itself)
            for im in page.images if text.mode != 'scanned' else []:
                x0, top, x1, bottom = max(0, im['x0']), max(0, im['top']), min(width, im['x1']), min(height, im['bottom'])
                if x1 - x0 < 24 or bottom - top < 24:
                    continue
                if any(_inside(fb, {'x0': x0, 'x1': x1, 'top': top, 'bottom': bottom}) for fb in figures):
                    continue
                if any(_inside(b, {'x0': x0, 'x1': x1, 'top': top, 'bottom': bottom}) for b in table_boxes):
                    continue
                sig = (round(im['x0'] / 3), round(im['top'] / 3), round((im['x1'] - im['x0']) / 3), round((im['bottom'] - im['top']) / 3))
                if sig in repeated_images or (sig in template_images and page_no != min(image_sig_pages[sig])):
                    continue
                if sig in template_images and max(x1 - x0, bottom - top) < 60 and (top < 0.07 * height or bottom > 0.93 * height):
                    continue                    # the footer's / header's little icons (phone, fax…) — like its text, not content
                src = _render_region(page, (x0, top, x1, bottom), upload_dir)
                if src:
                    items.append((page_no, top, 'img', src))
                    images += 1

            # Text outside tables
            shapes = [sh for sh in _page_bullet_shapes(page)
                      if not any(_inside(b, {'x0': sh[0], 'x1': sh[2], 'top': sh[1], 'bottom': sh[3]}) for b in table_boxes)]
            outside_tables = lambda g: not any(_inside(b, g) for b in table_boxes) and not in_figure(g)  # noqa: E731
            for line in text.lines(outside_tables, doc_rtl, page_no, shapes):
                in_edge = line.top < 0.07 * height or line.bottom > 0.93 * height
                if in_edge and PAGE_NUMBER_RE.match(line.text):
                    continue
                if in_edge:
                    edge_texts.setdefault(_edge_key(line.text), set()).add(page_no)
                items.append((page_no, line.top, 'line', line))

    # Running headers/footers repeated on most pages
    repeated = {t for t, pages in edge_texts.items() if n_pages >= 2 and len(pages) >= max(2, n_pages * 0.5)}
    items = [it for it in items if not (it[2] == 'line' and _edge_key(it[3].text) in repeated)]
    # the same line at the same place on every page (a slide's header band below the logo): kept on its first page only
    same_place: dict = {}
    for it in items:
        if it[2] == 'line' and len(it[3].text.strip()) >= 8:
            same_place.setdefault((_edge_key(it[3].text), round(it[1] / 4)), set()).add(it[0])
    banner = {k: min(v) for k, v in same_place.items() if n_pages >= 2 and len(v) == n_pages}
    items = [it for it in items if not (it[2] == 'line' and banner.get((_edge_key(it[3].text), round(it[1] / 4)), it[0]) != it[0])]
    items.sort(key=lambda it: (it[0], it[1]))

    html_out = _pdf_blocks_to_html(items, body_size)
    if broken_pages:
        warnings.append(f"שכבת הטקסט ב-PDF פגומה ב-{broken_pages} עמודים; הטקסט בעברית זוהה באמצעות OCR – מומלץ לעבור על התוכן")
    if scanned_pages:
        warnings.append(f"{scanned_pages} עמודים סרוקים זוהו באמצעות OCR – מומלץ לעבור על התוכן")
    if image_only_pages:
        warnings.append(f"{image_only_pages} עמודים ללא טקסט יובאו כתמונה")
    if unreadable_pages:
        warnings.append(f"{unreadable_pages} עמודים יובאו כתמונה: לא ניתן לחלץ מהם טקסט (OCR אינו זמין בשרת)")
    title = ''
    m = re.search(r'<h1[^>]*>(.*?)</h1>', html_out, re.S)
    if m:
        title = BeautifulSoup(m.group(1), 'html.parser').get_text(strip=True)
    return ImportResult(title=title, html=html_out, images=images, warnings=warnings)


def pdf_pages_html(data: bytes, upload_dir: str, resolution: int = 144) -> str:
    """Every page as a picture — for a designed PDF whose text layer is damaged (the library keeps the original anyway)."""
    try:
        import pdfplumber
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception:
        raise ImportFailed("לא ניתן לקרוא את קובץ ה-PDF (ייתכן שהוא פגום או מוגן בסיסמה)")
    out = []
    with pdf:
        for page in pdf.pages[:60]:
            url = _render_region(page, (0, 0, float(page.width), float(page.height)), upload_dir, resolution)
            if url:
                out.append(f'<p><img src="{url}" alt=""></p>')
    if not out:
        raise ImportFailed("לא ניתן להציג את עמודי ה-PDF")
    return ''.join(out)


PAGE_FRAME = 0.85          # a found «table» covering this share of the page is the page's frame / background
FIGURE_AREA = 0.2          # a picture this big with ≥ FIGURE_GLYPHS characters over it is a figure (a plan, a diagram)
FIGURE_GLYPHS = 20


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _figure_regions(page, text: '_PageText', tables, width: float, height: float) -> List[tuple]:
    """Boxes of the page's figures: a big picture with text over it, grown to take in the tables / text lines that stick
    out of it (labels at its edge), so the rendered picture is whole."""
    out = []
    for im in page.images:
        box = [max(0, im['x0']), max(0, im['top']), min(width, im['x1']), min(height, im['bottom'])]
        if (box[2] - box[0]) * (box[3] - box[1]) < FIGURE_AREA * width * height:
            continue
        if sum(1 for g in text.glyphs if g.ch.strip() and _inside(box, g)) < FIGURE_GLYPHS:
            continue
        grown = True
        while grown:
            grown = False
            parts = [t.bbox for t in tables] + [(ln[0].x0, ln[0].top, ln[-1].x1, ln[-1].bottom) for ln in _group_lines(
                [g for g in text.glyphs if g.ch.strip()]) if ln]
            for b in parts:
                b = (min(b[0], b[2]), b[1], max(b[0], b[2]), b[3])
                if _overlap(box, b) and not (box[0] <= b[0] and box[1] <= b[1] and b[2] <= box[2] and b[3] <= box[3]):
                    nb = [min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3])]
                    if nb != box:
                        box, grown = nb, True
        out.append(tuple(box))
    return out


def _edge_key(text: str) -> str:
    """Running header/footer identity: page numbers differ from page to page."""
    return re.sub(r'\d+', '#', _norm_text(text))


def _render_region(page, bbox, upload_dir: str, resolution: int = 144) -> Optional[str]:
    try:
        img = page.crop(bbox).to_image(resolution=resolution).original
        buf = io.BytesIO()
        img.convert('RGB').save(buf, format='PNG', optimize=True)
        return _save_image_bytes(buf.getvalue(), 'png', upload_dir, prefix='imported_pdf')
    except Exception:
        return None


def _pdf_table_html(page, table, doc_rtl: bool, page_no: int, text: '_PageText') -> str:
    rows_html = []
    table_rtl = None
    all_cells_text = []
    parsed_rows = []
    for row in table.rows:
        cells = [c for c in row.cells if c is not None]
        parsed = []
        for bbox in cells:
            lines = text.lines(lambda g, bb=bbox: _inside(bb, g), doc_rtl, page_no, margins=(bbox[0], bbox[2]))
            cell_html = '<br>'.join(l.html for l in lines)
            bold = bool(lines) and all(l.bold for l in lines)
            plain_html = '<br>'.join(_heading_html(l) for l in lines)  # used if this turns out to be a header cell
            parsed.append((bbox[0], cell_html, bold, ' '.join(l.text for l in lines), plain_html))
            all_cells_text.append(' '.join(l.text for l in lines))
        parsed_rows.append(parsed)
    if not any(t.strip() for t in all_cells_text):
        return ''
    # A "table" with at most one non-empty cell per row is a bordered note box, not data
    if all(sum(1 for p in parsed if p[3].strip()) <= 1 for parsed in parsed_rows):
        paragraphs: List[tuple] = []  # (bold, [html parts])
        for parsed in parsed_rows:
            cell = next((p for p in parsed if p[3].strip()), None)
            if cell is None:
                continue
            if paragraphs and paragraphs[-1][0] == cell[2]:
                paragraphs[-1][1].append(cell[1])
            else:
                paragraphs.append((cell[2], [cell[1]]))
        body = ''.join('<p>' + ' '.join(parts).replace('<br>', ' ') + '</p>' for _, parts in paragraphs)
        return f'<div class="kb-callout" data-variant="info">{body}</div>'
    joined = ' '.join(all_cells_text)
    heb = len(HEBREW_RE.findall(joined))
    latin = len(re.findall(r'[A-Za-z]', joined))
    table_rtl = heb >= 0.3 * max(1, heb + latin) if (heb or latin) else doc_rtl

    for r_idx, parsed in enumerate(parsed_rows):
        parsed.sort(key=lambda p: p[0], reverse=table_rtl)  # RTL: rightmost column is the first cell
        header = r_idx == 0 and all(p[2] for p in parsed if p[3].strip()) and any(p[3].strip() for p in parsed)
        tag = 'th' if header else 'td'
        cells = ''.join(f'<{tag}>{p[4] if header else p[1]}</{tag}>' for p in parsed)
        rows_html.append((header, f'<tr>{cells}</tr>'))

    head = ''.join(r for h, r in rows_html if h)
    body = ''.join(r for h, r in rows_html if not h)
    return f'<table>{"<thead>" + head + "</thead>" if head else ""}<tbody>{body}</tbody></table>'


def _first_word_width(line: _Line) -> float:
    word = []
    for g in line.glyphs:
        if g.ch == ' ':
            break
        word.append(g)
    return (max(g.x1 for g in word) - min(g.x0 for g in word)) if word else 0


def _heading_html(line: _Line) -> str:
    # Headings are bold by nature; don't wrap the whole text in <strong>
    return _glyphs_html([_Glyph(g.ch, g.x0, g.x1, g.top, g.bottom, g.size, False, g.italic, g.mono) for g in line.glyphs]) \
        if line.bold else line.html


def _pdf_blocks_to_html(items, body_size: float) -> str:
    lines = [it[3] for it in items if it[2] == 'line']
    heading_sizes = sorted({round(l.size, 1) for l in lines if l.size >= body_size * 1.15 and not l.mono}, reverse=True)
    level_for = {s: min(i + 1, 3) for i, s in enumerate(heading_sizes)}

    out: List[str] = []
    para: List[_Line] = []
    code: List[_Line] = []
    # Nested lists: stack of {'tag', 'indent', 'items': [{'parts': [...], 'children': [...]}]}
    list_stack: List[dict] = []
    list_root: Optional[dict] = None
    list_marker_line: Optional[_Line] = None
    prev_line: Optional[_Line] = None

    def close_para():
        nonlocal para
        if para:
            out.append('<p>' + ' '.join(l.html for l in para) + '</p>')
            para = []

    def close_code():
        nonlocal code
        if code:
            out.append('<pre>' + html.escape('\n'.join(l.text for l in code)) + '</pre>')
            code = []

    def render_list(node) -> str:
        lis = ''.join('<li>' + ' '.join(it['parts']) + ''.join(render_list(c) for c in it['children']) + '</li>'
                      for it in node['items'])
        start = f' start="{node["start"]}"' if node.get('start', 1) > 1 else ''
        style = ' style="list-style-type: hebrew;"' if node.get('hebrew') else ''
        return f"<{node['tag']}{start}{style}>{lis}</{node['tag']}>"

    def close_list():
        nonlocal list_stack, list_root, list_marker_line
        if list_root:
            out.append(render_list(list_root))
        list_stack, list_root, list_marker_line = [], None, None

    def add_list_item(tag: str, line: _Line, item_html: str):
        nonlocal list_root, list_marker_line
        indent = (line.rm - line.marker_edge) if line.rtl else (line.marker_edge - line.lm)
        step = 0.8 * max(line.size, 1)
        while len(list_stack) > 1 and indent < list_stack[-1]['indent'] - step:
            list_stack.pop()
        if list_stack and indent > list_stack[-1]['indent'] + step and list_stack[-1]['items']:
            child = {'tag': tag, 'indent': indent, 'items': [],
                     'hebrew': bool(re.match(r'[\u05d0-\u05ea][.)]', line.marker or ''))}
            list_stack[-1]['items'][-1]['children'].append(child)
            list_stack.append(child)
        elif not list_stack:
            number = re.match(r'\d+', line.marker or '')
            letter = HEBREW_NUMERALS.find((line.marker or ' ')[0])
            start = int(number.group(0)) if number else (letter + 1 if letter >= 0 else 1)
            list_root = {'tag': tag, 'indent': indent, 'items': [], 'start': start,
                         'hebrew': bool(re.match(r'[\u05d0-\u05ea][.)]', line.marker or ''))}
            list_stack.append(list_root)
        list_stack[-1]['items'].append({'parts': [item_html], 'children': []})
        list_marker_line = line

    def close_all():
        close_para()
        close_code()
        close_list()

    for page_no, top, kind, payload in items:
        if kind != 'line':
            close_all()
            prev_line = None
            out.append(payload if kind == 'table' else f'<p><img src="{payload}" alt=""></p>')
            continue

        line: _Line = payload
        gap = (line.top - prev_line.bottom) if prev_line and prev_line.page == line.page else 999
        close_gap = gap < (1.0 if line.ocr else 0.7) * max(line.size, 1)

        if line.mono:
            if not code or not (gap < 2.5 * line.size):  # paragraph spacing between code lines
                close_all()
            code.append(line)
            prev_line = line
            continue
        close_code()

        level = level_for.get(round(line.size, 1))
        if level:
            close_all()
            # Multi-line headings of the same size are merged
            number = f'{html.escape(line.marker)} ' if line.marker and NUMBER_RE.match(line.marker + ' ') else ''
            if out and prev_line and close_gap and round(prev_line.size, 1) == round(line.size, 1) and out[-1].startswith(f'<h{level}>'):
                out[-1] = out[-1][:-len(f'</h{level}>')] + ' ' + number + _heading_html(line) + f'</h{level}>'
            else:
                out.append(f'<h{level}>{number}{_heading_html(line)}</h{level}>')
            prev_line = line
            continue

        item_tag, item_html = None, None
        if line.marker:
            item_tag = 'ol' if NUMBER_RE.match(line.marker + ' ') else 'ul'
            item_html = line.html
        else:
            bullet = BULLET_RE.match(line.text)
            number = None if bullet else NUMBER_RE.match(line.text)
            if bullet or number:
                item_tag = 'ul' if bullet else 'ol'
                item_html = _strip_marker(line, BULLET_RE if bullet else NUMBER_RE)
        # "1. Step title" in bold is a numbered heading, not a one-item list (keeps its number)
        if item_tag == 'ol' and line.bold and not line.mono and len(line.text) <= 70 and line.marker:
            close_all()
            out.append(f'<h3>{html.escape(line.marker)} {_heading_html(line)}</h3>')
            prev_line = line
            continue
        if item_tag:
            close_para()
            close_code()
            if list_root is not None and list_root['tag'] != item_tag and len(list_stack) == 1:
                close_list()  # e.g. a bullet list directly followed by a numbered one
            add_list_item(item_tag, line, item_html)
            prev_line = line
            continue

        if list_root is not None and list_marker_line and close_gap:
            m = list_marker_line
            # Continuation of the item text: starts inside the item's text column, not at the label
            indented = (line.x1 < m.marker_edge - 0.8 * line.size) if line.rtl else (line.x0 > m.marker_edge + 0.8 * line.size)
            if indented:
                list_stack[-1]['items'][-1]['parts'].append(line.html)
                prev_line = line
                continue
        close_list()

        if para:
            last = para[-1]
            # A line that stops well before the far margin ends its paragraph
            slack = 0.15 * max(last.rm - last.lm, 1)
            free_space = (last.x0 - last.lm) if last.rtl else (last.rm - last.x1)
            # ...unless the next line's first word simply did not fit there
            reaches_far_edge = free_space <= slack or free_space <= _first_word_width(line) + 2 * line.size
            same_style = last.rtl == line.rtl and abs(last.size - line.size) < 0.6
            if not (close_gap and same_style and reaches_far_edge):
                close_para()

        if line.bold and len(line.text) <= 70 and not para and not close_gap:
            out.append(f'<h3>{_heading_html(line)}</h3>')
            prev_line = line
            continue

        para.append(line)
        prev_line = line

    close_all()
    return ''.join(out)


