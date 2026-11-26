"""
Field schema of the company employee list (companies.employee_settings, docs/PROJECT_STATE.md §5.3).

Version 2 (2026-10-01) — an ordered list of fields:

    {"version": 2,
     "page_title": "",                       # empty = "ניהול עובדים"
     "fields": [{"key": "full_name", "label": "שם מלא", "type": "text", "builtin": true,
                 "visible": true, "in_table": true, "required": false, "options": []}, ...],
     "display_name_fields": [<first>, <last>],   # «שם מלא» = «שם פרטי» + «שם משפחה» (owner 2026-11-26), always these two
     "import_mappings": {"<normalized excel header>": "<field key>"}}   # remembered from earlier imports

«שם מלא» (owner 2026-11-26, every company, as in Priority): the two own fields «שם פרטי» / «שם משפחה» always exist and are
visible (`NAME_PARTS`; added with the fixed keys first_name / last_name where a company had none). When BOTH have a value the
name is «first last» and cannot be typed; otherwise the typed / imported / synced `full_name` stays (`display_name`).

A field may carry "priority": "<column>" — the Priority contact column it syncs with (services/priority_sync/). It is set
only by the sync (`priority_sync.engine.ensure_fields`), never by the dialog, and survives renaming the field.

Built-in fields live in columns of `employees`; custom fields in `employees.extra_data[key]`.
Version 1 ({"labels", "hidden", "custom_fields"}) is read as is and converted; custom field keys stay the
old names, so existing extra_data keeps working. New custom fields get a stable generated key (`cf_xxxxxxxx`),
so their label can change.
"""
import re
import secrets
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

FIELD_TYPES = ("text", "textarea", "email", "phone", "number", "date", "select", "checkbox", "url")

BUILTIN_FIELDS = [
    {"key": "full_name", "label": "שם מלא", "type": "text"},
    {"key": "email", "label": "אימייל", "type": "email"},
    {"key": "work_phone", "label": "טלפון עבודה", "type": "phone"},
    {"key": "mobile_phone", "label": "טלפון נייד", "type": "phone"},
    {"key": "position", "label": "תפקיד", "type": "text"},
    {"key": "username", "label": "שם משתמש", "type": "text"},
]
BUILTIN_KEYS = tuple(f["key"] for f in BUILTIN_FIELDS)
# A pseudo field of the import: the termination date column
TERMINATED = "terminated_date"
# «שם מלא» = «שם פרטי» + «שם משפחה» (owner 2026-11-26): part → (fixed key when added, label, Priority column, names it is known by)
NAME_PARTS = {"first": ("first_name", "שם פרטי", "FIRSTNAME", ("שם פרטי", "first name", "firstname", "given name")),
              "last": ("last_name", "שם משפחה", "LASTNAME", ("שם משפחה", "last name", "lastname", "surname", "family name"))}

MAX_FIELDS = 120         # the Priority contact alone brings ~45 own fields (services/priority_sync)
MAX_OPTIONS = 100
MAX_LABEL = 60
DEFAULT_TITLE = "ניהול עובדים"


class FieldSchemaError(ValueError):
    """Invalid schema from the settings dialog (Hebrew text for the user)."""


def _field(key: str, label: str, type_: str, builtin: bool, visible=True, in_table=True, required=False, options=None,
           priority: Optional[str] = None) -> dict:
    out = {"key": key, "label": label, "type": type_, "builtin": builtin, "visible": visible,
           "in_table": in_table, "required": required, "options": list(options or [])}
    if priority:
        out["priority"] = priority
    return out


def new_field_key() -> str:
    return "cf_" + secrets.token_hex(4)


def name_part_field(fields: list, part: str) -> Optional[dict]:
    """The own field of «שם פרטי» / «שם משפחה»: linked to its Priority column, else the fixed key, else a field named like it."""
    key, _label, col, names = NAME_PARTS[part]
    norm = {_norm(n) for n in names}
    own = [f for f in fields if not f["builtin"]]
    return (next((f for f in own if f.get("priority") == col), None)
            or next((f for f in own if f["key"] == key), None)
            or next((f for f in own if f["visible"] and _norm(f["label"]) in norm), None)
            or next((f for f in own if _norm(f["label"]) in norm), None))


