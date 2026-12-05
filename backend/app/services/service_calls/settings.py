"""
Settings of «קריאות שירות» (svc_settings, one row) — every rule is read through here, nothing hard-coded elsewhere.

* the working calendar (owner 2026-11-20: working days and hours are a setting): per weekday a list of [from, to] periods
  (Israel time) + holidays / closed days. The default (Sun–Thu 08:00–17:00) is only so the module works before someone
  fills it; the hub card says so while it was never saved.
* the status map: Priority status (CALLSTATUSES.CODE) → the portal's working state (CONCEPT.md §5.2). Statuses missing from
  the map fall back by their flags (final / cancel → closed, inactive → closed, else «ממתינה להקצאה»).
"""
from __future__ import annotations

import re
import uuid as _uuid
from datetime import date, datetime, time, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Jerusalem")

# the portal's working states (CONCEPT.md §5.2); «onsite», «quote», «lab» are portal-only and set by people later
STATES = {
    "unassigned": "ממתינה להקצאה",
    "assigned": "משויכת",
    "in_progress": "בטיפול",
    "waiting": "ממתינה",
    "onsite": "הגעה ללקוח",
    "quote": "הצעת מחיר",
    "lab": "מעבדה",
    "closed": "נסגרה",
    "final": "סגורה סופית",
    "cancelled": "בוטלה",
}
# Codes of both companies: production (survey 2026-11-20, docs/service_calls/PRIORITY_FIELDS.md §5) and test
DEFAULT_STATUS_MAP = {
    "שיבוץ טכנאי": "unassigned",     # production's initial status
    "אין מענה": "waiting",           # production: the customer does not answer
    "ממתין ללקוח": "waiting",        # production
    "שיבוץ לטכנאי": "unassigned",    # the test company's initial status
    "החזרה לשיבוץ": "unassigned",
    "שירות VIP": "unassigned",      # VIP is a mark, not a state (§5.3) — sync sets ticket.vip
    "לביצוע": "assigned",
    "תחילת טיפול": "in_progress",
    "הקפאה": "waiting",
    "נסגרה": "closed",
    "FAQ": "closed",
    "ביטול מהלקוח": "cancelled",
    "מבוטלת": "cancelled",
    "מאושר לחיוב": "final",
    "ללא חיוב": "final",
    "סופית": "final",
}
# production marks VIP by the call type (CALLTYPECODE «VIP»), and the bots open every ticket with the technician «מעבדה» —
# on production that login means «nobody assigned yet», not the workshop (PRIORITY_FIELDS.md §5)
# unassign_call_types (owner 2026-11-29): Priority refuses to cancel a call with technicians on it («לקריאה זו שובצו טכנאים ולכן יש לבטל
# את השיבוץ לפני ביטול הקריאה») — before writing one of these call types the outbox clears TECHNICIANLOGIN / 2 / 3 first
DEFAULT_RULES = {"vip_statuses": ["שירות VIP"], "vip_call_types": ["VIP"], "unassigned_logins": ["מעבדה", "ODATA"],
                 "unassign_call_types": ["מבוטלת", "מבוטלת לקוח"]}
# What the portal writes to Priority when a person moves a ticket (owner 2026-11-23): the field «סוג קריאה» (CALLTYPECODE), never
# the status — Priority's own rules move CALLSTATUSCODE by the call type (and keep its workflow). The portal reads the status as
# before (the status map). "" = do not change the call type. Values: CALLTYPES of both companies — test: לשיבוץ, בטיפול, סגורה,
# מבוטלת, מבוטלת לקוח, VIP, דחוף, תקלה משביתה; production also has «ממתין ללקוח» and «אין מענה» (owner 2026-11-23).
# «הגעה ללקוח», «הצעת מחיר» and «מעבדה» are the portal's own (owner: nothing changes in Priority when a device enters the lab).
DEFAULT_WRITE_CALL_TYPE = {"unassigned": "לשיבוץ", "assigned": "בטיפול", "in_progress": "בטיפול", "waiting": "", "closed": "סגורה",
                           "onsite": "", "quote": "", "lab": ""}
# «ממתינה» by its reason (empty = the «waiting» value above, and when that is empty too — no change)
DEFAULT_WAIT_CALL_TYPE = {"customer": "ממתין ללקוח", "no_answer": "אין מענה", "part": "", "agreed_date": "", "other": ""}
# «נסגרה» by how it was closed (empty = the «closed» value above)
DEFAULT_CLOSE_CALL_TYPE = {"solved": "", "workaround": "", "not_reproduced": "", "quote_declined": "",
                           "cancelled_by_customer": "מבוטלת לקוח", "duplicate": "מבוטלת", "other": ""}
# the values offered in the settings (Priority's CALLTYPES; the portal also offers every call type seen in the tickets)
KNOWN_CALL_TYPES = ["לשיבוץ", "בטיפול", "ממתין ללקוח", "אין מענה", "סגורה", "מבוטלת", "מבוטלת לקוח", "VIP", "דחוף", "תקלה משביתה"]
WORK_KINDS = {"remote": "מרחוק", "onsite": "באתר", "travel": "נסיעה", "lab": "מעבדה", "phone": "טלפון", "other": "אחר"}
WAIT_REASONS = {"customer": "ממתין ללקוח", "no_answer": "אין מענה מהלקוח", "part": "ממתין לחלק / לציוד", "agreed_date": "מועד מוסכם", "other": "אחר"}
CLOSE_CODES = {"solved": "נפתר", "workaround": "פתרון זמני", "not_reproduced": "לא משתחזר", "quote_declined": "הצעה נדחתה",
               "cancelled_by_customer": "בוטל ע״י הלקוח", "duplicate": "קריאה כפולה", "other": "אחר"}   # «קריאה כפולה» (owner 2026-12-04): + the original
# the portal's own moves of a ticket (stage 1B): from → allowed targets; «take» is separate. «onsite» / «quote» / «lab» are
# entered only through their forms (services/service_calls/routes.py) — ROUTE_FROM says from where
PERSON_MOVES = {"assigned": {"in_progress", "waiting", "closed"}, "in_progress": {"waiting", "closed"},
                "waiting": {"in_progress", "closed"}, "onsite": {"in_progress", "closed"}, "quote": {"in_progress", "closed"},
                "lab": {"in_progress", "closed"}}
