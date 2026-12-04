"""
Permission catalog: the single source of truth for RBAC keys.

A group's `permissions` is a flat JSON object {permission_key: level}, level in LEVELS.
Keys missing from a group mean "none". The frontend builds the group editor from
GET /api/rbac/catalog and receives each user's effective permissions from /api/auth/me,
so this module is the only place where keys are defined.

Some actions are not in the catalog and belong to the superuser (Creator) only:
restoring or browsing backups, resetting other users' passwords, audit cleanup,
assigning the Creator group and editing system groups.
"""
from typing import Any, Dict, Iterable, List, Optional

LEVELS = ("none", "read", "write")
_RANK = {level: i for i, level in enumerate(LEVELS)}

# Each category: key, Hebrew label, permissions (key, label, allowed levels, module flag).
# `module` names the switch in system_settings.module_settings that must be on (see module_enabled).
CATALOG: List[Dict[str, Any]] = [
    {
        "key": "companies", "label": "חברות",
        "permissions": [
            {"key": "companies", "label": "חברות", "description": "צפייה ברשימת החברות; עריכה: יצירה, עריכה, מחיקה וייבוא"},
        ],
    },
    {
        "key": "portfolio", "label": "תיק לקוח",
        "permissions": [
            {"key": "portfolio.home", "label": "דף הבית של החברה", "description": "כרטיס החברה ונתוני התיק"},
            {"key": "portfolio.employees", "label": "עובדים", "module": "employees"},
            {"key": "portfolio.employee_approve", "label": "אישור עובדים ושליחה ל-Priority", "module": "employees", "levels": ["none", "write"],
             "description": "אישור עובדים מ-Microsoft 365 / AD לרשימת «עובדים», «עדכון ב-Priority» וביטול. Creator תמיד"},
            {"key": "portfolio.employee_passwords", "label": "סיסמאות לאתר של העובדים", "module": "employees",
             "description": "צפייה: הצגת «סיסמה לאתר» של עובד (כל הצגה נרשמת ביומן); עריכה: יצירת סיסמה חדשה ושליחתה ל-Priority"},
            {"key": "portfolio.employee_mail", "label": "שליחת מיילים לעובדים", "module": "employees", "levels": ["none", "write"],
             "description": "שליחת מייל לעובדים שנבחרו בדף «עובדים» — נושא וטקסט עם שדות מהנתונים של כל עובד, קבצים מהספרייה או מהמחשב. "
                            "שדה «סיסמה לאתר» במייל דורש גם «סיסמאות לאתר של העובדים». המיילים יוצאים משרת הדואר של המערכת"},
            {"key": "portfolio.employee_mail_templates", "label": "תבניות מיילים לעובדים", "module": "employees",
             "description": "צפייה: רשימת התבניות (לשימוש בשליחה); עריכה: יצירה, שינוי ומחיקה של תבניות — נושא, טקסט, שדות וקבצים מצורפים"},
            {"key": "portfolio.kb", "label": "מאגר מידע", "module": "kb", "description": "מאמרים, תיקיות, קבצים מצורפים, ייבוא וייצוא"},
            {"key": "portfolio.work_procedures", "label": "נהלי עבודה",
             "description": "הלשונית «נהלי עבודה» בתיק לקוח (נהלים קריטיים / חשובים / נוספים): קריאה ואישור קריאה; כתיבה — עריכה, "
                            "גרירה בין העמודות, בקשת אישור קריאה עם בוחן, תזכורות וצפייה בתשובות. הוספה ומחיקה — בהרשאות נפרדות"},
            {"key": "portfolio.work_procedures_add", "label": "הוספת נהלי עבודה", "levels": ["none", "write"],
             "description": "הכפתור «הוספת נוהל» בלשונית «נהלי עבודה» — נוהל חדש, עם בקשת אישור קריאה ובוחן. "
                            "דורשת גם «נהלי עבודה» בצפייה; עריכה של נוהל קיים — «נהלי עבודה» בעריכה"},
            {"key": "portfolio.work_procedures_delete", "label": "מחיקת נהלי עבודה", "levels": ["none", "write"],
             "description": "מחיקת נוהל בלשונית «נהלי עבודה», יחד עם האישורים שנאספו עליו. דורשת גם «נהלי עבודה» בצפייה; "
                            "נוהל של החברה הראשית נמחק רק בחברה הראשית"},
            {"key": "portfolio.notes", "label": "פתקים"},
            {"key": "portfolio.network_map", "label": "מפת רשת", "module": "network_map"},
            {"key": "portfolio.diagram", "label": "דיאגרמת תשתית", "module": "diagram"},
            {"key": "portfolio.acronis", "label": "Acronis של החברה", "module": "acronis",
             "description": "צפייה: לשונית Acronis בתיק — רק הלקוח ב-Acronis המשויך לחברה (מכשירים, גיבויים, התראות, מגמות); עריכה: שיוך החברה ללקוח Acronis"},
            {"key": "portfolio.ad", "label": "Active Directory של החברה", "module": "ad",
             "description": "צפייה: לשונית Active Directory בתיק — מצב הדחיפה מהשרת של הלקוח והמשתמשים; עריכה: טוקן, סקריפט והגדרות"},
            {"key": "portfolio.domains", "label": "דומיינים של החברה", "module": "domain_tracking", "levels": ["none", "read"],
             "description": "צפייה: לשונית «דומיינים» בתיק — הדומיינים ששויכו לחברה, המצב, התוקף ומה לתקן"},
            {"key": "portfolio.firewall", "label": "פיירוול של החברה", "module": "firewall",
             "description": "צפייה: לשונית «פיירוול» בתיק — הפיירוולים של החברה, קושחה, רישיונות, VPN, גיבויים (בלי הורדה); עריכה: טוקן והגדרות FortiOS"},
            {"key": "portfolio.licenses", "label": "רישיונות Microsoft (C-Data) של החברה", "module": "cdata", "levels": ["none", "read"],
             "description": "צפייה: לשונית «רישיונות» בתיק — המנויים של הלקוח ב-C-Data, השוואה למה שבשימוש ב-Microsoft 365, חידושים וחשבוניות"},
            {"key": "portfolio.screenconnect", "label": "מחשבים (ScreenConnect) של החברה", "module": "screenconnect", "levels": ["none", "read"],
             "description": "צפייה: לשונית «מחשבים» בתיק — המחשבים של קבוצות ScreenConnect המשויכות לחברה, לפי אתרים. השיוך — רק בדף «מחשבים» (הגדרות ScreenConnect)"},
            {"key": "portfolio.service_calls", "label": "קריאות שירות של החברה", "module": "service_calls", "levels": ["none", "read"],
             "description": "צפייה: הלשוניות «קריאות שירות» ו«הסכם שירות» בתיק — הקריאות של החברה, עמידה ביעדי ה-SLA, זמן עבודה מול בנק השעות והסכם השירות (בלי עריכה)"},
            {"key": "portfolio.m365", "label": "Microsoft 365 של החברה", "module": "m365",
             "description": "צפייה: לשונית Microsoft 365 בתיק — רק הטננט של החברה (משתמשים, רישיונות, אבטחה, דוחות); עריכה: חיבור, סנכרון וניתוק הטננט של החברה"},
        ],
    },
    {
        "key": "service_calls", "label": "קריאות שירות (Priority)",
        "permissions": [
            {"key": "service_calls.work", "label": "עבודה על קריאות", "module": "service_calls",
             "description": "צפייה: תור הקריאות וכרטיס הקריאה (מ-Priority); עריכה: «קח אליי», מעבר בין מצבים ועדכון הסטטוס והטכנאי ב-Priority"},
            {"key": "service_calls.assign", "label": "שיבוץ וניהול", "module": "service_calls", "levels": ["none", "write"],
             "description": "קביעת מנהל תורן, שיבוץ קריאה לכל אחד (גם קריאה שאצל מישהו אחר) ותכנון יציאות לאחרים. המנהל התורן מקבל את אותן יכולות ליום שלו בלי ההרשאה"},
            {"key": "service_calls.bulk_state", "label": "שינוי מצב לכמה קריאות", "module": "service_calls", "levels": ["none", "write"],
             "description": "בתור הקריאות: מסמנים כמה קריאות ומשנים להן את המצב בבת אחת — «נסגרה» (עם איך נסגרה) או «ממתינה» (סיבה ועד מתי), "
                            "גם לקריאות של אחרים ולקריאות בלי מטפל. קודם תצוגה מקדימה; כל קריאה עוברת כמו מהכרטיס שלה ונכתבת ל-Priority. "
                            "דורשת גם «עבודה על קריאות» בעריכה. המנהל התורן לא מקבל אותה ליום שלו"},
            {"key": "service_calls.urgency", "label": "קביעת דחיפות", "module": "service_calls", "levels": ["none", "write"],
             "description": "בתור הקריאות: קביעה ידנית של «דחיפות» לקריאה — ירוקה, צהובה או אדומה — במקום החישוב האוטומטי "
                            "(SLA, VIP וזמן ההמתנה), והחזרה לאוטומטית. בלי ההרשאה רואים את הדחיפות ולא משנים"},
            {"key": "service_calls.presence", "label": "שינוי נוכחות של אחרים", "module": "service_calls", "levels": ["none", "write"],
             "description": "בלוח המנהל, ברשימת «הצוות»: «התחלת יום», הזמינות, איפה עובדים היום ו«סיום יום» של עובד אחר — עם סיבה, "
                            "ונרשם מי שינה. המנהל התורן מקבל אותה ליום שלו בלי ההרשאה"},
            {"key": "service_calls.field", "label": "יציאות לשטח", "module": "service_calls",
             "description": "הלשונית «יציאות לשטח»: צפייה — הקריאות שמחכות ליציאה והיציאות שתוכננו; עריכה — תכנון יציאה ושיבוץ טכנאי, "
                            "עריכת פרטי היציאה (גם הכתובת) ו«החזרה לתור». «היציאה שלי» (הביקורים שלי) לא צריכה את ההרשאה. "
                            "המנהל התורן מקבל אותה ליום שלו"},
            {"key": "service_calls.lab", "label": "מעבדה", "module": "service_calls",
             "description": "הלשונית «מעבדה»: צפייה — המכשירים שבמעבדה לפי שלב (וה-PDF של הצעת המחיר שלפיה מכינים); עריכה — מעבר בין שלבים, "
                            "עריכת פרטי המכשיר ו«החזרה לתור». «קבלה למעבדה» מהכרטיס — ב«עבודה על קריאות»; מי שהקריאה אצלו מטפל במכשיר שלה "
                            "גם בלי ההרשאה. המנהל התורן מקבל אותה ליום שלו"},
            {"key": "service_calls.quotes", "label": "הצעות מחיר", "module": "service_calls",
             "description": "הלשונית «הצעות מחיר»: צפייה — ההצעות להכנה, שנשלחו ושפג תוקפן; עריכה — «נשלחה» / «אושרה» / «נדחתה», עריכת ההצעה, "
                            "ה-PDF ו«החזרה לתור». «הצעת מחיר…» מהכרטיס — ב«עבודה על קריאות»; מי שהקריאה אצלו מטפל בהצעה שלה גם בלי ההרשאה. "
                            "המנהל התורן מקבל אותה ליום שלו"},
            {"key": "service_calls.agreements", "label": "הסכמי שירות ו-SLA", "module": "service_calls",
             "description": "צפייה: הסכמי השירות של הלקוחות, התוכניות ויעדי ה-SLA; עריכה: יצירה ועדכון של הסכמים ותוכניות (כל שמירה נשמרת כגרסה)"},
            {"key": "service_calls.reports", "label": "דוחות קריאות שירות", "module": "service_calls", "levels": ["none", "read"],
             "description": "הדף «דוחות»: נפתחו / נסגרו, פתוחות לפי גיל ומצב, זמני תגובה ופתרון, עמידה ב-SLA, זמן עבודה לפי טכנאי, סוג ולקוח, יציאות, מעבדה, הצעות והעברות — עם רשימת הקריאות מאחורי כל מספר וייצוא ל-CSV"},
            {"key": "service_calls.tv", "label": "מסך טלוויזיה", "module": "service_calls", "levels": ["none", "read"],
             "description": "רק המסך «מסך טלוויזיה» של הקריאות: מספרים, קריאות בלי מטפל ומי זמין — בלי פרטי קשר ובלי פעולות. למשתמש נפרד של המסך במשרד"},
            {"key": "service_calls.settings", "label": "הגדרות קריאות שירות", "module": "service_calls",
             "description": "צפייה: מצב הסנכרון וההגדרות; עריכה: מאיזה תאריך לעקוב, שעות עבודה, מרווחי סנכרון, מגבלת קריאות ל-Priority, מיפוי סטטוסים, טכנאים ו«סנכרון עכשיו»"},
        ],
    },
    {
        "key": "domains", "label": "ניטור דומיינים",
        "permissions": [
            {"key": "domains", "label": "דומיינים", "module": "domain_tracking", "description": "כולל נמענים והגדרות התראה"},
        ],
    },
    {
        "key": "kms", "label": "מאגר מידע פנימי",
        "permissions": [
            {"key": "kms.general", "label": "האזור הכללי", "module": "internal_kms",
             "description": "צפייה: מאמרי הארגון; עריכה: כתיבה, תיקיות, סל המחזור ואישורי קריאה. האזור האישי — לכל משתמש ורק לבעליו"},
            {"key": "kms.confirm_request", "label": "בקשת אישור קריאה", "module": "internal_kms", "levels": ["none", "write"],
             "description": "לבקש ממשתמשים לקרוא מאמר כללי, להבין ולאשר אותו (עם מייל, תאריך יעד ותזכורות), ולראות מי אישר"},
            {"key": "kms.approve", "label": "אישור העברה לאזור הכללי", "module": "internal_kms", "levels": ["none", "write"],
             "description": "קבלה או דחייה של בקשות להעביר מאמר אישי לאזור הכללי (מקבל מייל על כל בקשה חדשה)"},
        ],
    },
    {
        "key": "mail2priority", "label": "Mail2Priority (מייל לקריאות Priority)",
        "permissions": [
            {"key": "mail2priority.journal", "label": "לוח בקרה ויומן מיילים", "module": "mail2priority",
             "description": "צפייה: מצב הסוכן, לוג ויומן; עריכה: הפעלה ידנית, איפוס מונים, «נסה שוב» ובחירת לקוח"},
            {"key": "mail2priority.settings", "label": "הגדרות", "module": "mail2priority",
             "description": "Priority, IMAP, קבצים מצורפים, מענה אוטומטי ו-SMTP. סיסמאות לעולם לא מוצגות"},
            {"key": "mail2priority.contacts", "label": "ייבוא אנשי קשר", "module": "mail2priority",
             "levels": ["none", "write"], "description": "ייבוא אנשי קשר של לקוח מקובץ Excel ל-Priority"},
        ],
    },
    {
        "key": "whatsapp", "label": "WhatsApp (פתיחת קריאות Priority מוואטסאפ)",
        "permissions": [
            {"key": "whatsapp.journal", "label": "פניות ויומן", "module": "whatsapp",
             "description": "צפייה: לוח בקרה, פניות וכל היומן; עריכה: ניסיון חוזר, סגירה ידנית, הודעה ללקוח וסימולטור"},
            {"key": "whatsapp.settings", "label": "הגדרות", "module": "whatsapp",
             "description": "חיבור WhatsApp, מיתוג, Priority, תהליך והודעות. סודות לעולם לא מוצגים"},
        ],
    },
    {
        "key": "wa_relay", "label": "בוט טכנאים (WhatsApp: תמונות מלקוחות לטכנאים)",
        "permissions": [
            {"key": "wa_relay.journal", "label": "ערוצים ויומן", "module": "wa_relay",
             "description": "צפייה: ערוצים, הודעות ותמונות שעברו ויומן; עריכה: סגירת ערוץ מהפורטל וסימולטור"},
            {"key": "wa_relay.settings", "label": "הגדרות", "module": "wa_relay",
             "description": "חיבור WhatsApp, טכנאים ומספרי הטלפון שלהם, זמנים, תבניות והודעות. סודות לעולם לא מוצגים"},
        ],
    },
    {
        "key": "firewall", "label": "פיירוולים (FortiGate)",
        "permissions": [
            {"key": "firewall.view", "label": "צפייה בפיירוולים", "module": "firewall", "levels": ["none", "read"],
             "description": "כל הפיירוולים של כל הלקוחות: דגם, קושחה, רישיונות, VPN, בדיקות אבטחה, אירועים"},
            {"key": "firewall.backups", "label": "הורדת גיבויי תצורה", "module": "firewall", "levels": ["none", "read"],
             "description": "הורדה והשוואה של גיבויי התצורה (מכילים סודות: מפתחות VPN, סיסמאות מוצפנות) — כל פעולה נרשמת"},
            {"key": "firewall.settings", "label": "הגדרות וחיבור", "module": "firewall",
             "description": "יצירת טוקן והגדרות FortiOS לחברה, מחיקת פיירוול מהפורטל"},
        ],
    },
    {
        "key": "documents", "label": "ספריית מסמכים",
        "permissions": [
            {"key": "documents", "label": "ספריית מסמכים", "module": "documents",
             "description": "צפייה: עיון בתיקיות ובמסמכים, הורדה וצירוף למיילים; עריכה: העלאה, עריכת הטקסט, שינוי שם, העברה ומחיקה"},
        ],
    },
    {
        "key": "screenconnect", "label": "ScreenConnect — מחשבי הלקוחות (קריאה בלבד)",
        "permissions": [
            {"key": "screenconnect.view", "label": "צפייה במחשבים", "module": "screenconnect", "levels": ["none", "read"],
             "description": "כל המחשבים של כל הלקוחות מ-ScreenConnect: מערכת, חומרה, רשת, משתמשים ומצב חיבור — קריאה בלבד"},
            {"key": "screenconnect.settings", "label": "הגדרות, סנכרון ושיוך קבוצות", "module": "screenconnect",
             "description": "צפייה: מצב החיבור ויומן הקריאות; עריכה: כתובת השרת, הסוד (לעולם לא מוצג), סנכרון ושיוך קבוצות ScreenConnect לחברות"},
        ],
    },
    {
        "key": "telephony", "label": "טלפוניה — מרכזיית החברה (Asterisk / FreePBX)",
        "permissions": [
            {"key": "telephony.view", "label": "צפייה במצב הטלפוניה וחיפוש לפי טלפון", "module": "telephony", "levels": ["none", "read"],
             "description": "המספרים של המרכזייה ב«מספרים ומכשירים», ניטור הטלפונים ותעודת ה-SSL (צפייה) וחיפוש עובד/חברה לפי מספר טלפון — קריאה בלבד"},
            {"key": "telephony.settings", "label": "חיבור למרכזייה ושיוך מספרים פנימיים", "module": "telephony",
             "description": "צפייה: הגדרות החיבור; עריכה: כתובת השרת, מפתח הפורטל (המפתח הפרטי לעולם לא מוצג) ושיוך מספר פנימי למשתמשי הפורטל. "
                            "הפורטל מנהל במרכזייה רק את ההקצאה של הטלפונים — לא ניתובים, קווים או תוכנית חיוג"},
            {"key": "telephony.phones", "label": "רשימת הטלפונים (MAC ← מספר פנימי)", "module": "telephony",
             "description": "צפייה: רשימת הטלפונים והשוואה למרכזייה; עריכה: הוספה, שינוי ומחיקה של טלפון, ייבוא וסנכרון הרשימה למרכזייה "
                            "(כל שמירה מייצרת מחדש את קבצי ההגדרות של הטלפונים)"},
            {"key": "telephony.assign", "label": "הקצאת מספר לטלפון חדש", "module": "telephony", "levels": ["none", "write"],
             "description": "הקצאת מספר פנימי לטלפון שהגיע לראשונה לשרת ההגדרות (רשימת «טלפונים חדשים») — בלי הרשאה לערוך את שאר הרשימה"},
            {"key": "telephony.calls_own", "label": "יומן השיחות שלי", "module": "telephony", "levels": ["none", "read"],
             "description": "השיחות שנענו או נוצרו במספר הפנימי שלי: הכרטיס בזמן שיחה (מעבר ל«בית» של החברה), היומן והשיחות שלא נענו"},
            {"key": "telephony.calls_all", "label": "יומן כל השיחות", "module": "telephony",
             "description": "צפייה: כל שיחות המרכזייה; עריכה: קישור מספר טלפון לחברה / לעובד ותיעוד «חזרנו ללקוח». שיחות הן מידע אישי — כל תיעוד נשמר 12 חודשים"},
            {"key": "telephony.provision_own", "label": "QR ל-Linphone — למספר שלי", "module": "telephony", "levels": ["none", "write"],
             "description": "יצירת קוד QR להגדרת Linphone בנייד למספר הפנימי ששויך למשתמש. הקישור שווה לסיסמת ה-SIP של המספר: לא נשמר ולא נרשם, תקף 24 שעות עד הסריקה"},
            {"key": "telephony.provision_any", "label": "QR ל-Linphone — לכל מספר פנימי", "module": "telephony", "levels": ["none", "write"],
             "description": "יצירת קוד QR ל-Linphone לכל מספר פנימי במרכזייה (לא רק לשלי). כל הנפקה נרשמת ביומן ומופיעה בפעמון של מנהלי הטלפוניה"},
            {"key": "telephony.template", "label": "תבנית ההגדרות של טלפוני M7", "module": "telephony",
             "description": "צפייה: התבנית והיסטוריית הגרסאות; עריכה: טעינת XML מטלפון לדוגמה, השוואה לפני שמירה, שמירה ושחזור גרסה — "
                            "ההגדרות המשותפות של כל הטלפונים (מפתחות אישיים וסודיים נזרקים במרכזייה)"},
            {"key": "telephony.restrictions", "label": "הגבלות המרכזייה (ניתובי יציאה, קווים, PIN, fail2ban)", "module": "telephony",
             "description": "צפייה: ניתובי השיחות היוצאות, מגבלת הקווים, מספר ה-PIN והגדרות המכשירים למספר — קריאה בלבד. עריכה (בהמשך): שינוי ההגבלות מהפורטל "
                            "בתצוגה מקדימה ובאישור, עם תיעוד וביטול. ברירת מחדל: רק Creator"},
        ],
    },
    {
        "key": "voice_ai", "label": "עוזר קולי (AI) — מענה לשיחות שלא נענו במקום שידורית",
        "permissions": [
            {"key": "voice_ai.calls", "label": "השיחות של העוזר הקולי", "module": "voice_ai",
             "description": "צפייה: יומן השיחות שהעוזר ענה עליהן — תמליל, הקלטה, השדות שהבין והקריאה ב-Priority (מידע אישי, נשמר 12 חודשים); "
                            "עריכה: ניסיון חוזר לפתיחת קריאה ו«טופל» לשיחה דחופה / לטיפול ידני"},
            {"key": "voice_ai.settings", "label": "הגדרות העוזר הקולי והפעלה / כיבוי", "module": "voice_ai",
             "description": "צפייה: ההגדרות והמצב; עריכה: הפעלה וכיבוי מיידי (כבוי = שידורית כמו קודם), מצב D / C, טקסטים, תסריט, ספקי קול, מפתחות API "
                            "(לעולם לא מוצגים), טוקן למרכזייה, סימולטור ובדיקות קול"},
        ],
    },
    {
        "key": "cdata", "label": "C-Data — רישיונות Microsoft (חשבון חי!)",
        "permissions": [
            {"key": "cdata.view", "label": "צפייה ברישיונות", "module": "cdata", "levels": ["none", "read"],
             "description": "לקוחות, מנויים, כמויות, תאריכי חידוש, מחירים ורווח, חשבוניות, מחירון ודוחות של C-Data — קריאה בלבד"},
            {"key": "cdata.orders", "label": "שינויים במנויים (כסף!)", "module": "cdata", "levels": ["none", "write"],
             "description": "רכישה, שינוי כמות, חידוש או סיום, שדרוג, השעיה וביטול מנויים בחשבון C-Data החי — כל פעולה עם סיבה, אישור, יומן ומייל. "
                            "רק כשהמתג «לאפשר שינויים ב-C-Data» דלוק"},
            {"key": "cdata.customers", "label": "לקוחות, מחלקות ומשתמשים ב-C-Data", "module": "cdata", "levels": ["none", "write"],
             "description": "יצירה ועדכון לקוחות, מחלקות ומשתמשים בחנות C-Data, וסגירתם — רק כשהמתג «לאפשר שינויים» דלוק"},
            {"key": "cdata.admin", "label": "ניהול המשווק: מחירים, אשראי, הנחות, תפקידים", "module": "cdata", "levels": ["none", "write"],
             "description": "מחירונים ומחירים ללקוחות, מסגרות אשראי ואישור הזמנות, הנחות מיוחדות, תפקידי משתמשים — רק כשהמתג «לאפשר שינויים» דלוק"},
            {"key": "cdata.settings", "label": "הגדרות, סנכרון ושיוך לקוחות", "module": "cdata",
             "description": "צפייה: מצב החיבור ויומני הקריאות והפעולות; עריכה: כתובת, משתמש, סיסמה (לעולם לא מוצגת), סנכרון, התראות ושיוך לקוחות C-Data לחברות. "
                            "את מתג השינויים מפעיל רק Creator"},
        ],
    },
    {
        "key": "acronis", "label": "Acronis Cyber Protect (קריאה בלבד)",
        "permissions": [
            {"key": "acronis.view", "label": "צפייה בנתוני Acronis", "module": "acronis", "levels": ["none", "read"],
             "description": "לקוחות (tenants), התראות, דוחות ומצב הגנה — קריאה בלבד מ-Acronis"},
            {"key": "acronis.reports", "label": "דוחות", "module": "acronis",
             "description": "צפייה: הפקת דוחות וייצוא; עריכה: שמירת תבניות דוחות (בפורטל בלבד)"},
            {"key": "acronis.billing", "label": "חיוב ושימוש", "module": "acronis",
             "description": "צפייה: דוח שימוש לתקופה, SKU וחשבוניות Acronis; עריכה: העלאת קבצים מ-Acronis ותצוגות שמורות"},
            {"key": "acronis.settings", "label": "הגדרות וחיבור", "module": "acronis",
             "description": "כתובת מרכז הנתונים ו-API client. הסוד לעולם לא מוצג"},
            {"key": "acronis.finance", "label": "כספים ורווחיות", "module": "acronis",
             "description": "צפייה: מחירון Acronis, מחיר ללקוח, עלות / הכנסה / רווח של כל לקוח ושותף; עריכה: העלאת מחירונים, מחיר ללקוח ודרגת ה-Commitment"},
        ],
    },
    {
        "key": "m365", "label": "Microsoft 365 של הלקוחות",
        "permissions": [
            {"key": "m365.view", "label": "צפייה בנתוני Microsoft 365", "module": "m365", "levels": ["none", "read"],
             "description": "משתמשים, רישיונות ומועדי חידוש, 2FA, אבטחה ודוחות — קריאה בלבד מ-Microsoft 365"},
            {"key": "m365.priority", "label": "שליחת אנשי קשר ל-Priority", "module": "m365",
             "description": "צפייה: השוואה בין העובדים לאנשי הקשר ב-Priority; עריכה: אישור ושליחה ל-Priority"},
            {"key": "m365.settings", "label": "הגדרות וחיבור לקוחות", "module": "m365",
             "description": "אפליקציית Microsoft של הפורטל, חיבור וניתוק טננטים של לקוחות, סנכרון ידני. הסוד לעולם לא מוצג"},
        ],
    },
    {
        "key": "priority_sync", "label": "סנכרון עובדים ↔ אנשי קשר ב-Priority",
        "permissions": [
            {"key": "priority_sync.run", "module": "priority_sync", "label": "סנכרון",
             "description": "צפייה: מצב הסנכרון, היומן ו«בדיקה» בלי שינוי; עריכה: סנכרון ידני והפעלת סנכרון אוטומטי לחברה"},
            {"key": "priority_sync.settings", "module": "priority_sync", "label": "הגדרות",
             "description": "תדירות, כיוון, טיפול בהתנגשויות, שדות ושמותיהם, כללי מחיקה והתראות"},
            {"key": "priority_sync.delete", "module": "priority_sync", "label": "מחיקת עובד שמסונכרן", "levels": ["none", "write"],
             "description": "מחיקת עובד שיש לו איש קשר ב-Priority (נמחק אחרי תקופת ההמתנה)"},
            {"key": "priority_sync.cancel", "module": "priority_sync", "label": "ביטול מחיקה ממתינה", "levels": ["none", "write"],
             "description": "החזרת עובד שממתין למחיקה. קבוצת Creator תמיד יכולה"},
            {"key": "priority_sync.customers", "module": "priority_sync", "label": "חברות ↔ לקוחות Priority",
             "description": "צפייה: רשימת הלקוחות, ההתאמה לחברות ובדיקה; עריכה: שיוך, יצירת חברות (גם הרשאת «חברות») וסנכרון נתוני החברה"},
            {"key": "priority_sync.relink", "module": "priority_sync", "label": "ביטול / החלפת שיוך ללקוח Priority", "levels": ["none", "write"],
             "description": "ביטול שיוך של חברה ללקוח ב-Priority או העברתו לחברה אחרת (גם שינוי «מספר לקוח ב-Priority» שכבר מולא בדף הבית). Creator תמיד"},
        ],
    },
    {
        "key": "users", "label": "משתמשים והרשאות",
        "permissions": [
            {"key": "users", "label": "משתמשים", "description": "עריכה: יצירה, עריכה והשבתה של משתמשים עם הרשאות שאינן גבוהות משלך. איפוס סיסמאות – רק Creator"},
            {"key": "users.mfa", "label": "אימות דו-שלבי של משתמשים", "levels": ["none", "write"],
             "description": "הפעלה וביטול של אימות דו-שלבי (Duo) למשתמשים — רק למשתמשים שההרשאות שלהם לא גבוהות משלך. בלי ההרשאה אי אפשר לבטל אימות דו-שלבי שהופעל (להפעיל ביצירת משתמש אפשר תמיד)"},
            {"key": "users.groups", "label": "קבוצות והרשאות", "description": "עריכה: קבוצות עם הרשאות שאינן גבוהות משלך"},
            {"key": "users.audit", "label": "יומן ביקורת", "levels": ["none", "read"]},
        ],
    },
    {
        "key": "system", "label": "מערכת",
        "permissions": [
            {"key": "system.smtp", "label": "הגדרות SMTP"},
            {"key": "system.diagnostics", "label": "אבחון מערכת", "levels": ["none", "read", "write"],
             "description": "צפייה: מצב השרת, השירותים, מסד הנתונים וה-Redis; עריכה: גם «בדיקה מלאה». Creator תמיד"},
            {"key": "system.modules", "label": "ניהול מודולים", "levels": ["none", "write"]},
            {"key": "system.backup", "label": "גיבויים", "description": "יצירה ומחיקה של גיבויים. שחזור – רק Creator"},
            {"key": "system.priority", "label": "חיבור ל-Priority",
             "description": "צפייה: כתובת, משתמש ומצב MOCK; עריכה: שינוי החיבור, בדיקה ומעבר בין MOCK ל-LIVE — משותף ל-Mail2Priority, WhatsApp וסנכרון העובדים"},
        ],
    },
]

