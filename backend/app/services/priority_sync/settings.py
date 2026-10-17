"""Options of the sync (priority_sync_settings.options) — every rule is a setting; read only through `normalize`."""
import re
from typing import Optional

from app.services.priority_sync.columns import COLUMNS, DIRECTIONS, default_direction

DEFAULTS = {
    "enabled": False,                 # nothing runs until the owner turns it on (the portal writes to the real Priority)
    "interval_hours": 48,
    "companies": "selected",          # selected (enabled one by one) | all (every company with a Priority customer number)
    "direction": "both",              # both | to_priority | from_priority — the whole sync; columns narrow it further
    "conflict": "portal",             # a value changed on both sides since the last run: portal | priority wins
    "create_in_priority": True,       # an employee without a contact → a new contact — only by «עדכון ב-Priority» (2026-10-17)
    "create_on_portal": True,         # a contact without an employee → a new employee
    "import_inactive": False,         # … also contacts that are inactive in Priority (as «לא פעיל»)
    "status_sync": True,              # «לא פעיל» on the portal ↔ INACTIVE='Y' in Priority, both ways
    "priority_missing": "terminate",  # a linked contact deleted in Priority: terminate | unlink | ignore
    "delete": {
        "enabled": True,              # deleting an employee deletes the contact in Priority (after the delay)
        "delay_days": 7,
        "mode": "delete",             # delete | inactive — what happens to the contact in Priority
        "fallback_inactive": True,    # Priority refused the delete (linked documents) → INACTIVE='Y'
        "scope": "linked",            # linked (employees with a Priority contact) | all (every employee of a synced company)
        "notify_creators": True,      # e-mail the users of the Creator group(s) on every request
        "extra_recipients": "",
        "notify_done": True,          # e-mail when the delay ended and the contact was deleted
        "require_permission": True,   # deleting a linked employee needs priority_sync.delete (write)
    },
    "fields": {},                     # column → {"label": …, "direction": …} (defaults from columns.COLUMNS)
    # the customer site (owner 2026-10-13): «איש קשר לאתר שירות» on for a new / approved contact; a password for one that
    # has none; the rules of every generated password (also the «סיסמה» button on «עובדים»)
    "site": {
        "contact_flag": True,
        "password_auto": True,
        "password": {"length": 8, "upper": 1, "lower": 1, "digits": 1, "symbols": 1, "symbol_set": "!@#$%*-_+", "no_ambiguous": True},
    },
    # company data ↔ the Priority customer (services/priority_sync/customers.py)
    "customers": {
        "enabled": False,             # the automatic two-way sync of linked companies
        "interval_hours": 48,
        "conflict": "portal",
        "include_inactive": False,    # the import wizard lists inactive customers too
        "cache_hours": 24,            # our copy of the customers is refreshed when older (one call)
        "mapping": None,              # [{column, target, direction}] — None = DEFAULT_MAPPING of customers.py
    },
}


def _int(v, default: int, lo: int, hi: int) -> int:
    try:
        return min(max(int(v), lo), hi)
    except (TypeError, ValueError):
        return default


def normalize(raw: Optional[dict]) -> dict:
    r = raw if isinstance(raw, dict) else {}
    out = {
        "enabled": bool(r.get("enabled", DEFAULTS["enabled"])),
        "interval_hours": _int(r.get("interval_hours"), 48, 1, 24 * 30),
        "companies": r.get("companies") if r.get("companies") in ("selected", "all") else "selected",
        "direction": r.get("direction") if r.get("direction") in ("both", "to_priority", "from_priority") else "both",
        "conflict": r.get("conflict") if r.get("conflict") in ("portal", "priority") else "portal",
        "create_in_priority": bool(r.get("create_in_priority", True)),
        "create_on_portal": bool(r.get("create_on_portal", True)),
        "import_inactive": bool(r.get("import_inactive", False)),
        "status_sync": bool(r.get("status_sync", True)),
        "priority_missing": r.get("priority_missing") if r.get("priority_missing") in ("terminate", "unlink", "ignore") else "terminate",
    }
    d = r.get("delete") if isinstance(r.get("delete"), dict) else {}
    dd = DEFAULTS["delete"]
    out["delete"] = {
        "enabled": bool(d.get("enabled", dd["enabled"])),
        "delay_days": _int(d.get("delay_days"), 7, 0, 90),
        "mode": d.get("mode") if d.get("mode") in ("delete", "inactive") else "delete",
        "fallback_inactive": bool(d.get("fallback_inactive", True)),
        "scope": d.get("scope") if d.get("scope") in ("linked", "all") else "linked",
        "notify_creators": bool(d.get("notify_creators", True)),
        "extra_recipients": ", ".join(e for e in re.split(r"[,;\s]+", str(d.get("extra_recipients") or "")) if "@" in e)[:1000],
        "notify_done": bool(d.get("notify_done", True)),
        "require_permission": bool(d.get("require_permission", True)),
    }
    from app.services.priority_sync.customers import normalize_mapping
    c = r.get("customers") if isinstance(r.get("customers"), dict) else {}
    out["customers"] = {
        "enabled": bool(c.get("enabled", False)),
        "interval_hours": _int(c.get("interval_hours"), 48, 1, 24 * 30),
        "conflict": c.get("conflict") if c.get("conflict") in ("portal", "priority") else "portal",
        "include_inactive": bool(c.get("include_inactive", False)),
        "cache_hours": _int(c.get("cache_hours"), 24, 1, 24 * 30),
        "mapping": normalize_mapping(c.get("mapping")),
    }
    from app.services.site_password import normalize_policy
    st = r.get("site") if isinstance(r.get("site"), dict) else {}
    out["site"] = {"contact_flag": bool(st.get("contact_flag", True)), "password_auto": bool(st.get("password_auto", True)),
                   "password": normalize_policy(st.get("password"))}
    fields = r.get("fields") if isinstance(r.get("fields"), dict) else {}
    out["fields"] = {}
    for col, meta in COLUMNS.items():
        f = fields.get(col) if isinstance(fields.get(col), dict) else {}
        direction = f.get("direction") if f.get("direction") in DIRECTIONS else default_direction(col)
        if not meta[3] and direction in ("both", "to_priority"):
            direction = "from_priority"          # Priority computes it: never written
        out["fields"][col] = {"label": (str(f.get("label") or "").strip() or meta[0])[:60], "direction": direction}
    return out


def pushes(opts: dict, col: str) -> bool:
    return opts["direction"] in ("both", "to_priority") and opts["fields"][col]["direction"] in ("both", "to_priority")


def pulls(opts: dict, col: str) -> bool:
    return opts["direction"] in ("both", "from_priority") and opts["fields"][col]["direction"] in ("both", "from_priority")


async def load(db):
    """(row, options) — the row is created on first use."""
    from sqlalchemy import select
    from app.models.priority_sync import PrioritySyncSettings
    row = (await db.execute(select(PrioritySyncSettings).order_by(PrioritySyncSettings.id).limit(1))).scalars().first()
    if row is None:
        row = PrioritySyncSettings(options={})
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row, normalize(row.options)