# owner 2026-11-23: also a ticket nobody took yet — the routes need no owner, and the ticket moves between them freely
ROUTE_FROM = {"unassigned", "assigned", "in_progress", "waiting", "onsite", "quote", "lab"}
VISIT_OUTCOMES = {"solved": "נפתר במקום", "again": "נדרשת הגעה נוספת", "lab": "נלקח למעבדה", "quote": "נדרשת הצעת מחיר", "not_done": "לא בוצע"}
QUOTE_STEPS = {"prepare": "להכנה", "sent": "נשלחה", "approved": "אושרה", "declined": "נדחתה", "expired": "פג תוקף",
               "cancelled": "בוטלה"}
QUOTE_OPEN = ("prepare", "sent", "expired")              # a quote still on the board («בוטלה» — the ticket went elsewhere, owner 2026-11-23)
# owner 2026-11-25: «התקבל» → «הכנה / תיקון» (the main step, the work itself; who moves the device there takes the ticket — «בטיפול»)
# → optionally «ממתין לחלקים / ספק» or «מעבדה חיצונית» → «מוכן להחזרה». «בתיקון» (repair) is gone — its jobs are «הכנה / תיקון».
LAB_STEPS = {"received": "התקבל", "diagnosis": "הכנה / תיקון", "waiting_parts": "ממתין לחלקים / ספק", "external": "מעבדה חיצונית",
             "ready": "מוכן להחזרה / הספקה", "returned": "הוחזר ללקוח", "out": "יצא מהמעבדה"}
LAB_WAITING_OLD = "ממתין לחלקים"                         # the label of «waiting_parts» in the step events before 2026-11-25 (sla.lab_held)
QUOTE_VALID_DAYS = 7                                     # «בתוקף עד» when nothing else is chosen at «נשלחה» (owner 2026-11-25)
LAB_DONE = ("returned", "out")                           # «יצא מהמעבדה» — to a visit or back to the queue (owner 2026-11-23)
VISIT_OPEN = ("pool", "planned")
ROUTES = ("onsite", "quote", "lab")
TEMPLATE_VARS = {"customer": "שם הלקוח", "contact": "איש הקשר", "docno": "מספר הקריאה", "details": "נושא הקריאה", "technician": "השם שלי"}
QUOTE_NO_ANSWER_DAYS = 3
LAB_STUCK_DAYS = 3
DAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
DAY_LABELS = {"sun": "ראשון", "mon": "שני", "tue": "שלישי", "wed": "רביעי", "thu": "חמישי", "fri": "שישי", "sat": "שבת"}
DEFAULT_CALENDAR = {
    "days": {"sun": [["08:00", "17:00"]], "mon": [["08:00", "17:00"]], "tue": [["08:00", "17:00"]], "wed": [["08:00", "17:00"]],
             "thu": [["08:00", "17:00"]], "fri": [], "sat": []},
    "holidays": [],
    "saved": False,
}
INTERVAL_MIN_S, INTERVAL_MAX_S = 30, 3600
FULL_MIN, FULL_MAX = 15, 24 * 60
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$|^24:00$")


class SettingsError(ValueError):
    pass


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def normalize_calendar(raw: Optional[dict], strict: bool = False) -> dict:
    """{"days": {sun..sat: [[HH:MM, HH:MM], …]}, "holidays": [{"date": YYYY-MM-DD, "name": …}], "saved": bool}.
    strict (a person's save): a bad value is an error; otherwise (stored data) it is dropped."""
    raw = raw or {}
    if not raw.get("days"):
        out = {"days": {d: [list(p) for p in DEFAULT_CALENDAR["days"][d]] for d in DAYS}, "holidays": [], "saved": False}
    else:
        out = {"days": {}, "holidays": [], "saved": bool(raw.get("saved"))}
        for d in DAYS:
            periods = []
            for p in (raw["days"].get(d) or []):
                ok = isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(x, str) and _HHMM.match(x) for x in p) \
                    and _minutes(p[0]) < _minutes(p[1])
                if not ok:
                    if strict:
                        raise SettingsError(f"שעות לא תקינות ביום {DAY_LABELS[d]}: {p}")
                    continue
                periods.append([p[0], p[1]])
            periods.sort(key=lambda p: _minutes(p[0]))
            for a, b in zip(periods, periods[1:]):
                if _minutes(b[0]) < _minutes(a[1]):
                    if strict:
                        raise SettingsError(f"שעות חופפות ביום {DAY_LABELS[d]}")
            out["days"][d] = periods[:4]
    seen = set()
    for h in (raw.get("holidays") or [])[:200]:
        try:
            day = date.fromisoformat(str(h.get("date") if isinstance(h, dict) else h))
        except ValueError:
            if strict:
                raise SettingsError(f"תאריך חג לא תקין: {h}")
            continue
        if day.isoformat() in seen:
            continue
        seen.add(day.isoformat())
        name = (str(h.get("name") or "") if isinstance(h, dict) else "").strip()[:60]
        out["holidays"].append({"date": day.isoformat(), "name": name})
    out["holidays"].sort(key=lambda h: h["date"])
    return out


def normalize_status_map(raw: Optional[dict]) -> dict:
    out = dict(DEFAULT_STATUS_MAP)
    for code, state in (raw or {}).items():
        if isinstance(code, str) and code.strip() and state in STATES:
            out[code.strip()[:32]] = state
    return out


def _codes(v, n=20) -> list:
    out = []
    for x in (v if isinstance(v, (list, tuple)) else []):
        x = str(x).strip()[:32]
        if x and x not in out:
            out.append(x)
    return out[:n]


