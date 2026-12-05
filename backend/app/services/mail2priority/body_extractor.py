"""
app/services/mail2priority/body_extractor.py — extracts the "clean" email text for a ticket.

Only the customer's new text goes into the ticket (a NEW ticket also gets the quoted earlier correspondence under it —
`extract_thread_text`, owner 2026-12-04):
  - no quote of the previous correspondence (Gmail/Outlook/Apple/Thunderbird);
  - no signature (mail client signature blocks, "-- ", "Sent from my iPhone",
    closing phrases such as "בברכה," / "Best regards" and everything after them);
  - no formatting: colors, fonts, tables and images are dropped,
    only paragraphs and line breaks are kept.

For forwarded emails (FW:/Fwd:) the forwarded part is kept — it usually holds the actual request.

Priority stores text in cp1255: characters outside this encoding (Cyrillic, emoji, Arabic)
turn into "?". So they are sent as HTML entities (&#1082;), which
Priority stores as is.
"""
import html
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

from lxml import etree
from lxml import html as lxml_html

TZ = ZoneInfo("Asia/Jerusalem")

SEPARATOR_LINE = "-" * 25
FOOTER_LINE = "_" * 27

# ─── Structural markers in HTML ───────────────────────────────────────────────
# Removed together with their content
_REMOVE_XPATH = [
    "//script", "//style", "//head", "//title", "//img",
    "//blockquote",
    "//*[contains(concat(' ', normalize-space(@class), ' '), ' gmail_quote ')]",
    "//*[contains(concat(' ', normalize-space(@class), ' '), ' gmail_signature ')]",
    "//*[contains(@class, 'moz-cite-prefix')]",
    "//*[contains(@class, 'moz-signature')]",
    "//*[contains(translate(@id, 'SIGNATURE', 'signature'), 'signature')]",
    "//*[contains(translate(@class, 'SIGNATURE', 'signature'), 'signature')]",
    "//*[@data-smartmail='gmail_signature']",
]
# Start of a quote: the element itself and everything after it in the document are removed
_CUT_FROM_XPATH = [
    "//*[@id='divRplyFwdMsg']",
    "//*[@id='x_divRplyFwdMsg']",
    "//*[@id='appendonsend']",
    "//hr[@id='stopSpelling']",
    "//*[contains(@class, 'OutlookMessageHeader')]",
    # Outlook desktop: "From: / Sent:" block with a top border
    "//div[contains(translate(@style, ' ', ''), 'border-top:solid#E1E1E1')]",
    "//div[contains(translate(@style, ' ', ''), 'border-top:solid#B5C4DF')]",
]

_BLOCK_TAGS = {
    "p", "div", "br", "li", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6",
    "pre", "hr", "ul", "ol", "section", "article", "header", "footer",
}

# ─── Text markers ─────────────────────────────────────────────────────────────
# Russian-language markers are written as \u escapes: "Original Message", "From",
# "Sent from", "Regards", "Thanks (in advance)", "All the best", "forwarded".
_REPLY_HEADER_RE = re.compile(
    r"^\s*("
    r"-{2,}\s*(Original Message|\u0418\u0441\u0445\u043e\u0434\u043d\u043e\u0435 \u0441\u043e\u043e\u0431\u0449\u0435\u043d\u0438\u0435|הודעה מקורית|Ursprüngliche Nachricht)\s*-{2,}"
    r"|_{10,}"
    r"|(From|Von|De|\u041e\u0442|מאת)\s*:\s*.+"
    r"|On\s.+wrote:"
    r"|Le\s.+a écrit\s*:"
    r"|בתאריך\s.+(כתב|כתבה|נכתב).*:"
    r"|.+\d{1,2}:\d{2}.*<[^>]+@[^>]+>\s*:"          # Gmail: "..., 21:24 Name <a@b>:"
    r"|\d{1,2}[./]\d{1,2}[./]\d{2,4}.*<[^>]+@[^>]+>\s*:?"
    r")\s*$",
    re.IGNORECASE,
)
_SIGNATURE_START_RE = re.compile(
    r"^\s*("
    r"--\s*"
    r"|Sent from my .+|Sent from (Mail|Outlook|Yahoo).*|Get Outlook for .+"
    r"|נשלח מה-?.+|נשלח מ.+(iPhone|Android|Samsung|Outlook).*|השג את Outlook.*"
    r"|\u041e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d\u043e \u0441 .+"
    r")\s*$",
    re.IGNORECASE,
)
_CLOSING_RE = re.compile(
    r"^\s*("
    r"בברכה|בברכה רבה|בברכת .+|בכבוד רב|תודה( רבה)?( מראש)?|המון תודה|ביי"
    r"|Best( regards)?|Kind regards|Regards|Warm regards|Best wishes|Thanks( a lot)?( in advance)?|Thank you|Cheers|Sincerely"
    r"|\u0421 \u0443\u0432\u0430\u0436\u0435\u043d\u0438\u0435\u043c|\u0421\u043f\u0430\u0441\u0438\u0431\u043e( \u0437\u0430\u0440\u0430\u043d\u0435\u0435)?|\u0412\u0441\u0435\u0433\u043e \u0434\u043e\u0431\u0440\u043e\u0433\u043e"
    r")\s*[,.!]*\s*$",
    re.IGNORECASE,
)
_FORWARD_SUBJECT_RE = re.compile(r"^\s*(fw|fwd|הועבר|\u043f\u0435\u0440\u0435\u0441\u043b)\s*:", re.IGNORECASE)


