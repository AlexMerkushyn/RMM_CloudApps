"""
Shared HTML pipeline for knowledge-base articles (portfolio KB and internal KMS).

prepare_article_html() is the single entry point used on every save and import:
  1. data:image/* URIs (pasted screenshots) are written to data/uploads and replaced by /static URLs
  2. bleach sanitization with a CSS sanitizer (inline styles survive, scripts/handlers do not)
  3. &nbsp; produced by Quill 2 between words is turned back into normal spaces
"""
import base64
import binascii
import os
import re
import uuid

import bleach
from bleach.css_sanitizer import CSSSanitizer
from bs4 import BeautifulSoup, NavigableString

UPLOAD_DIR = "data/uploads"

ALLOWED_TAGS = [
    # text blocks
    'p', 'div', 'span', 'br', 'hr', 'blockquote', 'pre', 'code', 'kbd', 'samp',
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
    # inline formatting
    'b', 'strong', 'i', 'em', 'u', 's', 'strike', 'del', 'ins', 'sub', 'sup', 'mark', 'small', 'abbr', 'q', 'cite',
    'a', 'img',
    # lists
    'ul', 'ol', 'li', 'dl', 'dt', 'dd',
    # tables
    'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td', 'caption', 'colgroup', 'col',
    # structure
    'figure', 'figcaption', 'section', 'article', 'header', 'footer', 'aside', 'details', 'summary',
]

_COMMON_ATTRS = ['class', 'style', 'dir', 'lang', 'title', 'align']
# Editor data attributes: TipTap (task lists, callouts, highlight colours, column widths) and legacy
# quill-better-table (keeps its table structure in data-*; dropping them corrupted tables on reload)
_QUILL_DATA_ATTRS = ['data-type', 'data-checked', 'data-variant', 'data-color', 'data-colwidth',
                     'data-list', 'data-language', 'data-row', 'data-cell', 'data-rowspan', 'data-colspan']

_SAFE_IMG_SRC = re.compile(r'^(https?://|/static/|data:image/(png|jpe?g|gif|webp);base64,)', re.I)
_SAFE_HREF = re.compile(r'^(https?://|mailto:|tel:|/|#)', re.I)


def _allow_attr(tag, name, value):
    if name in _COMMON_ATTRS or name in _QUILL_DATA_ATTRS:
        return True
    if tag == 'a':
        if name == 'href':
            return bool(_SAFE_HREF.match(value.strip()))
        return name in ('target', 'rel', 'data-id')
    if tag == 'img':
        if name == 'src':
            return bool(_SAFE_IMG_SRC.match(value.strip()))
        return name in ('alt', 'width', 'height', 'loading')
    if tag in ('td', 'th'):
        return name in ('colspan', 'rowspan', 'scope', 'width', 'valign')
    if tag == 'col':
        return name in ('span', 'width')
    if tag == 'ol':
        return name in ('start', 'type', 'reversed')
    if tag == 'li':
        return name == 'value'
    if tag == 'table':
        return name in ('border', 'cellpadding', 'cellspacing', 'width')
    if tag == 'details':
        return name == 'open'
    return False


CSS_SANITIZER = CSSSanitizer(allowed_css_properties=[
    'color', 'background', 'background-color',
    'font-size', 'font-weight', 'font-style', 'font-family', 'text-decoration', 'line-height', 'letter-spacing',
    'text-align', 'direction', 'unicode-bidi', 'vertical-align', 'white-space', 'text-indent',
    'width', 'max-width', 'min-width', 'height', 'max-height',
    'margin', 'margin-top', 'margin-bottom', 'margin-left', 'margin-right', 'margin-inline-start', 'margin-inline-end',
    'padding', 'padding-top', 'padding-bottom', 'padding-left', 'padding-right', 'padding-inline-start', 'padding-inline-end',
    'border', 'border-top', 'border-bottom', 'border-left', 'border-right', 'border-color', 'border-style',
    'border-width', 'border-radius', 'border-collapse', 'border-spacing',
    'list-style-type', 'display', 'float', 'clear', 'gap', 'justify-content', 'align-items', 'flex-wrap',
    'box-shadow', 'opacity', 'overflow', 'overflow-x',
])


_DROP_WITH_CONTENT = re.compile(
    r'<(script|style|noscript|iframe|object|embed|template|svg|math|head|title)\b[^>]*>.*?</\1\s*>', re.I | re.S)


def sanitize_article_html(html_str: str) -> str:
    if not html_str:
        return ""
    # bleach strip=True keeps the text of removed tags; these must disappear with their content
    html_str = _DROP_WITH_CONTENT.sub('', html_str)
    return bleach.clean(
        html_str,
        tags=ALLOWED_TAGS,
        attributes=_allow_attr,
        protocols=['http', 'https', 'mailto', 'tel', 'data'],  # data: is further restricted to images in _allow_attr
        css_sanitizer=CSS_SANITIZER,
        strip=True,
        strip_comments=True,
    )


_DATA_IMG_RE = re.compile(r'''src=(["'])data:image/(png|jpe?g|gif|webp);base64,([A-Za-z0-9+/=\s]+)\1''', re.I)


def extract_data_images(html_str: str, upload_dir: str = UPLOAD_DIR) -> str:
    """Store inline base64 images as files and reference them via /static (keeps articles small)."""
    if not html_str or 'data:image' not in html_str:
        return html_str

    def _save(match):
        ext = match.group(2).lower().replace('jpeg', 'jpg')
        try:
            data = base64.b64decode(re.sub(r'\s+', '', match.group(3)), validate=True)
        except (binascii.Error, ValueError):
            return match.group(0)
        os.makedirs(upload_dir, exist_ok=True)
        filename = f"pasted_{uuid.uuid4().hex}.{ext}"
        with open(os.path.join(upload_dir, filename), "wb") as f:
            f.write(data)
        return f'src="/static/{filename}"'

    return _DATA_IMG_RE.sub(_save, html_str)


_PRESERVE_WS_TAGS = {'pre', 'code', 'kbd', 'samp'}


def normalize_nbsp(html_str: str) -> str:
    """
    Quill 2's getSemanticHTML() writes every space as &nbsp;, which disables word wrapping.
    Replace single non-breaking spaces with normal ones (runs of 2+ are kept so intentional spacing survives).
    """
    if not html_str or ('&nbsp;' not in html_str and '\xa0' not in html_str):
        return html_str
    soup = BeautifulSoup(html_str, 'html.parser')
    for node in list(soup.find_all(string=True)):
        if '\xa0' not in node:
            continue
        if any(p.name in _PRESERVE_WS_TAGS for p in node.parents if p.name):
            continue
        fixed = re.sub(r'(?<![\xa0 ])\xa0(?![\xa0 ])', ' ', str(node))
        if fixed != str(node):
            node.replace_with(NavigableString(fixed))
    return str(soup)


def prepare_article_html(html_str: str, upload_dir: str = UPLOAD_DIR) -> str:
    """Full pipeline applied to article content before it is stored."""
    if not html_str:
        return ""
    html_str = extract_data_images(html_str, upload_dir)
    html_str = sanitize_article_html(html_str)
    return normalize_nbsp(html_str)