def normalize_rules(raw: Optional[dict]) -> dict:
    raw = raw or {}
    out = {k: (_codes(raw[k]) if k in raw else list(v)) for k, v in DEFAULT_RULES.items()}
    for key, default in (("write_call_type", DEFAULT_WRITE_CALL_TYPE), ("wait_call_type", DEFAULT_WAIT_CALL_TYPE),
                         ("close_call_type", DEFAULT_CLOSE_CALL_TYPE)):
        got = raw.get(key) if isinstance(raw.get(key), dict) else {}
        out[key] = {k: (str(got[k]).strip()[:32] if k in got and got[k] is not None else v) for k, v in default.items()}
    return out


def call_type_for(rules: dict, state: str, wait_reason: Optional[str] = None, close_code: Optional[str] = None) -> str:
    """The «סוג קריאה» the portal writes for a working state ("" = leave Priority's as it is)."""
    if state == "waiting" and rules["wait_call_type"].get(wait_reason or ""):
        return rules["wait_call_type"][wait_reason]
    if state == "closed" and rules["close_call_type"].get(close_code or ""):
        return rules["close_call_type"][close_code]
    return rules["write_call_type"].get(state) or ""


def state_of_call_type(call_type: str, rules: dict) -> Optional[str]:
    """The working state a call type the portal wrote stands for (a retried write after a conflict brings the portal back to it)."""
    if not call_type:
        return None
    if call_type in rules["wait_call_type"].values():
        return "waiting"
    if call_type in rules["close_call_type"].values():
        return "closed"
    for st in ("unassigned", "in_progress", "assigned", "waiting", "closed", "onsite", "quote", "lab"):
        if rules["write_call_type"].get(st) == call_type:
            return st
    return None


def wait_reason_of(call_type: str, rules: dict) -> Optional[str]:
    """The waiting reason whose call type this is (Priority's «ממתין ללקוח» → «customer»), or None."""
    for k, v in rules["wait_call_type"].items():
        if v and v == call_type:
            return k
    return None


def follow_priority(t: Any, f: dict, rules: dict, status_map: dict) -> Optional[tuple[str, Optional[str]]]:
    """The portal state a change read from Priority asks for — (state, waiting reason) — or None = the state stays.
    Owner 2026-11-23: «סוג קריאה» leads (people in Priority change it; its rules move the status after it):
    * closed / reopened in Priority — by the status map, as before;
    * another call type than the one read before, and not the one the portal's state writes → the state of that call type
      (`state_of_call_type`; a call type of no state — «VIP», «דחוף» — falls through to the status);
    * Priority's call type is the one the portal's state writes → the state stays (the status is Priority's own business: after
      «קח אליי» its rule may set «תחילת טיפול» while the person's state is «משויכת»);
    * otherwise a changed status → the status map."""
    if not f["prio_active"] or not t.prio_active:
        if f["prio_status"] != t.prio_status or f["prio_active"] != t.prio_active:
            return state_for(f["prio_status"], status_map, f["prio_active"]), None
        return None
    ours = call_type_for(rules, t.state, t.wait_reason, t.close_code)
    have = f.get("call_type") or ""
    if have != (t.call_type or "") and have != ours:
        st = state_of_call_type(have, rules)
        if st:
            return st, (wait_reason_of(have, rules) if st == "waiting" else None)
    if ours and have == ours:
        return None
    if f["prio_status"] != t.prio_status:
        return state_for(f["prio_status"], status_map, True), None
    return None


def is_vip(status: Optional[str], call_type: Optional[str], rules: dict) -> bool:
    return bool((status and status in rules["vip_statuses"]) or (call_type and call_type in rules["vip_call_types"]))


def technician_of(login: Optional[str], rules: dict) -> Optional[str]:
    """The real technician: None for the logins that mean «nobody assigned yet»."""
    return None if not login or login in rules["unassigned_logins"] else login


def state_label(state: Optional[str], prio_status: Optional[str] = None, prio_active: Optional[bool] = True) -> str:
    """The state's name as shown. Owner 2026-11-26: a ticket cancelled in Priority carries Priority's own status — «ביטול מהלקוח»
    (or «מבוטלת»), not the generic «בוטלה». The state stays «cancelled» (filters, reports and rules are unchanged)."""
    if state == "cancelled" and prio_status and prio_active is False:
        return prio_status
    return STATES.get(state or "", state or "")


def label_of(t: Any) -> str:
    return state_label(t.state, getattr(t, "prio_status", None), getattr(t, "prio_active", True))


def state_for(status: Optional[str], status_map: dict, active: bool = True) -> str:
    if status and status in status_map:
        return status_map[status]
    return "unassigned" if active else "closed"


def is_work_time(calendar: dict, now: Optional[datetime] = None) -> bool:
    local = (now or datetime.now(TZ)).astimezone(TZ)
    if local.date().isoformat() in {h["date"] for h in calendar.get("holidays", [])}:
        return False
    minute = local.hour * 60 + local.minute
    day = DAYS[(local.weekday() + 1) % 7]           # Python: Monday = 0; ours start on Sunday
    return any(_minutes(a) <= minute < _minutes(b) for a, b in calendar.get("days", {}).get(day, []))


def interval_s(row: Any, now: Optional[datetime] = None) -> int:
    cal = normalize_calendar(row.calendar)
    return int(row.interval_work_s if is_work_time(cal, now) else row.interval_off_s)


# automatic rules (stage 2g, services/service_calls/rules.py): on / off and the thresholds — they only record and notify
RULES_AUTO = {
    "unassigned_long": "קריאה בלי מטפל זמן רב",
    "vip_untaken": "קריאת VIP שאף אחד לא לקח",
    "follow_up_due": "מועד המעקב הגיע",
    "stale": "קריאה בלי תנועה",
    "pool_old": "ממתינה להגעה ימים רבים",
}
DEFAULT_AUTO_RULES = {**{k: True for k in RULES_AUTO}, "vip_untaken_min": 15, "stale_hours": 24, "pool_days": 2, "vip_factor_pct": 50}
AUTO_LIMITS = {"vip_untaken_min": (5, 240, "VIP בלי מטפל (דקות)"), "stale_hours": (2, 24 * 14, "בלי תנועה (שעות)"), "pool_days": (1, 30, "ממתינה להגעה (ימים)"),
               "vip_factor_pct": (10, 100, "מקדם VIP (%)")}   # §5.3: for a VIP «בלי מטפל» / «בלי תנועה» fire at this share of the threshold