def _with_name_parts(fields: list) -> list:
    """Makes sure both name parts exist and are visible (in place); returns [first key, last key]."""
    keys = []
    for part in ("first", "last"):
        f = name_part_field(fields, part)
        if f is None:
            key, label, _col, _names = NAME_PARTS[part]
            if any(x["visible"] and _norm(x["label"]) == _norm(label) for x in fields):
                label = f"{label} (שם מלא)"            # a built-in field renamed «שם פרטי» — never two visible fields with one name
            f = _field(key, label, "text", False, visible=True, in_table=False)
            at = next((i for i, x in enumerate(fields) if x["key"] == "full_name"), len(fields) - 1)
            fields.insert(at + 1 + len(keys), f)
        elif not f["visible"]:
            f["visible"] = True
        keys.append(f["key"])
    return keys


def normalize_settings(raw: Optional[dict]) -> dict:
    """Any stored shape (empty, v1, v2) → a complete v2 document. Never raises."""
    raw = raw if isinstance(raw, dict) else {}
    builtin_defaults = {f["key"]: f for f in BUILTIN_FIELDS}
    if raw.get("version") == 2 and isinstance(raw.get("fields"), list):
        fields, seen = [], set()
        for f in raw["fields"]:
            if not isinstance(f, dict) or not f.get("key") or f["key"] in seen:
                continue
            key = str(f["key"])
            seen.add(key)
            builtin = key in builtin_defaults
            type_ = builtin_defaults[key]["type"] if builtin else (f.get("type") if f.get("type") in FIELD_TYPES else "text")
            fields.append(_field(key, str(f.get("label") or (builtin_defaults[key]["label"] if builtin else key))[:MAX_LABEL],
                                 type_, builtin, bool(f.get("visible", True)), bool(f.get("in_table", True)),
                                 bool(f.get("required", False)), f.get("options") if type_ == "select" else [],
                                 priority=str(f["priority"])[:40] if f.get("priority") else None))
        for b in BUILTIN_FIELDS:           # a built-in field is never lost, at worst hidden
            if b["key"] not in seen:
                fields.append(_field(b["key"], b["label"], b["type"], True, visible=False))
        display = _with_name_parts(fields)
        seen |= set(display)
        views, default_view = normalize_views(raw.get("views"), raw.get("default_view"), seen)
        return {"version": 2, "page_title": str(raw.get("page_title") or "")[:MAX_LABEL], "fields": fields,
                "display_name_fields": display, "import_mappings": dict(raw.get("import_mappings") or {}),
                "import_m365": _import_m365(raw.get("import_m365")), "views": views, "default_view": default_view}

    # version 1 or nothing
    labels = raw.get("labels") or {}
    hidden = set(raw.get("hidden") or [])
    fields = [_field(b["key"], (labels.get(b["key"]) or b["label"])[:MAX_LABEL], b["type"], True,
                     visible=b["key"] not in hidden) for b in BUILTIN_FIELDS]
    customs = [c for c in (raw.get("custom_fields") or []) if isinstance(c, str) and c.strip()]
    for name in customs:
        if name in BUILTIN_KEYS:
            continue
        fields.append(_field(name, (labels.get(name) or name)[:MAX_LABEL], type_for_label(labels.get(name) or name), False))
    # A hidden system field and an own field with the same name (seen in real data: «תפקיד»): tell them apart
    custom_labels = {_norm(f["label"]) for f in fields if not f["builtin"]}
    for f in fields:
        if f["builtin"] and not f["visible"] and _norm(f["label"]) in custom_labels:
            f["label"] = f"{f['label']} (שדה מערכת)"[:MAX_LABEL]
    # «שם מלא» = «שם פרטי» + «שם משפחה» (owner 2026-11-26; own fields with these names are used, else added)
    display = _with_name_parts(fields)
    return {"version": 2, "page_title": str(labels.get("page_title") or "")[:MAX_LABEL], "fields": fields,
            "display_name_fields": display, "import_mappings": {}, "import_m365": {}, "views": [], "default_view": ""}


