"""
The Priority ticket body (DOCTEXT_Q_2_SUBFORM) → messages (CONCEPT.md §7, PRIORITY_FIELDS.md §5).

The body is one HTML document; APPEND puts new text on TOP. We keep the last text read (plain, svc_body_snapshots): the new
part is what stands before it. Formats seen on production (survey 2026-11-20):
* ours — every bot (Mail2Priority, WhatsApp, «עוזר קולי») and the portal's replies write `format_ticket_entry`:
  «------------------------- name DD/MM/YYYY HH:MM:SS -------------------------» … «___________________________»;
* Priority's web interface / the customers' program: a line «name HH:MM DD/MM/YY» (after its own <style> block);
* anything else (an e-mail quote, text typed in the office) has no header → one block «לא מזוהה», never a guess.
* the technician's entry (owner 2026-11-23, the format technicians use in Priority itself): Priority's own header with the word
  «תאריך» as its name — «תאריך HH:MM DD/MM/YY» — the text, the signature «בברכה,» + the full name, a line; blue and on the right.
  The portal's replies are written this way (`tech_entry`), and such an entry typed in Priority is a technician's reply too.
Only plain text is kept and shown — never HTML from outside.
"""
from __future__ import annotations

import hashlib
import html as htmllib
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from app.services.service_calls.settings import TZ

OURS = re.compile(r"^-{10,}\s*(?P<name>.+?)\s+(?P<d>\d{1,2}/\d{1,2}/\d{4})\s+(?P<t>\d{1,2}:\d{2}(?::\d{2})?)\s*-{10,}$")
PRIO = re.compile(r"^(?P<name>[^\d\n:/]{1,40}?)\s+(?P<t>\d{1,2}:\d{2})\s+(?P<d>\d{1,2}/\d{1,2}/\d{2,4})$")
FOOTER = re.compile(r"^_{10,}$")
TECH_WORD = "תאריך"                  # the «name» in the header of a technician's entry
SIGN = re.compile(r"^בברכה\s*,?$")
TECH_STYLE = "color: #0000ff; text-align: right; direction: rtl;"


def plain(html: Optional[str]) -> str:
    """HTML → plain text lines (styles and scripts dropped, entities decoded, blank runs collapsed)."""
    s = html or ""
    s = re.sub(r"(?is)<(style|script)[^>]*>.*?</\1>", "", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = htmllib.unescape(s).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines()]
    out: list[str] = []
    for ln in lines:
        if ln or (out and out[-1]):
            out.append(ln)
    return "\n".join(out).strip()


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class Entry:
    kind: str                 # ours / priority / unknown
    author: Optional[str]
    at: Optional[datetime]
    header: Optional[str]     # the header line as it stands (how our own reply is found again)
    text: str


def _when(d: str, t: str) -> Optional[datetime]:
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%y %H:%M"):
        try:
            return datetime.strptime(f"{d} {t}", fmt).replace(tzinfo=TZ)
        except ValueError:
            continue
    return None


def split(text: str) -> list[Entry]:
    """Plain body text → entries, in the order they stand (newest first)."""
    entries: list[Entry] = []
    cur: Optional[Entry] = None
    buf: list[str] = []

    def close():
        nonlocal cur, buf
        rest: list[str] = []
        if cur is not None and cur.kind == "priority" and cur.author == TECH_WORD:
            _tech(cur, buf, rest)
        body = "\n".join(buf).strip()
        if cur is not None:
            cur.text = body
            entries.append(cur)
        elif body:
            entries.append(Entry("unknown", None, None, None, body))
        tail = "\n".join(rest).strip()
        if tail:                          # text under a technician's signature: not part of the entry
            entries.append(Entry("unknown", None, None, None, tail))
        cur, buf = None, []

    for ln in text.splitlines():
        m = OURS.match(ln)
        p = None if m else PRIO.match(ln)
        if m or p:
            close()
            g = (m or p).groupdict()
            cur = Entry("ours" if m else "priority", g["name"].strip(), _when(g["d"], g["t"]), ln.strip(), "")
            continue
        if FOOTER.match(ln) and cur is not None:
            close()
            continue
        buf.append(ln)
    close()
    return entries


def _tech(cur: Entry, buf: list[str], rest: list[str]) -> None:
    """A technician's entry: the author is the name under the last «בברכה,»; the signature is not the text; what stands under
    the name is not this entry's. The header key gets the name — two technicians may answer in the same minute."""
    cur.kind, cur.author = "tech", None
    idx = [i for i, ln in enumerate(buf) if SIGN.match(ln.strip())]
    if not idx:
        return
    i = idx[-1]
    j = next((k for k in range(i + 1, len(buf)) if buf[k].strip()), None)
    if j is None:
        return
    cur.author = buf[j].strip()[:120]
    cur.header = f"{cur.header} · {cur.author}"
    rest.extend(buf[j + 1:])
    del buf[i:]


def tech_entry(name: str, when: datetime, text: str) -> str:
    """The portal's reply as Priority shows a technician's entry (see the module's docstring): Priority's header «תאריך HH:MM
    DD/MM/YY», the text, «בברכה,» + the full name, a line — blue, on the right."""
    from app.services.mail2priority.body_extractor import priority_escape
    body = "<br>".join(priority_escape(line) for line in (text or "").split("\n"))
    return (f'<div dir="rtl" style="{TECH_STYLE}">'
            f"<p>{TECH_WORD} {when.strftime('%H:%M')} {when.strftime('%d/%m/%y')}</p>"
            f"<p>{body}</p>"
            f"<p>בברכה,<br>{priority_escape(name)}</p>"
            "<hr></div>")


def new_part(old: str, new: str) -> Optional[str]:
    """The text added on top since `old` was read: '' = nothing new, None = the old text is not there any more (edited)."""
    if not old:
        return new
    if new == old:
        return ""
    if new.endswith(old):
        return new[: len(new) - len(old)].strip()
    return None