def vip_threshold(value: float, vip: bool, rules: dict) -> float:
    """§5.3: a VIP ticket's rule threshold is `vip_factor_pct` % of the normal one (default 50 %)."""
    return value * rules.get("vip_factor_pct", 100) / 100 if vip else value


def normalize_auto_rules(raw: Any, strict: bool = False) -> dict:
    out = dict(DEFAULT_AUTO_RULES)
    for k, v in (raw if isinstance(raw, dict) else {}).items():
        if k in RULES_AUTO:
            out[k] = bool(v)
        elif k in AUTO_LIMITS:
            lo, hi, label = AUTO_LIMITS[k]
            try:
                n = int(v)
            except (TypeError, ValueError):
                if strict:
                    raise SettingsError(f"{label}: מספר לא תקין")
                continue
            if not lo <= n <= hi:
                if strict:
                    raise SettingsError(f"{label}: בין {lo} ל-{hi}")
                continue
            out[k] = n
    return out


# The stage-5 options (owner 2026-11-21: «делаем как опция») — every one is OFF until an admin turns it on.
# ai: Claude for a ticket (assist.py) — a summary, a draft reply, similar solved tickets; only suggestions a technician edits.
AI_MODELS = {"claude-opus-5-5": "Claude Opus 5.5", "claude-sonnet-5-5": "Claude Sonnet 5.5", "claude-haiku-5-5": "Claude Haiku 5.5"}
# notify: «עדכון ללקוח» — an e-mail by hand (owner 2026-11-21: by hand only, e-mail, the technician edits and sends) — notices.py.
# survey: a satisfaction survey link added to that e-mail for a closed ticket; `public_url` is the https address customers can open.
# tasks: «משימות» (owner 2026-11-28, tasks.py) — which reasons the portal turns into a task by itself; all on.
TASK_AUTO_DEFAULTS = {k: True for k in ("wait", "visit_late", "quote_late", "quote_noanswer", "lab_part", "lab_stuck", "replied", "due",
                                        "sla", "outbox", "survey", "mention", "transfer", "vip")}
# 2nd round (owner 2026-11-28: «выполни все предложения, всё должно быть полностью настраиваемо»):
# - the other modules' problems as tasks (task_sources.py, our local copies only) — OFF until an admin turns them on (the first run
#   would make a task of every current problem); each source: who gets it ('' = the manager of the day), its priority, its limits;
TASK_EXT_KINDS = ("acronis_fail", "acronis_stale", "fw_offline", "fw_firmware", "fw_vuln", "domain_expiry", "ssl_expiry", "m365_alert", "missed")
TASK_AUTO_DEFAULTS.update({k: False for k in TASK_EXT_KINDS})
TASK_SOURCES = {"acronis": ("acronis_fail", "acronis_stale"), "firewall": ("fw_offline", "fw_firmware", "fw_vuln"),
                "domains": ("domain_expiry", "ssl_expiry"), "m365": ("m365_alert",), "calls": ("missed",)}
TASK_SOURCE_DEFAULTS = {"acronis": {"assignee": "", "priority": "high", "stale_days": 0},       # 0 = Acronis's own «ימים בלי גיבוי»
                        "firewall": {"assignee": "", "priority": "normal"},
                        "domains": {"assignee": "", "priority": "normal", "days": 14},
                        "m365": {"assignee": "", "priority": "high", "min_severity": "high"},
                        "calls": {"assignee": "", "priority": "normal"}}
M365_SEVERITIES = ("high", "medium", "low")
# - the parts of the module, each a switch;
TASK_FEATURES = {"kanban": True, "bulk": True, "comments": True, "files": True, "checklists": True, "subtasks": True, "templates": True,
                 "recurring": True, "reports": True, "company_tab": True, "card_assign": True, "reminders": True}
# - the board's columns (an open task's `status`) — their names;
TASK_STATUSES = {"new": "חדשה", "doing": "בעבודה", "waiting": "ממתינה"}
# - the morning e-mail «המשימות שלך להיום» (task_digest.py) — off by default (keep it off on dev); days 0 = Sunday … 6;
TASK_DIGEST_DEFAULTS = {"enabled": False, "hour": 7, "days": [0, 1, 2, 3, 4], "late": True, "today": True, "new": True, "skip_empty": True}
# - escalation of an overdue task (task_digest.escalate): `hours` after the due, once, to the manager of the day or a chosen user;
#   `reassign` gives it to him, otherwise he is told (the bell, and an e-mail when `email`).
TASK_ESCALATION_DEFAULTS = {"enabled": False, "hours": 4, "to": "manager", "reassign": False, "email": False}
# - «תזכורת» (owner 2026-11-28, 3rd round): a pop-up at an exact date and time in every open tab — of whose the task / ticket is; with
#   nobody: `nobody` = «all» (everyone who works on tickets) or «manager» (the manager of the day); `days` — how long an unconfirmed one
#   keeps popping up.
TASK_REMINDER_DEFAULTS = {"nobody": "all", "days": 3}
# - «מייל למי שקיבל משימה» (owner 2026-12-04, task_mail.py): an e-mail to every person a task was given to by someone else (the
#   main one and «עוד אחראים», a new task, a change of who, a sub-task) — off by default (keep it off on dev); `recurring` — also the
#   tasks a recurring task makes by itself.
TASK_MAIL_DEFAULTS = {"enabled": False, "recurring": False}
_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _task_int(v, lo: int, hi: int, label: str, strict: bool, default: int) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        n = None
    if n is None or not lo <= n <= hi:
        if strict:
            raise SettingsError(f"{label}: בין {lo} ל-{hi}")
        return default
    return n


def _task_user(v, label: str, strict: bool, allow_manager: bool = False) -> str:
    v = str(v or "").strip()
    if not v or (allow_manager and v == "manager") or _UUID_RE.fullmatch(v):
        return v
    if strict:
        raise SettingsError(f"{label}: משתמש לא תקין")
    return "manager" if allow_manager else ""


