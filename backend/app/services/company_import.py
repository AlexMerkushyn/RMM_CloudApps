"""
Excel import of companies (docs/PORTFOLIO_HOME.md § Импорт): one row = one company, every column goes where the user maps it —
a company property (name, slug, parent, active), the description / tags of «דף הבית», a field of a «דף הבית» section
(from the template), a contact, or a new field in a chosen section. Values land in the company's page (portfolio_data v2).

Targets (strings, the same in preview, import and the remembered mapping):
    name | slug | parent | is_active | about | tags
    field:<section title>\x1f<field label>       a field of the template
    contact:<1..3>:<name|role|phone|email|note> a contact in the contacts section
    __new__ (with label / type / section)        a new field;  __ignore__
"""
import re
from typing import Any, Dict, List, Optional, Tuple

from app.services import employee_fields as ef
from app.services import portfolio_home as ph

SEP = "\x1f"
PROPS = {
    "name": "שם החברה", "slug": "מזהה (slug)", "parent": "חברת אם (שם או מזהה)", "is_active": "פעילה (כן / לא)",
    "about": "תיאור קצר (דף הבית)", "tags": "תגיות (מופרדות בפסיק)",
}
PROP_ALIASES = {
    "name": {"name", "company", "company name", "company_name", "שם", "שם חברה", "שם החברה", "חברה", "ארגון", "שם ארגון", "לקוח", "שם לקוח"},
    "slug": {"slug", "identifier", "company slug", "מזהה", "סלאג", "מזהה slug", "קוד", "קוד חברה"},
    "parent": {"parent", "parent company", "חברת אם", "חברה ראשית", "שייכת ל", "שייך ל"},
    "is_active": {"active", "is active", "status", "פעילה", "פעיל", "סטטוס"},
    "about": {"about", "description", "תיאור", "תיאור קצר", "על החברה", "הערות כלליות"},
    "tags": {"tags", "תגיות", "תגית", "קטגוריה", "סיווג"},
}
CONTACT_PROPS = {"name": "שם", "role": "תפקיד", "phone": "טלפון", "email": "אימייל", "note": "הערה"}
CONTACT_SLOTS = 3
CONTACTS_TITLE = "אנשי קשר"
NEW_SECTION = "פרטים נוספים"

_IP = re.compile(r"^\d{1,3}(\.\d{1,3}){3}(/\d{1,2})?$")
_URL = re.compile(r"^(https?://|www\.)\S+$|^[\w-]+(\.[\w-]+)+(/\S*)?$", re.I)


def norm(text: Any) -> str:
    return ef._norm(text)


def field_key(section: str, label: str) -> str:
    return f"field:{section}{SEP}{label}"


def parse_field_key(key: str) -> Optional[Tuple[str, str]]:
    if not key.startswith("field:") or SEP not in key:
        return None
    s, l = key[6:].split(SEP, 1)
    return s, l


def parse_contact_key(key: str) -> Optional[Tuple[int, str]]:
    m = re.fullmatch(r"contact:(\d):(\w+)", key)
    if not m or not 1 <= int(m.group(1)) <= CONTACT_SLOTS or m.group(2) not in CONTACT_PROPS:
        return None
    return int(m.group(1)), m.group(2)


def catalog(template: dict) -> dict:
    """What a column can go to (the select of the mapping step)."""
    fields = [{"key": field_key(s["title"], f["label"]), "section": s["title"], "label": f["label"], "type": f["type"]}
              for s in template["sections"] if s["kind"] == "fields" for f in s["fields"] if f["label"]]
    contacts = [{"key": f"contact:{n}:{p}", "label": f"איש קשר {n} — {l}"} for n in range(1, CONTACT_SLOTS + 1) for p, l in CONTACT_PROPS.items()]
    sections = [s["title"] for s in template["sections"] if s["kind"] == "fields"]
    return {"props": [{"key": k, "label": v} for k, v in PROPS.items()], "fields": fields, "contacts": contacts,
            "sections": sections, "default_section": sections[0] if sections else NEW_SECTION}


def valid_target(template: dict, target: str) -> bool:
    if target in PROPS or target in ("__new__", "__ignore__") or parse_contact_key(target):
        return True
    return any(f["key"] == target for f in catalog(template)["fields"])


# ---------- suggestions ----------

def _values(samples: List[Any]) -> List[str]:
    return [ef.phone_text(v) for v in samples if ef.plain_text(v)]


