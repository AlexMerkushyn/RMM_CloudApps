"""
«דף הבית» of a company in «תיק לקוח» (companies.portfolio_data, docs/PORTFOLIO_HOME.md).

Version 2 of portfolio_data — every part of the page is set up by the user:
    {"version": 2,
     "about": "short description", "tags": ["…"],
     "sections": [{"id", "title", "kind": "fields|contacts|text", "width": "third|half|full",
                   "fields": [{"id", "label", "value", "type"}],          # kind=fields
                   "contacts": [{"id", "name", "role", "phone", "email", "note"}],   # kind=contacts
                   "text": "…"}],                                         # kind=text
     "widgets": {"stats", "acronis", "kb", "notes", "hide_empty"}}
Version 1 (three fixed blocks general / services_location / used_services of {label, value}) is converted on read.
`normalize` is the only way the data is read or written: unknown keys are dropped, lengths and counts are capped.
"""
import re
import uuid
from typing import Any

FIELD_TYPES = ("text", "multiline", "phone", "email", "url", "ip", "yesno", "date", "number")
KINDS = ("fields", "contacts", "text")
WIDTHS = ("third", "half", "full")
WIDGETS = {"stats": True, "acronis": True, "kb": True, "notes": True, "hide_empty": False}

MAX_SECTIONS, MAX_ITEMS, MAX_TAGS = 30, 60, 20
SHORT, VALUE, LONG = 120, 1000, 5000

V1_SECTIONS = (("general", "מידע כללי"), ("services_location", "מיקום שירותים"), ("used_services", "שירותים בשימוש"))

# The built-in template (used until a Creator saves another one in ניהול / on the page)
DEFAULT_TEMPLATE = {
    "version": 2, "about": "", "tags": [],
    "sections": [
        {"title": "מידע כללי", "kind": "fields", "width": "third", "fields": [
            {"label": "טלפון", "type": "phone"}, {"label": "כתובת", "type": "text"}, {"label": "אימייל מרכזי", "type": "email"},
            {"label": "אתר", "type": "url"}, {"label": "שעות פעילות", "type": "text"}]},
        {"title": "רשת ואינטרנט", "kind": "fields", "width": "third", "fields": [
            {"label": "ספק אינטרנט", "type": "text"}, {"label": "קו אינטרנט", "type": "text"}, {"label": "כתובת IP חיצונית", "type": "ip"},
            {"label": "חומת אש", "type": "text"}]},
        {"title": "מיקום שירותים", "kind": "fields", "width": "third", "fields": [
            {"label": "דואר", "type": "text"}, {"label": "שרתים", "type": "text"}, {"label": "גיבוי", "type": "text"}, {"label": "דומיין", "type": "text"}]},
        {"title": "שירותים בשימוש", "kind": "fields", "width": "half", "fields": [
            {"label": "Acronis", "type": "yesno"}, {"label": "Threatlocker", "type": "yesno"}, {"label": "Eset", "type": "yesno"},
            {"label": "DUO", "type": "yesno"}, {"label": "Antispam", "type": "yesno"}]},
        {"title": "אנשי קשר", "kind": "contacts", "width": "half", "contacts": []},
    ],
    "widgets": dict(WIDGETS),
}


def _id() -> str:
    return uuid.uuid4().hex[:10]


def _s(v: Any, limit: int) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "כן" if v else "לא"
    return str(v).strip()[:limit] if not isinstance(v, (dict, list)) else ""


def _list(v: Any) -> list:
    return v[:500] if isinstance(v, list) else []        # 500: a bound on the work, the real caps come after filtering


def _key(v: Any) -> str:
    s = _s(v, 32)
    return s if re.fullmatch(r"[A-Za-z0-9_-]{1,32}", s) else _id()


def guess_type(label: str, value: str = "") -> str:
    """Field type of a v1 field from its label / value (the page then shows a link, a copy button, a chip)."""
    lab = label.lower()
    if "טלפון" in label or "נייד" in label or "פקס" in label or "phone" in lab:
        return "phone"
    if "מייל" in label or "email" in lab or "e-mail" in lab:
        return "email"
    if re.search(r"\bip\b", lab) or re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", value.strip()):
        return "ip"
    if "אתר" in label or "url" in lab or re.match(r"https?://", value.strip()):
        return "url"
    return "text"