def normalize_tasks(tk: Any, strict: bool = False) -> dict:
    """`options.tasks` — every part of «משימות» that can be set (owner 2026-11-28)."""
    tk = tk if isinstance(tk, dict) else {}
    out = {"auto": dict(TASK_AUTO_DEFAULTS), "sources": {k: dict(v) for k, v in TASK_SOURCE_DEFAULTS.items()},
           "features": dict(TASK_FEATURES), "statuses": dict(TASK_STATUSES), "digest": {**TASK_DIGEST_DEFAULTS, "days": list(TASK_DIGEST_DEFAULTS["days"])},
           "escalation": dict(TASK_ESCALATION_DEFAULTS), "reminders": dict(TASK_REMINDER_DEFAULTS), "mail": dict(TASK_MAIL_DEFAULTS)}
    ta = tk.get("auto") if isinstance(tk.get("auto"), dict) else {}
    for k, v in ta.items():
        if k in TASK_AUTO_DEFAULTS:
            out["auto"][k] = bool(v)
        elif strict:
            raise SettingsError(f"משימה אוטומטית לא מוכרת: {k}")
    src = tk.get("sources") if isinstance(tk.get("sources"), dict) else {}
    for name, raw in src.items():
        if name not in TASK_SOURCE_DEFAULTS:
            if strict:
                raise SettingsError(f"מקור משימות לא מוכר: {name}")
            continue
        raw = raw if isinstance(raw, dict) else {}
        cur = out["sources"][name]
        if "assignee" in raw:
            cur["assignee"] = _task_user(raw["assignee"], "מי מקבל את המשימות", strict)
        if "priority" in raw:
            if raw["priority"] in ("normal", "high"):
                cur["priority"] = raw["priority"]
            elif strict:
                raise SettingsError("עדיפות לא מוכרת")
        if name == "acronis" and "stale_days" in raw:
            cur["stale_days"] = _task_int(raw["stale_days"], 0, 60, "Acronis — ימים בלי גיבוי", strict, cur["stale_days"])
        if name == "domains" and "days" in raw:
            cur["days"] = _task_int(raw["days"], 1, 120, "דומיינים ותעודות — ימים לפני שפג התוקף", strict, cur["days"])
        if name == "m365" and "min_severity" in raw:
            if raw["min_severity"] in M365_SEVERITIES:
                cur["min_severity"] = raw["min_severity"]
            elif strict:
                raise SettingsError("Microsoft 365 — חומרה לא מוכרת")
    ft = tk.get("features") if isinstance(tk.get("features"), dict) else {}
    for k, v in ft.items():
        if k in TASK_FEATURES:
            out["features"][k] = bool(v)
        elif strict:
            raise SettingsError(f"אפשרות לא מוכרת: {k}")
    stt = tk.get("statuses") if isinstance(tk.get("statuses"), dict) else {}
    for k, v in stt.items():
        if k not in TASK_STATUSES:
            if strict:
                raise SettingsError(f"עמודה לא מוכרת: {k}")
            continue
        name = " ".join(str(v or "").split())[:30]
        if name:
            out["statuses"][k] = name
        elif strict:
            raise SettingsError("שם העמודה ריק")
    dg = tk.get("digest") if isinstance(tk.get("digest"), dict) else {}
    for k in ("enabled", "late", "today", "new", "skip_empty"):
        if k in dg:
            out["digest"][k] = bool(dg[k])
    if "hour" in dg:
        out["digest"]["hour"] = _task_int(dg["hour"], 0, 23, "המייל היומי — שעה", strict, out["digest"]["hour"])
    if "days" in dg:
        days = dg["days"] if isinstance(dg["days"], list) else []
        good = sorted({int(d) for d in days if isinstance(d, (int, float, str)) and str(d).isdigit() and 0 <= int(d) <= 6})
        if strict and (len(good) != len(set(map(str, days))) or not good):
            raise SettingsError("המייל היומי — ימים: לבחור לפחות יום אחד")
        out["digest"]["days"] = good or out["digest"]["days"]
    es = tk.get("escalation") if isinstance(tk.get("escalation"), dict) else {}
    for k in ("enabled", "reassign", "email"):
        if k in es:
            out["escalation"][k] = bool(es[k])
    if "hours" in es:
        out["escalation"]["hours"] = _task_int(es["hours"], 1, 24 * 14, "הסלמה — שעות אחרי המועד", strict, out["escalation"]["hours"])
    if "to" in es:
        out["escalation"]["to"] = _task_user(es["to"], "הסלמה — למי", strict, allow_manager=True) or "manager"
    rm = tk.get("reminders") if isinstance(tk.get("reminders"), dict) else {}
    if "nobody" in rm:
        if rm["nobody"] in ("all", "manager"):
            out["reminders"]["nobody"] = rm["nobody"]
        elif strict:
            raise SettingsError("תזכורת — למי כשאין אחראי: לא מוכר")
    if "days" in rm:
        out["reminders"]["days"] = _task_int(rm["days"], 1, 30, "תזכורת — כמה ימים היא חוזרת עד «אישור»", strict, out["reminders"]["days"])
    ml = tk.get("mail") if isinstance(tk.get("mail"), dict) else {}
    for k in TASK_MAIL_DEFAULTS:
        if k in ml:
            out["mail"][k] = bool(ml[k])
    return out
# urgency: the queue's «דחיפות» (owner 2026-11-25, urgency.py) — the waiting time's thresholds (hours since opened: from
# `yellow_hours` yellow, from `red_hours` red, below — green) and whether SLA and VIP raise it. On always (it only shows).
DEFAULT_OPTIONS = {"ai": {"enabled": False, "model": "claude-opus-5-5"}, "notify": {"enabled": False},
                   "survey": {"enabled": False, "days": 14, "public_url": ""},
                   "urgency": {"yellow_hours": 4, "red_hours": 24, "sla": True, "vip": True},
                   # «מנהל תורן קבוע» (owner 2026-12-05): the manager of every day nobody else was set for (`svc_duty` wins);
                   # `backup_id` — «מחליף» while the standing one is not on shift today (no «התחלת יום» / after «סיום יום»)
                   "duty": {"user_id": None, "backup_id": None},
                   "tasks": normalize_tasks({}),
                   # «ממתינה» (owner 2026-12-01): `return` — a ticket waiting more than `hours` (counted from its own date when it has a
                   # later one) goes back to «ממתינה להקצאה» by itself with a mark, and the manager of the day gets a pop-up
                   # (`wait_return.run`); `mail` — «שליחת מייל ללקוח» in the «המתנה» window for `mail_reasons`, ticked from the start when
                   # `mail_checked`, the text filled from the reply template `template_id`
                   "wait": {"return": True, "hours": 24, "mail": True, "mail_reasons": ["no_answer"], "mail_checked": False, "template_id": None}}
