"""
The configurable flow of the WhatsApp bot (wa_settings.flow, JSONB). Everything the bot does or says is here;
`normalize_flow` merges a saved (possibly partial / older) config with the defaults, so new keys appear by themselves.

Messages: {key: {"enabled": bool, "text": str}}; placeholders in {braces} (PLACEHOLDERS), unknown ones stay as typed.
"""
from copy import deepcopy
from typing import Any

PLACEHOLDERS = {
    "name": "שם איש הקשר", "first_name": "שם פרטי", "email": "דוא\"ל", "phone": "טלפון", "company": "שם החברה",
    "ref": "מזהה הפנייה", "ticket_no": "מספר הקריאה", "max_files": "מקסימום קבצים", "max_file_mb": "גודל קובץ מקסימלי (MB)",
    "finish_word": "מילת סיום", "cancel_word": "מילת ביטול", "new_word": "מילת פתיחה", "files_count": "קבצים שהתקבלו",
    "filename": "שם הקובץ", "open_count": "קריאות פתוחות", "limit": "מגבלת קריאות", "portal_url": "כתובת פורטל הקריאות",
    "portal_user": "שם משתמש בפורטל", "portal_password": "סיסמה בפורטל", "credentials": "בלוק פרטי הכניסה",
    "new_ticket_hint": "הנחיה לקריאה חדשה", "over_limit_note": "הערת חריגה מקבצים", "companies_menu": "רשימת החברות",
    "timeout": "זמן חוסר פעילות (דקות)", "bot_name": "שם הבוט", "yes_word": "תשובת «כן»", "no_word": "תשובת «לא»",
    "presence_seconds": "שניות עד בדיקת הנוכחות",
}

