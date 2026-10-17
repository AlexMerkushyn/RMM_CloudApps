"""Options of a company's AD push (ad_sync_sources.options) — read only through `normalize`."""
import re

DEFAULT_EXCLUDE = "krbtgt, guest, defaultaccount, wdagutilityaccount, healthmailbox*, svc*, svc_*, sm_*, msol_*, aad_*, iusr*, iwam*, sql*"

DEFAULTS = {
    "search_base": "",            # an OU (distinguishedName) to read; empty = the whole domain
    "interval_hours": 4,          # how often the scheduled task pushes (written into the script)
    "stale_hours": 48,            # no push for that long → a warning on the portal
    "require_name": True,         # an employee only for users with a first or last name (service accounts usually have none)
    "require_mail": False,
    "exclude": DEFAULT_EXCLUDE,   # sAMAccountName patterns that are never employees
    "primary": "auto",            # auto | ad | m365 — with Microsoft 365 too: who owns the values (auto = M365 when connected)
    "create_when_secondary": False,   # AD is not the owner: still add users that M365 does not have
    "auto_deactivate": True,      # a user disabled / removed in AD → «לא פעיל» goes to Priority without an approval
    "pin_domain": True,           # the token works only from the domain of its first push
    "fill_home": True,            # fill «דף הבית» (domain, DCs, servers, network, public IP…) from the pushes (home_autofill.py)
}


def _int(v, d, lo, hi):
    try:
        return min(max(int(v), lo), hi)
    except (TypeError, ValueError):
        return d


def normalize(raw) -> dict:
    r = raw if isinstance(raw, dict) else {}
    sb = str(r.get("search_base") or "").strip()[:500]
    if sb and not re.match(r"^(OU|CN|DC)=", sb, re.I):
        sb = ""
    return {
        "search_base": sb.replace("'", ""),           # it goes into the script between single quotes
        "interval_hours": _int(r.get("interval_hours"), 4, 1, 24),
        "stale_hours": _int(r.get("stale_hours"), 48, 2, 24 * 14),
        "require_name": bool(r.get("require_name", True)),
        "require_mail": bool(r.get("require_mail", False)),
        "exclude": ", ".join(p for p in (x.strip().lower() for x in str(r.get("exclude", DEFAULT_EXCLUDE)).split(",")) if p)[:1000],
        "primary": r.get("primary") if r.get("primary") in ("auto", "ad", "m365") else "auto",
        "create_when_secondary": bool(r.get("create_when_secondary", False)),
        "auto_deactivate": bool(r.get("auto_deactivate", True)),
        "pin_domain": bool(r.get("pin_domain", True)),
        "fill_home": bool(r.get("fill_home", True)),
    }


def excluded(sam: str, opts: dict) -> bool:
    import fnmatch
    s = (sam or "").lower()
    if not s or s.endswith("$"):
        return True
    return any(fnmatch.fnmatch(s, p) for p in opts["exclude"].split(", ") if p)
