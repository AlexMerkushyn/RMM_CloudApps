"""
The configurable flow of «בוט טכנאים» (wr_settings.flow, JSONB; docs/WA_RELAY.md). Every text, word, interval and
switch is here; `normalize_flow` merges a saved (possibly partial / older) config with the defaults.

Messages: {key: {"enabled": bool, "text": str}}; placeholders in {braces} (PLACEHOLDERS), unknown ones stay as typed.
The technician's phone is never a placeholder — customers must not learn it.
"""
from copy import deepcopy
from typing import Any

PLACEHOLDERS = {
    "client_name": "שם הלקוח (מ-WhatsApp)", "client_phone": "טלפון הלקוח", "tech_name": "שם הטכנאי", "ref": "מזהה הפנייה",
    "service": "השירות שנבחר", "services_menu": "רשימת השירותים", "techs_menu": "רשימת הטכנאים", "max_photos": "מקסימום תמונות",
    "max_mb": "גודל קובץ מקסימלי (MB)", "photos_count": "תמונות שהתקבלו", "finish_word": "מילת סיום", "cancel_word": "מילת ביטול",
    "close_word": "מילת סגירה", "yes_word": "תשובת «כן»", "no_word": "תשובת «לא»", "available_word": "מילת «זמין»",
    "unavailable_word": "מילת «לא זמין»", "minutes": "דקות ללא פעילות", "bot_name": "שם הבוט",
}