# key → (label, description, default enabled, default text)
MESSAGES: dict[str, tuple[str, str, bool, str]] = {
    "idle_help": ("הודעה מחוץ לפנייה", "כשמגיעה הודעה ואין פנייה פתוחה (ולא נכתבה מילת פתיחה)", True,
                  "שלום! זהו ערוץ פתיחת קריאות השירות.\nלפתיחת קריאה חדשה כתבו: {new_word}"),
    "unknown": ("מספר לא מזוהה", "מספר הטלפון לא נמצא באנשי הקשר של Priority — הפנייה לא נפתחת", True,
                "מספר הטלפון שלך לא מזוהה במערכת. לרישום פנו למנהל/ת שלכם."),
    "choose_company": ("בחירת חברה", "המספר משויך לכמה לקוחות ב-Priority", True,
                       "המספר שלך משויך לכמה חברות. השיבו במספר החברה המתאימה:\n{companies_menu}\nלביטול כתבו: {cancel_word}"),
    "choose_invalid": ("בחירת חברה לא תקינה", "התשובה אינה מספר מהרשימה", True,
                       "בחירה לא תקינה. השיבו במספר מהרשימה:\n{companies_menu}"),
    "limit_reached": ("מגבלת קריאות פתוחות", "ללקוח כבר יש היום מספר הקריאות המרבי בסטטוסים שנספרים", True,
                      "שלום {first_name}, יש לך כבר {open_count} קריאות שירות פתוחות היום שממתינות לטיפול (המקסימום הוא {limit}).\nצוות התמיכה יטפל בהן בהקדם."),
    "welcome": ("פתיחה והנחיות", "אחרי זיהוי מוצלח", True,
                "שלום {name}.\nהפרטים שלך במערכת: {email}, {phone}.\nנא לתאר בבירור את הבעיה.\n"
                "אפשר לשלוח כמה הודעות ולצרף עד {max_files} מסמכים או תמונות (עד {max_file_mb}MB כל קובץ).\n"
                "לסיום ושליחת הקריאה כתבו בהודעה נפרדת: {finish_word}\nלביטול כתבו בהודעה נפרדת: {cancel_word}"),
    "text_received": ("אישור על הודעת טקסט", "אחרי כל הודעת טקסט בזמן איסוף הפרטים", False, "התקבל ✔"),
    "file_received": ("אישור על קובץ", "קובץ נשמר לצירוף לקריאה", True, "הקובץ התקבל ({files_count}/{max_files})."),
    "file_too_big": ("קובץ גדול מדי", "קובץ מעל הגודל המותר — לא יצורף", True,
                     "הקובץ {filename} גדול מ-{max_file_mb}MB ולא יצורף לקריאה."),
    "file_type": ("סוג קובץ לא מותר", "סוג הקובץ / ההודעה לא ברשימת המותרים", True,
                  "סוג הקובץ {filename} אינו נתמך ולא יצורף לקריאה."),
    "file_over_limit": ("חריגה ממספר הקבצים (מיד)", "בכל קובץ מעבר למקסימום; ההערה בסיום נשלחת בנפרד", False,
                        "כבר התקבלו {max_files} קבצים — קבצים נוספים לא יצורפו."),
    "unsupported": ("הודעה שאינה נתמכת", "מדבקה, מיקום, איש קשר וכד׳", True,
                    "סוג הודעה זה אינו נתמך. אפשר לשלוח טקסט, תמונות או מסמכים."),
    "no_description": ("אין תיאור", "נשלחה מילת הסיום בלי טקסט", True,
                       "לא התקבל תיאור של הבעיה. נא לתאר את הבעיה ולשלוח שוב: {finish_word}"),
    "cancelled": ("ביטול", "הלקוח ביטל — הנתונים הזמניים נמחקים", True,
                  "הפנייה בוטלה. לפתיחת קריאה חדשה כתבו: {new_word}"),
    "submitting": ("פתיחת הקריאה בתהליך", "מיד אחרי מילת הסיום", True, "פותחים את קריאת השירות, רגע…"),
    "busy": ("הודעה בזמן פתיחה", "הודעה שהגיעה בזמן שהקריאה נפתחת", True,
             "קריאת השירות בתהליך פתיחה, נא להמתין להודעת האישור."),
    "created": ("הקריאה נפתחה", "הודעת ההצלחה; {credentials}, {new_ticket_hint} ו-{over_limit_note} נבנים מההודעות למטה", True,
                "קריאת שירות מספר {ticket_no} נפתחה והועברה לצוות התמיכה.\n"
                "לצפייה בקריאה ולהמשך ההתכתבות: {portal_url}\n{credentials}\n"
                "המשך הטיפול יתבצע רק במערכת הקריאות — הודעות נוספות בוואטסאפ לא יצורפו לקריאה זו.\n"
                "{over_limit_note}\n{new_ticket_hint}"),
    "credentials": ("פרטי כניסה לפורטל", "חלק מהודעת ההצלחה; מאנשי הקשר של הלקוח ב-Priority («סיסמה לאתר»)", True,
                    "שם משתמש: {portal_user}\nסיסמה: {portal_password}"),
    "credentials_missing": ("אין פרטי כניסה", "חלק מהודעת ההצלחה כש-Priority לא החזיר פרטי כניסה", False,
                            "לקבלת פרטי כניסה לפורטל פנו לצוות התמיכה."),
    "new_ticket_hint": ("הנחיה לקריאה חדשה", "חלק מהודעת ההצלחה כשעוד אפשר לפתוח קריאות היום", True,
                        "לפתיחת קריאה חדשה כתבו: {new_word}"),
    "new_ticket_limit_hint": ("הגעה למגבלה", "חלק מהודעת ההצלחה כשהלקוח הגיע למגבלת הקריאות", True,
                              "לא ניתן לפתוח היום קריאות נוספות דרך הוואטסאפ ({limit} קריאות פתוחות)."),
    "over_limit_note": ("נשלחו יותר קבצים מהמותר", "חלק מהודעת ההצלחה", True,
                        "צורפו רק {max_files} הקבצים הראשונים. לא ניתן להוסיף יותר."),
    "unconfirmed": ("פתיחה לא אושרה", "Priority נכשל והקריאה לא נמצאה — הפנייה נשמרת לבדיקה", True,
                    "לא הצלחנו לאשר את פתיחת הקריאה. הפנייה נשמרה לבדיקה. נא לא לשלוח אותה שוב."),
    "exists_after_error": ("קריאה נמצאה אחרי שגיאה", "Priority החזיר שגיאה אבל הקריאה קיימת — נדרשת בדיקה פנימית", False,
                           "קריאת שירות מספר {ticket_no} נפתחה. צוות התמיכה יבדוק את הפרטים."),
    "expired": ("סגירה בגלל חוסר פעילות", "לא הגיעו הודעות במשך זמן הפנייה", True,
                "הפנייה נסגרה בגלל חוסר פעילות ({timeout} דקות) והקריאה לא נפתחה. לפתיחת קריאה חדשה כתבו: {new_word}"),
    "error": ("תקלה פנימית", "תקלה לא צפויה בטיפול בהודעה", True,
              "אירעה תקלה בטיפול בפנייה. הפנייה נשמרה לבדיקה של צוות התמיכה."),
    "collect_prompt": ("כפתורי סיום וביטול", "נשלחת אחרי הפסקה קצרה של הלקוח בזמן איסוף הפרטים — כדי שהכפתורים יהיו תמיד בתחתית הצ'אט", True,
                       "אפשר להמשיך לכתוב ולצרף קבצים. כשסיימתם — לחצו «{finish_word}»."),
    "still_there": ("בדיקת נוכחות", "אין תגובה מהלקוח זמן מה באמצע הפנייה; התשובה «לא» = ביטול", True,
                    "אנחנו עדיין מחכים לך 🙂 את/ה כאן?"),
    "resume_collect": ("ממשיכים — איסוף פרטים", "הלקוח ענה «כן» לבדיקת הנוכחות", True,
                       "מצוין, ממשיכים. תארו את הבעיה וצרפו קבצים, ובסיום לחצו «{finish_word}»."),
    "resume_choose": ("ממשיכים — בחירת חברה", "הלקוח ענה «כן» כשהבוט מחכה לבחירת חברה", True,
                      "מצוין, ממשיכים. בחרו את החברה:\n{companies_menu}"),
}