# ─── HTML → text ──────────────────────────────────────────────────────────────
def _remove_with_following(el) -> None:
    """Removes the element and everything after it in document order."""
    node = el
    while node is not None and node.getparent() is not None:
        parent = node.getparent()
        for sib in list(node.itersiblings()):
            parent.remove(sib)
        node = parent
    el.getparent().remove(el)


def _html_to_text(raw_html: str, cut_quotes: bool) -> str:
    try:
        doc = lxml_html.document_fromstring(raw_html)
    except (etree.ParserError, ValueError):
        return ""

    if cut_quotes:
        for xp in _CUT_FROM_XPATH:
            found = doc.xpath(xp)
            if found and found[0].getparent() is not None:
                _remove_with_following(found[0])
                break
        xpaths = _REMOVE_XPATH
    else:
        xpaths = [x for x in _REMOVE_XPATH if "quote" not in x and "blockquote" not in x and "cite" not in x]

    for xp in xpaths:
        for el in doc.xpath(xp):
            if el.getparent() is not None:
                el.drop_tree()

    return _render_text(doc.body if doc.find("body") is not None else doc)


def _render_text(root) -> str:
    """
    Tree walk: block elements start a new line, <br> is a line break.
    An empty line is kept only where the email has one (empty paragraph, <br><br>).
    """
    lines: list[str] = []
    buf: list[str] = []

    def flush(force_empty: bool = False) -> None:
        text = "".join(buf).strip()
        buf.clear()
        if text or force_empty:
            lines.append(text)

    def walk(el) -> None:
        if not isinstance(el.tag, str):
            # Comments (including conditional <!--[if mso]-->) and processing instructions
            if el.tail:
                buf.append(el.tail)
            return
        tag = el.tag.lower()
        is_block = tag in _BLOCK_TAGS and tag != "br"
        if tag == "br":
            flush(force_empty=True)
        elif is_block:
            flush()
            if not "".join(el.itertext()).strip():
                lines.append("")          # empty paragraph = empty line
        if tag != "br" and el.text:
            buf.append(el.text)
        for child in el:
            walk(child)
        if is_block:
            flush()
        if el.tail:
            buf.append(el.tail)

    walk(root)
    flush()
    return "\n".join(lines)


# ─── Text cleanup ─────────────────────────────────────────────────────────────
def _normalize_lines(text: str) -> list[str]:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    text = re.sub("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]", "", text)  # bidi/zero-width
    return [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]


def _cut_lines(lines: list[str], cut_quotes: bool) -> list[str]:
    result: list[str] = []
    for line in lines:
        if cut_quotes and (_REPLY_HEADER_RE.match(line) or line.startswith(">")):
            break
        if _SIGNATURE_START_RE.match(line):
            break
        # Closing phrase (בברכה, / Best regards) — the signature follows
        if _CLOSING_RE.match(line) and any(result):
            break
        result.append(line)

    # Collapse empty lines
    cleaned: list[str] = []
    for line in result:
        if not line and (not cleaned or not cleaned[-1]):
            continue
        cleaned.append(line)
    while cleaned and not cleaned[-1]:
        cleaned.pop()
    return cleaned


