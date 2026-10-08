"""
«דף הבית» of a company in «תיק לקוח» (companies.portfolio_data, docs/PORTFOLIO_HOME.md).

Version 2 of portfolio_data — every part of the page is set up by the user:
    {"version": 2,
     "about": "short description", "tags": ["…"],
     "sections": [{"id", "title", "kind": "fields|contacts|text", "width": "quarter|third|half|full",
                   "fields": [{"id", "label", "value", "type"}],          # kind=fields
                   "contacts": [{"id", "name", "role", "phone", "email", "note"}],   # kind=contacts
                   "text": "…"}],                                         # kind=text
     "widgets": {"stats", "acronis", "kb", "notes", "hide_empty"},
     "auto": {field_id: {"by": {"m365|ad": "value"}, "value": "…", "at": "iso"}}}   # fields filled by home_autofill.py
Version 1 (three fixed blocks general / services_location / used_services of {label, value}) is converted on read.
`normalize` is the only way the data is read or written: unknown keys are dropped, lengths and counts are capped.
Named templates live in portfolio_home_templates (structure only, `as_template`); `merge` applies one to a filled page
without touching the data in it.
"""
import re
import uuid
from typing import Any

FIELD_TYPES = ("text", "multiline", "phone", "email", "url", "ip", "yesno", "date", "number", "priority")
# «מספר לקוח ב-Priority» (type priority) links the company to its customer in Priority (the Microsoft 365 → Priority push)
PRIORITY_LABEL = "מספר לקוח ב-Priority"
PRIORITY_ALIASES = {"מספר לקוח", "קוד לקוח", "מס לקוח", "מס' לקוח", "custname", "קוד priority", "מספר לקוח בפריוריטי",
                    "מספר לקוח priority", "מספר לקוח ב-priority", "מספר לקוח בפריורטי"}
KINDS = ("fields", "contacts", "text")
WIDTHS = ("quarter", "third", "half", "full")
# off by default except the notes board (owner's choice 2026-10-05)
WIDGETS = {"stats": False, "acronis": False, "m365": False, "kb": False, "notes": True, "hide_empty": False}

MAX_SECTIONS, MAX_ITEMS, MAX_TAGS = 30, 60, 20
SHORT, VALUE, LONG = 120, 1000, 5000

V1_SECTIONS = (("general", "מידע כללי"), ("services_location", "מיקום שירותים"), ("used_services", "שירותים בשימוש"))