for _cat in CATALOG:
    for _p in _cat["permissions"]:
        _p.setdefault("levels", list(LEVELS))
        _p.setdefault("description", "")
        _p.setdefault("module", None)

PERMISSIONS: Dict[str, Dict[str, Any]] = {p["key"]: p for c in CATALOG for p in c["permissions"]}
PERMISSION_KEYS = tuple(PERMISSIONS)


class InvalidPermissions(ValueError):
    """Invalid permission document (unknown key or level)."""


def validate_key(key: str) -> str:
    if key not in PERMISSIONS:
        raise KeyError(f"Unknown permission key: {key}")
    return key


def normalize_permissions(raw: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """
    Validate a group's permissions against the catalog and return the full flat map
    (every key present). Raises InvalidPermissions on unknown keys or levels.
    A write-only permission ("none"/"write") given as "read" is rejected, not rounded.
    """
    raw = raw or {}
    if not isinstance(raw, dict):
        raise InvalidPermissions("permissions must be an object")
    unknown = [k for k in raw if k not in PERMISSIONS]
    if unknown:
        raise InvalidPermissions(f"Unknown permission keys: {', '.join(sorted(unknown))}")
    result: Dict[str, str] = {}
    for key, meta in PERMISSIONS.items():
        level = raw.get(key, "none")
        if level not in meta["levels"]:
            raise InvalidPermissions(f"Invalid level '{level}' for {key}")
        result[key] = level
    return result


def stored_level(permissions: Optional[Dict[str, Any]], key: str) -> str:
    """Level of `key` in a stored (already validated) permission map; anything unexpected is 'none'."""
    level = (permissions or {}).get(key, "none")
    return level if level in _RANK else "none"


def level_allows(level: str, required: str) -> bool:
    return _RANK.get(level, 0) >= _RANK[required]


def all_levels(level: str) -> Dict[str, str]:
    """Every key at the highest allowed level not above `level` (used for the superuser)."""
    out = {}
    for key, meta in PERMISSIONS.items():
        allowed = [lv for lv in meta["levels"] if _RANK[lv] <= _RANK[level]]
        out[key] = allowed[-1]
    return out


def exceeding_keys(candidate: Dict[str, Any], ceiling: Dict[str, Any]) -> List[str]:
    """Keys where `candidate` grants more than `ceiling` (anti-escalation check)."""
    return [
        key for key in PERMISSION_KEYS
        if _RANK[stored_level(candidate, key)] > _RANK[stored_level(ceiling, key)]
    ]


# modules that are OFF until an administrator switches them on (a missing switch means off): they reach a system that is not ours
OFF_BY_DEFAULT = ("telephony", "voice_ai", "service_calls")


def module_enabled(module_settings: Optional[Dict[str, Any]], module: Optional[str]) -> bool:
    """Whether a module switch from system_settings.module_settings is on (missing means on)."""
    if not module:
        return True
    ms = module_settings or {}
    portfolio_modules = ("employees", "kb", "network_map", "diagram")
    if module in portfolio_modules:
        portfolio = ms.get("portfolio") or {}
        if portfolio.get("enabled", True) is False:
            return False
        return (portfolio.get("submodules") or {}).get(module, True) is not False
    if module in OFF_BY_DEFAULT:
        return ms.get(module, False) is True
    return ms.get(module, True) is not False


def catalog_for_client() -> List[Dict[str, Any]]:
    return [
        {"key": c["key"], "label": c["label"], "permissions": [
            {k: p[k] for k in ("key", "label", "description", "levels")} for p in c["permissions"]
        ]}
        for c in CATALOG
    ]


# ---------------------------------------------------------------------------
# Legacy (pre-2026-09-26) tree format, used only by the Alembic migration
# ---------------------------------------------------------------------------

def _legacy_resolve(permissions: Any, path: str) -> str:
    current = permissions
    found = "none"
    if isinstance(current, dict):
        found = current.get("_access", "none")
    elif isinstance(current, str):
        found = current
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
            value = current.get("_access") if isinstance(current, dict) else current
            if isinstance(value, str) and value != "inherit":
                found = value
        else:
            break
    return found if found in _RANK else "none"


# new key -> legacy path whose resolved level it takes
_LEGACY_SOURCES = {
    "companies": "management",
    "portfolio.home": "portfolio.home",
    "portfolio.employees": "portfolio.employees",
    "portfolio.employee_passwords": None,
    "portfolio.employee_approve": None,     # 2026-10-17: only groups that are given it (Creator always)   # 2026-10-13: only groups that are given it (Creator always)
    "portfolio.employee_mail": None,
    "portfolio.employee_mail_templates": None,
    "portfolio.kb": "portfolio.kb",
    "portfolio.work_procedures": None,   # 2026-10-21: migration l1n3p5r7t9v1 gives it with the level of portfolio.kb
    "portfolio.work_procedures_add": None,      # 2026-12-04: migration b3d5f7h9j1l4 gives it to groups with portfolio.work_procedures:write
    "portfolio.work_procedures_delete": None,   # same (adding / deleting were part of portfolio.work_procedures:write until then)
    "portfolio.notes": "portfolio",
    "portfolio.network_map": "portfolio.network_map",
    "portfolio.diagram": "portfolio.diagram",
    "portfolio.acronis": None,
    "portfolio.m365": None,
    "portfolio.ad": None,
    "domains": "domain_tracking",
    "kms.general": "internal_kms",
    "kms.approve": None,
    "kms.confirm_request": None,   # granted by migration k2m4o6q8s0u2 to groups with kms.general:write      # 2026-10-09: given explicitly (Creator always)
    "users": "users",
    "users.groups": None,     # was part of management:write; granted explicitly now
    "users.mfa": None,        # 2026-10-13: turning 2FA on / off for others — given explicitly (Creator always)
    "users.audit": "users",
    "system.smtp": "management",
    "system.modules": None,   # same
    "system.diagnostics": None,   # 2026-10-17: only groups that are given it (Creator always)
    "system.backup": "management",
    "system.priority": None,  # 2026-10-09: granted by migration g8i0k2m4o6q8 from mail2priority.settings / priority_sync.settings
    "mail2priority.journal": None,    # modules added after the rework start at none
    "mail2priority.settings": None,
    "mail2priority.contacts": None,
    "whatsapp.journal": None,
    "whatsapp.settings": None,
    "wa_relay.journal": None,
    "firewall.view": None,
    "firewall.backups": None,
    "firewall.settings": None,
    "portfolio.firewall": None,
    "portfolio.screenconnect": None,
    "portfolio.service_calls": None,
    "portfolio.licenses": None,
    "documents": None,
    "cdata.view": None,
    "cdata.orders": None,
    "cdata.customers": None,
    "cdata.admin": None,
    "cdata.settings": None,
    "screenconnect.view": None,
    "screenconnect.settings": None,
    "telephony.view": None,
    "telephony.settings": None,
    "telephony.phones": None,
    "telephony.assign": None,
    "telephony.template": None,
    "telephony.provision_own": None,
    "telephony.calls_own": None,
    "telephony.calls_all": None,
    "telephony.provision_any": None,
    "telephony.restrictions": None,
    "voice_ai.calls": None,
    "voice_ai.settings": None,
    "service_calls.work": None,
    "service_calls.assign": None,
    "service_calls.bulk_state": None,     # 2026-11-22: only groups that are given it (Creator always)
    "service_calls.presence": None,       # 2026-12-04: only groups that are given it (Creator always); the manager of the day has it for his day
    "service_calls.urgency": None,        # 2026-11-25: only groups that are given it (Creator always) — owner: «only who has the right»
    "service_calls.field": None,          # 2026-11-23: only groups that are given it (Creator always) — owner: «only who has the right»
    "service_calls.lab": None,            # 2026-11-24: as «יציאות לשטח» — only groups that are given it (Creator always)
    "service_calls.quotes": None,         # 2026-11-24: as «יציאות לשטח»
    "service_calls.agreements": None,
    "service_calls.reports": None,
    "service_calls.tv": None,
    "service_calls.settings": None,
    "portfolio.domains": None,
    "wa_relay.settings": None,
    "acronis.view": None,
    "acronis.settings": None,
    "acronis.reports": None,
    "acronis.billing": None,
    "acronis.finance": None,     # 2026-11-13: only groups that are given it (Creator always)
    "m365.view": None,
    "m365.priority": None,
    "m365.settings": None,
    "priority_sync.run": None,
    "priority_sync.settings": None,
    "priority_sync.delete": None,
    "priority_sync.cancel": None,
    "priority_sync.customers": None,
    "priority_sync.relink": None,   # 2026-10-17: only groups that are given it (Creator always)
}


def convert_legacy(permissions: Any) -> Dict[str, str]:
    out = {}
    for key, meta in PERMISSIONS.items():
        source = _LEGACY_SOURCES[key]
        level = _legacy_resolve(permissions, source) if source else "none"
        if key == "users.audit":
            # the audit log used to need users:write
            level = "read" if level == "write" else "none"
        if level not in meta["levels"]:
            level = "write" if level == "write" and "write" in meta["levels"] else "none"
        out[key] = level
    return out