# key → (label, description, who gets it, default enabled, default text)
MESSAGES: dict[str, tuple[str, str, str, bool, str]] = {
    # ---- the customer ----
    "menu": ("תפריט שירותים", "ההודעה הראשונה ללקוח: בחירת שירות", "client", True,
             "שלום {client_name} 👋\nבמה נוכל לעזור? בחרו שירות:\n{services_menu}"),
    "menu_invalid": ("בחירת שירות לא תקינה", "התשובה אינה שירות מהרשימה", "client", True,
                     "בחירה לא תקינה. בחרו שירות מהרשימה:\n{services_menu}"),
    "choose_tech": ("בחירת טכנאי", "רשימת הטכנאים הזמינים (כל טכנאי — כפתור)", "client", True,
                    "למי לשלוח את התמונות? בחרו טכנאי:\n{techs_menu}"),
    "choose_invalid": ("בחירת טכנאי לא תקינה", "התשובה אינה טכנאי מהרשימה", "client", True,
                       "בחירה לא תקינה. בחרו טכנאי מהרשימה:\n{techs_menu}"),
    "no_techs": ("אין טכנאים זמינים", "אין אף טכנאי פעיל וזמין — הפנייה נסגרת", "client", True,
                 "כרגע אין טכנאים זמינים. נסו שוב מאוחר יותר."),
    "tech_busy": ("הטכנאי עסוק", "לטכנאי כבר יש ערוץ פתוח עם לקוח אחר; הרשימה נשלחת שוב", "client", True,
                  "{tech_name} עסוק/ה כרגע עם לקוח אחר. אפשר לבחור טכנאי אחר:\n{techs_menu}"),
    "waiting_tech": ("ממתינים לאישור הטכנאי", "נשלחה לטכנאי בקשה לפתוח ערוץ", "client", True,
                     "פנינו אל {tech_name} ✔ נעדכן ברגע שהוא/היא יאשרו."),
    "still_waiting": ("עדיין ממתינים", "הלקוח כתב בזמן שמחכים לאישור הטכנאי (ההודעה לא מועברת)", "client", True,
                      "עדיין מחכים לאישור של {tech_name}. לביטול הבקשה — «{cancel_word}»."),
    "client_trying": ("מנסים ליצור קשר", "הטכנאי לא ענה בזמן — נשלחה לו תזכורת", "client", True,
                      "מנסים ליצור קשר עם {tech_name}…"),
    "tech_unavailable": ("הטכנאי סירב", "הטכנאי ענה «לא» — הפנייה נסגרת", "client", True,
                         "{tech_name} לא זמין/ה כרגע. אפשר לנסות שוב מאוחר יותר או לבחור טכנאי אחר — שלחו הודעה כדי להתחיל מחדש."),
    "tech_no_answer": ("הטכנאי לא ענה", "גם אחרי התזכורת לא הגיעה תשובה — הפנייה נסגרת", "client", True,
                       "{tech_name} לא זמין/ה כרגע. אפשר לנסות שוב מאוחר יותר או לבחור טכנאי אחר — שלחו הודעה כדי להתחיל מחדש."),
    "tech_unreachable": ("לא ניתן לפנות לטכנאי", "שליחת הבקשה לטכנאי נכשלה (למשל: אין תבנית מאושרת ב-Meta)", "client", True,
                         "לא הצלחנו להגיע אל {tech_name} כרגע. אפשר לבחור טכנאי אחר — שלחו הודעה כדי להתחיל מחדש."),
    "channel_open": ("הטכנאי ממתין לתמונות", "הטכנאי אישר; איסוף התמונות עד «סיימתי»", "client", True,
                     "{tech_name} ממתין/ה לתמונות שלך 📷\nאפשר לשלוח עד {max_photos} תמונות וגם הודעות טקסט.\n"
                     "בסיום לחצו «{finish_word}», לביטול — «{cancel_word}»."),
    "channel_open_live": ("הטכנאי מחובר (בלי איסוף)", "הטכנאי אישר כשהאפשרות «איסוף עד סיימתי» כבויה", "client", True,
                          "{tech_name} מחובר/ת ✔ כל הודעה ותמונה שתשלחו תועבר אליו/אליה. לסיום השיחה — «{close_word}»."),
    "photo_received": ("התמונה התקבלה", "אחרי כל תמונה בזמן האיסוף", "client", True,
                       "התמונה התקבלה ({photos_count}/{max_photos})."),
    "text_received": ("הטקסט התקבל", "אחרי כל הודעת טקסט בזמן האיסוף", "client", False, "התקבל ✔"),
    "photo_over_limit": ("יותר מדי תמונות", "תמונה מעבר למקסימום — לא תועבר", "client", True,
                         "אפשר לשלוח עד {max_photos} תמונות — התמונה הזו לא תועבר. לחצו «{finish_word}» כדי לשלוח את מה שהתקבל."),
    "photo_too_big": ("קובץ גדול מדי", "קובץ מעל הגודל המותר", "client", True,
                      "הקובץ גדול מ-{max_mb}MB ולא יועבר."),
    "photo_failed": ("קבלת התמונה נכשלה", "לא הצלחנו להוריד את התמונה מ-WhatsApp", "client", True,
                     "לא הצלחנו לקבל את התמונה. נסו לשלוח אותה שוב."),
    "collect_prompt": ("כפתורי סיום וביטול", "אחרי הפסקה קצרה של הלקוח בזמן האיסוף — כדי שהכפתורים יהיו בתחתית הצ'אט", "client", True,
                       "כשסיימתם — לחצו «{finish_word}» והתמונות יועברו אל {tech_name}."),
    "nothing_to_send": ("אין מה לשלוח", "נלחץ «סיימתי» לפני שנשלחה תמונה או הודעה", "client", True,
                        "עוד לא התקבלו תמונות או הודעות. שלחו תמונה ואז לחצו «{finish_word}»."),
    "photos_sent": ("התמונות הועברו", "אחרי «סיימתי» — מעכשיו הערוץ פתוח בשני הכיוונים", "client", True,
                    "התמונות הועברו אל {tech_name} ✔\nמעכשיו כל הודעה שתשלחו תועבר אליו/אליה, והתשובות יגיעו לכאן."),
    "relay_failed": ("ההודעה לא הועברה", "העברת הודעה של הלקוח לטכנאי נכשלה", "client", True,
                     "ההודעה לא הועברה אל {tech_name}. נסו שוב בעוד רגע."),
    "unsupported": ("הודעה שאינה נתמכת", "מדבקה, מיקום, הודעה קולית וכד׳ (לפי סוגי הקבצים המותרים)", "client", True,
                    "סוג הודעה זה אינו נתמך. אפשר לשלוח טקסט ותמונות."),
    "cancelled": ("ביטול", "הלקוח ביטל לפני שהערוץ נפתח", "client", True,
                  "הפנייה בוטלה. שלחו הודעה כדי להתחיל מחדש."),
    "client_closed": ("הלקוח סגר את השיחה", "הלקוח כתב «ביטול» / «סגירה» כשהערוץ פתוח", "client", True,
                      "השיחה עם {tech_name} נסגרה. שלחו הודעה כדי להתחיל מחדש."),
    "channel_closed": ("השיחה נסגרה", "הטכנאי סגר את הערוץ (או סגירה אוטומטית); כבוי = הלקוח לא מקבל הודעה", "client", True,
                       "השיחה עם {tech_name} הסתיימה. לפנייה חדשה שלחו הודעה."),
    "expired": ("סגירה בגלל חוסר בחירה", "הלקוח לא בחר שירות / טכנאי בזמן", "client", True,
                "הפנייה נסגרה כי לא התקבלה בחירה. שלחו הודעה כדי להתחיל מחדש."),
    # ---- the technician ----
    "tech_consent": ("בקשה לפתיחת ערוץ", "נשלחת לטכנאי כשלקוח בחר בו; כפתורי כן / לא. מחוץ לחלון 24 השעות של Meta — נשלחת התבנית", "tech", True,
                     "לקוח/ה {client_name} ({client_phone}) מבקש/ת לשלוח לך תמונות.\nלפתוח ערוץ?"),
    "tech_consent_reminder": ("תזכורת לטכנאי", "הטכנאי לא ענה לבקשה בזמן", "tech", True,
                              "תזכורת: {client_name} מחכה לאישור שלך. לפתוח ערוץ?"),
    "tech_consent_answer": ("נא לענות כן / לא", "הטכנאי כתב משהו אחר כשיש בקשה פתוחה", "tech", True,
                            "יש בקשה פתוחה מ-{client_name}. לפתוח ערוץ? «{yes_word}» או «{no_word}»."),
    "tech_opened": ("הערוץ נפתח", "הטכנאי אישר", "tech", True,
                    "הערוץ עם {client_name} פתוח ✔ התמונות יגיעו לכאן, וכל הודעה שתשלח/י תועבר ללקוח/ה.\nלסגירה — «{close_word}»."),
    "tech_declined": ("אישור סירוב", "הטכנאי ענה «לא»", "tech", True, "בסדר, {client_name} עודכן/ה שאינך זמין/ה כרגע."),
    "tech_request_expired": ("הבקשה פגה", "הטכנאי לא ענה גם אחרי התזכורת", "tech", True,
                             "הבקשה של {client_name} בוטלה כי לא התקבלה תשובה."),
    "tech_request_cancelled": ("הלקוח ביטל את הבקשה", "הלקוח ביטל לפני שהטכנאי ענה", "tech", True, "{client_name} ביטל/ה את הבקשה."),
    "tech_photos_header": ("כותרת התמונות", "לפני התמונות וההודעות שנאספו", "tech", True,
                           "📷 {client_name} שלח/ה {photos_count} תמונות:"),
    "tech_no_channel": ("אין ערוץ פתוח", "הטכנאי כתב לבוט כשאין לו ערוץ פתוח — ההודעה לא מועברת", "tech", True,
                        "אין ערוץ פתוח עם לקוח — ההודעה לא הועברה."),
    "open_prompt_tech": ("תזכורת: הערוץ פתוח (לטכנאי)", "אחרי כמה שניות של שקט בערוץ פתוח — עם כפתור הסגירה, כדי שיהיה תמיד בתחתית הצ'אט", "tech", True,
                         "הערוץ עם {client_name} פתוח — כל הודעה עוברת ללקוח. לסיום לחצו «{close_word}»."),
    "open_prompt_client": ("תזכורת: השיחה פתוחה (ללקוח)", "אחרי כמה שניות של שקט בערוץ פתוח — עם כפתור הסגירה (אם הלקוח רשאי לסגור)", "client", False,
                           "השיחה עם {tech_name} פתוחה. לסיום לחצו «{close_word}»."),
    "tech_close_question": ("לסגור את הערוץ?", "אין פעילות משני הצדדים זמן מה; כפתורי כן / לא", "tech", True,
                            "אין פעילות עם {client_name} כבר {minutes} דקות. לסגור את הערוץ?"),
    "tech_closed": ("הערוץ נסגר", "הטכנאי סגר (או סגירה אוטומטית)", "tech", True, "הערוץ עם {client_name} נסגר."),
    "tech_kept": ("הערוץ נשאר פתוח", "הטכנאי ענה «לא» לשאלת הסגירה", "tech", True, "הערוץ עם {client_name} נשאר פתוח."),
    "tech_client_closed": ("הלקוח סגר את השיחה", "הלקוח ביטל / סגר כשהערוץ פתוח", "tech", True, "{client_name} סגר/ה את השיחה."),
    "tech_relay_failed": ("ההודעה לא הועברה ללקוח", "העברת הודעה של הטכנאי ללקוח נכשלה", "tech", True,
                          "ההודעה לא הועברה ל-{client_name}. נסו שוב בעוד רגע."),
    "tech_unsupported": ("הודעה שאינה נתמכת (טכנאי)", "סוג הודעה שלא מועבר", "tech", True,
                         "סוג הודעה זה אינו מועבר ללקוח. אפשר לשלוח טקסט, תמונות ומסמכים."),
    "tech_set_unavailable": ("סימון «לא זמין»", "הטכנאי כתב «לא זמין» — לא יופיע ברשימה ללקוחות", "tech", True,
                             "סימנת שאינך זמין/ה — לקוחות לא יראו אותך ברשימה. כדי לחזור כתבו «{available_word}»."),
    "tech_set_available": ("סימון «זמין»", "הטכנאי כתב «זמין»", "tech", True, "את/ה שוב ברשימת הטכנאים ✔"),
}