URGENCY_HOURS_MAX = 24 * 60
WAIT_RETURN_HOURS_MAX = 24 * 30


def normalize_options(raw: Any, strict: bool = False) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out = {k: dict(v) for k, v in DEFAULT_OPTIONS.items()}
    out["tasks"] = normalize_tasks(raw.get("tasks"), strict)
    out["wait"] = normalize_wait(raw.get("wait"), strict)
    out["duty"] = normalize_duty(raw.get("duty"), strict)
    ai = raw.get("ai") if isinstance(raw.get("ai"), dict) else {}
    if "enabled" in ai:
        out["ai"]["enabled"] = bool(ai["enabled"])
    if "model" in ai:
        if ai["model"] in AI_MODELS:
            out["ai"]["model"] = ai["model"]
        elif strict:
            raise SettingsError("מודל Claude לא מוכר")
    nt = raw.get("notify") if isinstance(raw.get("notify"), dict) else {}
    if "enabled" in nt:
        out["notify"]["enabled"] = bool(nt["enabled"])
    sv = raw.get("survey") if isinstance(raw.get("survey"), dict) else {}
    if "public_url" in sv:
        url = str(sv["public_url"] or "").strip().rstrip("/")
        if url and not re.fullmatch(r"https://[A-Za-z0-9.\-]+(:\d{2,5})?(/[\w\-./]*)?", url):
            if strict:
                raise SettingsError("הכתובת הציבורית: https://… בלבד")
            url = ""
        out["survey"]["public_url"] = url
    if "days" in sv:
        try:
            d = int(sv["days"])
        except (TypeError, ValueError):
            d = 0
        if 1 <= d <= 60:
            out["survey"]["days"] = d
        elif strict:
            raise SettingsError("תוקף הסקר: בין 1 ל-60 ימים")
    if "enabled" in sv:
        out["survey"]["enabled"] = bool(sv["enabled"])
    ug = raw.get("urgency") if isinstance(raw.get("urgency"), dict) else {}
    for k in ("sla", "vip"):
        if k in ug:
            out["urgency"][k] = bool(ug[k])
    hours = {}
    for k, label in (("yellow_hours", "«גבוהה» (חום) מ-"), ("red_hours", "«בהול» (אדום) מ-")):
        if k in ug:
            try:
                n = int(ug[k])
            except (TypeError, ValueError):
                n = 0
            if 1 <= n <= URGENCY_HOURS_MAX:
                hours[k] = n
            elif strict:
                raise SettingsError(f"דחיפות — {label}: בין 1 ל-{URGENCY_HOURS_MAX} שעות")
    y, r = hours.get("yellow_hours", out["urgency"]["yellow_hours"]), hours.get("red_hours", out["urgency"]["red_hours"])
    if y < r:
        out["urgency"].update(yellow_hours=y, red_hours=r)
    elif strict:
        raise SettingsError("דחיפות: השעות של «בהול» צריכות להיות יותר מאלה של «גבוהה»")
    if strict and out["survey"]["enabled"] and not out["survey"]["public_url"]:
        raise SettingsError("לסקר צריך כתובת ציבורית (https) שהלקוחות יכולים לפתוח")
    if strict and out["survey"]["enabled"] and not out["notify"]["enabled"]:
        raise SettingsError("הסקר נשלח עם «עדכון ללקוח» — מפעילים קודם את «עדכון ללקוח»")
    return out


def normalize_duty(raw: Any, strict: bool = False) -> dict:
    """`options.duty` (owner 2026-12-05): the standing «מנהל תורן» and his «מחליף» — user ids (the users are checked by the router)."""
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT_OPTIONS["duty"])
    for k in ("user_id", "backup_id"):
        v = raw.get(k)
        if v in (None, ""):
            continue
        try:
            out[k] = str(_uuid.UUID(str(v)))
        except ValueError:
            if strict:
                raise SettingsError("מנהל תורן קבוע: משתמש לא מוכר")
    if out["backup_id"] and out["backup_id"] == out["user_id"]:
        if strict:
            raise SettingsError("המחליף צריך להיות מישהו אחר מהמנהל הקבוע")
        out["backup_id"] = None
    if out["backup_id"] and not out["user_id"]:
        if strict:
            raise SettingsError("מחליף — רק כשיש מנהל תורן קבוע")
        out["backup_id"] = None
    return out


def normalize_wait(raw: Any, strict: bool = False) -> dict:
    """`options.wait` (owner 2026-12-01): the automatic return from «ממתינה» and the «אין מענה מהלקוח» e-mail."""
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT_OPTIONS["wait"], mail_reasons=list(DEFAULT_OPTIONS["wait"]["mail_reasons"]))
    for k in ("return", "mail", "mail_checked"):
        if k in raw:
            out[k] = bool(raw[k])
    if "hours" in raw:
        try:
            n = int(raw["hours"])
        except (TypeError, ValueError):
            n = 0
        if 1 <= n <= WAIT_RETURN_HOURS_MAX:
            out["hours"] = n
        elif strict:
            raise SettingsError(f"חזרה מ«ממתינה»: בין 1 ל-{WAIT_RETURN_HOURS_MAX} שעות")
    if "mail_reasons" in raw:
        got = raw["mail_reasons"] if isinstance(raw["mail_reasons"], list) else []
        bad = [r for r in got if r not in WAIT_REASONS]
        if bad and strict:
            raise SettingsError("סיבת המתנה לא מוכרת: " + ", ".join(map(str, bad)))
        out["mail_reasons"] = [r for r in WAIT_REASONS if r in got]
    if "template_id" in raw:
        v = raw["template_id"]
        out["template_id"] = v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None
    return out