def validate_settings(body: dict, previous: dict) -> dict:
    """Settings from the dialog → a clean v2 document; FieldSchemaError on an invalid schema."""
    if not isinstance(body, dict) or not isinstance(body.get("fields"), list):
        raise FieldSchemaError("מבנה הגדרות לא תקין")
    builtin_defaults = {f["key"]: f for f in BUILTIN_FIELDS}
    linked = {f["key"]: f.get("priority") for f in (previous or {}).get("fields", []) if f.get("priority")}   # kept, never from the body
    fields, keys, labels = [], set(), set()
    for f in body["fields"]:
        if not isinstance(f, dict):
            raise FieldSchemaError("מבנה שדה לא תקין")
        key = str(f.get("key") or "").strip() or new_field_key()
        if key in keys:
            raise FieldSchemaError("שדה מופיע פעמיים")
        if key == TERMINATED or key.startswith("__"):
            raise FieldSchemaError("מפתח שדה שמור")
        builtin = key in builtin_defaults
        label = str(f.get("label") or "").strip()
        if not label:
            raise FieldSchemaError("לכל שדה צריך שם")
        if len(label) > MAX_LABEL:
            raise FieldSchemaError(f"שם השדה «{label[:20]}…» ארוך מדי")
        visible = bool(f.get("visible", True))
        if visible and _norm(label) in labels:
            raise FieldSchemaError(f"יש שני שדות גלויים בשם «{label}»")
        type_ = builtin_defaults[key]["type"] if builtin else str(f.get("type") or "text")
        if key in linked:              # a Priority column keeps its type (the sync converts values by it)
            type_ = next((p.get("type") for p in previous["fields"] if p.get("key") == key), type_) or type_
        if type_ not in FIELD_TYPES:
            raise FieldSchemaError(f"סוג שדה לא מוכר: {type_}")
        options: List[str] = []
        if type_ == "select":
            for o in f.get("options") or []:
                o = str(o).strip()
                if o and o not in options:
                    options.append(o[:MAX_LABEL])
            if not options:
                raise FieldSchemaError(f"לשדה הבחירה «{label}» צריך לפחות אפשרות אחת")
            if len(options) > MAX_OPTIONS:
                raise FieldSchemaError(f"יותר מדי אפשרויות בשדה «{label}»")
        fields.append(_field(key, label, type_, builtin, visible, bool(f.get("in_table", True)) and visible,
                             bool(f.get("required", False)) and visible, options, priority=linked.get(key)))
        keys.add(key)
        if visible:
            labels.add(_norm(label))
    for b in BUILTIN_FIELDS:
        if b["key"] not in keys:
            raise FieldSchemaError(f"לא ניתן למחוק את שדה המערכת «{b['label']}» — אפשר להסתיר אותו")
    if len(fields) > MAX_FIELDS:
        raise FieldSchemaError(f"עד {MAX_FIELDS} שדות")
    before = {part: name_part_field((previous or {}).get("fields", []), part) for part in NAME_PARTS}
    for part, was in before.items():
        f = next((x for x in fields if was and x["key"] == was["key"]), None)
        if was and f is None:
            raise FieldSchemaError(f"לא ניתן למחוק את השדה «{was['label']}» — ממנו נבנה «שם מלא»")
        if f is not None and not f["visible"]:
            raise FieldSchemaError(f"לא ניתן להסתיר את השדה «{f['label']}» — ממנו נבנה «שם מלא»")
    display = _with_name_parts(fields)
    mappings = {h: k for h, k in (previous.get("import_mappings") or {}).items() if k in keys or k == TERMINATED}
    # the saved column views stay (they are changed only by save_views); a deleted field leaves them
    views, default_view = normalize_views(previous.get("views"), previous.get("default_view"), set(keys))
    return {"version": 2, "page_title": str(body.get("page_title") or "").strip()[:MAX_LABEL], "fields": fields,
            "display_name_fields": display, "import_mappings": mappings, "import_m365": _import_m365(previous.get("import_m365")),
            "views": views, "default_view": default_view}