SERVICE_KEYS = ("photos_to_tech",)
MEDIA_KINDS = ("image", "document", "video", "audio")

DEFAULT_FLOW: dict[str, Any] = {
    # services the customer chooses from (now one; more will come). skip_single: with one service go straight to the technicians
    "services": {"skip_single": False, "photos_to_tech": {"enabled": True, "label": "שליחת תמונות לטכנאי"}},
    "commands": {"finish": ["סיימתי"], "cancel": ["ביטול"], "close": ["סגירה"], "more": ["עוד"],
                 "yes": ["כן"], "no": ["לא"], "available": ["זמין"], "unavailable": ["לא זמין"]},
    "match": {"ignore_punctuation": True},
    "photos": {
        "collect_first": True,        # photos / texts wait for «סיימתי» and go to the technician together (else: passed at once)
        "max_photos": 5, "max_mb": 10, "kinds": ["image"],            # what is collected before «סיימתי»
        "kinds_open": ["image", "document"],                           # what is passed once the channel is open
        "collect_texts": True,        # texts before «סיימתי» go with the photos (else: passed at once)
        "send_on_idle": True,         # photos still waiting when the channel goes quiet are sent before «לסגור?»
        "purge": False,               # obsolete (2026-10-17): files are always kept — «ניקוי קבצים» on the bot page
    },
    "timers": {
        "consent_seconds": 60,        # the technician's answer to «open a channel?» — then a reminder (and «trying» to the customer)
        "consent_retry_seconds": 60,  # after the reminder — then «not available» to the customer
        "inactivity_minutes": 10,     # no message from either side → the technician is asked whether to close
        "close_answer_minutes": 30,   # no answer to that question → closed automatically (0 = stays open)
        "menu_timeout_minutes": 10,   # no choice of a service / technician → the request is closed
        "collect_prompt": True, "collect_prompt_seconds": 10,   # the «סיימתי / ביטול» buttons again after the customer's pause
        # an open channel: after a quiet moment, «the channel is open — press «סגירה»» with the button (owner 2026-10-17)
        "open_prompt": True, "open_prompt_seconds": 10,
    },
    "relay": {
        "client_prefix": "{client_name}:",   # before every text passed to the technician (empty = none)
        "tech_prefix": "{tech_name}:",       # before every text passed to the customer
        "client_can_close": True,            # the customer's «ביטול» / «סגירה» closes an open channel
        "notify_client_on_close": True,      # «השיחה הסתיימה» to the customer when the technician / the timer closes
        "show_client_phone": True,           # {client_phone} in messages to the technician (otherwise empty)
    },
    "interaction": {"buttons": True},
    # Meta: a message to a technician who has not written to the bot for 24 hours must be an approved template
    "templates": {"enabled": False, "name": "", "language": "he", "params": ["{client_name}"], "window_hours": 23},
    "messages": {k: {"enabled": v[3], "text": v[4]} for k, v in MESSAGES.items()},
}