# SLA (stage 3a, CONCEPT.md §11): the terms of an agreement / a plan / a default policy, the Priority PRIORITY → level map,
# the first-response formula and the warning thresholds. An empty target is «אין יעד» — never an invented value (Т25).
SLA_LEVELS = {"critical": "קריטי", "high": "גבוה", "normal": "רגיל", "low": "נמוך"}
SLA_TARGETS = {"response": "תגובה ראשונה", "resolve": "פתרון", "visit": "הגעה ללקוח", "lab": "מעבדה"}
SLA_STOPS = {**WAIT_REASONS, "quote": "הצעת מחיר"}          # what may stop the clock: a wait reason or «הצעת מחיר»
SLA_DEFAULT_STOPS = ["customer", "part", "agreed_date", "quote"]
SLA_HOURS = {"calendar": "שעות העבודה של הפורטל", "24x7": "24/7"}
SLA_FORMULAS = {"message": "ההודעה הראשונה של טכנאי ללקוח", "take": "המעבר הראשון מ«ממתינה להקצאה» לעבודה"}
SLA_MINUTES_MAX = 60 * 24 * 60          # 60 days of working minutes
SLA_DAYS_MAX = 60
BANK_PERIODS = {"month": "חודש", "quarter": "רבעון"}
DEFAULT_SLA = {"priority_map": {}, "default_level": "normal", "response_formula": "message", "warn_pct": [50, 80], "vip_warn_pct": [30, 60],
               "policies": {"default": None, "vip": None}}


def _num(v, lo: int, hi: int, label: str, strict: bool) -> Optional[int]:
    if v in (None, ""):
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        if strict:
            raise SettingsError(f"{label}: מספר לא תקין")
        return None
    if not lo <= n <= hi:
        if strict:
            raise SettingsError(f"{label}: בין {lo} ל-{hi}")
        return None
    return n


def normalize_terms(raw: Any, strict: bool = False) -> dict:
    """{"hours": calendar|24x7, "targets": {level: {"response_min", "resolve_min"}}, "visit_days", "lab_days", "stops": [...],
    "bank_hours", "bank_period", "services"} — minutes are working minutes of `hours`, days are working days."""
    raw = raw if isinstance(raw, dict) else {}
    hours = raw.get("hours") if raw.get("hours") in SLA_HOURS else "calendar"
    if strict and raw.get("hours") not in (None, "") and raw.get("hours") not in SLA_HOURS:
        raise SettingsError("שעות השירות לא מוכרות")
    tg = raw.get("targets") if isinstance(raw.get("targets"), dict) else {}
    targets = {}
    for lvl, label in SLA_LEVELS.items():
        row = tg.get(lvl) if isinstance(tg.get(lvl), dict) else {}
        targets[lvl] = {"response_min": _num(row.get("response_min"), 1, SLA_MINUTES_MAX, f"תגובה ראשונה ({label})", strict),
                        "resolve_min": _num(row.get("resolve_min"), 1, SLA_MINUTES_MAX, f"פתרון ({label})", strict)}
    stops_raw = raw.get("stops") if isinstance(raw.get("stops"), list) else (None if "stops" not in raw else [])
    if strict and stops_raw and any(x not in SLA_STOPS for x in stops_raw):
        raise SettingsError("עצירת שעון לא מוכרת")
    stops = list(SLA_DEFAULT_STOPS) if stops_raw is None else [x for x in SLA_STOPS if x in stops_raw]
    period = raw.get("bank_period") if raw.get("bank_period") in BANK_PERIODS else "month"
    return {"hours": hours, "targets": targets,
            "visit_days": _num(raw.get("visit_days"), 1, SLA_DAYS_MAX, "הגעה ללקוח (ימי עבודה)", strict),
            "lab_days": _num(raw.get("lab_days"), 1, SLA_DAYS_MAX, "מעבדה (ימי עבודה)", strict),
            "stops": stops, "bank_hours": _num(raw.get("bank_hours"), 1, 10000, "בנק שעות", strict), "bank_period": period,
            "lab_stop_parts": bool(raw.get("lab_stop_parts", True)),      # §11: the lab's days do not count «ממתין לחלקים»
            "services": str(raw.get("services") or "").strip()[:2000]}


def terms_empty(terms: dict) -> bool:
    return not (terms["visit_days"] or terms["lab_days"] or any(v for row in terms["targets"].values() for v in row.values()))


def _pcts(v, strict: bool, label: str) -> list:
    out = []
    for x in (v if isinstance(v, list) else []):
        n = _num(x, 1, 99, label, strict)
        if n is not None and n not in out:
            out.append(n)
    return sorted(out)[:3]


def normalize_sla(raw: Any, strict: bool = False) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    pm = {}
    for code, lvl in (raw.get("priority_map") or {}).items() if isinstance(raw.get("priority_map"), dict) else []:
        code = str(code).strip()[:8]
        if code and lvl in SLA_LEVELS:
            pm[code] = lvl
        elif strict and code:
            raise SettingsError(f"רמת דחיפות לא מוכרת לקוד {code}")
    out = {"priority_map": pm,
           "default_level": raw.get("default_level") if raw.get("default_level") in SLA_LEVELS else "normal",
           "response_formula": raw.get("response_formula") if raw.get("response_formula") in SLA_FORMULAS else "message",
           "warn_pct": _pcts(raw["warn_pct"], strict, "אחוז התראה") if "warn_pct" in raw else list(DEFAULT_SLA["warn_pct"]),
           "vip_warn_pct": _pcts(raw["vip_warn_pct"], strict, "אחוז התראה ל-VIP") if "vip_warn_pct" in raw else list(DEFAULT_SLA["vip_warn_pct"]),
           "policies": {}}
    pol = raw.get("policies") if isinstance(raw.get("policies"), dict) else {}
    for k in ("default", "vip"):
        out["policies"][k] = normalize_terms(pol.get(k), strict) if isinstance(pol.get(k), dict) else normalize_terms({})
    return out