TICKET_HEADER = ""     # the entry line already has the contact name and the time (format_ticket_entry)
# defaults of earlier versions: a saved flow still holding one of them gets the current default
OLD_DEFAULTS = {
    ("ticket", "header"): ["פנייה מוואטסאפ ({ref})\nשם: {name}\nטלפון: {phone}\nדוא\"ל: {email}\nחברה: {company}"],
    # the test company's statuses only — production opens tickets in «שיבוץ טכנאי» and the limit counted nothing there (2026-11-22)
    ("limit", "statuses"): [["שיבוץ לטכנאי", "קריאה חדשה"]],
}

DEFAULT_FLOW: dict[str, Any] = {
    "start": {"mode": "keywords", "keywords": ["קריאה חדשה"], "include_first_message": False},
    "commands": {"finish": ["סיימתי"], "cancel": ["ביטול"]},
    "match": {"ignore_punctuation": True},
    "identify": {"multi_customer": "ask"},          # ask | first | reject
    "files": {"max_files": 5, "max_mb": 5, "kinds": ["image", "document"], "allowed_ext": ""},
    "limit": {"enabled": True, "max_open": 3, "statuses": ["שיבוץ טכנאי", "שיבוץ לטכנאי", "קריאה חדשה"],
              "scope": "contact"},
    "session": {"timeout_minutes": 60, "idle_help_cooldown_minutes": 10, "send_logo_with_welcome": False},
    "ticket": {
        "subject": "וואטסאפ {ref}", "technician": "מעבדה", "header": TICKET_HEADER, "message_times": True,
        "portal_url": "https://scall.cloudapps.co.il", "send_credentials": True,
        "credentials_entity": "CUSTPERSONNEL", "user_field": "EMAIL", "password_field": "EPIL_SITEPASS",
        "purge_files": False,         # obsolete (2026-10-17): files are always kept — «ניקוי קבצים» on the bot page
        "log_password": True,      # the portal password visible in the portal's log (False = "••••••")
    },
    # buttons and waiting (owner's request 2026-10-09): every choice as a button (text answers still work),
    # the «finish / cancel» buttons again after the customer's pause, «are you still there?» after a silence
    "interaction": {"buttons": True, "collect_prompt": True, "collect_prompt_seconds": 10,
                    "presence_check": True, "presence_seconds": 40, "presence_yes": ["כן"], "presence_no": ["לא"]},
    "messages": {k: {"enabled": v[2], "text": v[3]} for k, v in MESSAGES.items()},
}

