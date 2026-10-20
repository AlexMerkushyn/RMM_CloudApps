"""
Who looks like the same person — one rule for every source (owner 2026-10-19): the e-mail first; nobody with that e-mail →
a phone; nobody with that phone → the exact name. The answer is only a SUGGESTION («הצעת קישור», services/employee_links.py):
nothing is linked or merged by a match — a person compares and decides. Rows are linked automatically only by their
systems' own ids (the Priority contact key / number, the Microsoft 365 id, the AD objectGUID — and the GUID M365 keeps for a
user synced from AD).
"""
import re
from typing import Iterable, Optional

from app.services.mail2priority.priority_client import phone_keys

ORDER = ("email", "phone", "name")
HOW = {"email": "מייל", "phone": "טלפון", "name": "שם"}


def _mail(v) -> str:
    s = str(v or "").strip().lower()
    return s if "@" in s else ""


def _name(v) -> str:
    """The order of the words does not matter: Priority keeps «last first» (2026-10-20)."""
    return " ".join(sorted(re.sub(r"\s+", " ", str(v or "")).strip().lower().split()))


def keys(emails: Iterable = (), phones: Iterable = (), name=None) -> dict:
    out = {"email": {m for m in (_mail(x) for x in emails) if m}, "phone": set(), "name": _name(name)}
    for p in phones:
        out["phone"] |= phone_keys(str(p)) if p else set()
    return out


def of_employee(e, settings: Optional[dict] = None) -> dict:
    """An employee's keys: its e-mail / user name (when it is an address) and its phones — also kept in the company's own
    fields with that meaning («מייל», «נייד»)."""
    from app.services import employee_fields as ef
    extra = e.extra_data or {}
    emails, phones = [e.email, e.username], [e.mobile_phone, e.work_phone]
    if settings:
        for meaning, bucket in (("email", emails), ("mobile_phone", phones), ("work_phone", phones)):
            k = ef.meaning_field(settings, meaning)
            if k and k not in ef.BUILTIN_KEYS:
                bucket.append(extra.get(k))
    return keys(emails, phones, e.full_name)


def of_contact(c: dict) -> dict:
    return keys([c.get("EMAIL")], [c.get("CELLPHONE"), c.get("PHONENUM"), c.get("OFFICEPHONE")], c.get("NAME"))


def of_values(v: dict) -> dict:
    """Values a source brings ({"full_name", "email", "username", "mobile_phone", "work_phone"})."""
    return keys([v.get("email"), v.get("username")], [v.get("mobile_phone"), v.get("work_phone")], v.get("full_name"))


def find(target: dict, candidates: list) -> tuple[list, str]:
    """candidates: [(item, keys)] → (the items of the first rule that finds anyone, the rule) — ([], "") for nobody."""
    for how in ORDER:
        if how == "name":
            hits = [it for it, k in candidates if target["name"] and k["name"] == target["name"]]
        else:
            hits = [it for it, k in candidates if target[how] & k[how]]
        if hits:
            return hits, how
    return [], ""
