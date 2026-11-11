"""Stage C2 (docs/asterisc/STAGE_C_DESIGN.md, PROMPT_PBX_AGENT_HELPER_V6_C2.md): changing the limits of the PBX from the portal. The PBX helper validates and
applies; the portal checks the same rules first (a clear message before a round trip), shows the preview (`diff`) and applies only what the person saw
(`digest`). Pure functions here: the dialplan pattern matcher, the pattern / argument rules, the digest, the mail."""
import hashlib
import html
import ipaddress
import json
import re
import secrets

from app.services.pbx.contract import EXT_RE, PbxError

WRITE_OPS = ("route.patterns.set", "trunk.maxchans.set", "ext.max_contacts.set", "change.rollback", "pin.add", "pin.clear", "fail2ban.set", "fail2ban.unban", "lockdown")
MIN_WRITE_HELPER = 6
OP_MIN_HELPER = {"pin.add": 7, "pin.clear": 7, "fail2ban.set": 7, "fail2ban.unban": 7, "lockdown": 7}       # the rest: MIN_WRITE_HELPER (v6)
PIN_RE = re.compile(r"^[0-9]{4,8}$")
JAIL_RE = re.compile(r"^[A-Za-z0-9_.-]{1,48}$")
PATTERN_RE = re.compile(r"^[0-9XZN.+*\[\]\-!]{1,32}$")
MAX_PATTERNS = 40
CHANGE_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{4}$")
ALWAYS_FORBIDDEN = {".", "X.", "Z.", "N.", "!"}                    # match everything: never in a route, with a PIN or without
# numbers a route WITHOUT a PIN set must never let through: abroad (00… / +…, not Israel) and premium 1-9xx
UNSAFE_SAMPLES = ("00441234567", "+441234567", "0012125550100", "1900123456", "1919123456", "1956123456", "1957123456")


def matches(pattern: str, number: str) -> bool:
    """Whether a dial number fits a FreePBX / Asterisk pattern (X 0-9, Z 1-9, N 2-9, [abc] sets and ranges, . = one or more, ! = zero or more)."""
    rx, i = "", 0
    while i < len(pattern):
        c = pattern[i]
        if c == "[":
            j = pattern.find("]", i)
            if j == -1:
                return False
            rx += "[" + pattern[i + 1:j] + "]"
            i = j
        elif c == "X":
            rx += "[0-9]"
        elif c == "Z":
            rx += "[1-9]"
        elif c == "N":
            rx += "[2-9]"
        elif c == ".":
            rx += ".+"
        elif c == "!":
            rx += ".*"
        else:
            rx += re.escape(c)
        i += 1
    try:
        return re.fullmatch(rx, number) is not None
    except re.error:
        return False


def pattern_problem(pattern: str, has_pin: bool) -> str | None:
    """None when the pattern is allowed, otherwise the error code of the helper (`bad_request` / `unsafe_pattern`)."""
    if not PATTERN_RE.match(pattern):
        return "bad_request"
    if pattern in ALWAYS_FORBIDDEN:
        return "unsafe_pattern"
    if has_pin:
        return None
    if pattern.startswith("*") and (len(pattern) < 3 or "." in pattern or "!" in pattern):          # operator codes: a bounded code only, never «anything after *» (owner: `*X.` was removed on purpose)
        return "unsafe_pattern"
    if any(matches(pattern, n) for n in UNSAFE_SAMPLES):
        return "unsafe_pattern"
    return None


def clean_patterns(patterns, has_pin: bool) -> list[str]:
    """The sorted, de-duplicated list, or PbxError (a pattern that opens abroad / premium numbers on a route without a PIN is refused)."""
    if not isinstance(patterns, list) or not patterns or not all(isinstance(p, str) for p in patterns):
        raise PbxError("bad_request", "רשימת התבניות ריקה או לא תקינה")
    out = sorted({p.strip() for p in patterns})
    if len(out) > MAX_PATTERNS:
        raise PbxError("bad_request", f"יותר מ-{MAX_PATTERNS} תבניות")
    for p in out:
        code = pattern_problem(p, has_pin)
        if code == "bad_request":
            raise PbxError("bad_request", f"תבנית לא תקינה: {p[:40]}")
        if code:
            raise PbxError("unsafe_pattern", f"התבנית {p} פותחת חיוג לחו״ל או למספרי תשלום בניתוב ללא PIN")
    return out


def pin_too_simple(pin: str) -> bool:
    """All the same digit, or a straight run up or down («1234», «8765»)."""
    d = [int(c) for c in pin]
    return len(set(d)) == 1 or all(b - a == 1 for a, b in zip(d, d[1:])) or all(a - b == 1 for a, b in zip(d, d[1:]))


def new_pin() -> str:
    """A fresh 6-digit PIN for the international route (shown once, never stored by the portal)."""
    while True:
        pin = "".join(secrets.choice("0123456789") for _ in range(6))
        if not pin_too_simple(pin):
            return pin


