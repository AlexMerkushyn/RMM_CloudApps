"""The contract with `pbx-portal-helper` on the PBX (docs/asterisc/HELPER_REQUEST.md, PBX_REPORT_2026-11-07.md §5).
The portal only calls the operations listed here; the helper has no other entry (no shell, no SQL, no dialplan)."""
import re

CONTRACT = "pbx-portal/1"
MIN_HELPER_VERSION = 1

# read-only operations (stage 1); the writing ones are added with the stage that uses them
OPS_READ = ("status", "ext.list", "phones.get", "template.get", "cert.status", "admin.password.status", "security.status", "restrictions.get", "change.list", "change.get")
OPS_WRITE = ("phones.put", "template.put", "prov.generate", "linphone.link", "cert.csr", "cert.install", "ext.rotate_secret", "admin.password.set",
             "route.patterns.set", "trunk.maxchans.set", "ext.max_contacts.set", "change.rollback",
             "pin.add", "pin.clear", "fail2ban.set", "fail2ban.unban", "lockdown",
             "call.originate")                     # v9 (owner 2026-11-19): ring a number's phone, then dial (routers/telephony_dial.py)
OPS = OPS_READ + OPS_WRITE

# the error codes of the helper (the portal shows its own Hebrew text; the message of the helper is shown only for these)
ERRORS = {
    "bad_request": "הבקשה לא תקינה", "bad_mac": "כתובת MAC לא תקינה", "unknown_ext": "מספר פנימי לא קיים באגף",
    "locked": "פעולה אחרת רצה כרגע בשרת הטלפוניה", "gen_failed": "יצירת קבצי ההגדרות נכשלה", "cert_mismatch": "התעודה לא מתאימה למפתח",
    "cert_name": "שם התעודה לא תואם", "cert_expired": "התעודה פגה", "reload_failed": "טעינה מחדש של Apache נכשלה",
    "rate_limited": "חרגתם ממגבלת הבקשות", "empty_list": "הרשימה ריקה — השמירה נדחתה", "too_many_removed": "מחיקת יותר מדי טלפונים בבת אחת",
    "unknown_route": "הניתוב לא קיים במרכזייה", "unknown_trunk": "הקו לא קיים במרכזייה", "emergency_route": "ניתוב החירום אינו ניתן לשינוי",
    "unsafe_pattern": "התבנית פותחת חיוג לחו״ל או למספרי תשלום", "conflict": "השינוי מתנגש בשינוי מאוחר יותר באותם אובייקטים", "not_found": "השינוי לא נמצא",
    "verify_failed": "המרכזייה לא אישרה את השינוי — הוא בוטל אוטומטית", "unknown_pinset": "קבוצת ה-PIN לא קיימת", "unknown_jail": "ה-jail לא קיים ב-fail2ban",
    "too_large": "הבקשה גדולה מדי", "internal": "שגיאה פנימית בשרת הטלפוניה",
    "no_device": "אין מכשיר מחובר למספר", "not_dialable": "המרכזייה לא מחייגת למספר הזה מהפורטל",
    # portal-side
    "unreachable": "אין חיבור לשרת הטלפוניה", "timeout": "שרת הטלפוניה לא ענה בזמן", "auth": "שרת הטלפוניה דחה את המפתח של הפורטל",
    "host_key": "מפתח השרת לא תואם למפתח השמור", "bad_reply": "תשובה לא תקינה משרת הטלפוניה", "helper_outdated": "גרסת ה-helper בשרת הטלפוניה ישנה",
    "not_configured": "החיבור לשרת הטלפוניה לא הוגדר",
}

EXT_RE = re.compile(r"^[0-9]{2,6}$")             # ASCII digits only (\d also matches Arabic-Indic ones)
MAC_RE = re.compile(r"^[0-9a-f]{12}$")


class PbxError(Exception):
    """`code` is one of ERRORS; `message` is already safe to show (the portal's own text, never a secret)."""

    def __init__(self, code: str, message: str | None = None):
        self.code = code
        self.message = message or ERRORS.get(code, ERRORS["internal"])
        super().__init__(f"{code}: {self.message}")


def norm_mac(value: str) -> str:
    """Any format (aa:bb:…, aa-bb-…, aabb…) → 12 lower-case hex, or '' when it is not a MAC."""
    mac = re.sub(r"[^0-9a-fA-F]", "", value or "").lower()
    return mac if MAC_RE.match(mac) else ""