def _field(f: Any) -> dict | None:
    if not isinstance(f, dict):
        return None
    label, value = _s(f.get("label"), SHORT), _s(f.get("value"), LONG if f.get("type") == "multiline" else VALUE)
    if not label and not value:
        return None
    t = f.get("type") if f.get("type") in FIELD_TYPES else guess_type(label, value)
    return {"id": _key(f.get("id")), "label": label, "value": value, "type": t}


def _contact(c: Any) -> dict | None:
    if not isinstance(c, dict):
        return None
    out = {"id": _key(c.get("id")), "name": _s(c.get("name"), SHORT), "role": _s(c.get("role"), SHORT),
           "phone": _s(c.get("phone"), SHORT), "email": _s(c.get("email"), SHORT), "note": _s(c.get("note"), VALUE)}
    return out if any(out[k] for k in ("name", "role", "phone", "email", "note")) else None


def _section(s: Any) -> dict | None:
    if not isinstance(s, dict):
        return None
    kind = s.get("kind") if s.get("kind") in KINDS else "fields"
    out = {"id": _key(s.get("id")), "title": _s(s.get("title"), SHORT) or "ללא כותרת", "kind": kind,
           "width": s.get("width") if s.get("width") in WIDTHS else "third"}
    if kind == "fields":
        out["fields"] = [x for x in map(_field, _list(s.get("fields"))) if x][:MAX_ITEMS]
    elif kind == "contacts":
        out["contacts"] = [x for x in map(_contact, _list(s.get("contacts"))) if x][:MAX_ITEMS]
    else:
        out["text"] = _s(s.get("text"), LONG)
    return out


def from_v1(data: dict) -> dict:
    sections = []
    for key, title in V1_SECTIONS:
        items = data.get(key)
        if isinstance(items, list) and items:
            sections.append({"title": title, "kind": "fields", "width": "third", "fields": items})
    return {"version": 2, "sections": sections}


def is_empty(data: Any) -> bool:
    """No saved page yet (the company gets the template)."""
    return not isinstance(data, dict) or not any(data.get(k) for k in ("sections", "about", "tags", *(k for k, _ in V1_SECTIONS)))


def normalize(data: Any) -> dict:
    data = data if isinstance(data, dict) else {}
    if data.get("version") != 2 and any(k in data for k, _ in V1_SECTIONS):
        data = {**from_v1(data), **{k: data[k] for k in ("about", "tags", "widgets") if k in data}}
    widgets = data.get("widgets") if isinstance(data.get("widgets"), dict) else {}
    tags: list = []
    for t in _list(data.get("tags")):
        t = _s(t, 40)
        if t and t not in tags:
            tags.append(t)
    tags = tags[:MAX_TAGS]
    sections = [x for x in map(_section, _list(data.get("sections"))) if x][:MAX_SECTIONS]
    seen: set = set()
    for s in sections:                    # ids are the React keys and the edit handles — keep them unique
        if s["id"] in seen:
            s["id"] = _id()
        seen.add(s["id"])
    return {"version": 2, "about": _s(data.get("about"), LONG), "tags": tags, "sections": sections,
            "widgets": {k: bool(widgets.get(k, d)) for k, d in WIDGETS.items()}}


def as_template(data: Any) -> dict:
    """A page turned into a template: the structure stays, values / contacts / text are cleared."""
    t = normalize(data)
    t["about"] = ""
    for s in t["sections"]:
        if s["kind"] == "fields":
            s["fields"] = [{**f, "value": ""} for f in s["fields"]]
        elif s["kind"] == "contacts":
            s["contacts"] = []
        else:
            s["text"] = ""
    return t


def from_template(template: Any) -> dict:
    """A new page from a template (fresh ids so that two companies never share them)."""
    t = as_template(template or DEFAULT_TEMPLATE)
    for s in t["sections"]:
        s["id"] = _id()
        for f in s.get("fields", []):
            f["id"] = _id()
    return t