def content_type(samples: List[Any]) -> Optional[str]:
    """phone / email / ip / url when most values look like it."""
    vals = _values(samples)
    if not vals:
        return None
    share = lambda test: sum(1 for v in vals if test(v)) / len(vals)  # noqa: E731
    if share(lambda v: bool(ef._EMAIL_RE.match(v.lower()))) >= 0.6:
        return "email"
    if share(lambda v: bool(ef._ISRAELI_MOBILE.match(v.replace(" ", "")) or ef._ISRAELI_LANDLINE.match(v.replace(" ", "")))) >= 0.6:
        return "phone"
    if share(lambda v: bool(_IP.match(v))) >= 0.6:
        return "ip"
    if share(lambda v: bool(_URL.match(v)) and "@" not in v) >= 0.6:
        return "url"
    return None


def new_type(header: str, samples: List[Any]) -> str:
    """Type of a new «דף הבית» field from the column."""
    t = content_type(samples)
    if t:
        return t
    guessed = ph.guess_type(str(header or ""), "")
    if guessed != "text":
        return guessed
    vals = [v for v in samples if ef.plain_text(v)]
    if vals and all(ef.plain_text(v).lower() in (ef._TRUE | {"לא", "no", "false"}) for v in vals):
        return "yesno"
    t = ef.guess_type(samples)
    return {"date": "date", "number": "number"}.get(t, "multiline" if any(len(ef.plain_text(v)) > 80 for v in vals) else "text")


_KEYWORD_TYPE = [(("טלפון", "נייד", "פקס", "phone", "tel"), "phone"), (("מייל", "email", "e-mail", "דוא"), "email"),
                 (("ip",), "ip"), (("אתר", "website", "url", "site"), "url")]


def _contact_guess(header: str) -> Optional[str]:
    h = norm(header)
    if not any(w in h for w in ("איש קשר", "אנשי קשר", "contact", "אחראי")):
        return None
    slot = next((int(d) for d in re.findall(r"\d", h) if 1 <= int(d) <= CONTACT_SLOTS), 1)
    prop = "name"
    for words, p in ((("טלפון", "נייד", "phone"), "phone"), (("מייל", "email", "דוא"), "email"), (("תפקיד", "role"), "role"), (("הערה", "note"), "note")):
        if any(w in h for w in words):
            prop = p
    return f"contact:{slot}:{prop}"


def suggest(template: dict, headers: List[str], samples: List[List[Any]], saved: Dict[str, dict]) -> List[dict]:
    """
    For every column: {target, reason, label, type, section}. Reasons (in this order):
    saved (an earlier import), label (the header is a property / field name), alias (a known name), content (the values
    look like phones / e-mails / IPs / links), empty (no values → not imported), new (a new field named after the header).
    """
    cat = catalog(template)
    fields = cat["fields"]
    by_label = {}
    for f in fields:
        by_label.setdefault(norm(f["label"]), f["key"])
    taken: set = set()
    out = []
    for i, header in enumerate(headers):
        col = samples[i] if i < len(samples) else []
        h = norm(header)
        guess: Optional[Tuple[str, str]] = None
        s = dict(saved.get(h) or {})
        if s.get("target") == "__new__" and s.get("label"):       # the field created by that import is in the template now
            key = field_key(s.get("section") or cat["default_section"], s["label"])
            if any(f["key"] == key for f in fields):
                s["target"] = key
        if s and valid_target(template, s.get("target", "")) and (s["target"] in ("__new__", "__ignore__") or s["target"] not in taken):
            guess = (s["target"], "saved")
        if not guess:
            prop = next((k for k, names in PROP_ALIASES.items() if h in {norm(n) for n in names}), None)
            if prop and prop not in taken:
                guess = (prop, "label")
            elif by_label.get(h) and by_label[h] not in taken:
                guess = (by_label[h], "label")
        if not guess and h in {norm(a) for a in ph.PRIORITY_ALIASES} | {norm(ph.PRIORITY_LABEL)}:
            f = next((f["key"] for f in fields if f["type"] == "priority" and f["key"] not in taken), None)
            if f:
                guess = (f, "alias")
        if not guess:
            c = _contact_guess(header)
            if c and c not in taken:
                guess = (c, "alias")
        if not guess:
            kw = next((t for words, t in _KEYWORD_TYPE if any(w in h.split() or (len(w) > 3 and w in h) for w in words)), None)
            f = next((f["key"] for f in fields if kw and f["type"] == kw and f["key"] not in taken), None)
            if f:
                guess = (f, "alias")
        if not guess and _values(col):
            ct = content_type(col)
            f = next((f["key"] for f in fields if ct and f["type"] == ct and f["key"] not in taken), None)
            if f:
                guess = (f, "content")
        if not guess:
            guess = ("__ignore__", "empty") if not _values(col) else ("__new__", "new")
        target, reason = guess
        if target not in ("__new__", "__ignore__"):
            taken.add(target)
        prev = saved.get(h) if reason == "saved" else None
        out.append({"target": target, "reason": reason,
                    "label": (prev or {}).get("label") or (header or f"עמודה {i + 1}"),
                    "type": (prev or {}).get("type") or new_type(header, col),
                    "section": (prev or {}).get("section") or cat["default_section"]})
    return out