def level_of(prio_priority: Optional[int], sla: dict) -> str:
    return sla["priority_map"].get(str(prio_priority), sla["default_level"]) if prio_priority is not None else sla["default_level"]


def validate_update(body: dict) -> dict:
    """A person's change of the settings → the columns to set (raises SettingsError with a Hebrew text)."""
    out: dict = {}
    if "auto_sync" in body:
        out["auto_sync"] = bool(body["auto_sync"])
    if "writes_enabled" in body:
        out["writes_enabled"] = bool(body["writes_enabled"])
    if "duty_self" in body:
        out["duty_self"] = bool(body["duty_self"])
    if "monitor_from" in body:
        v = body["monitor_from"]
        if v in (None, ""):
            out["monitor_from"] = None
        else:
            try:
                d = date.fromisoformat(str(v))
            except ValueError:
                raise SettingsError("תאריך התחלת המעקב לא תקין")
            if d > datetime.now(TZ).date() + timedelta(days=366):
                raise SettingsError("תאריך התחלת המעקב רחוק מדי בעתיד")
            out["monitor_from"] = d
    for key, lo, hi, label in (("interval_work_s", INTERVAL_MIN_S, INTERVAL_MAX_S, "מרווח בשעות העבודה"),
                               ("interval_off_s", INTERVAL_MIN_S, INTERVAL_MAX_S * 4, "מרווח מחוץ לשעות העבודה"),
                               ("full_minutes", FULL_MIN, FULL_MAX, "רענון מלא"),
                               ("body_minutes", 5, FULL_MAX, "קריאת הטקסט של קריאות שאף אחד לא עובד עליהן"),
                               ("unassigned_alert_min", 5, FULL_MAX, "התראה על קריאה בלי מטפל"),
                               ("onsite_alert_min", 30, 12 * 60, "תזכורת על «אצל לקוח» שנשכח"),
                               ("transfer_accept_min", 5, 24 * 60, "העברה שלא התקבלה")):
        if key in body:
            try:
                n = int(body[key])
            except (TypeError, ValueError):
                raise SettingsError(f"{label}: מספר לא תקין")
            if not lo <= n <= hi:
                raise SettingsError(f"{label}: בין {lo} ל-{hi}")
            out[key] = n
    if "daily_call_limit" in body:
        v = body["daily_call_limit"]
        if v in (None, "", 0):
            out["daily_call_limit"] = None
        else:
            try:
                n = int(v)
            except (TypeError, ValueError):
                raise SettingsError("מגבלת קריאות ביום: מספר לא תקין")
            if n < 50:
                raise SettingsError("מגבלת קריאות ביום: לפחות 50 (או ריק = ללא מגבלה)")
            out["daily_call_limit"] = n
    if "calendar" in body:
        cal = normalize_calendar(body["calendar"] or {}, strict=True)
        cal["saved"] = True
        out["calendar"] = cal
    if "rules" in body:
        if not isinstance(body["rules"], dict):
            raise SettingsError("כללים לא תקינים")
        keys = set(DEFAULT_RULES) | {"write_call_type", "wait_call_type", "close_call_type"}
        out["rules"] = normalize_rules({**normalize_rules(None), **{k: v for k, v in body["rules"].items() if k in keys}})
    if "auto_rules" in body:
        if not isinstance(body["auto_rules"], dict):
            raise SettingsError("כללים אוטומטיים לא תקינים")
        out["auto_rules"] = normalize_auto_rules(body["auto_rules"], strict=True)
    if "options" in body:
        if not isinstance(body["options"], dict):
            raise SettingsError("אפשרויות לא תקינות")
        out["options"] = normalize_options(body["options"], strict=True)
    if "sla" in body:
        if not isinstance(body["sla"], dict):
            raise SettingsError("הגדרות SLA לא תקינות")
        out["sla"] = normalize_sla(body["sla"], strict=True)
    if "status_map" in body:
        bad = [s for s in (body["status_map"] or {}).values() if s not in STATES]
        if bad:
            raise SettingsError(f"מצב לא מוכר: {bad[0]}")
        out["status_map"] = {k: v for k, v in normalize_status_map(body["status_map"]).items() if DEFAULT_STATUS_MAP.get(k) != v}
    return out


def public(row: Any) -> dict:
    return {
        "auto_sync": bool(row.auto_sync),
        "writes_enabled": bool(row.writes_enabled), "duty_self": bool(row.duty_self), "unassigned_alert_min": row.unassigned_alert_min,
        "onsite_alert_min": row.onsite_alert_min, "transfer_accept_min": row.transfer_accept_min,
        "wait_reasons": WAIT_REASONS, "close_codes": CLOSE_CODES, "work_kinds": WORK_KINDS, "call_types": KNOWN_CALL_TYPES,
        "monitor_from": row.monitor_from.isoformat() if row.monitor_from else None,
        "interval_work_s": row.interval_work_s, "interval_off_s": row.interval_off_s, "full_minutes": row.full_minutes, "body_minutes": row.body_minutes,
        "daily_call_limit": row.daily_call_limit,
        "calendar": normalize_calendar(row.calendar),
        "status_map": normalize_status_map(row.status_map),
        "rules": normalize_rules(row.rules),
        "auto_rules": normalize_auto_rules(row.auto_rules), "auto_rule_labels": RULES_AUTO,
        "options": normalize_options(row.options), "ai_models": AI_MODELS,
        "sla": normalize_sla(row.sla), "sla_labels": {"levels": SLA_LEVELS, "targets": SLA_TARGETS, "stops": SLA_STOPS, "hours": SLA_HOURS,
                                                      "formulas": SLA_FORMULAS, "bank_periods": BANK_PERIODS},
        "states": STATES,
        "work_time_now": is_work_time(normalize_calendar(row.calendar)),
        "last_sync": row.last_sync or {},
        "last_list_at": row.last_list_at.isoformat() if row.last_list_at else None,
        "last_full_at": row.last_full_at.isoformat() if row.last_full_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "updated_by": row.updated_by,
    }


def day_start(d: date) -> datetime:
    return datetime.combine(d, time.min, TZ)