# Saved column views of «עובדים» (owner 2026-10-13): {id, name, columns: [field keys, in order]}; `default_view` = the
# view the page opens with for everyone: "" (the fields marked «in the table»), "priority" (built in: every Priority
# column, as in Priority) or a view id. Built-in views are not stored.
MAX_VIEWS, BUILTIN_VIEWS = 30, ("", "priority")


def normalize_views(raw, default_view, keys: set) -> tuple:
    out, seen = [], set()
    for v in raw if isinstance(raw, list) else []:
        if not isinstance(v, dict) or not re.fullmatch(r"v_[0-9a-f]{8}", str(v.get("id") or "")) or v["id"] in seen:
            continue
        cols = [str(c) for c in v.get("columns") or [] if str(c) in keys]
        name = str(v.get("name") or "").strip()[:MAX_LABEL]
        if not name or not cols:
            continue
        seen.add(v["id"])
        out.append({"id": v["id"], "name": name, "columns": list(dict.fromkeys(cols))})
    dv = str(default_view or "")
    return out[:MAX_VIEWS], dv if dv in BUILTIN_VIEWS or dv in seen else ""


def validate_views(body: dict, settings: dict) -> tuple:
    """The views from the page (name required, unique names, known columns) → (views, default_view)."""
    keys = {f["key"] for f in settings["fields"]}
    raw = body.get("views") if isinstance(body, dict) else None
    if not isinstance(raw, list) or len(raw) > MAX_VIEWS:
        raise FieldSchemaError(f"עד {MAX_VIEWS} תצוגות")
    names = set()
    for v in raw:
        name = str((v or {}).get("name") or "").strip()
        if not name:
            raise FieldSchemaError("לתצוגה חייב להיות שם")
        if name in names:
            raise FieldSchemaError(f"כבר יש תצוגה בשם «{name}»")
        names.add(name)
        if not [c for c in (v or {}).get("columns") or [] if c in keys]:
            raise FieldSchemaError(f"בתצוגה «{name}» לא נבחרו עמודות")
    return normalize_views(raw, body.get("default_view"), keys)


def custom_keys(settings: dict) -> List[str]:
    return [f["key"] for f in settings["fields"] if not f["builtin"]]


# ─── Values ─────────────────────────────────────────────────────────────────────
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_TRUE = {"true", "1", "yes", "y", "v", "x", "✓", "✔", "כן", "פעיל"}
_FALSE = {"false", "0", "no", "n", "לא", ""}
_DATE_FORMATS = ("%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%d.%m.%y", "%Y/%m/%d")


def parse_date(value: Any) -> Optional[str]:
    """Cell / form value → ISO date, or None when it is not a date."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if "T" in text:
        text = text.split("T")[0]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def plain_text(value: Any) -> str:
    """Excel / JSON value as text: 5.0 → "5", dates → dd/mm/yyyy."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "כן" if value else "לא"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y") if (value.hour, value.minute) == (0, 0) else value.strftime("%d/%m/%Y %H:%M")
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    return str(value).strip()


def phone_text(value: Any) -> str:
    """A phone that Excel stored as a number lost its leading 0 (501234567 → 0501234567)."""
    text = plain_text(value)
    digits = re.sub(r"\D", "", text)
    if isinstance(value, (int, float)) and len(digits) in (8, 9) and not digits.startswith("0"):
        return "0" + digits
    return text


def coerce(field: dict, value: Any, *, add_option=None) -> Tuple[Any, Optional[str]]:
    """
    A value for `field` → (stored value, problem text or None). Empty → (None, None).
    A problem means the value was not stored (except e-mail, kept with a warning).
    `add_option(field, text)` is called for a select value that is not an option yet (the import adds it).
    """
    t = field["type"]
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, None
    if t == "checkbox":
        if isinstance(value, bool):
            return value, None
        s = plain_text(value).lower()
        if s in _TRUE:
            return True, None
        if s in _FALSE:
            return False, None
        return None, f"«{plain_text(value)}» אינו כן / לא"
    if t == "number":
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return (int(value) if float(value).is_integer() else float(value)), None
        s = plain_text(value).replace(",", "")
        try:
            n = float(s)
            return (int(n) if n.is_integer() else n), None
        except ValueError:
            return None, f"«{plain_text(value)}» אינו מספר"
    if t == "date":
        d = parse_date(value)
        return (d, None) if d else (None, f"«{plain_text(value)}» אינו תאריך")
    if t == "email":
        s = plain_text(value).lower()
        return s, (None if _EMAIL_RE.match(s) else f"כתובת דוא\"ל לא תקינה: {s}")
    if t == "phone":
        return phone_text(value), None
    if t == "select":
        s = plain_text(value)
        match = next((o for o in field.get("options") or [] if o.lower() == s.lower()), None)
        if match:
            return match, None
        if add_option:
            add_option(field, s)
            return s, None
        return None, f"«{s}» אינו אחת מהאפשרויות"
    return plain_text(value), None


