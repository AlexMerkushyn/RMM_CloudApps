"""
Column-view templates of «עובדים» for every company (owner 2026-10-13: «a view can be saved and applied to all
companies»).

Field keys differ per company (own fields are `cf_xxxxxxxx`), so a template keeps portable references:
{"b": built-in key} | {"p": Priority column} | {"l": field label}. Applying resolves them in each company's schema
(a column the company has no field for is left out; a company with none of them is skipped) and stores the result as
an ordinary saved view (`employee_settings.views`, id `v_` + the template's hex, so applying again replaces it) —
always through `employee_fields.normalize_views`. Kept in `system_settings.employee_view_templates`.
"""
import re
import secrets

from app.services import employee_fields as ef

MAX_TEMPLATES = 30


def ref_of(field: dict) -> dict:
    if field.get("builtin"):
        return {"b": field["key"]}
    if field.get("priority"):
        return {"p": field["priority"]}
    return {"l": field["label"]}


def _clean_ref(r) -> dict | None:
    if not isinstance(r, dict):
        return None
    for k in ("b", "p", "l"):
        v = str(r.get(k) or "").strip()
        if v:
            return {k: v[:ef.MAX_LABEL]}
    return None


def normalize(raw) -> list:
    out, seen = [], set()
    for t in raw if isinstance(raw, list) else []:
        if not isinstance(t, dict) or not re.fullmatch(r"t_[0-9a-f]{8}", str(t.get("id") or "")) or t["id"] in seen:
            continue
        name = str(t.get("name") or "").strip()[:ef.MAX_LABEL]
        cols = [c for c in (_clean_ref(r) for r in t.get("columns") or []) if c]
        if not name or not cols:
            continue
        seen.add(t["id"])
        out.append({"id": t["id"], "name": name, "columns": cols, "by": str(t.get("by") or "")[:64], "at": str(t.get("at") or "")[:40]})
    return out[:MAX_TEMPLATES]


def from_columns(settings: dict, keys: list) -> list:
    by_key = {f["key"]: f for f in settings["fields"]}
    return [ref_of(by_key[k]) for k in dict.fromkeys(keys) if k in by_key]


def resolve(settings: dict, refs: list) -> list:
    fields = settings["fields"]
    by_key = {f["key"]: f for f in fields}
    by_col = {f["priority"]: f for f in fields if f.get("priority")}
    by_label = {ef._norm(f["label"]): f for f in fields}
    out = []
    for r in refs:
        f = (by_key.get(r["b"]) if "b" in r and by_key.get(r["b"], {}).get("builtin") else None) \
            or (by_col.get(r["p"]) if "p" in r else None) or (by_label.get(ef._norm(r["l"])) if "l" in r else None)
        if f and f["key"] not in out:
            out.append(f["key"])
    return out


def new_id() -> str:
    return "t_" + secrets.token_hex(4)


def apply(raw_settings, template: dict, main: bool) -> tuple[dict | None, int]:
    """A company's employee_settings with the template as a saved view → (new settings or None if no column fits, columns)."""
    settings = ef.normalize_settings(raw_settings)
    cols = resolve(settings, template["columns"])
    if not cols:
        return None, 0
    vid = "v_" + template["id"][2:]
    views = [v for v in settings.get("views") or [] if v["id"] != vid and v["name"] != template["name"]]
    views = (views + [{"id": vid, "name": template["name"], "columns": cols}])[-ef.MAX_VIEWS:]
    keys = {f["key"] for f in settings["fields"]}
    dv = vid if main else (settings.get("default_view") or "")
    views, dv = ef.normalize_views(views, dv, keys)
    return {**settings, "views": views, "default_view": dv}, len(cols)