MEDIA_KINDS = ("image", "document", "video", "audio")


def _merge(default: Any, saved: Any) -> Any:
    if isinstance(default, dict):
        out = {}
        saved = saved if isinstance(saved, dict) else {}
        for k, v in default.items():
            out[k] = _merge(v, saved.get(k))
        return out
    if saved is None:
        return deepcopy(default)
    if isinstance(default, bool):
        return bool(saved)
    if isinstance(default, int):
        try:
            return int(saved)
        except (TypeError, ValueError):
            return default
    if isinstance(default, list):
        return [str(x).strip() for x in saved if str(x).strip()] if isinstance(saved, list) else deepcopy(default)
    return str(saved)


def normalize_flow(saved: Any) -> dict:
    flow = _merge(DEFAULT_FLOW, saved or {})
    for (section, key), olds in OLD_DEFAULTS.items():
        if flow[section][key] in olds:
            flow[section][key] = DEFAULT_FLOW[section][key]
    flow["ticket"]["credentials_entity"] = "CUSTPERSONNEL"   # the portal password is only there (PHONEBOOK has none)
    f = flow["files"]
    f["max_files"] = max(0, min(f["max_files"], 20))
    f["max_mb"] = max(1, min(f["max_mb"], 100))
    f["kinds"] = [k for k in f["kinds"] if k in MEDIA_KINDS]
    lim = flow["limit"]
    lim["max_open"] = max(1, min(lim["max_open"], 50))
    if lim["scope"] not in ("contact", "customer"):
        lim["scope"] = "contact"
    if flow["start"]["mode"] not in ("keywords", "any"):
        flow["start"]["mode"] = "keywords"
    if flow["identify"]["multi_customer"] not in ("ask", "first", "reject"):
        flow["identify"]["multi_customer"] = "ask"
    s = flow["session"]
    s["timeout_minutes"] = max(5, min(s["timeout_minutes"], 24 * 60))
    s["idle_help_cooldown_minutes"] = max(0, min(s["idle_help_cooldown_minutes"], 24 * 60))
    it = flow["interaction"]
    it["collect_prompt_seconds"] = max(3, min(it["collect_prompt_seconds"], 600))
    it["presence_seconds"] = max(15, min(it["presence_seconds"], 3600))
    for key in ("presence_yes", "presence_no"):
        if not it[key]:
            it[key] = deepcopy(DEFAULT_FLOW["interaction"][key])
    for key in ("finish", "cancel"):
        if not flow["commands"][key]:
            flow["commands"][key] = deepcopy(DEFAULT_FLOW["commands"][key])
    if not flow["start"]["keywords"]:
        flow["start"]["keywords"] = deepcopy(DEFAULT_FLOW["start"]["keywords"])
    flow["ticket"]["purge_files"] = False      # the owner (2026-10-17): every conversation keeps its files
    return flow


def validate_flow(flow: dict) -> list[str]:
    """Hebrew problems that block saving."""
    problems = []
    words = {}
    for group, label in (("finish", "סיום"), ("cancel", "ביטול")):
        for w in flow["commands"][group]:
            words.setdefault(w.strip().lower(), []).append(label)
    for w in flow["start"]["keywords"]:
        words.setdefault(w.strip().lower(), []).append("פתיחה")
    for group, label in (("presence_yes", "«כן»"), ("presence_no", "«לא»")):
        for w in flow["interaction"][group]:
            words.setdefault(w.strip().lower(), []).append(label)
    for w, groups in words.items():
        if len(set(groups)) > 1:
            problems.append(f"המילה «{w}» מוגדרת גם כ{' וגם כ'.join(sorted(set(groups)))}")
    if "{ref}" not in flow["ticket"]["subject"]:
        problems.append("נושא הקריאה חייב לכלול {ref} — לפיו מזהים קריאה שנפתחה למרות שגיאה")
    if not flow["ticket"]["technician"].strip():
        problems.append("חסר משתמש הטכנאי לקריאה (TECHNICIANLOGIN)")
    for f in ("user_field", "password_field"):
        v = flow["ticket"][f]
        if v and not v.replace("_", "").isalnum():
            problems.append(f"שם שדה לא תקין ב-Priority: {v}")
    return problems