def display_name(settings: dict, values: Dict[str, Any]) -> str:
    """«שם פרטי» + «שם משפחה» when BOTH have a value (owner 2026-11-26, as in Priority), else "" — then the typed / imported /
    synced `full_name` stays (values: key → value, built-in and custom)."""
    parts = [plain_text(values.get(k)) for k in settings["display_name_fields"]]
    if len(parts) != 2 or not all(parts):
        return ""
    return " ".join(parts).strip()


# The Excel import with Microsoft 365 (owner 2026-11-26): where each field's value comes from — per field of the company,
# remembered as the company's template (`import_m365`). file / m365 = only that side (empty stays empty), none = leave empty,
# file_m365 / m365_file = that side, and the other one when it is empty.
SOURCE_MODES = ("file", "m365", "none", "file_m365", "m365_file")
DEFAULT_SOURCE_MODE = "file_m365"


def _import_m365(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    return {str(k)[:40]: v for k, v in raw.items() if v in SOURCE_MODES}


# ─── Excel header matching ─────────────────────────────────────────────────────
_ALIASES = {
    "full_name": ["שם מלא", "שם", "שם העובד", "שם עובד", "שם ושם משפחה", "name", "full name", "fullname", "employee", "employee name", "display name"],
    "email": ["אימייל", "דואר אלקטרוני", "דוא\"ל", "דואל", "מייל", "כתובת מייל", "email", "e-mail", "mail", "email address"],
    "work_phone": ["טלפון עבודה", "טלפון במשרד", "טלפון משרד", "טלפון", "שלוחה", "work phone", "office phone", "phone", "telephone", "business phone"],
    "mobile_phone": ["טלפון נייד", "נייד", "סלולרי", "פלאפון", "טלפון אישי", "mobile", "mobile phone", "cell", "cell phone", "cellphone"],
    "position": ["תפקיד", "הגדרת תפקיד", "משרה", "תואר", "position", "role", "title", "job title"],
    "username": ["שם משתמש", "משתמש", "username", "user", "user name", "login", "samaccountname"],
    TERMINATED: ["תאריך פיטורין", "תאריך עזיבה", "תאריך סיום", "סיום העסקה", "termination date", "end date"],
}


def _norm(text: Any) -> str:
    s = str(text or "").replace("״", '"').replace("׳", "'").lower()
    s = re.sub(r"[*:()\[\]._\-]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


_SEMANTIC_TYPE = {"email": "email", "work_phone": "phone", "mobile_phone": "phone", TERMINATED: "date"}


def alias_key(label: Any) -> Optional[str]:
    """The system meaning of a name: "מייל" → email, "נייד" → mobile_phone… (None when unknown)."""
    h = _norm(label)
    return next((k for k, names in _ALIASES.items() if h in {_norm(n) for n in names}), None)


def type_for_label(label: Any) -> str:
    """Type of an old (v1) own field from its name: מייל → email, נייד → phone, "תאריך …" → date."""
    t = _SEMANTIC_TYPE.get(alias_key(label) or "")
    if t:
        return t
    return "date" if "תאריך" in str(label) or "date" in str(label).lower() else "text"


_ISRAELI_MOBILE = re.compile(r"^(\+?972|0)?5\d[\s-]?\d{3}[\s-]?\d{4}$")
_ISRAELI_LANDLINE = re.compile(r"^(\+?972|0)?[23489][\s-]?\d{3}[\s-]?\d{4}$")


def _content_guess(samples: List[Any]) -> Optional[str]:
    values = [phone_text(v) for v in samples if plain_text(v)]
    if len(values) < 2:
        return None
    share = lambda rx: sum(1 for v in values if rx.match(v.replace(" ", ""))) / len(values)  # noqa: E731
    if sum(1 for v in values if _EMAIL_RE.match(v.lower())) / len(values) >= 0.6:
        return "email"
    if share(_ISRAELI_MOBILE) >= 0.6:
        return "mobile_phone"
    if share(_ISRAELI_LANDLINE) >= 0.6:
        return "work_phone"
    return None


def meaning_field(settings: dict, meaning: str) -> Optional[str]:
    """The visible field that holds e.g. the e-mail: the system field, or an own field named like it ("מייל")."""
    for f in settings["fields"]:
        if f["visible"] and (f["key"] == meaning if f["builtin"] else alias_key(f["label"]) == meaning):
            return f["key"]
    return None


def guess_type(samples: List[Any]) -> str:
    """Type for a new field from the column values."""
    values = [v for v in samples if plain_text(v)]
    if len(values) < 1:
        return "text"
    content = _content_guess(values) if len(values) >= 2 else None
    if content:
        return "email" if content == "email" else "phone"
    if all(isinstance(v, (datetime, date)) or parse_date(v) for v in values):
        return "date"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
        return "number"
    return "text"


def suggest_mapping(settings: dict, headers: List[str], samples: List[List[Any]]) -> List[dict]:
    """
    For every Excel column: {"target": field key | TERMINATED | "__new__" | "__ignore__", "reason"}.
    reason: saved (earlier import of this company) | label (header = the field's name on the portal) |
    alias (a known name of a system field) | content (the values look like e-mails / phones) | new | empty.
    Each target is used by one column at most; the stronger reason wins.
    """
    fields = settings["fields"]
    by_label = {_norm(f["label"]): f["key"] for f in fields}
    by_key = {_norm(f["key"]): f["key"] for f in fields}
    alias = {}
    for key, names in _ALIASES.items():
        for n in names:
            alias.setdefault(_norm(n), key)
    remembered = settings.get("import_mappings") or {}
    # only visible fields: data mapped into a hidden field would be invisible (seen in real data)
    valid = {f["key"] for f in fields if f["visible"]} | {TERMINATED}
    by_label = {h: k for h, k in by_label.items() if k in valid}
    by_key = {h: k for h, k in by_key.items() if k in valid}
    # meaning → visible field: the system field itself, or an own field named like it ("מייל" when email is hidden)
    meaning: Dict[str, str] = {}
    for f in fields:
        if not f["visible"]:
            continue
        m = f["key"] if f["builtin"] else alias_key(f["label"])
        if m and m not in meaning:
            meaning[m] = f["key"]
    meaning.setdefault(TERMINATED, TERMINATED)
    resolve = lambda m: meaning.get(m) if m else None  # noqa: E731
    rank = {"saved": 0, "label": 1, "alias": 2, "content": 3}

    candidates = []
    for i, header in enumerate(headers):
        h = _norm(header)
        if not h and not any(plain_text(v) for v in samples[i]):
            candidates.append((i, "__ignore__", "empty"))
            continue
        if h and remembered.get(h) in valid:
            candidates.append((i, remembered[h], "saved"))
        elif h and h in by_label:
            candidates.append((i, by_label[h], "label"))
        elif h and h in by_key:
            candidates.append((i, by_key[h], "label"))
        elif h and resolve(alias.get(h)):
            candidates.append((i, resolve(alias[h]), "alias"))
        else:
            guess = resolve(_content_guess(samples[i]))
            candidates.append((i, guess, "content") if guess else (i, "__new__", "new"))

    taken: Dict[str, int] = {}
    for i, target, reason in sorted(candidates, key=lambda c: (rank.get(c[2], 9), c[0])):
        if target in valid:
            if target in taken:
                continue
            taken[target] = i
    result = []
    for i, target, reason in candidates:
        if target in valid and taken.get(target) != i:
            result.append({"target": "__new__", "reason": "new"})
        else:
            result.append({"target": target, "reason": reason})
    return result