# ---------- values ----------

def coerce(type_: str, raw: Any) -> Tuple[str, Optional[str]]:
    """A cell for a «דף הבית» field of this type → (text to store, warning or None). The value is always kept."""
    if raw is None or not ef.plain_text(raw):
        return "", None
    text = ef.plain_text(raw)
    if type_ == "phone":
        return ef.phone_text(raw), None
    if type_ == "priority":
        return text.upper(), None
    if type_ == "email":
        v = text.lower()
        return v, None if ef._EMAIL_RE.match(v) else f"כתובת דוא\"ל לא תקינה: {text}"
    if type_ == "date":
        d = ef.parse_date(raw)
        return (d, None) if d else (text, f"«{text}» אינו תאריך — נשמר כטקסט")
    if type_ == "number":
        try:
            n = float(text.replace(",", ""))
            return (str(int(n)) if n.is_integer() else str(n)), None
        except ValueError:
            return text, f"«{text}» אינו מספר — נשמר כטקסט"
    if type_ == "yesno":
        low = text.lower()
        if low in ef._TRUE:
            return "כן", None
        if low in {"לא", "no", "false", "0", "n", "אין"}:
            return "לא", None
        return text, f"«{text}» אינו כן / לא — נשמר כטקסט"
    return text, None


def _section(page: dict, title: str, kind: str = "fields") -> dict:
    for s in page["sections"]:
        if s["kind"] == kind and norm(s["title"]) == norm(title):
            return s
    s = {"id": ph._id(), "title": title, "kind": kind, "width": "half" if kind == "contacts" else "third"}
    s["fields" if kind == "fields" else "contacts"] = []
    page["sections"].append(s)
    return s


def set_field(page: dict, section: str, label: str, type_: str, value: str) -> None:
    """Writes a value into the page (creates the section / field when missing). An empty value never erases."""
    s = _section(page, section)
    f = next((f for f in s["fields"] if norm(f["label"]) == norm(label)), None)
    if not f:
        f = {"id": ph._id(), "label": label, "value": "", "type": type_}
        s["fields"].append(f)
    if value:
        f["value"] = value


def set_contacts(page: dict, contacts: Dict[int, Dict[str, str]]) -> None:
    """Contacts of a row; a contact with the same name (or phone / e-mail) is updated instead of being added twice."""
    people = {n: c for n, c in contacts.items() if any(c.values())}
    if not people:
        return
    s = next((x for x in page["sections"] if x["kind"] == "contacts"), None) or _section(page, CONTACTS_TITLE, "contacts")
    for n in sorted(people):
        c = people[n]
        same = next((x for x in s["contacts"] if any(c.get(k) and norm(x.get(k)) == norm(c[k]) for k in ("name", "phone", "email"))), None)
        if same:
            same.update({k: v for k, v in c.items() if v})
        else:
            s["contacts"].append({"id": ph._id(), **{k: c.get(k, "") for k in CONTACT_PROPS}})


def add_to_template(template: dict, new_fields: List[dict], contacts_used: bool) -> dict:
    """The template with the new fields (and the contacts section) of an import — structure only."""
    t = ph.as_template(template)
    for f in new_fields:
        set_field(t, f["section"], f["label"], f["type"], "")
    if contacts_used and not any(s["kind"] == "contacts" for s in t["sections"]):
        _section(t, CONTACTS_TITLE, "contacts")
    return ph.as_template(t)