# The built-in template (seeded as the first named template; used when the table is empty)
DEFAULT_TEMPLATE = {
    "version": 2, "about": "", "tags": [],
    "sections": [
        {"title": "מידע כללי", "kind": "fields", "width": "third", "fields": [
            {"label": PRIORITY_LABEL, "type": "priority"}, {"label": "טלפון", "type": "phone"}, {"label": "כתובת", "type": "text"}, {"label": "אימייל מרכזי", "type": "email"},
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
            "widgets": {k: bool(widgets.get(k, d)) for k, d in WIDGETS.items()}, "auto": _auto(data.get("auto"), sections)}


AUTO_SOURCES = ("m365", "ad")


def _auto(raw: Any, sections: list) -> dict:
    """What services/home_autofill.py wrote into a field (the value, by source): it may update the field only while the
    value is still the one it wrote — a value a person changed is never touched again. Only fields that still exist."""
    if not isinstance(raw, dict):
        return {}
    ids = {f["id"] for s in sections if s["kind"] == "fields" for f in s["fields"]}
    out = {}
    for fid, rec in raw.items():
        if fid not in ids or not isinstance(rec, dict):
            continue
        by = rec.get("by") if isinstance(rec.get("by"), dict) else {}
        out[fid] = {"by": {k: _s(v, LONG) for k, v in by.items() if k in AUTO_SOURCES},
                    "value": _s(rec.get("value"), LONG), "at": _s(rec.get("at"), 40)}
    return out


def as_template(data: Any) -> dict:
    """A page turned into a template: the structure stays, values / contacts / text are cleared."""
    t = normalize(data)
    t["about"], t["auto"] = "", {}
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


def _n(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def section_has_data(s: dict) -> bool:
    if s["kind"] == "fields":
        return any(f["value"] for f in s["fields"])
    if s["kind"] == "contacts":
        return bool(s["contacts"])
    return bool(s.get("text"))


def merge(page: Any, template: Any) -> tuple[dict, dict]:
    """
    Applies a template to a page without losing data (docs/PORTFOLIO_HOME.md § Применение шаблона):
    - the result has the template's sections in its order, titles, widths and widgets;
    - a filled field keeps its value and type — wherever it was, it moves to the template's field with the same name;
      empty fields take the template's type;
    - template fields / sections the page lacks are added (empty);
    - fields and sections that are not in the template stay only when they hold data (empty ones disappear);
    - contacts and free text of a matching section stay; description and tags of the page stay.
    Returns (page, {"kept", "added", "removed"}) — counts of filled values kept, fields added, empty fields removed.
    """
    p, t = normalize(page), as_template(template)
    stats = {"kept": 0, "added": 0, "removed": 0}
    pool = [(s, f) for s in p["sections"] if s["kind"] == "fields" for f in s["fields"]]   # page fields not used yet
    used: set = set()

    def take(section_title: str, label: str):
        best = None
        for s, f in pool:
            if id(f) in used or _n(f["label"]) != _n(label):
                continue
            if _n(s["title"]) == _n(section_title):
                best = f
                break
            if best is None and f["value"]:
                best = f
        if best is not None:
            used.add(id(best))
        return best

    matched_sections: set = set()
    out_sections = []
    for ts in t["sections"]:
        ps = next((s for s in p["sections"] if id(s) not in matched_sections and s["kind"] == ts["kind"] and _n(s["title"]) == _n(ts["title"])), None)
        if ps is not None:
            matched_sections.add(id(ps))
        ns = {"id": ps["id"] if ps else _id(), "title": ts["title"], "kind": ts["kind"], "width": ts["width"]}
        if ts["kind"] == "fields":
            ns["fields"] = []
            for tf in ts["fields"]:
                pf = take(ts["title"], tf["label"])
                if pf and pf["value"]:
                    ns["fields"].append(dict(pf))
                    stats["kept"] += 1
                else:
                    ns["fields"].append({"id": pf["id"] if pf else _id(), "label": tf["label"], "value": "", "type": tf["type"]})
                    if not pf:
                        stats["added"] += 1
        elif ts["kind"] == "contacts":
            ns["contacts"] = list(ps["contacts"]) if ps else []
        else:
            ns["text"] = ps.get("text", "") if ps else ""
        out_sections.append(ns)
    # what the template does not have: filled data stays (in its section), empty goes away
    for ps in p["sections"]:
        if ps["kind"] == "fields":
            left = [f for f in ps["fields"] if id(f) not in used]
            filled = [f for f in left if f["value"]]
            stats["removed"] += len(left) - len(filled)
            if not filled:
                continue
            target = next((s for s in out_sections if s["kind"] == "fields" and _n(s["title"]) == _n(ps["title"])), None)
            if target is None:
                target = {"id": ps["id"] if id(ps) not in matched_sections else _id(), "title": ps["title"], "kind": "fields", "width": ps["width"], "fields": []}
                out_sections.append(target)
            target["fields"].extend(filled)
            stats["kept"] += len(filled)
        elif id(ps) not in matched_sections and section_has_data(ps):
            out_sections.append(ps)
    result = {**p, "sections": out_sections, "widgets": dict(t["widgets"]),
              "tags": p["tags"] or t["tags"]}
    return normalize(result), stats


def custname_of(page: Any) -> str:
    """The company's customer number in Priority from its page (a field of type priority, or one named like it)."""
    p = normalize(page)
    fields = [f for s in p["sections"] if s["kind"] == "fields" for f in s["fields"]]
    f = next((f for f in fields if f["type"] == "priority" and f["value"]), None) \
        or next((f for f in fields if _n(f["label"]) in PRIORITY_ALIASES and f["value"]), None)
    return f["value"].strip().upper()[:16] if f else ""
