"""
The columns of a Priority contact (CUSTPERSONNEL, read from Priority's $metadata 2026-10-08: 49 properties, key NAME + FIRM).

Each column: Hebrew label (the default name of the employee field — renamed per company in «שדות» or globally in the
settings), field type on the portal, Priority max length, whether the portal may write it, and the built-in employee
field it maps to (others become own fields with `priority` = the column).

The customer-site password EPIL_SITEPASS («סיסמה לאתר») is NOT a column: since 2026-10-13 (owner) it is read with the
contacts and kept on the employee encrypted (services/site_password.py), shown only with portfolio.employee_passwords and
written to Priority only by a person (the «סנכרון עם Priority» button) or for a new / approved contact without one —
never in plan rows, snapshots, logs or exports. INACTIVE is the employee's status («לא פעיל» ↔ INACTIVE='Y').
FIRM and PHONE are the contact's identity (read only).
"""

# column: (label, type, max length, writable, built-in employee field)
COLUMNS = {
    "NAME": ("שם מלא", "text", 37, True, "full_name"),
    "FIRSTNAME": ("שם פרטי", "text", 16, True, None),
    "LASTNAME": ("שם משפחה", "text", 20, True, None),
    "ENAME": ("שם באנגלית", "text", 32, True, None),
    "TITLEDES": ("תואר", "text", 5, True, None),
    "GENDER": ("מין", "text", 1, True, None),
    "EMAIL": ("אימייל", "email", 68, True, "email"),
    "CELLPHONE": ("טלפון נייד", "phone", 20, True, "mobile_phone"),
    "PHONENUM": ("טלפון", "phone", 20, True, "work_phone"),
    "OFFICEPHONE": ("טלפון משרד", "phone", 20, True, None),
    "HOMEPHONE": ("טלפון בבית", "phone", 20, True, None),
    "FAX": ("פקס", "phone", 20, True, None),
    "POSITIONDES": ("תפקיד", "text", 32, True, "position"),
    "POSITIONCODE": ("קוד תפקיד", "text", 4, True, None),
    "POSITIONDES2": ("תפקיד נוסף", "text", 32, True, None),
    "DEPARTMENT": ("מחלקה", "text", 16, True, None),
    "PROFESSION": ("מקצוע", "text", 16, True, None),
    "MANAGERNAME": ("שם המנהל", "text", 24, True, None),
    "ASSISTANTNAME": ("שם העוזר/ת", "text", 24, True, None),
    "ASSISTANTPHONE": ("טלפון העוזר/ת", "phone", 20, True, None),
    "BIRTHDATE10": ("תאריך לידה", "date", None, True, None),
    "OWNERLOGIN": ("משתמש אחראי ב-Priority", "text", 20, True, None),
    "AGENTCODE": ("קוד סוכן", "text", 16, True, None),
    "AGENTNAME": ("שם סוכן", "text", 32, False, None),
    "DCODE": ("קוד מחלקה (DCODE)", "text", 6, True, None),
    "CODEDES": ("תיאור קוד מחלקה", "text", 48, False, None),
    "LANG": ("קוד שפה", "number", None, True, None),
    "LANGNAME": ("שפה", "text", 32, False, None),
    "STATDES": ("סטטוס ב-Priority", "text", 20, False, None),
    "MAINPHONE": ("איש קשר ראשי", "checkbox", 1, True, None),
    "MAILAPP": ("דיוור (MAILAPP)", "checkbox", 1, True, None),
    "DEALFLAG": ("עסקאות (DEALFLAG)", "checkbox", 1, True, None),
    "CPROFFLAG": ("הצעות מחיר (CPROFFLAG)", "checkbox", 1, True, None),
    "ORDFLAG": ("הזמנות (ORDFLAG)", "checkbox", 1, True, None),
    "DOCFLAG": ("תעודות משלוח (DOCFLAG)", "checkbox", 1, True, None),
    "CIVFLAG": ("חשבוניות (CIVFLAG)", "checkbox", 1, True, None),
    "TIVFLAG": ("חשבוניות מס (TIVFLAG)", "checkbox", 1, True, None),
    "FNCFLAG": ("כספים (FNCFLAG)", "checkbox", 1, True, None),
    "SERVCALLFLAG": ("קריאות שירות (SERVCALLFLAG)", "checkbox", 1, True, None),
    "CONSINGEEFLAG": ("נמען משלוח (CONSINGEEFLAG)", "checkbox", 1, True, None),
    "NOTIFYFLAG": ("התראות (NOTIFYFLAG)", "checkbox", 1, True, None),
    "GWREGISTERED": ("רשום ל-Gateway", "checkbox", 1, False, None),
    "EPIL_SITESERV": ("גישה לאתר הלקוחות", "checkbox", 1, True, None),            # names of the owner, 2026-10-18
    "EPIL_SITESERVMAIN": ("משתמש ראשי באתר הלקוחות", "checkbox", 1, True, None),
    "EXTFILENAME": ("קובץ מצורף ב-Priority", "text", 66, False, None),
    "FIRM": ("מזהה הלקוח (FIRM)", "text", 48, False, None),
    "PHONE": ("מזהה איש הקשר ב-Priority", "number", None, False, None),
}
PASSWORD = "EPIL_SITEPASS"        # «סיסמה לאתר» — max 16 characters in Priority
PASSWORD_MAX = 16
SITE_CONTACT, SERVICE_MAIN = "EPIL_SITESERV", "EPIL_SITESERVMAIN"
# in the table by default and switched by a click on «עובדים» — written to Priority at once (routers/employee_site.py);
# «קוד תפקיד» is the VIP mark (owner 2026-10-18): VIP or empty
VIP_COLUMN, VIP_VALUE = "POSITIONCODE", "VIP"
SITE_FLAGS = (SERVICE_MAIN, SITE_CONTACT, VIP_COLUMN)
NEVER = ("INACTIVE",)              # not a column of the field list (the password has its own way, see above)
STATUS = "INACTIVE"
# What a column does by default: both ways, only from Priority to the portal, only from the portal, or not at all.
DIRECTIONS = ("both", "from_priority", "to_priority", "off")
# Columns that change access / billing in Priority: read from Priority by default; the owner can open them
SENSITIVE = ("OWNERLOGIN", "AGENTCODE", "DCODE", "LANG", "EPIL_SITESERV", "EPIL_SITESERVMAIN", "MAINPHONE", "MAILAPP", "DEALFLAG",
             "CPROFFLAG", "ORDFLAG", "DOCFLAG", "CIVFLAG", "TIVFLAG", "FNCFLAG", "SERVCALLFLAG", "CONSINGEEFLAG", "NOTIFYFLAG")


def default_direction(col: str) -> str:
    if not COLUMNS[col][3]:
        return "from_priority"
    return "from_priority" if col in SENSITIVE else "both"


def select_list() -> str:
    """The $select of a read: every column, the status and the site password (kept encrypted, never in the rows)."""
    return ",".join(list(COLUMNS) + [STATUS, PASSWORD])