def clean_args(op: str, args: dict) -> dict:
    """The arguments of one writing operation, checked and reduced to the fields of the contract (nothing else is ever sent to the PBX)."""
    a = args if isinstance(args, dict) else {}
    if op == "route.patterns.set":
        route = str(a.get("route") or "")
        if not 1 <= len(route) <= 64:
            raise PbxError("bad_request", "שם ניתוב חסר")
        return {"route": route, "patterns": a.get("patterns")}
    if op == "trunk.maxchans.set":
        trunk, n = str(a.get("trunk") or ""), a.get("maxchans")
        if not 1 <= len(trunk) <= 64 or isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= 50:
            raise PbxError("bad_request", "מגבלת קווים: מספר שלם 0–50 (0 = ללא הגבלה)")
        return {"trunk": trunk, "maxchans": n}
    if op == "ext.max_contacts.set":
        ext, n = str(a.get("ext") or ""), a.get("max_contacts")
        if not EXT_RE.match(ext) or isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 5:
            raise PbxError("bad_request", "מכשירים למספר: מספר שלם 1–5")
        return {"ext": ext, "max_contacts": n}
    if op in ("pin.add", "pin.clear"):
        ps = a.get("pinset")
        if isinstance(ps, bool) or not isinstance(ps, int) or not 1 <= ps <= 100000:
            raise PbxError("bad_request", "מזהה קבוצת PIN לא תקין")
        out = {"pinset": ps}
        if op == "pin.add" and a.get("pin") is not None:
            pin = a["pin"]
            if not isinstance(pin, str) or not PIN_RE.match(pin) or pin_too_simple(pin):
                raise PbxError("bad_request", "PIN: 4–8 ספרות, לא פשוט מדי")
            out["pin"] = pin
        return out
    if op == "fail2ban.set":
        jail = str(a.get("jail") or "")
        bounds = {"bantime_s": (60, 604800), "findtime_s": (60, 86400), "maxretry": (1, 50)}
        out = {"jail": jail}
        for k, (lo, hi) in bounds.items():
            if k in a and a[k] is not None:
                if isinstance(a[k], bool) or not isinstance(a[k], int) or not lo <= a[k] <= hi:
                    raise PbxError("bad_request", f"{k}: מספר שלם {lo}–{hi}")
                out[k] = a[k]
        if not JAIL_RE.match(jail) or len(out) < 2:
            raise PbxError("bad_request", "שם jail או ערך חסר")
        return out
    if op == "fail2ban.unban":
        try:
            return {"ip": str(ipaddress.ip_address(str(a.get("ip") or "")))}
        except ValueError:
            raise PbxError("bad_request", "כתובת IP לא תקינה")
    if op == "lockdown":
        if not isinstance(a.get("on"), bool):
            raise PbxError("bad_request", "יש לציין הפעלה או כיבוי")
        return {"on": a["on"]}
    if op == "change.rollback":
        cid = str(a.get("change_id") or "")
        if not CHANGE_ID_RE.match(cid):
            raise PbxError("bad_request", "מזהה שינוי לא תקין")
        return {"change_id": cid}
    raise PbxError("bad_request", "פעולה לא מוכרת")


def digest(diff) -> str:
    """What the person saw: the same preview must still be true at the moment of writing."""
    return hashlib.sha256(json.dumps(diff, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def render_mail(op: str, by: str, reason: str, diff: list, change_id: str, link: str) -> tuple[str, str]:
    names = {"route.patterns.set": "תבניות ניתוב", "trunk.maxchans.set": "מגבלת קווים", "ext.max_contacts.set": "מכשירים למספר", "change.rollback": "ביטול שינוי",
             "pin.add": "הוספת PIN לחיוג לחו״ל", "pin.clear": "מחיקת כל קודי ה-PIN", "fail2ban.set": "הגדרות fail2ban", "fail2ban.unban": "שחרור כתובת מחסימה", "lockdown": "כפתור אדום — חסימת שיחות יוצאות"}
    rows = "".join(f"<li>{html.escape(str(d.get('object')))} · {html.escape(str(d.get('field')))}: {html.escape(str(d.get('before')))} ← {html.escape(str(d.get('after')))}</li>" for d in diff[:30])
    subject = f"[מרכזייה] שונתה הגבלה: {names.get(op, op)}"
    body = (f"<div dir='rtl' style='font-family:Arial,sans-serif'><p>{html.escape(by)} שינה/תה הגבלה במרכזייה ({html.escape(names.get(op, op))}).</p>"
            f"<p>סיבה: {html.escape(reason)}</p><ul>{rows}</ul><p>מזהה שינוי (לביטול): {html.escape(change_id)}</p><p><a href='{html.escape(link)}'>פתיחה בפורטל</a></p></div>")
    return subject, body