def extract_body_text(html_body: str | None, text_body: str | None, subject: str = "") -> str:
    """Returns the clean email text (no quotes, signature or formatting)."""
    cut_quotes = not _FORWARD_SUBJECT_RE.match(subject or "")
    text = ""
    if html_body and html_body.strip():
        text = _html_to_text(html_body, cut_quotes)
    if not text.strip():
        text = text_body or ""
    lines = _cut_lines(_normalize_lines(text), cut_quotes)
    if not lines and cut_quotes:
        # If everything was cut (e.g. the email starts with a quote), retry without cutting quotes
        lines = _cut_lines(_normalize_lines(text), cut_quotes=False)
    return "\n".join(lines)


# ─── The earlier correspondence of a new ticket (owner 2026-12-04) ─────────────
THREAD_TITLE = "ההתכתבות הקודמת (מתוך המייל)"
THREAD_MAX = 20000
_RULE_RUN_RE = re.compile(r"^[-_=~]{10,}|[-_=~]{10,}$")


def extract_thread_text(html_body: str | None, text_body: str | None, subject: str = "") -> str:
    """
    The correspondence quoted under the new text — from the first reply header («From:» / «מאת:» / «On … wrote:» / «> …») to the end,
    as plain text, the «>» marks removed. Only for a NEW ticket (`build_ticket_text(with_thread=True)`): an e-mail that opens a ticket
    is often an answer to a technician's e-mail sent outside the portal, or a customer's second e-mail after the first was not
    recognised — the ticket must carry the whole conversation, not only the last message. A forward keeps it in the body already ("").
    Long runs of - _ = ~ are shortened: the portal's body parser reads them as entry borders (service_calls/body.py).
    """
    if _FORWARD_SUBJECT_RE.match(subject or ""):
        return ""
    text = _html_to_text(html_body, cut_quotes=False) if html_body and html_body.strip() else ""
    if not text.strip():
        text = text_body or ""
    lines = _normalize_lines(text)
    start = next((i for i, line in enumerate(lines) if _REPLY_HEADER_RE.match(line) or line.startswith(">")), None)
    if start is None:
        return ""
    out: list[str] = []
    for line in lines[start:]:
        line = _RULE_RUN_RE.sub("———", re.sub(r"^(>\s?)+", "", line).strip())
        if not line and (not out or not out[-1]):
            continue
        out.append(line)
    while out and not out[-1]:
        out.pop()
    thread = "\n".join(out)
    if len(thread) > THREAD_MAX:
        thread = thread[:THREAD_MAX].rstrip() + "\n… (ההתכתבות קוצרה)"
    return thread


def with_thread(body: str, thread: str) -> str:
    """The new text, then the earlier correspondence under its title."""
    if not thread:
        return body
    return f"{body}\n\n——— {THREAD_TITLE} ———\n{thread}" if body else f"——— {THREAD_TITLE} ———\n{thread}"


# ─── Building HTML for Priority ───────────────────────────────────────────────
def priority_escape(text: str) -> str:
    """HTML escaping + characters outside cp1255 → numeric entities."""
    out = []
    for ch in html.escape(text, quote=False):
        try:
            ch.encode("cp1255")
            out.append(ch)
        except UnicodeEncodeError:
            out.append(f"&#{ord(ch)};")
    return "".join(out)


def received_at(msg_obj, fallback: datetime | None = None) -> datetime:
    """
    Time the email was received: date from the topmost Received header
    (added by our server), otherwise the Date header. The result is in Israel time.
    """
    for received in msg_obj.get_all("Received") or []:
        _, _, date_part = str(received).rpartition(";")
        try:
            dt = parsedate_to_datetime(date_part.strip())
            if dt.tzinfo:
                return dt.astimezone(TZ)
        except (TypeError, ValueError):
            pass
        break
    if fallback and fallback.tzinfo and fallback.year > 1900:
        return fallback.astimezone(TZ)
    return datetime.now(TZ)


def format_ticket_entry(contact_name: str, when: datetime, body_text: str) -> str:
    """
    Ticket log entry in the portal format:

      ------------------------- Contact Name 20/07/2026 09:55:58 -------------------------
      email text
      ___________________________
    """
    header = f"{SEPARATOR_LINE} {contact_name} {when.strftime('%d/%m/%Y %H:%M:%S')} {SEPARATOR_LINE}"
    body = "<br>".join(priority_escape(line) for line in body_text.split("\n")) if body_text else ""
    return (
        '<div style="color: #ff0000;">'
        f"<p>{priority_escape(header)}</p>"
        f"<p>{body}</p>"
        f"<p>{FOOTER_LINE}</p>"
        "</div>"
    )