def _merge(default: Any, saved: Any) -> Any:
    if isinstance(default, dict):
        saved = saved if isinstance(saved, dict) else {}
        return {k: _merge(v, saved.get(k)) for k, v in default.items()}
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


def _clamp(d: dict, key: str, lo: int, hi: int) -> None:
    d[key] = max(lo, min(d[key], hi))


def normalize_flow(saved: Any) -> dict:
    flow = _merge(DEFAULT_FLOW, saved or {})
    for key, words in flow["commands"].items():
        if not words:
            flow["commands"][key] = deepcopy(DEFAULT_FLOW["commands"][key])
    p = flow["photos"]
    _clamp(p, "max_photos", 1, 20)
    _clamp(p, "max_mb", 1, 100)
    p["kinds"] = [k for k in p["kinds"] if k in MEDIA_KINDS] or ["image"]
    p["kinds_open"] = [k for k in p["kinds_open"] if k in MEDIA_KINDS]
    t = flow["timers"]
    _clamp(t, "consent_seconds", 15, 3600)
    _clamp(t, "consent_retry_seconds", 15, 3600)
    _clamp(t, "inactivity_minutes", 1, 24 * 60)
    _clamp(t, "close_answer_minutes", 0, 24 * 60)
    _clamp(t, "menu_timeout_minutes", 1, 24 * 60)
    _clamp(t, "collect_prompt_seconds", 3, 600)
    _clamp(t, "open_prompt_seconds", 5, 3600)
    flow["photos"]["purge"] = False             # the owner (2026-10-17): every channel keeps its files
    tp = flow["templates"]
    _clamp(tp, "window_hours", 1, 24)
    tp["name"] = tp["name"].strip()
    tp["language"] = tp["language"].strip() or "he"
    for k in SERVICE_KEYS:
        if not flow["services"][k]["label"].strip():
            flow["services"][k]["label"] = DEFAULT_FLOW["services"][k]["label"]
    return flow


def validate_flow(flow: dict) -> list[str]:
    """Hebrew problems that block saving."""
    problems = []
    c = flow["commands"]
    for group_keys, who in ((("finish", "cancel", "close", "more"), "הלקוח"), (("yes", "no", "close", "available", "unavailable"), "הטכנאי")):
        seen: dict[str, str] = {}
        for key in group_keys:
            for w in c[key]:
                w = w.strip().lower()
                if w in seen and seen[w] != key:
                    problems.append(f"המילה «{w}» מוגדרת פעמיים בפקודות של {who}")
                seen[w] = key
    if not any(flow["services"][k]["enabled"] for k in SERVICE_KEYS):
        problems.append("צריך לפחות שירות אחד פעיל")
    tp = flow["templates"]
    if tp["enabled"] and not tp["name"]:
        problems.append("חסר שם התבנית של Meta")
    if tp["enabled"] and tp["name"] and not tp["name"].replace("_", "").isalnum():
        problems.append("שם תבנית ב-Meta: אותיות לטיניות קטנות, ספרות וקו תחתון")
    return problems
