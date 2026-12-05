"""
«קריאות שירות» stage 1A (docs/service_calls/CONCEPT.md, PRIORITY_FIELDS.md): settings, the working calendar, when a read is
due, reading the Priority tickets into svc_tickets with their events, and the API (permissions, module switch, queue, card,
technicians). Priority is a fake — no network, nothing written anywhere. Rows of this test: tickets «SVT…», companies /
users / groups «svctest…»; the settings row and the module switch are put back afterwards.
"""
import re
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.service_calls import SvcEvent, SvcSettings, SvcTechnician, SvcTicket
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.service_calls import settings as cfg
from app.services.service_calls import sync

PREFIX = "svctest"
TZ = ZoneInfo("Asia/Jerusalem")


# ------------------------------------------------------------------ pure parts

def test_calendar_default_and_work_time():
    cal = cfg.normalize_calendar({})
    assert cal["saved"] is False and cal["days"]["sun"] == [["08:00", "17:00"]] and cal["days"]["fri"] == []
    assert cfg.is_work_time(cal, datetime(2026, 11, 22, 10, 0, tzinfo=TZ))          # Sunday 10:00
    assert not cfg.is_work_time(cal, datetime(2026, 11, 22, 17, 0, tzinfo=TZ))      # the end is not inside
    assert not cfg.is_work_time(cal, datetime(2026, 11, 20, 10, 0, tzinfo=TZ))      # Friday
    assert cfg.is_work_time(cal, datetime(2026, 11, 22, 6, 30, tzinfo=timezone.utc))  # 08:30 in Israel
    cal = cfg.normalize_calendar({"days": {"fri": [["08:00", "13:00"]]}, "holidays": [{"date": "2026-11-22", "name": "חג"}, "bad"]})
    assert cal["days"]["sun"] == [] and cal["days"]["fri"] == [["08:00", "13:00"]] and cal["holidays"] == [{"date": "2026-11-22", "name": "חג"}]
    assert cfg.is_work_time(cal, datetime(2026, 11, 20, 12, 0, tzinfo=TZ)) and not cfg.is_work_time(cal, datetime(2026, 11, 22, 10, 0, tzinfo=TZ))
    for bad in ({"days": {"sun": [["09:00", "08:00"]]}}, {"days": {"sun": [["08:00", "12:00"], ["11:00", "14:00"]]}},
                {"days": {"sun": [["8", "9"]]}}, {"days": {"sun": []}, "holidays": ["2026-13-40"]}):
        with pytest.raises(cfg.SettingsError):
            cfg.normalize_calendar(bad, strict=True)


def test_validate_update_and_status_map():
    out = cfg.validate_update({"monitor_from": "2026-11-01", "interval_work_s": 60, "interval_off_s": 900, "daily_call_limit": "",
                               "auto_sync": False, "calendar": {"days": {"sun": [["08:00", "18:00"]]}}})
    assert out["monitor_from"] == date(2026, 11, 1) and out["daily_call_limit"] is None and out["auto_sync"] is False
    assert out["calendar"]["saved"] is True and out["calendar"]["days"]["sun"] == [["08:00", "18:00"]]
    for bad in ({"interval_work_s": 5}, {"daily_call_limit": 10}, {"monitor_from": "nope"}, {"status_map": {"X": "nope"}},
                {"full_minutes": 1}):
        with pytest.raises(cfg.SettingsError):
            cfg.validate_update(bad)
    m = cfg.normalize_status_map({"מעבדה חיצונית": "lab", "שירות VIP": "in_progress", "bad": "nope"})
    assert m["מעבדה חיצונית"] == "lab" and m["שירות VIP"] == "in_progress" and "bad" not in m and m["נסגרה"] == "closed"
    assert cfg.state_for("לא קיים", m, True) == "unassigned" and cfg.state_for("לא קיים", m, False) == "closed"
    # only what differs from the default is stored
    assert cfg.validate_update({"status_map": {"נסגרה": "closed", "X": "lab"}})["status_map"] == {"X": "lab"}


def test_production_codes_and_rules():
    """Production (survey 2026-11-20): «שיבוץ טכנאי» / «אין מענה» / «ממתין ללקוח», VIP by the call type, «מעבדה» = nobody yet."""
    m = cfg.normalize_status_map(None)
    assert m["שיבוץ טכנאי"] == "unassigned" and m["אין מענה"] == "waiting" and m["ממתין ללקוח"] == "waiting" and m["שיבוץ לטכנאי"] == "unassigned"
    r = cfg.normalize_rules(None)
    assert cfg.is_vip("שיבוץ טכנאי", "VIP", r) and cfg.is_vip("שירות VIP", None, r) and not cfg.is_vip("לביצוע", "בטיפול", r)
    assert cfg.technician_of("מעבדה", r) is None and cfg.technician_of("ODATA", r) is None and cfg.technician_of("דימה", r) == "דימה"
    r2 = cfg.validate_update({"rules": {"vip_call_types": ["VIP", " VIP ", "זהב"], "unassigned_logins": []}})["rules"]
    assert {k: r2[k] for k in ("vip_statuses", "vip_call_types", "unassigned_logins")} == {"vip_statuses": ["שירות VIP"], "vip_call_types": ["VIP", "זהב"], "unassigned_logins": []}
    assert r2["write_call_type"]["in_progress"] == "בטיפול" and r2["wait_call_type"]["customer"] == "ממתין ללקוח"
    r3 = cfg.validate_update({"rules": {"write_call_type": {"waiting": "ממתין ללקוח", "lab": None}, "wait_call_type": {"part": " ממתין ללקוח "},
                                        "write_status": {"closed": "נסגרה"}}})["rules"]
    assert r3["write_call_type"]["waiting"] == "ממתין ללקוח" and r3["write_call_type"]["lab"] == "" and r3["write_call_type"]["assigned"] == "בטיפול"
    assert r3["wait_call_type"]["part"] == "ממתין ללקוח" and "write_status" not in r3       # the status is never written (owner 2026-11-23)
    with pytest.raises(cfg.SettingsError):
        cfg.validate_update({"rules": "x"})


def test_due():
    now = datetime(2026, 11, 22, 8, 0, tzinfo=timezone.utc)                         # Sunday 10:00 Israel — working time
    row = SimpleNamespace(monitor_from=None, full_minutes=60, daily_call_limit=None, last_full_at=None, last_sync={},
                          calendar={}, interval_work_s=60, interval_off_s=900)
    assert sync.due(row, now, 0) is None                                             # no date — nothing
    row.monitor_from = date(2026, 11, 1)
    assert sync.due(row, now, 0) == "full"
    row.last_full_at, row.last_sync = now - timedelta(minutes=10), {"at": (now - timedelta(seconds=30)).isoformat()}
    assert sync.due(row, now, 0) is None
    row.last_sync = {"at": (now - timedelta(seconds=61)).isoformat()}
    assert sync.due(row, now, 0) == "delta"
    night = datetime(2026, 11, 22, 20, 0, tzinfo=timezone.utc)                       # 22:00 — outside: every 15 minutes
    row.last_full_at, row.last_sync = night - timedelta(minutes=10), {"at": (night - timedelta(minutes=5)).isoformat()}
    assert sync.due(row, night, 0) is None
    row.last_sync = {"at": (now - timedelta(seconds=61)).isoformat(), "kind": "full", "counts": {"active": 87}}
    assert sync.due(row, now, 0) == "full"                                           # a short list: every read is a full one
    row.last_sync = {"at": (now - timedelta(seconds=61)).isoformat(), "kind": "full", "counts": {"active": 1655}}
    assert sync.due(row, now, 0) == "delta"
    row.daily_call_limit = 100                                                       # the limit reached: no deltas
    row.last_sync = {"at": (now - timedelta(minutes=5)).isoformat()}
    assert sync.due(row, now, 100) is None and sync.due(row, now, 99) == "delta"
    row.last_full_at = now - timedelta(minutes=61)
    assert sync.due(row, now, 500) == "full"


# ------------------------------------------------------------------ a fake Priority

class FakeClient:
    """DOCUMENTS_Q by the filters sync.Reader builds; GET only."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.methods = []
        self.patches = []

    def put(self, docno, **f):
        base = {"DOCNO": docno, "TYPE": "Q", "DOC": int(re.sub(r"\D", "", docno)), "CUSTNAME": "SVT001", "CDES": "svctest customer",
                "NAME": "דנה", "PHONENUM": "050-0000000", "DETAILS": "מחשב לא עולה", "ACTIVEFLAG": "Y", "CALLSTATUSCODE": "שיבוץ לטכנאי",
                "TECHNICIANLOGIN": "ODATA", "SUSERLOGIN": "ODATA", "PRIORITY": 0}
        self.rows[docno] = {**base, **self.rows.get(docno, {}), **f}

    refuse: dict = {}            # call type → Priority's refusal text (a business error, 400)
    # Priority's own rules (owner 2026-11-23): the call type («סוג קריאה») moves the status; a technician alone → «תחילת טיפול»
    ct_rules = {"לשיבוץ": "החזרה לשיבוץ", "בטיפול": "תחילת טיפול", "ממתין ללקוח": "ממתין ללקוח", "אין מענה": "אין מענה",
                "סגורה": "נסגרה", "מבוטלת": "מבוטלת", "מבוטלת לקוח": "ביטול מהלקוח"}
    tech_rule = "תחילת טיפול"
    cancel_types: tuple = ()     # call types Priority refuses while the call has technicians (set in a test)
    lose_answer = 0              # the next N APPENDs go through, but the answer is lost (a timeout)
    transient = 0                # the next N PATCHes fail with a 5xx

    def _request(self, method, path, params=None, body=None, **kw):
        self.methods.append(method)
        if path.startswith("DOCUMENTS_Q(DOCNO="):
            from app.services.mail2priority.priority_client import PriorityError
            docno = re.search(r"DOCNO='([^']+)'", path).group(1)
            r = self.rows[docno]
            m = re.search(r"/EXTFILES_SUBFORM\((\d+)\)$", path)
            if m:                                   # one attachment: the whole file as a data: URI (or a path on Priority's server)
                assert method == "GET" and "EXTFILENAME" in params["$select"]
                f = next(x for x in r.get("_files", []) if x["EXTFILENUM"] == int(m.group(1)))
                return {"EXTFILENUM": f["EXTFILENUM"], "EXTFILEDES": f["EXTFILEDES"], "EXTFILENAME": f["_data"]}
            if path.endswith("/EXTFILES_SUBFORM"):        # a reply's file (owner 2026-11-25): POST the bytes; GET only the names
                if method == "GET":
                    assert "EXTFILENAME" not in params["$select"], "the list never asks for the files themselves"
                    return {"value": [{"EXTFILENUM": f["EXTFILENUM"], "EXTFILEDES": f["EXTFILEDES"]} for f in r.get("_files", [])]}
                assert method == "POST" and kw.get("retries") == 1, "a file POST is never repeated by the client itself"
                assert body["EXTFILENAME"].startswith("data:") and ";base64," in body["EXTFILENAME"]
                files = r.setdefault("_files", [])
                files.append({"EXTFILENUM": len(files) + 1, "EXTFILEDES": body["EXTFILEDES"], "_data": body["EXTFILENAME"], "SUFFIX": "", "FILESIZE": 0})
                self.patches.append((docno, {"FILE": body["EXTFILEDES"]}))
                if self.lose_answer:
                    self.lose_answer -= 1
                    raise PriorityError("ReadTimeout", transient=True)
                return {"EXTFILENUM": len(files)}
            if path.endswith("/DOCTEXT_Q_2_SUBFORM"):
                if method == "GET":
                    return {"TEXT": r.get("_body", "")}
                assert method == "PATCH" and body["APPEND"] is True
                assert kw.get("retries") == 1, "an APPEND is never repeated by the client itself (a blind second APPEND)"
                r["_body"] = body["TEXT"] + r.get("_body", "")       # APPEND puts new text on top
                self.patches.append((docno, {"APPEND": True}))
                if self.lose_answer:
                    self.lose_answer -= 1
                    raise PriorityError("ReadTimeout", transient=True)
                return {"TEXT": r["_body"]}
            if method == "GET":
                return {k: v for k, v in r.items() if not k.startswith("_")}
            assert method == "PATCH" and body and set(body) <= {"CALLTYPECODE", "TECHNICIANLOGIN", "TECHNICIANLOGIN2", "TECHNICIANLOGIN3", "EDATE"}, \
                "the portal never writes the status"
            assert kw.get("retries") == 1, "a ticket PATCH is one attempt — the outbox retries after a fresh GET"
            if self.transient:
                self.transient -= 1
                raise PriorityError("HTTP 503: busy", status=503, transient=True)
            if body.get("CALLTYPECODE") in self.refuse:
                raise PriorityError(f"HTTP 400: {self.refuse[body['CALLTYPECODE']]}", status=400)
            # Priority's workflow (production): «לטיפול» is required (2026-12-01, SC26001362), and a call with a real technician is not
            # cancelled (2026-11-29, SC26001313) — «מעבדה» («nobody yet») is not a real one
            if self.cancel_types and "TECHNICIANLOGIN" in body and not body["TECHNICIANLOGIN"]:
                raise PriorityError("HTTP 400: שורה 1- - חסר לטיפול", status=400)
            # «שיבוץ עד תאריך» (EDATE) set is «שובצו טכנאים» too (2026-12-01, after 2.56.1); the API empties a date only with 1988-01-01 —
            # null is answered 200 and ignored, "" is a 400 (live SC26000828)
            if "EDATE" in body:
                if body["EDATE"] == "":
                    raise PriorityError("HTTP 400: Cannot convert the literal '' to the expected type 'Edm.DateTimeOffset'", status=400)
                body = {k: v for k, v in body.items() if not (k == "EDATE" and v is None)}
            if body.get("CALLTYPECODE") in self.cancel_types and ((r.get("TECHNICIANLOGIN") or "") not in ("", "מעבדה", "ODATA")
                                                                  or r.get("TECHNICIANLOGIN2") or r.get("TECHNICIANLOGIN3") or r.get("EDATE")):
                raise PriorityError("HTTP 400: שורה 1- לקריאה זו שובצו טכנאים ולכן יש לבטל את השיבוץ לפני ביטול הקריאה.", status=400)
            self.patches.append((docno, dict(body)))
            r.update(body, STATUSDATE=datetime.now(TZ).isoformat())
            if str(r.get("EDATE") or "").startswith("1988-01-01"):
                r["EDATE"] = None
            if body.get("CALLTYPECODE") in self.ct_rules:
                r["CALLSTATUSCODE"] = self.ct_rules[body["CALLTYPECODE"]]
            elif self.tech_rule and body.get("TECHNICIANLOGIN") and body["TECHNICIANLOGIN"] not in ("מעבדה", "ODATA"):
                r["CALLSTATUSCODE"] = self.tech_rule          # «מעבדה» does not fire the rule (live test SC26000068, 2026-11-22)
            return dict(r)
        assert method == "GET" and path == "DOCUMENTS_Q"
        flt = params["$filter"]
        if "DOCNO eq" in flt:
            want = set(re.findall(r"DOCNO eq '([^']+)'", flt))
            if params.get("$expand", "").startswith("DOCTEXT_Q_2_SUBFORM"):
                assert "TYPE" in params["$select"]
                sel = re.search(r"EXTFILES_SUBFORM\(\$select=([^)]*)\)", params["$expand"])
                assert sel and "EXTFILENAME" not in sel.group(1), "the list never asks for the files themselves"
                keep = sel.group(1).split(",")
                return {"value": [{"DOCNO": d, "TYPE": "Q", "DOCTEXT_Q_2_SUBFORM": {"TEXT": r.get("_body", "")},
                                   "EXTFILES_SUBFORM": [{k: f.get(k) for k in keep} for f in r.get("_files", [])]} for d, r in self.rows.items() if d in want]}
            return {"value": [r for d, r in self.rows.items() if d in want]}
        since = datetime.fromisoformat(re.search(r"ge (\S+?Z)", flt).group(1).replace("Z", "+00:00"))
        if "ACTIVEFLAG eq 'N'" in flt:            # the history import: closed, STARTDATE in [ge, lt)
            until = datetime.fromisoformat(re.search(r"lt (\S+?Z)", flt).group(1).replace("Z", "+00:00"))
            out = [r for r in self.rows.values() if r["ACTIVEFLAG"] == "N" and since <= datetime.fromisoformat(r["STARTDATE"]) < until]
            skip, top = int(params.get("$skip", 0)), int(params.get("$top", 1000))
            return {"value": sorted(out, key=lambda r: r["DOC"])[skip:skip + top]}
        only_active = "ACTIVEFLAG eq 'Y'" in flt
        out = [r for r in self.rows.values()
               if (not only_active or r["ACTIVEFLAG"] == "Y")
               and any(r.get(k) and datetime.fromisoformat(r[k]) >= since for k in ("STATUSDATE", "STARTDATE"))]
        skip, top = int(params.get("$skip", 0)), int(params.get("$top", 1000))
        return {"value": sorted(out, key=lambda r: r["DOC"])[skip:skip + top]}


def _t(dt: datetime) -> str:
    return dt.astimezone(TZ).isoformat()


# ------------------------------------------------------------------ database parts

@pytest.fixture(autouse=True)
def _own_quotes_only(monkeypatch):
    """`prio_files.cprof_blocked` reads every quote; the DEV database has the real Priority refusal (PQ260001, 2026-11-24) —
    the tests see only their own tickets."""
    from functools import partial
    from app.services.service_calls import prio_files
    monkeypatch.setattr(prio_files, "cprof_blocked", partial(prio_files.cprof_blocked, tickets=select(SvcTicket.id).where(SvcTicket.docno.like("SVT%"))))


@pytest.fixture()
def env(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            ids = select(SvcTicket.id).where(SvcTicket.docno.like("SVT%"))
            # the database keeps tickets forever (migration r5u7w9y1a3c5) — only this session's own «SVT…» tickets go
            await db.execute(text("SET LOCAL svc.allow_ticket_delete = 'on'"))
            await db.execute(delete(SvcEvent).where(SvcEvent.ticket_id.in_(ids)))
            from app.models.service_calls import SvcTask
            await db.execute(delete(SvcTask).where(SvcTask.title.like("SVT%")))      # tasks without a ticket (kept forever — same switch)
            # the other modules' tasks of the test company (task_sources) and the 2nd round's tables (owner 2026-11-28)
            await db.execute(delete(SvcTask).where(SvcTask.company_id.in_(select(Company.id).where(Company.name.like(PREFIX + "%")))))
            from app.models.service_calls import SvcTaskRecurrence, SvcTaskTemplate
            await db.execute(delete(SvcTask).where(SvcTask.recurrence_id.in_(select(SvcTaskRecurrence.id).where(SvcTaskRecurrence.title.like("SVT%")))))
            await db.execute(delete(SvcTaskRecurrence).where(SvcTaskRecurrence.title.like("SVT%")))
            await db.execute(delete(SvcTaskTemplate).where(SvcTaskTemplate.name.like("SVT%")))
            from app.models.domain import Domain
            await db.execute(delete(Domain).where(Domain.url.like("svt-%")))
            await db.execute(delete(SvcTicket).where(SvcTicket.docno.like("SVT%")))
            from app.models.service_calls import SvcTemplate
            await db.execute(delete(SvcTemplate).where(SvcTemplate.title.like("SVT%")))
            from app.models.service_calls import SvcActionTemplate, SvcChecklist
            await db.execute(delete(SvcActionTemplate).where(SvcActionTemplate.title.like("SVT%")))
            await db.execute(delete(SvcChecklist).where(SvcChecklist.title.like("SVT%")))
            from app.models.service_calls import SvcIncident
            await db.execute(delete(SvcIncident).where(SvcIncident.title.like("SVT%")))
            from app.models.service_calls import SvcAgreement, SvcPlan
            await db.execute(delete(SvcAgreement).where(SvcAgreement.company_id.in_(select(Company.id).where(Company.name.like(PREFIX + "%")))))
            await db.execute(delete(SvcPlan).where(SvcPlan.name.like("SVT%")))
            from app.models.service_calls import SvcAsset
            await db.execute(delete(SvcAsset).where(SvcAsset.serial.like("SVT-%")))
            from app.models.pbx import PbxCall
            await db.execute(delete(PbxCall).where(PbxCall.linkedid.like("svt-%")))
            from app.models.mail2priority import Mail2PriorityEmail
            await db.execute(delete(Mail2PriorityEmail).where(Mail2PriorityEmail.message_id.like("svt-%")))
            from app.models.screenconnect import ScGroupLink, ScMachine
            await db.execute(delete(ScMachine).where(ScMachine.session_id.like("svt-%")))
            await db.execute(delete(ScGroupLink).where(ScGroupLink.group_key.like("svtgroup%")))
            uids = select(User.id).where(User.username.like(PREFIX + "%"))
            await db.execute(delete(SvcTechnician).where(SvcTechnician.user_id.in_(uids)))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            from app.models.employee import Employee
            await db.execute(delete(Employee).where(Employee.company_id.in_(select(Company.id).where(Company.name.like(PREFIX + "%")))))
            await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
            await db.commit()

    async def setup():
        from app.routers.backup import get_or_create_settings
        from app.services.priority_sync.customers import set_custname
        async with AsyncSessionLocal() as db:
            ss = await get_or_create_settings(db)
            saved_ms = dict(ss.module_settings or {})
            ss.module_settings = {**saved_ms, "service_calls": True}
            row = await sync.get_or_create(db)
            saved = {c.name: getattr(row, c.name) for c in SvcSettings.__table__.columns if c.name not in ("id", "updated_at")}
            row.monitor_from, row.last_full_at, row.last_list_at, row.last_sync, row.status_map = date(2026, 11, 1), None, None, {}, {}
            # the dev server's real worker must not sync or push while the test rows exist (the owner may have both on) —
            # put back with the rest of the row in teardown
            row.writes_enabled, row.auto_sync = False, False
            # today's real «מנהל תורן» (the owner may have set one) is set aside and put back in teardown — the bell tests expect none
            from app.models.service_calls import SvcDuty
            from app.services.service_calls.routes import today_il
            d = await db.get(SvcDuty, today_il())
            saved["_duty"] = {c.name: getattr(d, c.name) for c in SvcDuty.__table__.columns} if d is not None else None
            if d is not None:
                await db.delete(d)
            from app.services.portfolio_home import normalize
            co = Company(name=PREFIX + " Alpha", slug=PREFIX + "-alpha", portfolio_data=set_custname(normalize({}), "SVT001"))
            db.add(co)
            tokens, users = {}, {}
            for n, perms in {"admin": {"service_calls.settings": "write", "service_calls.work": "read"},
                             "tech": {"service_calls.work": "read"}, "none": {"documents": "read"},
                             "worker": {"service_calls.work": "write"}, "other": {"service_calls.work": "write"},
                             "lead": {"service_calls.work": "write", "service_calls.assign": "write", "portfolio.work_procedures": "read"},
                             "bulker": {"service_calls.work": "write", "service_calls.bulk_state": "write"},
                             "urger": {"service_calls.work": "write", "service_calls.urgency": "write"},
                             "presencer": {"service_calls.work": "write", "service_calls.presence": "write"},
                             "fieldro": {"service_calls.work": "write", "service_calls.field": "read", "service_calls.lab": "read", "service_calls.quotes": "read"},
                             "fieldrw": {"service_calls.work": "write", "service_calls.field": "write", "service_calls.lab": "write", "service_calls.quotes": "write"},
                             "tv": {"service_calls.tv": "read"},
                             "contract": {"service_calls.agreements": "write", "service_calls.work": "read"},
                             "folio": {"portfolio.service_calls": "read"},
                             "reporter": {"service_calls.reports": "read"},
                             "phone": {"service_calls.work": "write", "telephony.calls_own": "read"},
                             "phone2": {"service_calls.work": "write", "telephony.calls_own": "read"},
                             "devs": {"service_calls.work": "write", "portfolio.screenconnect": "read"}}.items():
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
                users[n] = str(u.id)
            await db.commit()
            return saved_ms, saved, str(co.id), tokens, users

    async def teardown(saved_ms, saved):
        from app.routers.backup import get_or_create_settings
        async with AsyncSessionLocal() as db:
            ss = await get_or_create_settings(db)
            ss.module_settings = saved_ms
            row = await sync.get_or_create(db)
            duty = saved.pop("_duty", None)
            for k, v in saved.items():
                setattr(row, k, v)
            from app.models.service_calls import SvcDuty
            from app.services.service_calls.routes import today_il
            await db.execute(delete(SvcDuty).where(SvcDuty.day == today_il()))
            if duty is not None:
                db.add(SvcDuty(**duty))
            await db.commit()

    app_client.portal.call(cleanup)
    try:
        saved_ms, saved, cid, tokens, users = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield SimpleNamespace(client=app_client, cid=cid, h=tokens, users=users)
    # the test rows go first, then the owner's settings come back («כתיבה ל-Priority» on again must never see an SVT outbox row)
    app_client.portal.call(cleanup)
    app_client.portal.call(teardown, saved_ms, saved)


async def _run(kind, fake, now):
    async with AsyncSessionLocal() as db:
        ops = []
        res = await sync.run(db, sync.Reader(fake, ops.append), kind, now)
        return res, ops


async def _ticket(docno):
    async with AsyncSessionLocal() as db:
        t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalars().first()
        ev = [] if t is None else [e.kind for e in (await db.execute(select(SvcEvent).where(SvcEvent.ticket_id == t.id).order_by(SvcEvent.id))).scalars().all()]
        return t, ev


def test_sync_full_and_delta(env):
    c = env.client
    now = datetime(2026, 11, 22, 8, 0, tzinfo=timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000001", STARTDATE=_t(now - timedelta(days=2)), STATUSDATE=_t(now - timedelta(days=2)))
    fake.put("SVT26000003", STARTDATE=_t(now - timedelta(days=1)), STATUSDATE=_t(now - timedelta(days=1)), CALLSTATUSCODE="שירות VIP", CUSTNAME="SVT999")
    fake.put("SVT26000004", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), CALLSTATUSCODE="לביצוע", TECHNICIANLOGIN="svtאלכס")     # no portal user has it
    # production: the initial status «שיבוץ טכנאי», VIP by the call type, the bots' technician «מעבדה»
    fake.put("SVT26000005", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), CALLSTATUSCODE="שיבוץ טכנאי",
             CALLTYPECODE="VIP", TECHNICIANLOGIN="מעבדה")
    # older than «monitor_from»: never imported
    fake.put("SVT26000002", STARTDATE="2025-03-01T10:00:00+02:00", STATUSDATE="2025-03-02T10:00:00+02:00")

    res, ops = c.portal.call(_run, "full", fake, now)
    # (other tickets already in this database are «missing» from the fake list and re-read by number — svc_get)
    assert res["ok"] and res["counts"]["new"] == 4 and res["counts"]["active"] == 4 and ops[0] == "svc_list" and set(fake.methods) == {"GET"}
    t5, _ = c.portal.call(_ticket, "SVT26000005")
    assert t5.state == "unassigned" and t5.vip and t5.call_type == "VIP" and t5.prio_technician == "מעבדה"
    t1, ev1 = c.portal.call(_ticket, "SVT26000001")
    assert t1.state == "unassigned" and str(t1.company_id) == env.cid and ev1 == ["new"] and t1.contact_name == "דנה"
    t3, _ = c.portal.call(_ticket, "SVT26000003")
    assert t3.vip and t3.vip_source == "priority" and t3.company_id is None and t3.state == "unassigned"
    t4, _ = c.portal.call(_ticket, "SVT26000004")
    assert t4.state == "assigned" and t4.prio_technician == "svtאלכס" and t4.owner_id is None
    assert c.portal.call(_ticket, "SVT26000002")[0] is None

    # an unchanged second read changes nothing
    later = now + timedelta(minutes=2)
    res, _ = c.portal.call(_run, "delta", fake, later)
    assert res["ok"] and res["counts"]["new"] == 0 and res["counts"]["changed"] == 0

    # in Priority: 0001 taken by a technician, 0004 closed
    later2 = later + timedelta(minutes=3)
    fake.put("SVT26000001", CALLSTATUSCODE="תחילת טיפול", TECHNICIANLOGIN="תומר", STATUSDATE=_t(later2 - timedelta(minutes=1)))
    fake.put("SVT26000004", CALLSTATUSCODE="נסגרה", ACTIVEFLAG="N", STATUSDATE=_t(later2 - timedelta(minutes=1)))
    res, _ = c.portal.call(_run, "delta", fake, later2)
    assert res["ok"] and res["counts"]["changed"] == 2 and res["counts"]["closed"] == 1
    t1, ev1 = c.portal.call(_ticket, "SVT26000001")
    assert t1.state == "in_progress" and t1.prio_technician == "תומר" and ev1 == ["new", "status", "state_from_priority", "technician"] and t1.version == 2
    t4, ev4 = c.portal.call(_ticket, "SVT26000004")
    assert t4.state == "closed" and not t4.prio_active and ev4 == ["new", "status", "state_from_priority", "closed"]

    # a full list without 0003 (cancelled in Priority with an old date): read again by its number
    fake.put("SVT26000003", CALLSTATUSCODE="מבוטלת", ACTIVEFLAG="N", STATUSDATE="2026-10-01T10:00:00+03:00")
    asked = []
    orig = fake._request
    fake._request = lambda m, p, params=None, **kw: (asked.append(params["$filter"]) or orig(m, p, params=params, **kw))
    res, ops = c.portal.call(_run, "full", fake, later2 + timedelta(hours=1))
    assert res["ok"] and "svc_get" in ops and any("SVT26000003" in f for f in asked)
    t3, ev3 = c.portal.call(_ticket, "SVT26000003")
    assert t3.state == "cancelled" and not t3.prio_active and ev3[-1] == "closed" and t3.vip   # VIP stays


def test_sync_error_is_recorded(env):
    class Broken(FakeClient):
        def _request(self, *a, **kw):
            raise RuntimeError("HTTP 500: Priority down")
    res, _ = env.client.portal.call(_run, "full", Broken(), datetime(2026, 11, 22, 8, 0, tzinfo=timezone.utc))
    assert res["ok"] is False and "Priority down" in res["error"]

    async def last():
        async with AsyncSessionLocal() as db:
            row = await sync.get_or_create(db)
            return row.last_sync, row.last_full_at
    ls, full = env.client.portal.call(last)
    assert ls["ok"] is False and full is None


def test_api(env, monkeypatch):
    c, h = env.client, env.h
    # settings
    assert c.get("/api/service-calls/settings", headers=h["none"]).status_code == 403
    assert c.get("/api/service-calls/settings", headers=h["tech"]).status_code == 403
    s = c.get("/api/service-calls/settings", headers=h["admin"]).json()
    assert s["monitor_from"] == "2026-11-01" and s["calendar"]["saved"] is False and "unassigned" in s["states"] and "connection" in s
    r = c.put("/api/service-calls/settings", headers=h["admin"], json={"interval_work_s": 5})
    assert r.status_code == 422 and "בין" in r.json()["detail"]
    r = c.put("/api/service-calls/settings", headers=h["admin"], json={"calendar": {"days": {"sun": [["07:30", "16:30"]]}}, "monitor_from": "2026-10-15"})
    assert r.status_code == 200 and r.json()["calendar"]["saved"] and r.json()["monitor_from"] == "2026-10-15"
    assert c.put("/api/service-calls/settings", headers=h["tech"], json={"auto_sync": False}).status_code == 403
    # «סנכרון עכשיו» only queues (never in tests)
    from app.tasks import service_calls_tasks
    queued = []
    monkeypatch.setattr(service_calls_tasks.service_calls_sync_now, "delay", lambda *a: queued.append(a))
    monkeypatch.setattr(service_calls_tasks, "is_running", lambda: False)
    assert c.post("/api/service-calls/sync", headers=h["admin"]).json() == {"queued": True} and queued == [(f"{PREFIX}_admin",)]
    assert c.post("/api/service-calls/sync", headers=h["tech"]).status_code == 403

    # the queue and the card
    now = datetime(2026, 11, 22, 8, 0, tzinfo=timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000011", STARTDATE=_t(now), STATUSDATE=_t(now), TECHNICIANLOGIN="svtlogin")
    fake.put("SVT26000012", STARTDATE=_t(now), STATUSDATE=_t(now), CALLSTATUSCODE="שירות VIP", TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now)
    assert c.get("/api/service-calls/tickets", headers=h["none"]).status_code == 403
    q = c.get("/api/service-calls/tickets", headers=h["tech"], params={"q": "SVT2600001"}).json()
    assert [r["docno"] for r in q["rows"]] == ["SVT26000012", "SVT26000011"]          # VIP first
    assert q["rows"][1]["company"] == PREFIX + " Alpha" and q["rows"][1]["state_label"] == "ממתינה להקצאה"
    assert c.get("/api/service-calls/tickets", headers=h["tech"], params={"q": "SVT2600001", "vip": True}).json()["total"] == 1
    nobody = c.get("/api/service-calls/tickets", headers=h["tech"], params={"q": "SVT2600001", "no_technician": True}).json()
    assert [r["docno"] for r in nobody["rows"]] == ["SVT26000012"] and nobody["rows"][0]["technician_assigned"] is False
    card = c.get("/api/service-calls/tickets/svt26000011", headers=h["tech"]).json()
    assert card["docno"] == "SVT26000011" and card["events"][0]["text"] == "הקריאה נקלטה מ-Priority" and card["technician_user"] is None
    assert c.get("/api/service-calls/tickets/SVT00000000", headers=h["tech"]).status_code == 404

    # technicians: a login once
    tech_id = env.users["tech"]
    assert c.put(f"/api/service-calls/technicians/{tech_id}", headers=h["admin"], json={"priority_login": "svtlogin"}).status_code == 200
    r = c.put(f"/api/service-calls/technicians/{env.users['admin']}", headers=h["admin"], json={"priority_login": "svtlogin"})
    assert r.status_code == 409 and "svtlogin" in r.json()["detail"]
    lst = c.get("/api/service-calls/technicians", headers=h["admin"]).json()
    assert any(x["login"] == "svtlogin" and x["linked"] for x in lst["logins_seen"])
    assert c.get("/api/service-calls/tickets/SVT26000011", headers=h["tech"]).json()["technician_user"] == f"{PREFIX}_tech"

    # the module switched off: 403 everywhere
    async def module(on):
        from app.routers.backup import get_or_create_settings
        async with AsyncSessionLocal() as db:
            ss = await get_or_create_settings(db)
            ss.module_settings = {**(ss.module_settings or {}), "service_calls": on}
            await db.commit()
    c.portal.call(module, False)
    assert c.get("/api/service-calls/tickets", headers=h["tech"]).status_code == 403
    assert c.get("/api/service-calls/settings", headers=h["admin"]).status_code == 403


def test_full_rereads_only_inside_the_border(env):
    """«מעקב מתאריך» moved later: an older active ticket is not re-read by number every full pass (paid calls)."""
    c = env.client
    now = datetime(2026, 11, 22, 8, 0, tzinfo=timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000021", STARTDATE=_t(now - timedelta(days=5)), STATUSDATE=_t(now - timedelta(days=5)))
    c.portal.call(_run, "full", fake, now)

    async def move(d):
        async with AsyncSessionLocal() as db:
            row = await sync.get_or_create(db)
            row.monitor_from = d
            await db.commit()
    c.portal.call(move, date(2026, 11, 20))
    asked = []
    orig = fake._request
    fake._request = lambda m, p, params=None, **kw: (asked.append(params["$filter"]) or orig(m, p, params=params, **kw))
    res, _ = c.portal.call(_run, "full", fake, now + timedelta(hours=1))
    assert res["ok"] and not any("SVT26000021" in f for f in asked)



# ------------------------------------------------------------------ stage 1B: working on a ticket, writes to Priority

async def _push(fake, docnos):
    from app.services.service_calls import outbox
    async with AsyncSessionLocal() as db:
        ids = {i for (i,) in (await db.execute(select(SvcTicket.id).where(SvcTicket.docno.in_(docnos)))).all()}
        return await outbox.push(db, fake, lambda op: None, ticket_ids=ids)


def test_take_move_and_push(env, monkeypatch):
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    for n in ("31", "32"):
        fake.put(f"SVT260000{n}", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now)
    assert c.put(f"/api/service-calls/technicians/{env.users['worker']}", headers=h["admin"], json={"priority_login": "svtw"}).status_code == 200
    card = c.get("/api/service-calls/tickets/SVT26000031", headers=h["worker"]).json()
    v = card["version"]
    assert card["moves"] == [] and card["can_work"] and card["writes_enabled"] is False
    # read-only users cannot act
    assert c.post("/api/service-calls/tickets/SVT26000031/take", headers=h["tech"], json={"version": v}).status_code == 403
    # «קח אליי»
    r = c.post("/api/service-calls/tickets/SVT26000031/take", headers=h["worker"], json={"version": v})
    assert r.status_code == 200, r.text
    card = r.json()
    assert card["state"] == "assigned" and card["mine"] and card["moves"] == ["closed", "in_progress", "waiting"]
    # owner 2026-11-23: the portal writes «סוג קריאה» (+ the technician) in one PATCH, never the status — Priority's rules move it
    assert card["outbox"][0]["payload"] == {"CALLTYPECODE": "בטיפול", "TECHNICIANLOGIN": "svtw"} and card["outbox"][0]["state_label"] == "ממתין"
    assert card["events"][0]["text"] == "נלקחה לטיפול"
    # someone else, or a stale version: 409 with a clear text
    r = c.post("/api/service-calls/tickets/SVT26000031/take", headers=h["other"], json={"version": card["version"]})
    assert r.status_code == 409 and "נלקחה" in r.json()["detail"] and f"{PREFIX}_worker" in r.json()["detail"]
    r = c.post("/api/service-calls/tickets/SVT26000031/state", headers=h["worker"], json={"version": v, "state": "in_progress"})
    assert r.status_code == 409 and "עודכנה בינתיים" in r.json()["detail"]
    assert c.post("/api/service-calls/tickets/SVT26000031/state", headers=h["other"], json={"version": card["version"], "state": "in_progress"}).status_code == 409
    # waiting needs a reason and a time in the future
    v = card["version"]
    r = c.post("/api/service-calls/tickets/SVT26000031/state", headers=h["worker"], json={"version": v, "state": "waiting"})
    assert r.status_code == 422 and "סיבת" in r.json()["detail"]
    until = (now + timedelta(days=1)).isoformat()
    r = c.post("/api/service-calls/tickets/SVT26000031/state", headers=h["worker"], json={"version": v, "state": "waiting", "wait_reason": "customer", "follow_up_at": until})
    card = r.json()
    assert r.status_code == 200 and card["state"] == "waiting" and card["wait_reason_label"] == "ממתין ללקוח"
    # «ממתינה» for the customer → «ממתין ללקוח»; the technician is already on its way, so only the call type
    assert [o["payload"] for o in card["outbox"][:2]] == [{"CALLTYPECODE": "ממתין ללקוח"}, {"CALLTYPECODE": "בטיפול", "TECHNICIANLOGIN": "svtw"}]
    # nothing goes while «כתיבה ל-Priority» is off — the rows wait; the task says «writes off»
    from app.tasks import service_calls_tasks as tasks
    assert c.portal.call(tasks._push) == "writes off"
    # sending (the switch is the caller's business): both, in order; the status is what Priority's rules made of the call type
    res = c.portal.call(_push, fake, ["SVT26000031"])
    assert res == {"sent": 2, "failed": 0, "conflict": 0, "retry": 0}
    assert fake.patches == [("SVT26000031", {"CALLTYPECODE": "בטיפול", "TECHNICIANLOGIN": "svtw"}), ("SVT26000031", {"CALLTYPECODE": "ממתין ללקוח"})]
    assert all("CALLSTATUSCODE" not in b for _, b in fake.patches)
    card = c.get("/api/service-calls/tickets/SVT26000031", headers=h["worker"]).json()
    assert card["prio_status"] == "ממתין ללקוח" and card["call_type"] == "ממתין ללקוח" and card["prio_technician"] == "svtw" and card["technician_assigned"]
    assert card["state"] == "waiting" and [o["state"] for o in card["outbox"]] == ["sent", "sent"] and card["events"][0]["text"] == "עודכן ב-Priority"
    # the next read of Priority brings our own change back without events and keeps the portal's state
    n_events = len(card["events"])
    c.portal.call(_run, "full", fake, now + timedelta(minutes=5))
    card = c.get("/api/service-calls/tickets/SVT26000031", headers=h["worker"]).json()
    assert card["state"] == "waiting" and len(card["events"]) == n_events

    # a conflict: the office changed «סוג קריאה» in Priority meanwhile → nothing is sent
    fake.put("SVT26000031", CALLTYPECODE="לשיבוץ")
    r = c.post("/api/service-calls/tickets/SVT26000031/state", headers=h["worker"], json={"version": card["version"], "state": "in_progress"})
    assert r.status_code == 200 and r.json()["outbox"][0]["payload"] == {"CALLTYPECODE": "בטיפול"}
    n_patches = len(fake.patches)
    assert c.portal.call(_push, fake, ["SVT26000031"])["conflict"] == 1 and len(fake.patches) == n_patches
    card = c.get("/api/service-calls/tickets/SVT26000031", headers=h["worker"]).json()
    o = card["outbox"][0]
    assert o["state"] == "conflict" and "לשיבוץ" in o["error"] and "סוג קריאה" in o["error"]
    # «שוב» expects what Priority has now and goes
    assert c.post(f"/api/service-calls/tickets/SVT26000031/outbox/{o['id']}/retry", headers=h["worker"]).status_code == 200
    assert c.portal.call(_push, fake, ["SVT26000031"])["sent"] == 1 and fake.patches[-1] == ("SVT26000031", {"CALLTYPECODE": "בטיפול"})
    assert fake.rows["SVT26000031"]["CALLSTATUSCODE"] == "תחילת טיפול"

    # «סגורה» refused by Priority: «נכשל» with Priority's own text, no retries
    fake.refuse = {"סגורה": "שורה 1- לא ניתן להעביר את התעודה לסטטוס נסגרה, עקב מגבלות שהוגדרו בתהליך העבודה."}
    card = c.get("/api/service-calls/tickets/SVT26000031", headers=h["worker"]).json()
    assert c.post("/api/service-calls/tickets/SVT26000031/state", headers=h["worker"], json={"version": card["version"], "state": "closed"}).status_code == 422
    r = c.post("/api/service-calls/tickets/SVT26000031/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "solved"})
    assert r.status_code == 200 and r.json()["state"] == "closed" and r.json()["close_label"] == "נפתר"
    assert r.json()["outbox"][0]["payload"] == {"CALLTYPECODE": "סגורה"}
    assert c.portal.call(_push, fake, ["SVT26000031"])["failed"] == 1
    card = c.get("/api/service-calls/tickets/SVT26000031", headers=h["worker"]).json()
    assert card["outbox"][0]["state"] == "failed" and "מגבלות שהוגדרו בתהליך העבודה" in card["outbox"][0]["error"]
    assert "העדכון ב-Priority נכשל" in [e["text"] for e in card["events"]] and card["moves"] == []
    # cancel it
    oid = card["outbox"][0]["id"]
    assert c.post(f"/api/service-calls/tickets/SVT26000031/outbox/{oid}/cancel", headers=h["worker"]).json()["outbox"][0]["state"] == "cancelled"
    assert c.post(f"/api/service-calls/tickets/SVT26000031/outbox/{oid}/retry", headers=h["worker"]).status_code == 409

    # a temporary error: tried again later, then sent; a user without a Priority login changes only the call type
    fake.transient = 1
    card = c.get("/api/service-calls/tickets/SVT26000032", headers=h["other"]).json()
    r = c.post("/api/service-calls/tickets/SVT26000032/take", headers=h["other"], json={"version": card["version"]})
    assert r.json()["outbox"][0]["payload"] == {"CALLTYPECODE": "בטיפול"} and "אין שם ב-Priority" in r.json()["events"][0]["data"]["note"]
    assert c.portal.call(_push, fake, ["SVT26000032"])["retry"] == 1
    assert c.portal.call(_push, fake, ["SVT26000032"])["sent"] == 0          # not yet due
    async def due_now():
        from app.models.service_calls import SvcOutbox
        async with AsyncSessionLocal() as db:
            for o in (await db.execute(select(SvcOutbox).join(SvcTicket, SvcTicket.id == SvcOutbox.ticket_id).where(SvcTicket.docno == "SVT26000032"))).scalars().all():
                o.next_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            await db.commit()
    c.portal.call(due_now)
    assert c.portal.call(_push, fake, ["SVT26000032"])["sent"] == 1
    # an earlier write refused by Priority: the next one, built on it, waits — no paid call, no false «conflict» (SC26000068, 2026-11-22)
    fake.put("SVT26000033", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now + timedelta(minutes=20))
    fake.refuse = {"בטיפול": "שורה 1- לא ניתן להעביר את התעודה לסטטוס תחילת טיפול, עקב מגבלות שהוגדרו בתהליך העבודה."}
    card = c.get("/api/service-calls/tickets/SVT26000033", headers=h["worker"]).json()
    card = c.post("/api/service-calls/tickets/SVT26000033/take", headers=h["worker"], json={"version": card["version"]}).json()
    card = c.post("/api/service-calls/tickets/SVT26000033/state", headers=h["worker"], json={"version": card["version"], "state": "in_progress"}).json()
    assert len(card["outbox"]) == 1          # «בטיפול» is already on its way: «משויכת» → «בטיפול» writes nothing more
    card = c.post("/api/service-calls/tickets/SVT26000033/state", headers=h["worker"],
                  json={"version": card["version"], "state": "waiting", "wait_reason": "no_answer", "follow_up_at": until}).json()
    assert card["outbox"][0]["payload"] == {"CALLTYPECODE": "אין מענה"}       # built on «בטיפול» still waiting
    assert c.portal.call(_push, fake, ["SVT26000033"])["failed"] == 1
    asked = []
    orig = fake._request
    fake._request = lambda m, p, params=None, **kw: (asked.append((m, p)) or orig(m, p, params=params, **kw))
    assert c.portal.call(_push, fake, ["SVT26000033"]) == {"sent": 0, "failed": 0, "conflict": 0, "retry": 0} and asked == []
    card = c.get("/api/service-calls/tickets/SVT26000033", headers=h["worker"]).json()
    waiting, failed = card["outbox"][0], card["outbox"][1]
    assert waiting["state"] == "pending" and "עדכון קודם" in waiting["error"] and failed["state"] == "failed"
    # Priority allows it now: «שוב» on the refused one → both go, in order
    fake.refuse = {}
    assert c.post(f"/api/service-calls/tickets/SVT26000033/outbox/{failed['id']}/retry", headers=h["worker"]).status_code == 200
    assert c.portal.call(_push, fake, ["SVT26000033"])["sent"] == 2
    assert fake.patches[-2:] == [("SVT26000033", {"CALLTYPECODE": "בטיפול", "TECHNICIANLOGIN": "svtw"}), ("SVT26000033", {"CALLTYPECODE": "אין מענה"})]
    assert fake.rows["SVT26000033"]["CALLSTATUSCODE"] == "אין מענה"
    fake._request = orig
    # «הקריאות שלי»
    mine = c.get("/api/service-calls/tickets", headers=h["other"], params={"mine": True, "q": "SVT"}).json()
    assert [r["docno"] for r in mine["rows"]] == ["SVT26000032"]
    # owner 2026-11-22: every column sorts on the server (the list is paged); an unknown key keeps the old order
    def order(**p):
        return [r["docno"] for r in c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT2600003", "active": True, **p}).json()["rows"]]
    up, down = order(sort="docno", dir="asc"), order(sort="docno", dir="desc")
    # (SVT26000031 was closed in the portal above — owner 2026-11-25: under «סגורות» even while Priority still has it open)
    assert len(up) >= 2 and up == sorted(up) and down == sorted(up, reverse=True)
    rank = ["unassigned", "assigned", "in_progress", "waiting", "onsite", "quote", "lab", "closed", "final", "cancelled"]
    rows = c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT2600003", "sort": "state", "dir": "asc"}).json()["rows"]
    assert [rank.index(r["state"]) for r in rows] == sorted(rank.index(r["state"]) for r in rows)
    rows = c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT2600003", "sort": "owner", "dir": "asc"}).json()["rows"]
    owners = [r["owner"] for r in rows]
    assert owners == sorted([o for o in owners if o], key=str.lower) + [None] * owners.count(None)      # nobody — last
    for key in ("flags", "details", "contact_name", "sla", "started_at"):
        assert c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT", "sort": key, "dir": "asc"}).status_code == 200
    assert order(sort="nope") == order()
    assert c.get("/api/service-calls/tickets", headers=h["worker"], params={"sort": "docno", "dir": "sideways"}).status_code == 422



# ------------------------------------------------------------------ stage 1B2: the body, replies, notes

from app.services.service_calls import body as bd   # noqa: E402

ENTRY = ("<div style=\"color: #ff0000;\"><p>------------------------- {name} {when} -------------------------</p>"
         "<p>{text}</p><p>___________________________</p></div>")
WEB = "<style>p{{margin:0}} div > p {{x: y}}</style><p dir=rtl>{name} {hm} {dmy}</p><p>{text}</p>"


def test_body_parsing():
    html = WEB.format(name="דנה", hm="10:05", dmy="21/11/26", text="תודה, עובד") + ENTRY.format(name="דנה כהן", when="20/11/2026 09:55:58", text="המחשב לא נדלק<br>דחוף") + "<p>טקסט ישן בלי כותרת</p>"
    text = bd.plain(html)
    assert "margin" not in text and "<" not in text
    es = bd.split(text)
    assert [e.kind for e in es] == ["priority", "ours", "unknown"]
    assert es[0].author == "דנה" and es[0].text == "תודה, עובד" and es[0].at.hour == 10
    assert es[1].author == "דנה כהן" and es[1].text == "המחשב לא נדלק\nדחוף" and es[1].at.second == 58
    assert es[2].text == "טקסט ישן בלי כותרת"
    assert bd.new_part("", "abc") == "abc" and bd.new_part("abc", "abc") == "" and bd.new_part("abc", "new\nabc") == "new" and bd.new_part("abc", "abx") is None
    assert bd.plain("<p>a &amp; b&nbsp;c</p><script>alert(1)</script>") == "a & b c"
    # a technician's entry (owner 2026-11-23): the portal's own and one typed in Priority read the same — the author from the signature
    when = datetime(2026, 11, 23, 16, 20, tzinfo=TZ)
    mine = bd.tech_entry("אלכס מרקושין", when, "קריאה טופלה\nבברכה,\nשורה שלי")
    es = bd.split(bd.plain(mine + ENTRY.format(name="רון קימלמן", when="17/11/2026 16:03:01", text="סגור") + "<p>תיאור ישן</p>"))
    assert [e.kind for e in es] == ["tech", "ours", "unknown"]
    assert es[0].author == "אלכס מרקושין" and es[0].header == "תאריך 16:20 23/11/26 · אלכס מרקושין" and es[0].at == when
    assert es[0].text == "קריאה טופלה\nבברכה,\nשורה שלי"          # only the last «בברכה,» is the signature
    typed = WEB.format(name="תאריך", hm="09:10", dmy="24/11/26", text="בוצע<br>בברכה,<br>דנה לוי") + "<p>בלי כותרת</p>"
    es = bd.split(bd.plain(typed))
    assert [(e.kind, e.author, e.text) for e in es] == [("tech", "דנה לוי", "בוצע"), ("unknown", None, "בלי כותרת")]
    es = bd.split(bd.plain(WEB.format(name="תאריך", hm="09:10", dmy="24/11/26", text="בלי חתימה")))
    assert (es[0].kind, es[0].author, es[0].header) == ("tech", None, "תאריך 09:10 24/11/26")


def test_body_due_owned_tickets_not_every_run():
    """Priority is paid per call: an owned ticket's body every WORK_BODY_MINUTES, a card open in a browser every run."""
    from types import SimpleNamespace as T
    now = datetime.now(timezone.utc)
    fresh = now - timedelta(minutes=1)
    stale = now - timedelta(minutes=sync.WORK_BODY_MINUTES + 1)
    rows = [T(docno="OWN_FRESH", owner_id=1, state="in_progress", body_read_at=fresh, started_at=now),
            T(docno="OWN_STALE", owner_id=1, state="in_progress", body_read_at=stale, started_at=now),
            # 2026-11-23: an owned ticket nobody works on now («משויכת» / «ממתינה») — the usual `body_minutes`, not every 5 minutes
            T(docno="OWN_WAITING", owner_id=1, state="waiting", body_read_at=stale, started_at=now),
            T(docno="OWN_NEVER", owner_id=1, state="assigned", body_read_at=None, started_at=now),
            T(docno="OPEN_FRESH", owner_id=None, state="unassigned", body_read_at=fresh, started_at=now),
            T(docno="IDLE_RECENT", owner_id=None, state="unassigned", body_read_at=stale, started_at=now),
            T(docno="IDLE_OLD", owner_id=None, state="unassigned", body_read_at=now - timedelta(minutes=61), started_at=now),
            T(docno="CLOSED_OWN", owner_id=1, state="closed", body_read_at=stale, started_at=now)]
    got = [t.docno for t in sync.body_due(rows, {"OPEN_FRESH"}, now, 60)]
    assert set(got) == {"OWN_STALE", "OWN_NEVER", "OPEN_FRESH", "IDLE_OLD"}
    assert got[0] == "OPEN_FRESH" and got[1] == "OWN_STALE" and got[-1] == "IDLE_OLD"   # the open card first, then the one worked on
    # many owned tickets never push an open card out of BODY_MAX
    many = [T(docno=f"W{i}", owner_id=1, state="in_progress", body_read_at=stale - timedelta(minutes=i), started_at=now) for i in range(sync.BODY_MAX + 5)]
    assert "OPEN_FRESH" in [t.docno for t in sync.body_due(many + rows, {"OPEN_FRESH"}, now, 60)]
    assert sync.body_due(rows[:1], set(), now, 60) == []


def test_body_reply_and_notes(env, monkeypatch):
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    monkeypatch.setattr(sync, "hot_now", lambda: {"SVT26000041"})     # its card is open (other tickets of this database wait)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000041", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="מעבדה",
             _body=ENTRY.format(name="דנה כהן", when="20/11/2026 09:55:58", text="המחשב לא נדלק"))
    res, ops = c.portal.call(_run, "full", fake, now)
    assert res["ok"] and "svc_text" in ops and res["counts"]["bodies"]["new"] >= 1
    card = c.get("/api/service-calls/tickets/SVT26000041", headers=h["worker"]).json()
    assert [(m["kind"], m["source"], m["history"]) for m in card["messages"]] == [("customer", "bots", True)]
    assert card["messages"][0]["text"] == "המחשב לא נדלק" and "המחשב לא נדלק" in card["full_text"] and not card["replied"]
    # a reply needs the ticket
    assert c.post("/api/service-calls/tickets/SVT26000041/reply", headers=h["worker"], json={"text": "שלום"}).status_code == 409
    card = c.post("/api/service-calls/tickets/SVT26000041/take", headers=h["worker"], json={"version": card["version"]}).json()
    assert c.post("/api/service-calls/tickets/SVT26000041/reply", headers=h["worker"], json={"text": "  "}).status_code == 422
    card = c.post("/api/service-calls/tickets/SVT26000041/reply", headers=h["worker"], json={"text": "שלום, בודקים"}).json()
    rep = card["messages"][0]
    assert rep["kind"] == "reply" and rep["source"] == "portal" and rep["send_state"] == "ממתין"
    app_row = [o for o in card["outbox"] if "TEXT" in o["payload"]][0]
    # owner 2026-11-23: a technician's entry — blue, on the right, Priority's «תאריך HH:MM DD/MM/YY», «בברכה,» + the full name, a line
    sent = app_row["payload"]["TEXT"]
    assert "בודקים" in sent and "#0000ff" in sent and "text-align: right" in sent and "<hr>" in sent and "בברכה," in sent
    assert app_row["payload"]["header"].startswith("תאריך ") and app_row["payload"]["header"].endswith(" · " + rep["author"]) and rep["author"] in sent
    assert app_row["payload"]["find"].endswith("בברכה,\n" + rep["author"])
    # an internal note never goes anywhere
    card = c.post("/api/service-calls/tickets/SVT26000041/notes", headers=h["worker"], json={"text": "לבדוק ספק כוח"}).json()
    assert card["messages"][0]["kind"] == "internal" and all("לבדוק ספק כוח" not in str(o["payload"]) for o in card["outbox"])
    assert c.post("/api/service-calls/tickets/SVT26000041/notes", headers=h["tech"], json={"text": "x"}).status_code == 403
    # sending: the answer of the first APPEND is lost — the retry finds our header in the body and does not append twice
    fake.lose_answer = 1
    res = c.portal.call(_push, fake, ["SVT26000041"])
    assert res["sent"] == 1 and res["retry"] == 1           # the status write went, the APPEND waits
    async def due_now():
        async with AsyncSessionLocal() as db:
            from app.models.service_calls import SvcOutbox
            for o in (await db.execute(select(SvcOutbox).join(SvcTicket, SvcTicket.id == SvcOutbox.ticket_id).where(SvcTicket.docno == "SVT26000041"))).scalars().all():
                o.next_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            await db.commit()
    c.portal.call(due_now)
    assert c.portal.call(_push, fake, ["SVT26000041"])["sent"] == 1
    assert fake.rows["SVT26000041"]["_body"].count("שלום, בודקים") == 1 and sum(1 for p in fake.patches if p == ("SVT26000041", {"APPEND": True})) == 1
    card = c.get("/api/service-calls/tickets/SVT26000041", headers=h["worker"]).json()
    assert [m for m in card["messages"] if m["kind"] == "reply"][0]["send_state"] == "נשלח"
    # the next read recognizes our own reply (no new message); the customer then answers from the web
    before = len(card["messages"])
    c.portal.call(_run, "full", fake, datetime.now(timezone.utc) + timedelta(minutes=1))
    card = c.get("/api/service-calls/tickets/SVT26000041", headers=h["worker"]).json()
    assert len(card["messages"]) == before and not card["replied"]
    soon = datetime.now(TZ) + timedelta(minutes=2)          # newer than the note written a moment ago (a fixed hour broke after 10:05)
    fake.rows["SVT26000041"]["_body"] = WEB.format(name="דנה", hm=soon.strftime("%H:%M"), dmy=soon.strftime("%d/%m/%y"), text="תודה, עכשיו עובד") + fake.rows["SVT26000041"]["_body"]
    c.portal.call(_run, "full", fake, datetime.now(timezone.utc) + timedelta(minutes=2))
    card = c.get("/api/service-calls/tickets/SVT26000041", headers=h["worker"]).json()
    new = card["messages"][0]
    assert (new["kind"], new["source"], new["author"], new["text"], new["history"]) == ("customer", "priority", "דנה", "תודה, עכשיו עובד", False)
    assert card["replied"] and "הודעה חדשה בקריאה" in [e["text"] for e in card["events"]]
    assert [r["docno"] for r in c.get("/api/service-calls/tickets", headers=h["worker"], params={"replied": True, "q": "SVT"}).json()["rows"]] == ["SVT26000041"]
    # the office rewrote the body in Priority: no guessing — an event, the full text kept
    fake.rows["SVT26000041"]["_body"] = "<p>נוסח חדש לגמרי</p>"
    c.portal.call(_run, "full", fake, datetime.now(timezone.utc) + timedelta(minutes=3))
    card = c.get("/api/service-calls/tickets/SVT26000041", headers=h["worker"]).json()
    assert any("שונה ב-Priority" in e["text"] for e in card["events"]) and card["full_text"] == "נוסח חדש לגמרי"



# ------------------------------------------------------------------ stage 1B2b: time, release / transfer, the bell, contacts

def test_timer_release_transfer_and_bell(env, monkeypatch):
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    for n in ("51", "52"):
        fake.put(f"SVT260000{n}", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now)
    c.put(f"/api/service-calls/technicians/{env.users['other']}", headers=h["admin"], json={"priority_login": "svto"})
    get = lambda d, who="worker": c.get(f"/api/service-calls/tickets/{d}", headers=h[who]).json()
    card = c.post("/api/service-calls/tickets/SVT26000051/take", headers=h["worker"], json={"version": get("SVT26000051")["version"]}).json()
    # «תחילת טיפול» starts my timer
    card = c.post("/api/service-calls/tickets/SVT26000051/state", headers=h["worker"], json={"version": card["version"], "state": "in_progress"}).json()
    assert card["time"][0]["running"] and card["time"][0]["mine"]
    tm = c.get("/api/service-calls/timer", headers=h["worker"]).json()
    assert tm["running"] and tm["docno"] == "SVT26000051"
    # another ticket: refused unless «השהה ועבור»
    card2 = c.post("/api/service-calls/tickets/SVT26000052/take", headers=h["worker"], json={"version": get("SVT26000052")["version"]}).json()
    r = c.post("/api/service-calls/tickets/SVT26000052/timer/start", headers=h["worker"], json={})
    assert r.status_code == 409 and "SVT26000051" in r.json()["detail"]
    r = c.post("/api/service-calls/tickets/SVT26000052/timer/start", headers=h["worker"], json={"switch": True})
    assert r.status_code == 200 and r.json()["time"][0]["running"]
    first = get("SVT26000051")["time"][0]
    assert not first["running"] and "הושהה" in first["description"]
    # stop with a description and kind
    assert c.post("/api/service-calls/timer/stop", headers=h["worker"], json={"description": "בדיקת רשת", "kind": "onsite"}).json() == {"running": False}
    e = get("SVT26000052")["time"][0]
    assert e["kind_label"] == "באתר" and e["description"] == "בדיקת רשת"
    # manual: a reason, not in the future, end after start; an overlap is a warning, not a refusal
    start, end = (now - timedelta(hours=3)).isoformat(), (now - timedelta(hours=2)).isoformat()
    assert c.post("/api/service-calls/tickets/SVT26000052/time", headers=h["worker"], json={"started_at": start, "ended_at": end}).status_code == 422
    assert c.post("/api/service-calls/tickets/SVT26000052/time", headers=h["worker"], json={"started_at": end, "ended_at": start, "reason": "x"}).status_code == 422
    r = c.post("/api/service-calls/tickets/SVT26000052/time", headers=h["worker"], json={"started_at": start, "ended_at": end, "kind": "phone", "reason": "שיחה שלא נרשמה"})
    assert r.status_code == 200 and r.json()["warnings"] == []
    r = c.post("/api/service-calls/tickets/SVT26000052/time", headers=h["worker"], json={"started_at": start, "ended_at": end, "reason": "שוב"})
    assert "חופף לרשומת זמן אחרת שלך" in r.json()["warnings"]
    mid = [x for x in r.json()["time"] if x["source"] == "manual"][0]
    # edit / delete: only mine, with a reason
    assert c.put(f"/api/service-calls/time/{mid['id']}", headers=h["other"], json={"started_at": start, "ended_at": end, "reason": "x"}).status_code == 403
    assert c.put(f"/api/service-calls/time/{mid['id']}", headers=h["worker"], json={"started_at": start, "ended_at": end}).status_code == 422
    r = c.put(f"/api/service-calls/time/{mid['id']}", headers=h["worker"], json={"started_at": start, "ended_at": (now - timedelta(hours=2, minutes=30)).isoformat(), "kind": "other", "reason": "תיקון"})
    assert r.status_code == 200
    assert c.delete(f"/api/service-calls/time/{mid['id']}", headers=h["worker"]).status_code == 422
    assert c.delete(f"/api/service-calls/time/{mid['id']}", headers=h["worker"], params={"reason": "כפול"}).status_code == 200
    # «שחרור»: back to the pool; in Priority «לשיבוץ» and the bots' «מעבדה», one write
    card2 = get("SVT26000052")
    assert c.post("/api/service-calls/tickets/SVT26000052/release", headers=h["other"], json={"version": card2["version"]}).status_code == 409
    card2 = c.post("/api/service-calls/tickets/SVT26000052/release", headers=h["worker"], json={"version": card2["version"], "reason": "לא בתחום שלי"}).json()
    assert card2["state"] == "unassigned" and card2["owner"] is None and card2["outbox"][0]["payload"] == {"CALLTYPECODE": "לשיבוץ"}   # Priority's technician is «מעבדה» already
    assert "הקריאה שוחררה — חזרה ל«ממתינה להקצאה»" in [x["text"] for x in card2["events"]]
    # transfer (stage 2e: with acceptance): it stays with the sender until the other technician accepts; then Priority gets their login
    card = get("SVT26000051")
    r = c.post("/api/service-calls/tickets/SVT26000051/transfer", headers=h["worker"], json={"version": card["version"], "user_id": env.users["worker"], "reason": "x"})
    assert r.status_code == 422
    card = c.post("/api/service-calls/tickets/SVT26000051/transfer", headers=h["worker"], json={"version": card["version"], "user_id": env.users["other"], "note": "אתה מכיר את הלקוח"}).json()
    assert card["owner"] == f"{PREFIX}_worker" and card["transfer"]["to"] == f"{PREFIX}_other" and card["transfer"]["reason"] == "אתה מכיר את הלקוח"
    card = c.post(f"/api/service-calls/transfers/{card['transfer']['id']}/accept", headers=h["other"]).json()
    assert card["owner"] == f"{PREFIX}_other" and card["transfer"] is None and card["outbox"][0]["payload"] == {"TECHNICIANLOGIN": "svto"}
    assert any(p["username"] == f"{PREFIX}_other" for p in c.get("/api/service-calls/people", headers=h["tech"]).json())

    # the bell of «other»: the customer answered, the follow-up time came, a write failed
    async def setup_bell():
        from app.models.service_calls import SvcOutbox
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000051"))).scalars().first()
            t.last_customer_at = datetime.now(timezone.utc)
            t.state, t.follow_up_at = "waiting", datetime.now(timezone.utc) - timedelta(minutes=1)
            o = (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == t.id).order_by(SvcOutbox.id.desc()))).scalars().first()
            o.state, o.error = "failed", "HTTP 400: x"
            await db.commit()
    c.portal.call(setup_bell)

    def bell(name):
        r = c.get("/api/notifications", headers=h[name]).json()
        items = r["items"] if isinstance(r, dict) else r
        return [i for i in items if i["kind"] == "service_calls" and "SVT" in i["title"]]
    items = bell("other")
    titles = sorted(i["title"] for i in items)
    assert titles == ["הלקוח השיב בקריאה SVT26000051", "מועד המעקב הגיע: SVT26000051", "עדכון ל-Priority לא עבר: SVT26000051"]
    assert all(i["link"] == "/service-calls?t=SVT26000051" for i in items)
    assert bell("worker") == []


def test_contacts_and_vip_contact(env):
    c = env.client
    now = datetime.now(timezone.utc)

    async def people():
        from app.models.employee import Employee
        async with AsyncSessionLocal() as db:
            cid = uuid_of(env.cid)
            db.add_all([Employee(company_id=cid, full_name="כהן דנה", mobile_phone="050-1112233"),
                        Employee(company_id=cid, full_name="לוי משה", work_phone="03-5550000", priority_fields={"POSITIONCODE": "VIP"}),
                        Employee(company_id=cid, full_name="ישראלי אבי"), Employee(company_id=cid, full_name="ישראלי אבי")])
            await db.commit()
    c.portal.call(people)
    fake = FakeClient()
    fake.put("SVT26000061", STARTDATE=_t(now), STATUSDATE=_t(now), NAME="דנה כהן", PHONENUM="")                 # by name, word order
    fake.put("SVT26000062", STARTDATE=_t(now), STATUSDATE=_t(now), NAME="מישהו", PHONENUM="+972-3-555-0000")   # by phone → a VIP
    fake.put("SVT26000063", STARTDATE=_t(now), STATUSDATE=_t(now), NAME="אבי ישראלי", PHONENUM="")             # two such — no guess
    c.portal.call(_run, "full", fake, now)
    t1, _ = c.portal.call(_ticket, "SVT26000061")
    t2, ev2 = c.portal.call(_ticket, "SVT26000062")
    t3, _ = c.portal.call(_ticket, "SVT26000063")
    assert t1.employee_id is not None and not t1.vip
    assert t2.employee_id is not None and t2.vip and t2.vip_source == "contact" and "vip_contact" in ev2
    assert t3.employee_id is None
    card = c.get("/api/service-calls/tickets/SVT26000062", headers=env.h["tech"]).json()
    assert card["employee"]["name"] == "לוי משה"


def uuid_of(s):
    import uuid
    return uuid.UUID(s)



# ------------------------------------------------------------------ stage 2a: «הגעה ללקוח», «הצעת מחיר», «מעבדה»

def test_routes_onsite_quote_lab(env, monkeypatch):
    from app.routers import service_calls as router
    from app.services.service_calls import routes
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    for n in ("71", "72", "73"):
        fake.put(f"SVT260000{n}", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now)
    c.put(f"/api/service-calls/technicians/{env.users['worker']}", headers=h["admin"], json={"priority_login": "svtw"})
    get = lambda d: c.get(f"/api/service-calls/tickets/{d}", headers=h["worker"]).json()
    for d in ("SVT26000071", "SVT26000072", "SVT26000073"):
        c.post(f"/api/service-calls/tickets/{d}/take", headers=h["worker"], json={"version": get(d)["version"]})

    # ---- «הגעה ללקוח»
    card = get("SVT26000071")
    r = c.post("/api/service-calls/tickets/SVT26000071/onsite", headers=h["worker"], json={"version": card["version"], "what": "", "address": "רחוב 1"})
    assert r.status_code == 422
    assert c.post("/api/service-calls/tickets/SVT26000071/state", headers=h["worker"], json={"version": card["version"], "state": "onsite"}).status_code == 422
    card = c.post("/api/service-calls/tickets/SVT26000071/onsite", headers=h["worker"], json={"version": card["version"], "what": "החלפת ספק כוח",
                  "address": "הרצל 1, חולון", "duration_min": 60, "bring": "ספק כוח", "notes": "  לתאם עם דנה מראש  "}).json()
    assert card["visit"]["notes"] == "לתאם עם דנה מראש"     # «הערות» at the move (owner 2026-11-25)
    assert card["state"] == "onsite" and card["visit"]["status"] == "pool" and card["outbox"] == [o for o in card["outbox"] if o["payload"].get("CALLTYPECODE") != ""]
    # owner 2026-11-23: «יציאות לשטח» has its own permission — read: the board; write: planning (for anyone)
    assert c.get("/api/service-calls/field", headers=h["worker"]).status_code == 403
    pool = c.get("/api/service-calls/field", headers=h["fieldro"]).json()
    assert pool["can_write"] is False
    vid = [v for v in pool["pool"] if v["ticket"]["docno"] == "SVT26000071"][0]["id"]
    today = routes.today_il().isoformat()
    assert c.post("/api/service-calls/field/plan", headers=h["other"], json={"day": today, "user_id": env.users["worker"], "visit_ids": [vid]}).status_code == 403
    assert c.post("/api/service-calls/field/plan", headers=h["fieldro"], json={"day": today, "user_id": env.users["worker"], "visit_ids": [vid]}).status_code == 403
    assert c.post("/api/service-calls/field/plan", headers=h["lead"], json={"day": today, "user_id": env.users["other"], "visit_ids": [vid]}).json() == {"planned": 1}
    card = c.get("/api/service-calls/tickets/SVT26000071", headers=h["other"]).json()
    assert card["owner"] == f"{PREFIX}_other" and card["visit"]["status"] == "planned" and card["visit"]["order_no"] == 1
    # «הערות» after the technician is chosen — by him; an edit without them keeps them
    v = card["visit"]
    keep = {k: v[k] for k in ("address", "what", "bring", "duration_min", "window", "due_date")}
    assert c.put(f"/api/service-calls/visits/{vid}", headers=h["other"], json={**keep, "notes": "הלקוח ביקש אחרי 10"}).json()["notes"] == "הלקוח ביקש אחרי 10"
    assert c.put(f"/api/service-calls/visits/{vid}", headers=h["other"], json=keep).json()["notes"] == "הלקוח ביקש אחרי 10"
    assert [x["notes"] for x in c.get("/api/service-calls/field/my", headers=h["other"]).json()["visits"] if x["id"] == vid] == ["הלקוח ביקש אחרי 10"]
    my = c.get("/api/service-calls/field/my", headers=h["other"]).json()
    assert [v["id"] for v in my["visits"]] == [vid] and my["visits"][0]["ticket"]["docno"] == "SVT26000071"
    assert c.post(f"/api/service-calls/visits/{vid}/arrive", headers=h["worker"]).status_code == 403
    assert c.post(f"/api/service-calls/visits/{vid}/arrive", headers=h["other"]).json()["arrived_at"]
    assert c.get("/api/service-calls/timer", headers=h["other"]).json()["docno"] == "SVT26000071"
    assert c.post(f"/api/service-calls/visits/{vid}/outcome", headers=h["other"], json={"outcome": "not_done"}).status_code == 422
    # «נדרשת הגעה נוספת»: done + a new visit in the pool; the timer stops
    r = c.post(f"/api/service-calls/visits/{vid}/outcome", headers=h["other"], json={"outcome": "again", "note": "חסר חלק"}).json()
    assert r["status"] == "done" and r["outcome_label"] == "נדרשת הגעה נוספת"
    assert c.get("/api/service-calls/timer", headers=h["other"]).json() == {"running": False}
    pool = c.get("/api/service-calls/field", headers=h["fieldrw"]).json()
    vid2 = [v for v in pool["pool"] if v["ticket"]["docno"] == "SVT26000071"][0]["id"]
    # a planned visit of a past day goes back to the pool by itself
    c.post("/api/service-calls/field/plan", headers=h["fieldrw"], json={"day": today, "user_id": env.users["other"], "visit_ids": [vid2]})
    async def yesterday():
        from app.models.service_calls import SvcVisit
        async with AsyncSessionLocal() as db:
            v = await db.get(SvcVisit, vid2)
            v.trip_date = routes.today_il() - timedelta(days=1)
            await db.commit()
            return await routes.return_stale_visits(db, routes.today_il())
    assert c.portal.call(yesterday) >= 1
    assert c.get("/api/service-calls/tickets/SVT26000071", headers=h["other"]).json()["visit"]["status"] == "pool"
    # «נפתר במקום» closes the ticket (Priority: «נסגרה»)
    c.post("/api/service-calls/field/plan", headers=h["fieldrw"], json={"day": today, "user_id": env.users["other"], "visit_ids": [vid2]})
    c.post(f"/api/service-calls/visits/{vid2}/arrive", headers=h["other"])
    c.post(f"/api/service-calls/visits/{vid2}/outcome", headers=h["other"], json={"outcome": "solved"})
    card = c.get("/api/service-calls/tickets/SVT26000071", headers=h["other"]).json()
    assert card["state"] == "closed" and card["close_label"] == "נפתר" and card["outbox"][0]["payload"].get("CALLTYPECODE") == "סגורה"

    # ---- «הצעת מחיר»
    card = get("SVT26000072")
    assert c.post("/api/service-calls/tickets/SVT26000072/quote", headers=h["worker"], json={"version": card["version"], "description": "SSD", "amount": "abc"}).status_code == 422
    card = c.post("/api/service-calls/tickets/SVT26000072/quote", headers=h["worker"], json={"version": card["version"], "description": "החלפת SSD 1TB",
                  "amount": "850", "due_date": (routes.today_il() - timedelta(days=1)).isoformat(), "notes": "מחיר מיוחד"}).json()
    assert card["state"] == "quote" and card["quote"]["step"] == "prepare" and card["quote"]["amount"] == 850.0 and card["quote"]["notes"] == "מחיר מיוחד"
    qid = card["quote"]["id"]
    bell = lambda who: [i["title"] for i in c.get("/api/notifications", headers=h[who]).json()["items"] if i["kind"] == "service_calls" and "SVT26000072" in i["title"]]
    assert "הצעת מחיר לא נשלחה: SVT26000072" in bell("worker")
    assert c.post(f"/api/service-calls/quotes/{qid}", headers=h["worker"], json={"step": "approved"}).status_code == 422
    assert c.post(f"/api/service-calls/quotes/{qid}", headers=h["worker"], json={"step": "sent"}).status_code == 422
    r = c.post(f"/api/service-calls/quotes/{qid}", headers=h["worker"], json={"step": "sent", "prio_number": "PQ26000123"}).json()
    assert r["step"] == "sent" and r["valid_until"] == (routes.today_il() + timedelta(days=7)).isoformat()   # a week unless chosen (2026-11-25)
    async def sent_long_ago():
        from app.models.service_calls import SvcQuote
        async with AsyncSessionLocal() as db:
            q = await db.get(SvcQuote, qid)
            q.sent_at = datetime.now(timezone.utc) - timedelta(days=4)
            await db.commit()
    c.portal.call(sent_long_ago)
    assert "אין תשובה להצעת מחיר: SVT26000072" in bell("worker")
    assert any(q["id"] == qid for q in c.get("/api/service-calls/quotes", headers=h["fieldro"]).json()["quotes"])
    assert c.post(f"/api/service-calls/quotes/{qid}", headers=h["worker"], json={"step": "declined"}).status_code == 422
    r = c.post(f"/api/service-calls/quotes/{qid}", headers=h["worker"], json={"step": "approved", "answer_by": "דנה", "answer_how": "טלפון"}).json()
    # owner 2026-11-23: an approved quote goes to the lab by itself, prepared by the quote; its PDF is asked from Priority
    card = get("SVT26000072")
    assert r["step"] == "approved" and r["pdf_state"] == "pending" and card["state"] == "lab"
    assert card["lab"]["how_arrived"] == "לפי הצעת מחיר" and card["lab"]["quote"]["prio_number"] == "PQ26000123" and card["route_path"] == ["quote", "lab"]
    assert not any(q["id"] == qid for q in c.get("/api/service-calls/quotes", headers=h["fieldro"]).json()["quotes"])
    lab = [j for j in c.get("/api/service-calls/lab", headers=h["fieldro"]).json()["jobs"] if j["ticket"]["docno"] == "SVT26000072"][0]
    assert lab["quote"]["description"] == "החלפת SSD 1TB" and lab["ticket"]["path"] == ["quote", "lab"]

    # ---- «מעבדה»
    card = get("SVT26000073")
    card = c.post("/api/service-calls/tickets/SVT26000073/lab", headers=h["worker"], json={"version": card["version"], "kind": "מחשב נייד",
                  "model": "Lenovo T14", "serial": "SVT-SN-1", "received_items": "מטען", "how_arrived": "הלקוח הביא", "notes": "סיסמה אצל דנה"}).json()
    assert card["state"] == "lab" and card["lab"]["step"] == "received" and card["lab"]["device"]["serial"] == "SVT-SN-1"
    jid = card["lab"]["id"]
    assert card["lab"]["notes"] == "סיסמה אצל דנה"
    assert c.put(f"/api/service-calls/lab/{jid}", headers=h["worker"], json={"notes": "  "}).json()["notes"] is None   # cleared on purpose
    assert c.put(f"/api/service-calls/lab/{jid}", headers=h["worker"], json={"notes": "סיסמה אצל דנה"}).json()["notes"] == "סיסמה אצל דנה"
    assert c.post(f"/api/service-calls/lab/{jid}/step", headers=h["worker"], json={"step": "waiting_parts"}).status_code == 422
    eta = routes.today_il().isoformat()
    assert c.post(f"/api/service-calls/lab/{jid}/step", headers=h["worker"], json={"step": "waiting_parts", "part": "מסך 14", "part_eta": eta}).json()["part"] == "מסך 14"
    assert "הגיע מועד החלק: SVT26000073" in [i["title"] for i in c.get("/api/notifications", headers=h["worker"]).json()["items"]]
    assert any(j["id"] == jid for j in c.get("/api/service-calls/lab", headers=h["fieldro"]).json()["jobs"])
    assert c.get("/api/service-calls/tickets/SVT26000073", headers=h["worker"]).json()["devices"]["linked"][0]["source"] == "portal"   # the device is tied (4b)
    # the intake receipt (5a-2): the device, the date and a QR link — never a contact or a note
    rc = c.get(f"/api/service-calls/lab/{jid}/receipt", headers=h["tech"]).json()
    assert rc["docno"] == "SVT26000073" and rc["device"]["serial"] == "SVT-SN-1" and rc["received_items"] == "מטען"
    assert rc["link"].endswith("/service-calls?t=SVT26000073") and rc["qr"].startswith("data:image/png;base64,")
    assert not ({"contact_name", "contact_phone", "notes", "messages"} & set(rc)) and "דנה" not in str(rc)
    assert c.get(f"/api/service-calls/lab/{jid}/receipt", headers=h["none"]).status_code == 403
    assert c.get("/api/service-calls/lab/999999999/receipt", headers=h["tech"]).status_code == 404
    card = get("SVT26000073")
    r = c.post("/api/service-calls/tickets/SVT26000073/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "solved"})
    assert r.status_code == 422 and "עוד במעבדה" in r.json()["detail"]
    assert c.post(f"/api/service-calls/lab/{jid}/step", headers=h["worker"], json={"step": "returned"}).status_code == 422
    assert c.post(f"/api/service-calls/lab/{jid}/step", headers=h["worker"], json={"step": "returned", "returned_to": "דנה", "return_how": "איסוף"}).json()["step"] == "returned"
    card = get("SVT26000073")
    assert c.post("/api/service-calls/tickets/SVT26000073/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "solved"}).status_code == 200
    # the same serial again → the same device in «ציוד לקוח»
    async def assets():
        from app.models.service_calls import SvcAsset
        async with AsyncSessionLocal() as db:
            return len((await db.execute(select(SvcAsset).where(SvcAsset.serial == "SVT-SN-1"))).scalars().all())
    assert c.portal.call(assets) == 1


# ------------------------------------------------------------------ stage 2b: «מנהל תורן», assigning, the dashboard

def test_routes_one_at_a_time_back_edit_and_quote_pdf(env, monkeypatch, tmp_path):
    """Owner 2026-11-23: a route needs no owner; the Hebrew name of a missing field; one route at a time (from any to any);
    «החזרה לתור»; editing what was typed; «יציאות לשטח» by its permission; an approved quote → the lab, its PDF from Priority."""
    import base64
    from app.routers import service_calls as router
    from app.services.service_calls import files as svc_files, prio_files, routes
    from app.services.priority_sync.port import count
    monkeypatch.setattr(svc_files, "STORE", tmp_path)
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    queued = []
    monkeypatch.setattr(router, "_queue_files", lambda: queued.append(1))
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    for n in ("311", "312", "313"):
        fake.put(f"SVT26000{n}", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now)
    get = lambda d, who="worker": c.get(f"/api/service-calls/tickets/{d}", headers=h[who]).json()

    # nobody took it: the route buttons are there; a missing field is named in Hebrew (also when the key is not sent at all)
    card = get("SVT26000311")
    assert card["state"] == "unassigned" and card["can_route"] is True and card["owner"] is None
    for body in ({"version": card["version"], "address": "הרצל 1"}, {"version": card["version"], "address": "הרצל 1", "what": "  "}):
        r = c.post("/api/service-calls/tickets/SVT26000311/onsite", headers=h["worker"], json=body)
        assert r.status_code == 422 and r.json()["detail"] == "חסר שדה חובה: «מה לעשות במקום»"
    r = c.post("/api/service-calls/tickets/SVT26000311/quote", headers=h["worker"], json={"version": card["version"]})
    assert r.status_code == 422 and r.json()["detail"] == "חסר שדה חובה: «מה מציעים»"
    r = c.post("/api/service-calls/tickets/SVT26000311/onsite", headers=h["worker"], json={"version": card["version"], "address": "x", "what": "y", "duration_min": "abc"})
    assert r.status_code == 422 and "משך משוער" in r.json()["detail"]
    card = c.post("/api/service-calls/tickets/SVT26000311/onsite", headers=h["worker"], json={"version": card["version"], "address": "הרצל 1, חולון",
                  "what": "התקנת מדפסת"}).json()
    assert card["state"] == "onsite" and card["owner"] is None and card["visit"]["status"] == "pool" and card["visit"]["can_edit"] is False
    vid = card["visit"]["id"]
    # someone else's ticket: only its owner or the manager
    c.post("/api/service-calls/tickets/SVT26000312/take", headers=h["other"], json={"version": get("SVT26000312")["version"]})
    card2 = get("SVT26000312")
    assert card2["can_route"] is False
    assert c.post("/api/service-calls/tickets/SVT26000312/lab", headers=h["worker"], json={"version": card2["version"]}).status_code == 403
    assert c.post("/api/service-calls/tickets/SVT26000312/lab", headers=h["lead"], json={"version": card2["version"], "kind": "מדפסת"}).json()["state"] == "lab"

    # editing a visit: «יציאות לשטח» in writing (or its technician / the ticket's owner)
    assert c.put(f"/api/service-calls/visits/{vid}", headers=h["worker"], json={"address": "x", "what": "y"}).status_code == 403
    assert c.put(f"/api/service-calls/visits/{vid}", headers=h["fieldrw"], json={"address": "", "what": "y"}).json()["detail"] == "חסר שדה חובה: «כתובת»"
    v = c.put(f"/api/service-calls/visits/{vid}", headers=h["fieldrw"], json={"address": "ביאליק 5, רמת גן", "what": "התקנת מדפסת", "bring": "כבל USB", "duration_min": "45"}).json()
    assert (v["address"], v["bring"], v["duration_min"]) == ("ביאליק 5, רמת גן", "כבל USB", 45)
    assert "פרטי היציאה עודכנו" in [e["text"] for e in get("SVT26000311")["events"]]

    # one route at a time: onsite → quote → lab → onsite; each board shows the ticket only where it went last
    on_board = lambda kind, who="fieldrw": [x["ticket"]["docno"] for x in c.get(f"/api/service-calls/{kind}", headers=h[who]).json()[{"field": "pool", "quotes": "quotes", "lab": "jobs"}[kind]]]
    assert "SVT26000311" in on_board("field")
    card = c.post("/api/service-calls/tickets/SVT26000311/quote", headers=h["worker"], json={"version": get("SVT26000311")["version"], "description": "מדפסת חדשה"}).json()
    assert card["state"] == "quote" and card["visit"] is None and "SVT26000311" not in on_board("field") and "SVT26000311" in on_board("quotes")
    qid = card["quote"]["id"]
    # owner 2026-11-24: the quotes / the lab — each its own permission (as «יציאות לשטח»), or the ticket is with the person
    for kind in ("quotes", "lab"):
        assert c.get(f"/api/service-calls/{kind}", headers=h["tech"]).status_code == 403
        assert c.get(f"/api/service-calls/{kind}", headers=h["fieldro"]).json()["can_write"] is False
        assert c.get(f"/api/service-calls/{kind}", headers=h["fieldrw"]).json()["can_write"] is True
    assert c.put(f"/api/service-calls/quotes/{qid}", headers=h["worker"], json={"description": "x"}).status_code == 403
    assert c.put(f"/api/service-calls/quotes/{qid}", headers=h["fieldro"], json={"description": "x"}).status_code == 403
    assert card["quote"]["can_edit"] is False and get("SVT26000311", "fieldrw")["quote"]["can_edit"] is True
    q = c.put(f"/api/service-calls/quotes/{qid}", headers=h["fieldrw"], json={"description": "מדפסת HP חדשה", "amount": "1200"}).json()
    assert (q["description"], q["amount"]) == ("מדפסת HP חדשה", 1200.0)
    card = c.post("/api/service-calls/tickets/SVT26000311/lab", headers=h["worker"], json={"version": get("SVT26000311")["version"], "kind": "מדפסת"}).json()
    assert card["state"] == "lab" and card["quote"]["step"] == "cancelled" and "SVT26000311" not in on_board("quotes") and "SVT26000311" in on_board("lab")
    jid = card["lab"]["id"]
    assert c.post(f"/api/service-calls/lab/{jid}/step", headers=h["worker"], json={"step": "diagnosis"}).status_code == 403
    j = c.put(f"/api/service-calls/lab/{jid}", headers=h["fieldrw"], json={"kind": "מדפסת", "model": "HP M404", "complaint": "לא מדפיסה"}).json()
    assert j["device"]["model"] == "HP M404" and j["complaint"] == "לא מדפיסה"
    card = c.post("/api/service-calls/tickets/SVT26000311/onsite", headers=h["worker"], json={"version": get("SVT26000311")["version"], "address": "ביאליק 5", "what": "להחזיר את המדפסת"}).json()
    assert card["state"] == "onsite" and card["lab"]["step"] == "out" and "SVT26000311" not in on_board("lab")
    assert card["route_path"] == ["lab", "onsite"]           # the cancelled visit / quote are not a way it went
    vid = card["visit"]["id"]

    # «החזרה לתור»: the visits need «יציאות לשטח» in writing; nobody's ticket → «ממתינה להקצאה»
    assert c.post("/api/service-calls/routes/back", headers=h["worker"], json={"kind": "onsite", "ids": [vid]}).status_code == 403
    assert c.post("/api/service-calls/routes/back", headers=h["fieldro"], json={"kind": "onsite", "ids": [vid]}).status_code == 403
    r = c.post("/api/service-calls/routes/back", headers=h["fieldrw"], json={"kind": "onsite", "ids": [vid]}).json()
    assert r == {"done": ["SVT26000311"], "skipped": []}
    card = get("SVT26000311")
    assert card["state"] == "unassigned" and card["visit"] is None and "הוחזרה לתור הקריאות" in [e["text"] for e in card["events"]]
    assert c.post("/api/service-calls/routes/back", headers=h["fieldrw"], json={"kind": "onsite", "ids": [vid]}).json()["skipped"][0]["docno"] == "SVT26000311"
    # the lab: back to the queue of its owner — the device «יצא מהמעבדה», the ticket can close
    jid2 = get("SVT26000312", "other")["lab"]["id"]
    assert "רק בהרשאה «מעבדה»" in c.post("/api/service-calls/routes/back", headers=h["worker"], json={"kind": "lab", "ids": [jid2]}).json()["skipped"][0]["why"]
    r = c.post("/api/service-calls/routes/back", headers=h["fieldrw"], json={"kind": "lab", "ids": [jid2]}).json()
    card2 = get("SVT26000312", "other")
    assert r["done"] == ["SVT26000312"] and card2["state"] == "assigned" and card2["owner"] == f"{PREFIX}_other" and card2["lab"]["step"] == "out"

    # a move out of a route (by its owner) ends its visit
    c.post("/api/service-calls/tickets/SVT26000313/take", headers=h["worker"], json={"version": get("SVT26000313")["version"]})
    card = c.post("/api/service-calls/tickets/SVT26000313/onsite", headers=h["worker"], json={"version": get("SVT26000313")["version"], "address": "a", "what": "b"}).json()
    card = c.post("/api/service-calls/tickets/SVT26000313/state", headers=h["worker"], json={"version": card["version"], "state": "in_progress"}).json()
    assert card["state"] == "in_progress" and card["visit"] is None and "היציאה בוטלה — הקריאה עברה למקום אחר" in [e["text"] for e in card["events"]]

    # an approved quote → the lab with its PDF read from Priority (one call), shown in the lab
    card = c.post("/api/service-calls/tickets/SVT26000313/quote", headers=h["worker"], json={"version": card["version"], "description": "מסך"}).json()
    qid = card["quote"]["id"]
    c.post(f"/api/service-calls/quotes/{qid}", headers=h["worker"], json={"step": "sent", "prio_number": "PQ26000777"})
    queued.clear()
    assert c.post(f"/api/service-calls/quotes/{qid}", headers=h["worker"], json={"step": "approved"}).json()["pdf_state"] == "pending" and queued
    pdf = b"%PDF-1.4\n%svt quote\n"
    asked = []
    class Quotes:
        def _request(self, method, path, params=None, **kw):
            asked.append((method, path, params))
            return {"value": [{"CPROFNUM": "PQ26000777", "EXTFILES_SUBFORM": [
                {"EXTFILENUM": 1, "EXTFILEDES": "logo.png", "SUFFIX": "png", "EXTFILENAME": "data:image/png;base64,AAAA"},
                {"EXTFILENUM": 2, "EXTFILEDES": "PQ26000777.pdf", "SUFFIX": "pdf", "EXTFILENAME": "data:application/pdf;base64," + base64.b64encode(pdf).decode()}]}]}
    async def fetch(client):
        async with AsyncSessionLocal() as db:
            return await prio_files.fetch_quote_pdfs(db, client, count)
    assert c.portal.call(fetch, Quotes()) == {"ready": 1}
    assert [(m, p, prm["$filter"]) for m, p, prm in asked] == [("GET", "CPROF", "CPROFNUM eq 'PQ26000777'")]
    card = get("SVT26000313")
    assert card["state"] == "lab" and card["lab"]["quote"]["pdf_state"] == "ready"
    f = card["lab"]["quote"]["files"][0]
    assert f["name"] == "PQ26000777.pdf" and c.get(f"/api/service-calls/files/{f['id']}", headers=h["tech"]).content == pdf
    # no PDF in Priority: said so — attached by hand
    c.post(f"/api/service-calls/quotes/{qid}/prio-pdf", headers=h["worker"])
    class NoPdf:
        def _request(self, *a, **kw):
            return {"value": [{"CPROFNUM": "PQ26000777", "EXTFILES_SUBFORM": []}]}
    assert c.portal.call(fetch, NoPdf()) == {"none": 1}
    assert "אין PDF" in get("SVT26000313")["lab"]["quote"]["pdf_error"]
    # Priority closes the quotes screen to the API (owner's PQ260001, 2026-11-24): said in Hebrew, and no more calls for a day
    c.post(f"/api/service-calls/quotes/{qid}/prio-pdf", headers=h["worker"])
    class Closed:
        def _request(self, *a, **kw):
            raise RuntimeError("HTTP 400: לא ניתן להפעיל API למסך זה.")
    assert c.portal.call(fetch, Closed()) == {"unavailable": 1}
    q = get("SVT26000313")["lab"]["quote"]
    assert q["pdf_error"] == prio_files.CPROF_BLOCKED and q["pdf_blocked"] is True
    r = c.post(f"/api/service-calls/quotes/{qid}/prio-pdf", headers=h["worker"])
    assert r.status_code == 409 and r.json()["detail"] == prio_files.CPROF_BLOCKED
    async def unblock():
        from app.models.service_calls import SvcQuote
        async with AsyncSessionLocal() as db:
            (await db.get(SvcQuote, qid)).pdf_at = datetime.now(timezone.utc) - timedelta(days=2)
            await db.commit()
    # an approval meanwhile does not ask Priority (no call, no task)
    card = c.post("/api/service-calls/tickets/SVT26000311/quote", headers=h["fieldrw"], json={"version": get("SVT26000311")["version"], "description": "טונר"}).json()
    qid2 = card["quote"]["id"]
    c.post(f"/api/service-calls/quotes/{qid2}", headers=h["fieldrw"], json={"step": "sent", "prio_number": "PQ26000778"})
    queued.clear()
    q2 = c.post(f"/api/service-calls/quotes/{qid2}", headers=h["fieldrw"], json={"step": "approved"}).json()
    assert q2["pdf_state"] == "unavailable" and q2["pdf_error"] == prio_files.CPROF_BLOCKED and not queued
    c.portal.call(unblock)
    assert get("SVT26000313")["lab"]["quote"]["pdf_blocked"] is False
    # Priority's raw refusal kept before 2026-11-24 («failed», «HTTP 400: …») — also read as the closed screen
    async def raw():
        from app.models.service_calls import SvcQuote
        async with AsyncSessionLocal() as db:
            q = await db.get(SvcQuote, qid)
            q.pdf_state, q.pdf_error, q.pdf_at = "failed", "HTTP 400: לא ניתן להפעיל API למסך זה.", datetime.now(timezone.utc)
            await db.commit()
    c.portal.call(raw)
    q = get("SVT26000313")["lab"]["quote"]
    assert q["pdf_blocked"] is True and q["pdf_error"] == prio_files.CPROF_BLOCKED
    c.portal.call(unblock)


def test_lab_delivery_and_every_stage(env, monkeypatch):
    """Owner 2026-11-24: «החזרה ללקוח» from the lab → «יציאות לשטח» (a visit «החזרת מכשיר»), the technician closes the ticket when it is
    delivered (his summary) and the device «הוחזר ללקוח» — also when the ticket is closed from its card; every stage to every stage:
    who writes on the board the ticket is on moves it, a planned visit back to the waiting ones, a lab job to any step, a quote back."""
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    monkeypatch.setattr(router, "_queue_files", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    for n in ("321", "322", "323"):
        fake.put(f"SVT26000{n}", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now)
    get = lambda d, who="fieldrw": c.get(f"/api/service-calls/tickets/{d}", headers=h[who]).json()
    texts = lambda d: [e["text"] for e in get(d)["events"]]

    # the device in the lab of someone else's ticket; the lab writer moves it to any step, also back
    c.post("/api/service-calls/tickets/SVT26000321/take", headers=h["other"], json={"version": get("SVT26000321")["version"]})
    card = c.post("/api/service-calls/tickets/SVT26000321/lab", headers=h["other"], json={"version": get("SVT26000321")["version"], "kind": "מחשב נייד",
                  "model": "Dell 5420", "serial": "SVT-321", "received_items": "מטען"}).json()
    jid = card["lab"]["id"]
    for step in ("external", "ready", "received", "ready"):
        assert c.post(f"/api/service-calls/lab/{jid}/step", headers=h["fieldrw"], json={"step": step}).json()["step"] == step
    assert c.post(f"/api/service-calls/lab/{jid}/step", headers=h["fieldrw"], json={"step": "repair"}).status_code == 422   # gone 2026-11-25
    # who writes on the lab board sends it on (the ticket is not theirs); others — no
    assert get("SVT26000321")["can_route"] is True and get("SVT26000321", "fieldro")["can_route"] is False
    assert c.post("/api/service-calls/tickets/SVT26000321/quote", headers=h["worker"], json={"version": get("SVT26000321")["version"], "description": "x"}).status_code == 403
    # «החזרה ללקוח…»: a visit that takes the device back, the job «יצא מהמעבדה»
    card = c.post("/api/service-calls/tickets/SVT26000321/onsite", headers=h["fieldrw"], json={"version": get("SVT26000321")["version"],
                  "address": "הרצל 1, חולון", "what": "להחזיר ללקוח את המכשיר מהמעבדה"}).json()
    v = card["visit"]
    assert card["state"] == "onsite" and card["owner"] == f"{PREFIX}_other" and v["delivery"] is True and v["status"] == "pool"
    assert "SVT-321" in v["bring"] and "מטען" in v["bring"] and card["lab"]["step"] == "out" and card["lab"]["return_how"] == "בביקור"
    pool = c.get("/api/service-calls/field", headers=h["fieldrw"]).json()["pool"]
    assert [x["delivery"] for x in pool if x["ticket"]["docno"] == "SVT26000321"] == [True]
    assert [x["ticket"]["version"] for x in pool if x["ticket"]["docno"] == "SVT26000321"] == [card["version"]]
    # planned, then back to the waiting ones («יציאות לשטח» in writing), planned again
    day = c.get("/api/service-calls/field", headers=h["fieldrw"]).json()["day"]
    plan = lambda: c.post("/api/service-calls/field/plan", headers=h["fieldrw"], json={"day": day, "user_id": env.users["worker"], "visit_ids": [v["id"]]})
    assert plan().json() == {"planned": 1}
    assert c.post(f"/api/service-calls/visits/{v['id']}/unplan", headers=h["fieldro"]).status_code == 403
    u = c.post(f"/api/service-calls/visits/{v['id']}/unplan", headers=h["fieldrw"]).json()
    assert (u["status"], u["technician"], u["trip_date"]) == ("pool", None, None) and "התכנון בוטל — הביקור חזר לממתינות" in texts("SVT26000321")
    assert c.post(f"/api/service-calls/visits/{v['id']}/unplan", headers=h["fieldrw"]).status_code == 409
    assert plan().json() == {"planned": 1}
    mine = c.get("/api/service-calls/field/my", headers=h["worker"]).json()["visits"]
    assert [x["delivery"] for x in mine if x["id"] == v["id"]] == [True]
    # delivered: the technician closes the ticket with his summary; the device «הוחזר ללקוח»
    r = c.post(f"/api/service-calls/visits/{v['id']}/outcome", headers=h["worker"], json={"outcome": "solved", "note": "המכשיר נמסר ללקוח. הוסבר על הגיבוי"}).json()
    assert r["outcome_note"] == "המכשיר נמסר ללקוח. הוסבר על הגיבוי"
    card = get("SVT26000321")
    assert card["state"] == "closed" and card["close_code"] == "solved" and card["lab"]["step"] == "returned" and card["lab"]["returned_at"]
    assert "המכשיר נמסר ללקוח" in texts("SVT26000321")

    # closed from the card at the customer: the planned visit counts as done, the device as delivered
    c.post("/api/service-calls/tickets/SVT26000322/take", headers=h["worker"], json={"version": get("SVT26000322")["version"]})
    c.post("/api/service-calls/tickets/SVT26000322/lab", headers=h["worker"], json={"version": get("SVT26000322")["version"], "serial": "SVT-322"})
    card = c.post("/api/service-calls/tickets/SVT26000322/onsite", headers=h["worker"], json={"version": get("SVT26000322")["version"], "address": "a", "what": "b"}).json()
    c.post("/api/service-calls/field/plan", headers=h["fieldrw"], json={"day": day, "user_id": env.users["worker"], "visit_ids": [card["visit"]["id"]]})
    card = c.post("/api/service-calls/tickets/SVT26000322/state", headers=h["worker"], json={"version": get("SVT26000322")["version"], "state": "closed", "close_code": "solved"}).json()
    assert card["state"] == "closed" and card["visit"]["status"] == "done" and card["visit"]["outcome"] == "solved" and card["lab"]["step"] == "returned"

    # every stage to every stage from the boards: quote → lab → quote → onsite → the queue, by who writes on those boards
    c.post("/api/service-calls/tickets/SVT26000323/take", headers=h["worker"], json={"version": get("SVT26000323")["version"]})
    card = c.post("/api/service-calls/tickets/SVT26000323/quote", headers=h["worker"], json={"version": get("SVT26000323")["version"], "description": "מסך"}).json()
    qid = card["quote"]["id"]
    # a quote back to «להכנה»
    c.post(f"/api/service-calls/quotes/{qid}", headers=h["fieldrw"], json={"step": "sent", "prio_number": "PQ26000999"})
    q = c.post(f"/api/service-calls/quotes/{qid}", headers=h["fieldrw"], json={"step": "prepare"}).json()
    assert q["step"] == "prepare" and q["prio_number"] == "PQ26000999"
    assert c.post("/api/service-calls/tickets/SVT26000323/lab", headers=h["fieldro"], json={"version": get("SVT26000323")["version"]}).status_code == 403
    card = c.post("/api/service-calls/tickets/SVT26000323/lab", headers=h["fieldrw"], json={"version": get("SVT26000323")["version"], "kind": "מסך"}).json()
    assert card["state"] == "lab" and card["owner"] == f"{PREFIX}_worker"
    card = c.post("/api/service-calls/tickets/SVT26000323/quote", headers=h["fieldrw"], json={"version": card["version"], "description": "מסך חדש"}).json()
    assert card["state"] == "quote" and card["lab"]["step"] == "received"          # the device waits in the lab for the answer
    card = c.post("/api/service-calls/tickets/SVT26000323/onsite", headers=h["fieldrw"], json={"version": card["version"], "address": "a", "what": "b"}).json()
    assert card["state"] == "onsite" and card["visit"]["delivery"] is False and card["quote"]["step"] == "cancelled"
    r = c.post("/api/service-calls/routes/back", headers=h["fieldrw"], json={"kind": "onsite", "ids": [card["visit"]["id"]]}).json()
    assert r["done"] == ["SVT26000323"] and get("SVT26000323")["state"] == "assigned"


def test_duty_assign_and_dashboard(env, monkeypatch):
    from app.models.service_calls import SvcDuty
    from app.routers import service_calls as router
    from app.services.service_calls import routes
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    today, tomorrow = routes.today_il(), routes.today_il() + timedelta(days=1)

    async def stash():
        async with AsyncSessionLocal() as db:
            rows = {r.day: (r.user_id, r.set_by) for r in (await db.execute(select(SvcDuty).where(SvcDuty.day.in_((today, tomorrow))))).scalars().all()}
            await db.execute(delete(SvcDuty).where(SvcDuty.day.in_((today, tomorrow))))
            await db.commit()
            return rows

    async def restore(rows):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(SvcDuty).where(SvcDuty.day.in_((today, tomorrow))))
            for d, (uid, by) in rows.items():
                db.add(SvcDuty(day=d, user_id=uid, set_by=by))
            await db.commit()
    saved = c.portal.call(stash)
    try:
        now = datetime.now(timezone.utc)
        fake = FakeClient()
        fake.put("SVT26000081", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), TECHNICIANLOGIN="מעבדה")
        c.portal.call(_run, "full", fake, now)
        c.put(f"/api/service-calls/technicians/{env.users['other']}", headers=h["admin"], json={"priority_login": "svto"})
        card = c.get("/api/service-calls/tickets/SVT26000081", headers=h["worker"]).json()
        # not a manager yet
        assert not card["can_assign"]
        assert c.post("/api/service-calls/tickets/SVT26000081/assign", headers=h["worker"], json={"version": card["version"], "user_id": env.users["other"]}).status_code == 403
        # «אני מנהל/ת תורן/ית היום» — only oneself, only today
        assert c.put("/api/service-calls/duty", headers=h["worker"], json={"user_id": env.users["other"]}).status_code == 403
        assert c.put("/api/service-calls/duty", headers=h["worker"], json={"user_id": env.users["worker"], "day": tomorrow.isoformat()}).status_code == 403
        d = c.put("/api/service-calls/duty", headers=h["worker"], json={"user_id": env.users["worker"]}).json()
        assert d["is_manager"] and d["days"][0]["name"] == f"{PREFIX}_worker"
        # the manager of the day assigns to anyone (Priority: the receiver's login), with the version check
        card = c.get("/api/service-calls/tickets/SVT26000081", headers=h["worker"]).json()
        assert card["can_assign"]
        assert c.post("/api/service-calls/tickets/SVT26000081/assign", headers=h["worker"], json={"version": card["version"] - 1, "user_id": env.users["other"]}).status_code == 409
        card = c.post("/api/service-calls/tickets/SVT26000081/assign", headers=h["worker"], json={"version": card["version"], "user_id": env.users["other"], "note": "דחוף"}).json()
        assert card["owner"] == f"{PREFIX}_other" and card["state"] == "assigned"
        assert card["outbox"][0]["payload"] == {"CALLTYPECODE": "בטיפול", "TECHNICIANLOGIN": "svto"}      # one write; Priority's rules set the status
        assert card["events"][0]["text"] == "שובצה ע״י המנהל"
        # owner 2026-11-22: the note is an internal note of the ticket (it was only in the timeline's small print) …
        note = next(m for m in card["messages"] if m["kind"] == "internal")
        assert note["text"] == f"שיבוץ ל-{PREFIX}_other: דחוף" and note["mine"] is True
        assert c.get("/api/service-calls/tickets/SVT26000081", headers=h["other"]).json()["messages"][0]["mine"] is False
        # … and the receiver gets the pop-up (and the bell) — not the manager who assigned
        pop = c.get("/api/service-calls/assigned/mine", headers=h["other"]).json()["items"]
        assert [(x["docno"], x["note"], x["by"]) for x in pop] == [("SVT26000081", "דחוף", f"{PREFIX}_worker")]
        assert c.get("/api/service-calls/assigned/mine", headers=h["worker"]).json()["items"] == []
        bell_other = c.get("/api/notifications", headers=h["other"]).json()["items"]
        assert any(i["title"] == "שובצה אליך קריאה: SVT26000081" and "הערה: דחוף" in i["text"] for i in bell_other)
        # «הקריאות שלי»: the tabs count only my tickets
        mine = c.get("/api/service-calls/tickets", headers=h["other"], params={"mine": True}).json()
        assert mine["by_state"].get("assigned", 0) >= 1 and "unassigned" not in mine["by_state"], mine["by_state"]
        # «שיבוץ וניהול» sets another day's manager; the self switch off stops self-claims
        assert c.put("/api/service-calls/duty", headers=h["lead"], json={"user_id": env.users["other"], "day": tomorrow.isoformat()}).status_code == 200
        c.put("/api/service-calls/settings", headers=h["admin"], json={"duty_self": False})
        assert c.put("/api/service-calls/duty", headers=h["other"], json={"user_id": env.users["other"]}).status_code == 403
        # the dashboard
        dash = c.get("/api/service-calls/dashboard", headers=h["tech"]).json()
        assert set(dash["tiles"]) >= {"open", "unassigned", "vip_unassigned", "in_progress", "replied", "lab", "quotes_open", "writes_failed"}
        assert dash["duty"]["name"] == f"{PREFIX}_worker" and not dash["is_manager"]
        assert any(t["name"] == f"{PREFIX}_other" and t["open"] >= 1 for t in dash["technicians"]), dash["technicians"]
        # the bell of the manager of the day: tickets nobody took for an hour
        fake.put("SVT26000082", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), TECHNICIANLOGIN="מעבדה")
        c.portal.call(_run, "full", fake, now + timedelta(minutes=1))
        items = [i for i in c.get("/api/notifications", headers=h["worker"]).json()["items"] if i["kind"] == "service_calls"]
        assert any("בלי מטפל יותר מ-60 דקות" in i["title"] for i in items)
        assert not any("בלי מטפל יותר מ" in i["title"] for i in c.get("/api/notifications", headers=h["lead"]).json()["items"])  # a manager is set
        assert any(x["why"] in ("בלי מטפל", "VIP בלי מטפל") and x["docno"] == "SVT26000082" for x in c.get("/api/service-calls/dashboard", headers=h["tech"]).json()["decide"])
        assert c.delete("/api/service-calls/duty", headers=h["other"]).status_code == 403
        assert c.delete("/api/service-calls/duty", headers=h["worker"]).status_code == 200
    finally:
        c.portal.call(restore, saved)



# ------------------------------------------------------------------ stage 2c: templates, tasks, «היום שלי»

def test_templates_tasks_my_day(env, monkeypatch):
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000091", STARTDATE=_t(now), STATUSDATE=_t(now), TECHNICIANLOGIN="מעבדה", NAME="דנה כהן", DETAILS="מדפסת")
    c.portal.call(_run, "full", fake, now)
    # templates: settings write only, known placeholders only
    body = {"title": "SVT שלום", "body": "שלום {contact}, לגבי קריאה {docno} ({details}) — {technician}"}
    assert c.post("/api/service-calls/templates", headers=h["worker"], json=body).status_code == 403
    assert c.post("/api/service-calls/templates", headers=h["admin"], json={**body, "body": "שלום {nope}"}).status_code == 422
    lst = c.post("/api/service-calls/templates", headers=h["admin"], json=body).json()
    assert any(t["title"] == "SVT שלום" for t in lst["templates"]) and "contact" in lst["vars"]
    card = c.get("/api/service-calls/tickets/SVT26000091", headers=h["worker"]).json()
    tp = [t for t in card["templates"] if t["title"] == "SVT שלום"][0]
    assert tp["text"] == f"שלום דנה כהן, לגבי קריאה SVT26000091 (מדפסת) — {PREFIX}_worker"
    # tasks: a required open one blocks «נסגרה»
    card = c.post("/api/service-calls/tickets/SVT26000091/take", headers=h["worker"], json={"version": card["version"]}).json()
    assert c.post("/api/service-calls/tickets/SVT26000091/tasks", headers=h["worker"], json={"title": " "}).status_code == 422
    card = c.post("/api/service-calls/tickets/SVT26000091/tasks", headers=h["worker"], json={"title": "להזמין טונר", "required": True,
                  "assignee_id": env.users["other"], "due_at": (now - timedelta(minutes=5)).isoformat()}).json()
    task = card["tasks"][0]
    assert task["title"] == "להזמין טונר" and task["required"] and task["assignee"] == f"{PREFIX}_other" and task["late"]
    assert any(i["title"] == "משימה: להזמין טונר" for i in c.get("/api/notifications", headers=h["other"]).json()["items"])
    r = c.post("/api/service-calls/tickets/SVT26000091/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "solved"})
    assert r.status_code == 422 and "משימת חובה" in r.json()["detail"]
    # «היום שלי» of the assignee
    md = c.get("/api/service-calls/my-day", headers=h["other"]).json()
    assert any(k["title"] == "להזמין טונר" and k["late"] for k in md["tasks"]) and "total_min" in md
    card = c.post(f"/api/service-calls/tasks/{task['id']}/done", headers=h["other"], json={"done": True}).json()
    assert card["tasks"][0]["done_by"] == f"{PREFIX}_other"
    assert not any(i["title"] == "משימה: להזמין טונר" for i in c.get("/api/notifications", headers=h["other"]).json()["items"])
    assert c.post("/api/service-calls/tickets/SVT26000091/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "solved"}).status_code == 200
    # delete: the creator, the assignee or a manager — not anyone
    card = c.post("/api/service-calls/tickets/SVT26000091/tasks", headers=h["worker"], json={"title": "עוד"}).json()
    kid = [k for k in card["tasks"] if k["title"] == "עוד"][0]["id"]
    assert c.delete(f"/api/service-calls/tasks/{kid}", headers=h["other"]).status_code == 403
    assert c.delete(f"/api/service-calls/tasks/{kid}", headers=h["worker"]).status_code == 200
    md = c.get("/api/service-calls/my-day", headers=h["worker"]).json()
    assert all(t["docno"] != "SVT26000091" for t in md["tickets"])          # closed — not in my open tickets



# ------------------------------------------------------------------ stage 2d: presence, the TV screen

def test_presence_and_tv(env, monkeypatch):
    from app.models.service_calls import SvcDuty, SvcPresence
    from app.services.service_calls import presence, routes
    c, h, u = env.client, env.h, env.users
    today = routes.today_il()

    async def stash():
        async with AsyncSessionLocal() as db:
            row = await db.get(SvcDuty, today)
            saved = (row.user_id, row.set_by) if row else None
            await db.execute(delete(SvcDuty).where(SvcDuty.day == today))
            await db.commit()
            return saved

    async def restore(saved):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(SvcDuty).where(SvcDuty.day == today))
            if saved:
                db.add(SvcDuty(day=today, user_id=saved[0], set_by=saved[1]))
            await db.commit()
    saved = c.portal.call(stash)
    try:
        me = c.post("/api/service-calls/presence/heartbeat", headers=h["worker"]).json()
        assert me["connection"] == "online" and not me["on_shift"] and me["status_label"] == "לא התחיל/ה יום"
        assert c.put("/api/service-calls/presence/me", headers=h["worker"], json={"place": "office"}).status_code == 409
        assert c.put("/api/service-calls/presence/me", headers=h["tech"], json={"shift": "start"}).status_code == 403     # read only
        me = c.put("/api/service-calls/presence/me", headers=h["worker"], json={"shift": "start"}).json()
        assert me["on_shift"] and me["status"] == "available"
        assert c.put("/api/service-calls/presence/me", headers=h["worker"], json={"shift": "start"}).status_code == 409   # one shift
        me = c.put("/api/service-calls/presence/me", headers=h["worker"], json={"place": "field", "status": "break"}).json()
        assert me["place_label"] == "שטח" and me["status_label"] == "בהפסקה"
        assert c.put("/api/service-calls/presence/me", headers=h["worker"], json={"status": "nope"}).status_code == 422
        # someone else's presence: only a manager, only with a reason
        assert c.put(f"/api/service-calls/presence/{u['worker']}", headers=h["other"], json={"status": "available", "reason": "x"}).status_code == 403
        assert c.put(f"/api/service-calls/presence/{u['worker']}", headers=h["lead"], json={"status": "unavailable"}).status_code == 422
        fixed = c.put(f"/api/service-calls/presence/{u['worker']}", headers=h["lead"], json={"status": "unavailable", "reason": "חולה"}).json()
        assert fixed["status"] == "unavailable"
        hist = c.get(f"/api/service-calls/presence/{u['worker']}/history", headers=h["worker"]).json()["events"]
        assert [e["kind"] for e in hist] == ["shift_start", "status", "place", "status"]
        assert hist[-1]["source"] == "manager" and hist[-1]["reason"] == "חולה" and hist[-1]["by"] == f"{PREFIX}_lead" and hist[-1]["after"] == "לא זמין"
        assert c.get(f"/api/service-calls/presence/{u['worker']}/history", headers=h["other"]).status_code == 403
        # «הגעתי» → «אצל לקוח» (the day starts by itself); a forgotten one reminds the technician and the manager
        async def arrive_other():
            async with AsyncSessionLocal() as db:
                who = await db.get(User, uuid_of(u["other"]))
                await presence.at_customer(db, who)
                await db.commit()
                p = await db.get(SvcPresence, who.id)
                p.status_since = datetime.now(timezone.utc) - timedelta(hours=4)
                await db.commit()
        c.portal.call(arrive_other)
        team = c.get("/api/service-calls/presence", headers=h["tech"]).json()
        oth = [x for x in team["team"] if x["user_id"] == u["other"]][0]
        assert oth["status"] == "onsite" and oth["place"] == "field" and oth["onsite_long"] and oth["on_shift"]
        assert any(i["title"].startswith("עדיין «אצל לקוח»") for i in c.get("/api/notifications", headers=h["other"]).json()["items"])
        assert any("«אצל לקוח» כבר" in i["title"] for i in c.get("/api/notifications", headers=h["lead"]).json()["items"])   # no manager today → «שיבוץ וניהול»
        assert not any("«אצל לקוח» כבר" in i["title"] for i in c.get("/api/notifications", headers=h["worker"]).json()["items"])
        back = c.put("/api/service-calls/presence/me", headers=h["other"], json={"status": "available"}).json()
        assert back["status"] == "available" and not back["onsite_long"]
        # «סיום יום»
        me = c.put("/api/service-calls/presence/me", headers=h["worker"], json={"status": "done"}).json()
        assert not me["on_shift"] and me["status"] == "done"
        assert c.put("/api/service-calls/presence/me", headers=h["worker"], json={"shift": "end"}).status_code == 409
        # the dashboard shows the team
        dash = c.get("/api/service-calls/dashboard", headers=h["tech"]).json()
        assert any(p["user_id"] == u["other"] and p["status"] == "available" for p in dash["presence"])
        # «מסך טלוויזיה»: its own permission, nothing else; no contact data in the queue
        assert c.get("/api/service-calls/tv", headers=h["none"]).status_code == 403
        assert c.get("/api/service-calls/tickets", headers=h["tv"]).status_code == 403
        assert c.post("/api/service-calls/presence/heartbeat", headers=h["tv"]).status_code == 403
        now = datetime.now(timezone.utc)
        fake = FakeClient()
        fake.put("SVT26000095", STARTDATE=_t(now - timedelta(minutes=20)), STATUSDATE=_t(now), TECHNICIANLOGIN="מעבדה", NAME="דנה כהן",
                 PHONENUM="050-1234567", DETAILS="מדפסת")
        c.portal.call(_run, "full", fake, now)
        tv = c.get("/api/service-calls/tv", headers=h["tv"]).json()
        assert {"open", "unassigned", "in_progress"} <= set(tv["tiles"])
        row = [q for q in tv["queue"] if q["docno"] == "SVT26000095"][0]
        assert set(row) == {"docno", "company", "details", "vip", "age_min"} and row["age_min"] >= 19
        assert "דנה כהן" not in str(row) and "050" not in str(row)
        assert any(t["name"] == f"{PREFIX}_other" and t["status_label"] == "זמין למענה" for t in tv["team"])
        assert c.get("/api/service-calls/tv", headers=h["worker"]).status_code == 200
    finally:
        c.portal.call(restore, saved)


# ------------------------------------------------------------------ stage 2e: hand-over with acceptance, saved views, mass actions

def test_transfers_views_bulk(env, monkeypatch):
    from app.models.service_calls import SvcDuty, SvcTransfer, SvcView
    from app.routers import service_calls as router
    from app.services.service_calls import routes
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h, u = env.client, env.h, env.users
    today = routes.today_il()

    async def stash():
        async with AsyncSessionLocal() as db:
            row = await db.get(SvcDuty, today)
            saved = (row.user_id, row.set_by) if row else None
            await db.execute(delete(SvcDuty).where(SvcDuty.day == today))
            await db.commit()
            return saved

    async def restore(saved):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(SvcDuty).where(SvcDuty.day == today))
            if saved:
                db.add(SvcDuty(day=today, user_id=saved[0], set_by=saved[1]))
            await db.execute(delete(SvcView).where(SvcView.name.like("SVT%")))
            await db.commit()
    saved = c.portal.call(stash)
    try:
        now = datetime.now(timezone.utc)
        fake = FakeClient()
        for n in ("SVT26000101", "SVT26000102", "SVT26000103", "SVT26000104"):
            fake.put(n, STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now), TECHNICIANLOGIN="מעבדה")
        c.portal.call(_run, "full", fake, now)
        c.put(f"/api/service-calls/technicians/{u['other']}", headers=h["admin"], json={"priority_login": "svto"})
        get = lambda d, who="worker": c.get(f"/api/service-calls/tickets/{d}", headers=h[who]).json()
        for d in ("SVT26000101", "SVT26000102", "SVT26000103"):
            c.post(f"/api/service-calls/tickets/{d}/take", headers=h["worker"], json={"version": get(d)["version"]})
        # offer: a reason is required; one waiting hand-over per ticket
        card = get("SVT26000101")
        assert c.post("/api/service-calls/tickets/SVT26000101/transfer", headers=h["worker"], json={"version": card["version"], "user_id": u["other"]}).status_code == 422
        card = c.post("/api/service-calls/tickets/SVT26000101/transfer", headers=h["worker"], json={
            "version": card["version"], "user_id": u["other"], "reason": "לא בתחום שלי", "checked": "הרשת תקינה", "next_step": "לבדוק את המדפסת"}).json()
        tr = card["transfer"]
        assert tr["checked"] == "הרשת תקינה" and tr["next_step"] == "לבדוק את המדפסת" and tr["can_cancel"] and not tr["can_accept"]
        assert c.post("/api/service-calls/tickets/SVT26000101/transfer", headers=h["worker"], json={"version": card["version"], "user_id": u["lead"], "reason": "x"}).status_code == 409
        assert get("SVT26000101", "other")["transfer"]["can_accept"]
        assert any(i["title"] == "הועברה אליך קריאה — לקבל? SVT26000101" for i in c.get("/api/notifications", headers=h["other"]).json()["items"])
        assert any(x["docno"] == "SVT26000101" for x in c.get("/api/service-calls/my-day", headers=h["other"]).json()["transfers"])
        # only the receiver accepts / declines; a decline needs an answer and reaches the sender
        assert c.post(f"/api/service-calls/transfers/{tr['id']}/accept", headers=h["worker"]).status_code == 403
        assert c.post(f"/api/service-calls/transfers/{tr['id']}/decline", headers=h["other"], json={}).status_code == 422
        card = c.post(f"/api/service-calls/transfers/{tr['id']}/decline", headers=h["other"], json={"answer": "אני בחופש מחר"}).json()
        assert card["transfer"] is None and card["owner"] == f"{PREFIX}_worker" and "ההעברה נדחתה" in [e["text"] for e in card["events"]]
        assert any(i["title"] == "ההעברה נדחתה: SVT26000101" and "אני בחופש מחר" in i["text"] for i in c.get("/api/notifications", headers=h["worker"]).json()["items"])
        # cancel: the sender or a manager, not someone else
        card = c.post("/api/service-calls/tickets/SVT26000101/transfer", headers=h["worker"], json={"version": get("SVT26000101")["version"], "user_id": u["other"], "reason": "שוב"}).json()
        assert c.post(f"/api/service-calls/transfers/{card['transfer']['id']}/cancel", headers=h["other"]).status_code == 403
        assert c.post(f"/api/service-calls/transfers/{card['transfer']['id']}/cancel", headers=h["lead"]).json()["transfer"] is None
        # not accepted for `transfer_accept_min` → the manager (no manager today → «שיבוץ וניהול»)
        card = c.post("/api/service-calls/tickets/SVT26000101/transfer", headers=h["worker"], json={"version": get("SVT26000101")["version"], "user_id": u["other"], "reason": "שוב"}).json()

        async def age(tid):
            async with AsyncSessionLocal() as db:
                (await db.get(SvcTransfer, tid)).created_at = datetime.now(timezone.utc) - timedelta(hours=1)
                await db.commit()
        c.portal.call(age, card["transfer"]["id"])
        assert any(i["title"] == "העברה לא התקבלה 30+ דקות: SVT26000101" for i in c.get("/api/notifications", headers=h["lead"]).json()["items"])
        assert not any("העברה לא התקבלה" in i["title"] for i in c.get("/api/notifications", headers=h["worker"]).json()["items"])
        # «שחרור» cancels the waiting hand-over; an old offer can't be accepted any more
        old = card["transfer"]["id"]
        c.post("/api/service-calls/tickets/SVT26000101/release", headers=h["worker"], json={"version": get("SVT26000101")["version"]})
        assert c.post(f"/api/service-calls/transfers/{old}/accept", headers=h["other"]).status_code == 409
        # the ticket changed outside the portal (closed in Priority) — accepting is refused and the offer is cancelled
        card = c.post("/api/service-calls/tickets/SVT26000103/transfer", headers=h["worker"], json={"version": get("SVT26000103")["version"], "user_id": u["other"], "reason": "x"}).json()

        async def close_in_priority(on):
            async with AsyncSessionLocal() as db:
                t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000103"))).scalars().first()
                t.prio_active = on
                await db.commit()
        c.portal.call(close_in_priority, False)
        r = c.post(f"/api/service-calls/transfers/{card['transfer']['id']}/accept", headers=h["other"])
        assert r.status_code == 409 and "השתנתה" in r.json()["detail"]
        c.portal.call(close_in_priority, True)
        assert get("SVT26000103")["transfer"] is None and get("SVT26000103")["owner"] == f"{PREFIX}_worker"
        # saved views: own, shared only with «שיבוץ וניהול» / settings, unknown filters dropped
        v = c.post("/api/service-calls/views", headers=h["worker"], json={"name": "SVT שלי", "query": {"mine": True, "state": "assigned", "hack": "x", "q": " מדפסת "}}).json()
        mine = [x for x in v["views"] if x["name"] == "SVT שלי"][0]
        assert mine["query"] == {"mine": True, "state": "assigned", "q": "מדפסת", "active": True} and mine["can_delete"] and not v["can_share"]
        assert c.post("/api/service-calls/views", headers=h["worker"], json={"name": "SVT כולם", "query": {}, "shared": True}).status_code == 403
        v = c.post("/api/service-calls/views", headers=h["lead"], json={"name": "SVT כולם", "query": {"vip": True}, "shared": True}).json()
        shared = [x for x in v["views"] if x["name"] == "SVT כולם"][0]
        seen = c.get("/api/service-calls/views", headers=h["worker"]).json()["views"]
        assert any(x["name"] == "SVT כולם" and not x["can_delete"] for x in seen) and not any(x["name"] == "SVT שלי" for x in c.get("/api/service-calls/views", headers=h["other"]).json()["views"])
        assert c.delete(f"/api/service-calls/views/{shared['id']}", headers=h["worker"]).status_code == 403
        assert c.delete(f"/api/service-calls/views/{mine['id']}", headers=h["worker"]).status_code == 200
        # mass actions: «שיבוץ ל…» only a manager, preview first, a result per ticket
        body = {"action": "assign", "docnos": ["SVT26000102", "SVT26000104", "SVT26000999"], "user_id": u["other"]}
        assert c.post("/api/service-calls/bulk", headers=h["worker"], json=body).status_code == 403
        pv = c.post("/api/service-calls/bulk", headers=h["lead"], json=body).json()
        assert pv["dry_run"] and [r["ok"] for r in pv["rows"]] == [True, True, False] and pv["rows"][0]["text"] == f"תשובץ ל-{PREFIX}_other (עכשיו אצל {PREFIX}_worker)"
        assert get("SVT26000102")["owner"] == f"{PREFIX}_worker"                      # the preview changed nothing
        res = c.post("/api/service-calls/bulk", headers=h["lead"], json={**body, "dry_run": False}).json()
        assert res["ok"] == 2 and res["skipped"] == 1 and get("SVT26000104")["owner"] == f"{PREFIX}_other" and get("SVT26000102")["owner"] == f"{PREFIX}_other"
        # «שחרור» in bulk: only my own tickets
        res = c.post("/api/service-calls/bulk", headers=h["worker"], json={"action": "release", "docnos": ["SVT26000102", "SVT26000103"], "dry_run": False}).json()
        assert [(r["docno"], r["ok"], r["text"]) for r in res["rows"]] == [("SVT26000102", False, "לא אצלך"), ("SVT26000103", True, "בוצע")]
        assert get("SVT26000103")["state"] == "unassigned"
        assert c.post("/api/service-calls/bulk", headers=h["worker"], json={"action": "nope", "docnos": ["SVT26000103"]}).status_code == 422
    finally:
        c.portal.call(restore, saved)



# ------------------------------------------------------------------ stage 2f: checklists, «נהלי עבודה», «פעולות מוכנות»

def test_checklists_procedures_actions(env, monkeypatch):
    from app.models.service_calls import SvcMessage
    from app.models.work_procedure import WorkProcedure
    from app.routers import service_calls as router
    from app.services.service_calls import kits
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h, u = env.client, env.h, env.users
    assert kits.procedure_items("<p>x</p><ol><li>שלב <b>א</b></li><li> </li><li>שלב&nbsp;ב</li></ol>") == ["שלב א", "שלב ב"]
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000111", STARTDATE=_t(now), STATUSDATE=_t(now), TECHNICIANLOGIN="מעבדה", NAME="דנה כהן", CUSTNAME="SVT001")
    c.portal.call(_run, "full", fake, now)
    get = lambda who="worker": c.get("/api/service-calls/tickets/SVT26000111", headers=h[who]).json()
    # checklists: settings write only, at least one item
    body = {"title": "SVT מדפסת", "items": [{"text": "לבדוק טונר", "required": True}, "לנקות ראש", " "]}
    assert c.post("/api/service-calls/checklists", headers=h["worker"], json=body).status_code == 403
    assert c.post("/api/service-calls/checklists", headers=h["admin"], json={"title": "SVT ריק", "items": [" "]}).status_code == 422
    cl = [x for x in c.post("/api/service-calls/checklists", headers=h["admin"], json=body).json()["checklists"] if x["title"] == "SVT מדפסת"][0]
    assert cl["items"] == [{"text": "לבדוק טונר", "required": True}, {"text": "לנקות ראש", "required": False}]
    card = get()
    assert any(x["id"] == cl["id"] for x in card["checklists"])
    # the person's selection: only items of the source
    card = c.post("/api/service-calls/tickets/SVT26000111/checklist", headers=h["worker"], json={"checklist_id": cl["id"], "items": [{"text": "לבדוק טונר", "required": True}, "נוסף מבחוץ"]}).json()
    assert [(k["title"], k["required"]) for k in card["tasks"]] == [("לבדוק טונר", True)] and "נוסף צ'ק-ליסט" in [e["text"] for e in card["events"]]
    # «נהלי עבודה»: only who may read them, only the ticket's company
    async def add_proc():
        async with AsyncSessionLocal() as db:
            p = WorkProcedure(company_id=uuid_of(env.cid), title="SVT החלפת טונר", content="<ol><li>לכבות</li><li>להחליף</li></ol>")
            db.add(p)
            await db.commit()
            return str(p.id)
    pid = c.portal.call(add_proc)
    assert get("worker")["procedures"] == [] and get("worker")["procedures_access"] == "no_right"
    assert get("lead")["procedures_access"] == "ok"
    assert c.post("/api/service-calls/tickets/SVT26000111/checklist", headers=h["worker"], json={"procedure_id": pid}).status_code == 404
    procs = get("lead")["procedures"]
    assert procs == [{"id": pid, "title": "SVT החלפת טונר", "items": ["לכבות", "להחליף"], "level": "other", "inherited": None}]
    card = c.post("/api/service-calls/tickets/SVT26000111/checklist", headers=h["lead"], json={"procedure_id": pid}).json()
    assert {"לכבות", "להחליף"} <= {k["title"] for k in card["tasks"]}
    # owner 2026-11-26: the main company's procedures too (the ticket's company is its child); an unrelated one's never
    async def main_company(on: bool):
        from app.models.company import Company
        async with AsyncSessionLocal() as db:
            mine = await db.get(Company, uuid_of(env.cid))
            if on:
                m = Company(name=PREFIX + "_main", slug=PREFIX.lower().replace("_", "-") + "-main")
                db.add(m)
                await db.flush()
                mine.parent_id = m.id
                p = WorkProcedure(company_id=m.id, title="SVT נוהל של הראשית", content="<ul><li>לדווח</li></ul>")
                db.add(p)
                await db.commit()
                return str(p.id)
            mine.parent_id = None
            await db.flush()
            await db.execute(delete(Company).where(Company.name == PREFIX + "_main"))
            await db.commit()
    try:
        mpid = c.portal.call(main_company, True)
        assert [x["title"] for x in get("lead")["procedures"]] == ["SVT החלפת טונר", "SVT נוהל של הראשית"]
        # «נהלי החברה» on the ticket (owner 2026-11-28): the main company's name; the text on hover through the ticket company's route
        assert get("lead")["procedures"][1]["inherited"] == PREFIX + "_main"
        one = c.get(f"/api/companies/{env.cid}/work-procedures/{mpid}", headers=h["lead"]).json()
        assert "<li>לדווח</li>" in one["content"] and one["inherited"]["company"] == PREFIX + "_main"
        card = c.post("/api/service-calls/tickets/SVT26000111/checklist", headers=h["lead"], json={"procedure_id": mpid}).json()
        assert "לדווח" in {k["title"] for k in card["tasks"]}
    finally:
        c.portal.call(main_company, False)
    assert c.post("/api/service-calls/tickets/SVT26000111/checklist", headers=h["lead"], json={"procedure_id": mpid}).status_code == 404
    # «פעולות מוכנות»: settings write only, at least one part, known reason
    assert c.post("/api/service-calls/action-templates", headers=h["worker"], json={"title": "SVT x", "task_title": "y"}).status_code == 403
    assert c.post("/api/service-calls/action-templates", headers=h["admin"], json={"title": "SVT x"}).status_code == 422
    assert c.post("/api/service-calls/action-templates", headers=h["admin"], json={"title": "SVT x", "wait_reason": "nope", "wait_hours": 2}).status_code == 422
    assert c.post("/api/service-calls/action-templates", headers=h["admin"], json={"title": "SVT x", "reply": "{nope}"}).status_code == 422
    tpl = {"title": "SVT ממתין ללקוח", "reply": "שלום {contact}, ממתינים לתשובתך בקריאה {docno}", "wait_reason": "customer", "wait_hours": 48,
           "task_title": "להתקשר שוב", "task_hours": 24, "checklist_id": cl["id"]}
    at = [x for x in c.post("/api/service-calls/action-templates", headers=h["admin"], json=tpl).json()["actions"] if x["title"] == "SVT ממתין ללקוח"][0]
    prep = [x for x in get()["actions"] if x["id"] == at["id"]][0]
    assert prep["reply"] == "שלום דנה כהן, ממתינים לתשובתך בקריאה SVT26000111" and prep["checklist"]["title"] == "SVT מדפסת"
    assert 47 <= (datetime.fromisoformat(prep["follow_up_at"]) - now).total_seconds() / 3600 <= 49
    run = {"template_id": at["id"], "reply": prep["reply"] + " (נערך)", "wait_reason": "customer", "follow_up_at": prep["follow_up_at"],
           "task_title": "להתקשר שוב", "task_due_at": prep["task_due_at"], "checklist_id": cl["id"], "checklist_items": ["לנקות ראש"]}
    card = get()
    assert c.post("/api/service-calls/tickets/SVT26000111/action", headers=h["worker"], json={**run, "version": card["version"]}).status_code == 409   # not taken
    card = c.post("/api/service-calls/tickets/SVT26000111/take", headers=h["worker"], json={"version": card["version"]}).json()
    # a stale version: nothing at all is done
    assert c.post("/api/service-calls/tickets/SVT26000111/action", headers=h["worker"], json={**run, "version": card["version"] - 1}).status_code == 409

    async def counts():
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000111"))).scalars().first()
            return len((await db.execute(select(SvcMessage).where(SvcMessage.ticket_id == t.id, SvcMessage.kind == "reply"))).scalars().all())
    assert c.portal.call(counts) == 0 and "להתקשר שוב" not in {k["title"] for k in get()["tasks"]}
    card = c.post("/api/service-calls/tickets/SVT26000111/action", headers=h["worker"], json={**run, "version": card["version"]}).json()
    assert card["state"] == "waiting" and card["wait_reason"] == "customer"
    assert any(m["kind"] == "reply" and m["text"].endswith("(נערך)") for m in card["messages"])
    titles = [k["title"] for k in card["tasks"]]
    assert "להתקשר שוב" in titles and titles.count("לנקות ראש") == 1 and "בוצעה פעולה מוכנה" in [e["text"] for e in card["events"]]


# ------------------------------------------------------------------ stage 2g: automatic rules with a journal

def test_auto_rules_journal(env, monkeypatch):
    from app.models.service_calls import SvcRuleHit
    from app.routers import service_calls as router
    from app.services.service_calls import rules
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    # settings: switches and thresholds, checked
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"auto_rules": {"stale_hours": 1}}).status_code == 422
    s = c.put("/api/service-calls/settings", headers=h["admin"], json={"auto_rules": {"stale_hours": 24, "vip_untaken_min": 15, "nope": 1}}).json()
    assert s["auto_rules"]["stale_hours"] == 24 and "nope" not in s["auto_rules"] and s["auto_rule_labels"]["stale"] == "קריאה בלי תנועה"
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000121", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), TECHNICIANLOGIN="מעבדה")
    fake.put("SVT26000122", STARTDATE=_t(now - timedelta(minutes=20)), STATUSDATE=_t(now - timedelta(minutes=20)), TECHNICIANLOGIN="מעבדה", CALLTYPECODE="VIP")
    fake.put("SVT26000123", STARTDATE=_t(now - timedelta(days=2)), STATUSDATE=_t(now - timedelta(days=2)), TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now)
    card = c.get("/api/service-calls/tickets/SVT26000123", headers=h["worker"]).json()
    c.post("/api/service-calls/tickets/SVT26000123/take", headers=h["worker"], json={"version": card["version"]})

    async def stop_moving(docno, hours):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalars().first()
            t.state_since = t.last_tech_at = datetime.now(timezone.utc) - timedelta(hours=hours)
            await db.commit()
            return t.version
    version = c.portal.call(stop_moving, "SVT26000123", 30)

    async def evaluate():
        async with AsyncSessionLocal() as db:
            only = list((await db.execute(select(SvcTicket.id).where(SvcTicket.docno.like("SVT%")))).scalars())
            await rules.evaluate(db, only=only)
            mine = (await db.execute(select(SvcRuleHit.rule, SvcTicket.docno).join(SvcTicket, SvcTicket.id == SvcRuleHit.ticket_id)
                                     .where(SvcTicket.docno.like("SVT%")))).all()
            return sorted((r, d) for r, d in mine)
    hits = c.portal.call(evaluate)
    assert ("unassigned_long", "SVT26000121") in hits and ("vip_untaken", "SVT26000122") in hits and ("stale", "SVT26000123") in hits
    assert ("vip_untaken", "SVT26000121") not in hits and ("unassigned_long", "SVT26000122") not in hits     # 20 min < 60
    assert c.portal.call(evaluate) == hits                                     # once per occurrence
    # the journal and the timeline; the rule changed nothing on the ticket
    j = c.get("/api/service-calls/rules/journal", headers=h["tech"], params={"rule": "stale"}).json()
    assert any(x["docno"] == "SVT26000123" and x["label"] == "קריאה בלי תנועה" and x["data"]["hours"] == 24 for x in j["hits"])
    card = c.get("/api/service-calls/tickets/SVT26000123", headers=h["worker"]).json()
    assert card["version"] == version and card["owner"] == f"{PREFIX}_worker" and card["state"] == "assigned"
    assert any(e["text"] == "כלל אוטומטי" and e["data"].get("reason") == "קריאה בלי תנועה" for e in card["events"])
    # the bell: the owner; the manager gets the count; the dashboard tile and journal
    stale = lambda who: [i for i in c.get("/api/notifications", headers=h[who]).json()["items"] if "בלי תנועה" in i["title"]]
    assert any(i["title"] == "קריאה בלי תנועה 24+ שעות: SVT26000123" for i in stale("worker"))
    assert any(i["link"] == "/service-calls/dashboard" for i in stale("lead")) and not any("SVT26000123" in i["title"] for i in stale("other"))
    dash = c.get("/api/service-calls/dashboard", headers=h["tech"]).json()
    assert dash["tiles"]["stale"] >= 1 and dash["stale_hours"] == 24 and any(x["docno"] == "SVT26000123" for x in dash["journal"])
    # a movement or a running timer ends it; a switched-off rule neither records nor notifies
    card = c.post("/api/service-calls/tickets/SVT26000123/timer/start", headers=h["worker"], json={}).json()
    assert not any("SVT26000123" in i["title"] for i in stale("worker"))
    c.portal.call(stop_moving, "SVT26000123", 30)                               # a long running timer is work — still not «בלי תנועה»
    assert not any("SVT26000123" in i["title"] for i in stale("worker"))
    c.post("/api/service-calls/timer/stop", headers=h["worker"], json={})
    c.portal.call(stop_moving, "SVT26000123", 30)
    assert any("SVT26000123" in i["title"] for i in stale("worker"))
    c.put("/api/service-calls/settings", headers=h["admin"], json={"auto_rules": {"stale": False, "vip_untaken": False}})
    assert stale("worker") == [] and not any("SVT26000122" in i["title"] for i in c.get("/api/notifications", headers=h["worker"]).json()["items"])


def test_sla_calendar_math_and_holidays():
    from app.services.service_calls import holidays, sla
    y26 = {h["date"]: h["name"] for h in holidays.for_year(2026)}
    assert y26["2026-09-12"] == "ראש השנה" and y26["2026-09-21"] == "יום כיפור" and y26["2026-04-02"] == "פסח" and y26["2026-04-22"] == "יום העצמאות"
    assert {h["date"] for h in holidays.for_year(2025)} >= {"2025-05-01", "2025-06-02", "2025-10-14"}     # 5 Iyar on Friday → Thursday
    cal = cfg.normalize_calendar(None)                                     # Sun–Thu 08:00–17:00
    thu = datetime(2026, 11, 26, 16, 0, tzinfo=TZ)                         # a Thursday
    assert sla.work_minutes(cal, "calendar", thu, datetime(2026, 11, 29, 9, 0, tzinfo=TZ)) == 120        # Fri / Sat are not counted
    assert sla.add_work_minutes(cal, "calendar", thu, 120) == datetime(2026, 11, 29, 9, 0, tzinfo=TZ)
    cal["holidays"] = [{"date": "2026-11-29", "name": "x"}]
    assert sla.add_work_minutes(cal, "calendar", thu, 120) == datetime(2026, 11, 30, 9, 0, tzinfo=TZ)   # the holiday is skipped
    assert sla.work_minutes(cal, "24x7", thu, thu + timedelta(hours=50)) == 3000
    assert sla.days_due(cal, "calendar", thu, 1) == datetime(2026, 12, 1, 0, 0, tzinfo=TZ)            # Monday (Sun is a holiday) to its end
    assert sla.add_work_minutes({"days": {}, "holidays": []}, "calendar", thu, 10) is None              # no working time at all
    t = cfg.normalize_terms({"targets": {"normal": {"response_min": "60"}}, "stops": ["customer"]})
    assert t["targets"]["normal"]["response_min"] == 60 and t["targets"]["high"]["resolve_min"] is None and t["stops"] == ["customer"]
    assert cfg.normalize_terms({})["stops"] == cfg.SLA_DEFAULT_STOPS and cfg.terms_empty(cfg.normalize_terms({}))
    with pytest.raises(cfg.SettingsError):
        cfg.normalize_terms({"targets": {"normal": {"response_min": 0}}}, strict=True)


def test_sla_agreements(env, monkeypatch):
    from app.models.service_calls import SvcOutbox, SvcSlaMark, SvcSlaPause
    from app.routers import service_calls as router
    from app.services.service_calls import sla
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    # settings: the level map and the default policies (24/7 here — the arithmetic must not depend on the hour the test runs)
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"sla": {"priority_map": {"1": "urgent"}}}).status_code == 422
    pol = {"hours": "24x7", "targets": {"normal": {"response_min": 60, "resolve_min": 600}}, "stops": ["customer"]}
    s = c.put("/api/service-calls/settings", headers=h["admin"], json={"sla": {"priority_map": {"1": "critical"}, "policies": {"default": pol}}}).json()
    assert s["sla"]["policies"]["default"]["targets"]["normal"]["response_min"] == 60 and s["sla"]["policies"]["vip"]["targets"]["normal"]["response_min"] is None
    # «הוספת חגים לשנה»: from the code, once
    assert c.post("/api/service-calls/settings/holidays", headers=h["tech"], json={"year": 2026}).status_code == 403
    r = c.post("/api/service-calls/settings/holidays", headers=h["admin"], json={"year": 2026}).json()
    assert r["added"] >= 1 and any(x["name"] == "יום כיפור" for x in r["settings"]["calendar"]["holidays"])
    assert c.post("/api/service-calls/settings/holidays", headers=h["admin"], json={"year": 2026}).json()["added"] == 0
    # agreements: their own permission
    assert c.get("/api/service-calls/agreements", headers=h["worker"]).status_code == 403
    terms = {"hours": "24x7", "targets": {"normal": {"response_min": 120, "resolve_min": 1200}}, "visit_days": 2, "stops": ["customer"]}
    assert c.post("/api/service-calls/plans", headers=h["admin"], json={"name": "SVT Premium", "terms": terms}).status_code == 403
    d = c.post("/api/service-calls/plans", headers=h["contract"], json={"name": "SVT Premium", "terms": terms}).json()
    plan = [p for p in d["plans"] if p["name"] == "SVT Premium"][0]
    assert c.post("/api/service-calls/plans", headers=h["contract"], json={"name": "SVT Premium", "terms": terms}).status_code == 409
    base = {"company_id": env.cid, "plan_id": plan["id"], "valid_from": "2026-11-01", "vip": True, "terms": terms}
    assert c.post("/api/service-calls/agreements", headers=h["contract"], json={**base, "valid_to": "2026-10-01"}).status_code == 422
    assert c.post("/api/service-calls/agreements", headers=h["contract"], json={**base, "escalation": ["00000000-0000-4000-8000-000000000001"]}).status_code == 422
    d = c.post("/api/service-calls/agreements", headers=h["contract"], json=base).json()
    ag = [a for a in d["agreements"] if a["company_id"] == env.cid][0]
    assert ag["version"] == 1 and ag["status"] == "active" and ag["plan"] == "SVT Premium" and ag["vip"]
    u = {**base, "version": 1, "notes": "נחתם"}
    assert c.put(f"/api/service-calls/agreements/{ag['id']}", headers=h["contract"], json=u).status_code == 422          # no reason
    assert c.put(f"/api/service-calls/agreements/{ag['id']}", headers=h["contract"], json={**u, "version": 7, "reason": "x"}).status_code == 409
    d = c.put(f"/api/service-calls/agreements/{ag['id']}", headers=h["contract"], json={**u, "reason": "נוספו הערות"}).json()
    assert [a for a in d["agreements"] if a["id"] == ag["id"]][0]["version"] == 2
    vs = c.get(f"/api/service-calls/agreements/{ag['id']}/versions", headers=h["contract"]).json()["versions"]
    assert [v["version"] for v in vs] == [2, 1] and vs[0]["reason"] == "נוספו הערות"
    # tickets: A — the agreement's company (VIP by the agreement, response 120 min, 3 h old); B / C — no company (the default policy)
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000131", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)))
    fake.put("SVT26000132", CUSTNAME="SVT999", STARTDATE=_t(now - timedelta(minutes=20)), STATUSDATE=_t(now - timedelta(minutes=20)))
    fake.put("SVT26000133", CUSTNAME="SVT999", STARTDATE=_t(now - timedelta(hours=5)), STATUSDATE=_t(now - timedelta(hours=5)))
    fake.put("SVT26000134", CUSTNAME="SVT999", STARTDATE=_t(now - timedelta(hours=5)), STATUSDATE=_t(now - timedelta(hours=5)), ACTIVEFLAG="N", CALLSTATUSCODE="נסגרה")
    c.portal.call(_run, "full", fake, now)

    async def evaluate():                     # only the test's tickets — never stamp the server's real ones
        async with AsyncSessionLocal() as db:
            ids = list((await db.execute(select(SvcTicket.id).where(SvcTicket.docno.like("SVT%")))).scalars())
            return await sla.evaluate(db, only=ids)

    async def marks(docno):
        async with AsyncSessionLocal() as db:
            return sorted((m.target, m.pct) for m in (await db.execute(select(SvcSlaMark).join(SvcTicket, SvcTicket.id == SvcSlaMark.ticket_id)
                                                                           .where(SvcTicket.docno == docno))).scalars())
    # C waits for the customer since 4 h ago (a stop of its terms) — set before the first evaluation
    card = c.get("/api/service-calls/tickets/SVT26000133", headers=h["worker"]).json()
    card = c.post("/api/service-calls/tickets/SVT26000133/take", headers=h["worker"], json={"version": card["version"]}).json()
    c.post("/api/service-calls/tickets/SVT26000133/state", headers=h["worker"],
           json={"version": card["version"], "state": "waiting", "wait_reason": "customer", "follow_up_at": (now + timedelta(days=1)).isoformat()})

    async def waited_since(docno, hours):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalars().first()
            t.state_since = datetime.now(timezone.utc) - timedelta(hours=hours)
            await db.commit()
    c.portal.call(waited_since, "SVT26000133", 4)
    c.portal.call(evaluate)
    a, _ = c.portal.call(_ticket, "SVT26000131")
    assert a.vip and a.vip_source == "company" and a.sla["source"] == "agreement" and a.sla["version"] == 2 and a.sla["level"] == "normal"
    assert a.sla_status["response"]["breached"] and a.sla_status["response"]["pct"] >= 140 and a.sla_status["visit"] if "visit" in a.sla_status else True
    assert c.portal.call(marks, "SVT26000131") == [("response", 30), ("response", 60), ("response", 100)]      # VIP thresholds
    b, _ = c.portal.call(_ticket, "SVT26000132")
    assert b.sla["source"] == "policy" and b.sla["policy"] == "default" and b.sla_status["response"]["pct"] < 50 and b.sla_status["response"]["due_at"]
    assert c.portal.call(marks, "SVT26000132") == []
    cc, _ = c.portal.call(_ticket, "SVT26000133")
    assert cc.sla_status["resolve"]["paused"] and cc.sla_status["resolve"]["due_at"] is None
    assert 50 <= cc.sla_status["resolve"]["elapsed"] <= 70                  # 5 h minus the 4 h wait for the customer
    d4, _ = c.portal.call(_ticket, "SVT26000134")
    assert d4 is None or d4.sla is None                                     # closed before it got terms: not measured
    # the bell: the owner sees his ticket's breach; the manager sees the count; others see nothing
    bell = lambda who: [i["title"] for i in c.get("/api/notifications", headers=h[who]).json()["items"] if "SLA" in i["title"]]
    assert "חריגה מ-SLA (תגובה ראשונה): SVT26000133" in bell("worker") and not any("SVT2600013" in x for x in bell("other"))
    assert any(x.endswith("קריאות בחריגה מ-SLA") for x in bell("lead")) and not any("קריאות בחריגה" in x for x in bell("worker"))
    c.portal.call(evaluate)
    assert c.portal.call(marks, "SVT26000131") == [("response", 30), ("response", 60), ("response", 100)]      # once each
    # a later change of the agreement never rewrites a ticket's terms
    c.put(f"/api/service-calls/agreements/{ag['id']}", headers=h["contract"], json={**u, "version": 2, "reason": "יעד חדש",
                                                                                    "terms": {**terms, "targets": {"normal": {"response_min": 999}}}})
    c.portal.call(evaluate)
    a, ev = c.portal.call(_ticket, "SVT26000131")
    assert a.sla["version"] == 2 and a.sla["targets"]["response"] == 120 and ev.count("sla_breach") == 1 and "vip_company" in ev
    # the card and «הסבר חריגה»: the owner / a manager / who manages agreements; only a breach, with a text
    card = c.get("/api/service-calls/tickets/SVT26000131", headers=h["worker"]).json()
    assert card["sla_card"]["snapshot"]["level_label"] == "רגיל" and card["sla_card"]["snapshot"]["name"] == "SVT Premium" and not card["can_explain"]
    br = card["sla_card"]["breaches"][0]
    assert br["label"] == "תגובה ראשונה" and br["data"]["state"] == "unassigned"
    url = f"/api/service-calls/tickets/SVT26000131/sla/{br['id']}/explain"
    assert c.post(url, headers=h["worker"], json={"text": "x"}).status_code == 403
    assert c.post(url, headers=h["lead"], json={"text": "  "}).status_code == 422
    warn_id = c.portal.call(lambda: _mark_id("SVT26000131", 30))
    assert c.post(f"/api/service-calls/tickets/SVT26000131/sla/{warn_id}/explain", headers=h["lead"], json={"text": "x"}).status_code == 422
    card = c.post(url, headers=h["lead"], json={"text": "הלקוח לא היה זמין"}).json()
    assert card["sla_card"]["breaches"][0]["explanation"] == "הלקוח לא היה זמין" and any(e["kind"] == "sla_explained" for e in card["events"])
    assert c.get("/api/service-calls/dashboard", headers=h["tech"]).json()["tiles"]["sla_breached"] >= 1
    # the queue: the chip and «חריגה מ-SLA»
    q = c.get("/api/service-calls/tickets", headers=h["tech"], params={"sla": "breached", "q": "SVT2600013"}).json()
    rows = {r["docno"]: r for r in q["rows"]}
    assert "SVT26000131" in rows and "SVT26000132" not in rows and rows["SVT26000131"]["sla"]["open_breach"]
    # B: a reply counts only once it reached Priority; then the target is met and frozen
    card = c.get("/api/service-calls/tickets/SVT26000132", headers=h["worker"]).json()
    card = c.post("/api/service-calls/tickets/SVT26000132/take", headers=h["worker"], json={"version": card["version"]}).json()
    card = c.post("/api/service-calls/tickets/SVT26000132/reply", headers=h["worker"], json={"text": "בודקים"}).json()
    c.portal.call(evaluate)
    b, _ = c.portal.call(_ticket, "SVT26000132")
    assert b.first_response_at is None and not b.sla_status["response"]["met_at"]

    async def sent(docno):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalars().first()
            for o in (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == t.id, SvcOutbox.payload["TEXT"].isnot(None)))).scalars():
                o.state, o.sent_at = "sent", datetime.now(timezone.utc)
            await db.commit()
    c.portal.call(sent, "SVT26000132")
    c.portal.call(evaluate)
    b, _ = c.portal.call(_ticket, "SVT26000132")
    assert b.first_response_at and b.sla_status["response"]["met_at"] and not b.sla_status["response"]["breached"]
    # closing meets «פתרון» and ends the measuring; the pause of C closes when it stops waiting
    card = c.get("/api/service-calls/tickets/SVT26000132", headers=h["worker"]).json()
    c.post("/api/service-calls/tickets/SVT26000132/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "solved"})
    card = c.get("/api/service-calls/tickets/SVT26000133", headers=h["worker"]).json()
    c.post("/api/service-calls/tickets/SVT26000133/state", headers=h["worker"], json={"version": card["version"], "state": "in_progress"})
    c.portal.call(evaluate)
    b, _ = c.portal.call(_ticket, "SVT26000132")
    assert b.sla_status["done"] and b.sla_status["resolve"]["met_at"] and b.sla_due_at is None
    cc, _ = c.portal.call(_ticket, "SVT26000133")
    assert not cc.sla_status["resolve"]["paused"] and cc.sla_status["resolve"]["due_at"]

    # «החלת היעדים…»: only open tickets whose terms had no target (an empty VIP policy) — never one with a target
    async def empty_terms(docno):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalars().first()
            t.sla = {**t.sla, "targets": {"response": None, "resolve": None, "visit": None, "lab": None}}
            t.sla_status = {"done": False, "empty": True}
            await db.commit()
    c.portal.call(empty_terms, "SVT26000133")

    async def reapply():
        async with AsyncSessionLocal() as db:
            ids = list((await db.execute(select(SvcTicket.id).where(SvcTicket.docno.like("SVT%")))).scalars())
            return await sla.reapply_empty(db, only=ids)
    assert c.portal.call(reapply) == 1
    c.portal.call(evaluate)
    cc, _ = c.portal.call(_ticket, "SVT26000133")
    a, _ = c.portal.call(_ticket, "SVT26000131")
    assert cc.sla["targets"]["resolve"] == 600 and a.sla["version"] == 2
    assert c.post("/api/service-calls/settings/sla/reapply", headers=h["tech"]).status_code == 403

    async def pauses(docno):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalars().first()
            return [(p.reason, p.ended_at is not None) for p in (await db.execute(select(SvcSlaPause).where(SvcSlaPause.ticket_id == t.id))).scalars()]
    assert ("customer", True) in c.portal.call(pauses, "SVT26000133")


async def _mark_id(docno, pct):
    from app.models.service_calls import SvcSlaMark
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(SvcSlaMark.id).join(SvcTicket, SvcTicket.id == SvcSlaMark.ticket_id)
                                 .where(SvcTicket.docno == docno, SvcSlaMark.pct == pct))).scalar()


def test_company_tab(env, monkeypatch):
    from app.models.service_calls import SvcTimeEntry
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000141", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), CALLTYPECODE="VIP")
    fake.put("SVT26000142", STARTDATE=_t(now - timedelta(days=3)), STATUSDATE=_t(now - timedelta(days=1)))
    fake.put("SVT26000143", CUSTNAME="SVT999", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)))   # another customer
    c.portal.call(_run, "full", fake, now)

    async def closed_yesterday(docno):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalars().first()
            t.state, t.state_since, t.prio_active = "closed", datetime.now(timezone.utc) - timedelta(days=1), False
            await db.commit()
    c.portal.call(closed_yesterday, "SVT26000142")
    terms = {"hours": "24x7", "targets": {"normal": {"response_min": 60}}, "bank_hours": 10, "bank_period": "month"}
    c.post("/api/service-calls/agreements", headers=h["contract"], json={"company_id": env.cid, "valid_from": "2026-01-01", "terms": terms})

    async def worked(docno, minutes, status):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalars().first()
            end = datetime.now(timezone.utc)
            db.add(SvcTimeEntry(ticket_id=t.id, user_id=uuid_of(env.users["worker"]), started_at=end - timedelta(minutes=minutes), ended_at=end, kind="remote", source="manual"))
            if status is not None:
                t.sla_status = status
            await db.commit()
    c.portal.call(worked, "SVT26000141", 90, {"response": {"target": 60, "unit": "min", "pct": 120, "met_at": None, "breached": True, "final": False, "paused": False, "due_at": None}, "done": False})
    c.portal.call(worked, "SVT26000143", 30, None)
    url = f"/api/service-calls/company/{env.cid}"
    assert c.get(url, headers=h["none"]).status_code == 403
    assert c.get("/api/service-calls/tickets", headers=h["folio"]).status_code == 403          # the tab is not the queue
    d = c.get(url, headers=h["folio"]).json()
    docs = {r["docno"]: r for r in d["rows"]}
    assert set(docs) >= {"SVT26000141", "SVT26000142"} and "SVT26000143" not in docs             # only this company
    assert docs["SVT26000141"]["contact_name"] is None and not d["can_open"] and not d["can_agreements"]   # no contacts without the right
    assert d["tiles"]["open"] >= 1 and d["tiles"]["vip_open"] >= 1 and d["tiles"]["breached_open"] >= 1 and d["tiles"]["closed_30d"] >= 1
    assert d["time"]["worked_min"] == 90 and d["time"]["bank_hours"] == 10 and d["time"]["period"] == "month"   # the other company's 30 min not counted
    assert d["agreement"] and d["agreement"]["terms"]["bank_hours"] == 10
    w = c.get(url, headers=h["worker"]).json()
    assert {r["docno"]: r for r in w["rows"]}["SVT26000141"]["contact_name"] == "דנה" and w["can_open"]
    closed = c.get(url, headers=h["folio"], params={"active": False}).json()
    assert {r["docno"] for r in closed["rows"]} >= {"SVT26000142"} and "SVT26000141" not in {r["docno"] for r in closed["rows"]}
    assert c.get(f"/api/service-calls/company/{uuid_of('00000000-0000-4000-8000-000000000009')}", headers=h["folio"]).status_code == 404


def test_reports(env, monkeypatch):
    from app.models.service_calls import SvcTimeEntry
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000151", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), DETAILS="=HYPERLINK(\"x\")", CALLTYPECODE="VIP")
    fake.put("SVT26000152", STARTDATE=_t(now - timedelta(days=5)), STATUSDATE=_t(now - timedelta(days=5)))
    fake.put("SVT26000153", STARTDATE=_t(now - timedelta(days=2)), STATUSDATE=_t(now - timedelta(days=2)))
    c.portal.call(_run, "full", fake, now)

    async def shape():
        async with AsyncSessionLocal() as db:
            t = {x.docno: x for x in (await db.execute(select(SvcTicket).where(SvcTicket.docno.like("SVT2600015%")))).scalars()}
            t["SVT26000153"].state, t["SVT26000153"].state_since = "closed", now - timedelta(days=1)          # closed in the period
            t["SVT26000152"].started_at = now - timedelta(days=5)
            t["SVT26000151"].first_response_at = t["SVT26000151"].started_at + timedelta(minutes=30)
            t["SVT26000151"].sla_status = {"response": {"target": 20, "unit": "min", "pct": 150, "met_at": now.isoformat(), "breached": True, "final": False,
                                                        "paused": False, "due_at": None}, "done": False}
            t["SVT26000151"].owner_id = uuid_of(env.users["worker"])
            db.add(SvcTimeEntry(ticket_id=t["SVT26000151"].id, user_id=uuid_of(env.users["worker"]), started_at=now - timedelta(minutes=50),
                                ended_at=now - timedelta(minutes=5), kind="remote", source="manual"))
            await db.commit()
    c.portal.call(shape)
    p = {"company_id": env.cid}
    assert c.get("/api/service-calls/reports/summary", headers=h["worker"], params=p).status_code == 403
    assert c.get("/api/service-calls/reports/summary", headers=h["reporter"], params={**p, "date_from": "2026-11-20", "date_to": "2026-11-01"}).status_code == 422
    d = c.get("/api/service-calls/reports/summary", headers=h["reporter"], params=p).json()
    assert d["totals"]["received"] == 3 and d["totals"]["closed"] == 1 and d["totals"]["open_now"] == 2 and d["totals"]["vip_received"] == 1
    ages = {a["key"]: a["count"] for a in d["backlog"]["ages"]}
    assert ages["lt1"] == 1 and ages["d3_7"] == 1
    assert d["sla"]["response"]["late"] == 1 and d["time"]["total_min"] == 45
    assert d["technicians"][0]["name"] == f"{PREFIX}_worker" and d["technicians"][0]["worked_min"] == 45 and d["technicians"][0]["open"] == 1
    assert sum(x["received"] for x in d["by_day"]) == 3 and d["response"]["count"] == 1
    # «נסגרו» counts by the closing moment: opened before the period, closed inside it
    y = (datetime.now(TZ) - timedelta(days=1)).date().isoformat()
    short = c.get("/api/service-calls/reports/summary", headers=h["reporter"], params={**p, "date_from": y}).json()
    assert short["totals"]["closed"] == 1 and short["totals"]["received"] == 1
    # every number has its tickets (the same definition)
    drill = lambda metric, key=None: [r["docno"] for r in c.get("/api/service-calls/reports/tickets", headers=h["reporter"],
                                                                params={**p, "metric": metric, **({"key": key} if key else {})}).json()["rows"]]
    assert sorted(drill("received")) == ["SVT26000151", "SVT26000152", "SVT26000153"] and drill("closed") == ["SVT26000153"]
    assert drill("backlog_age", "d3_7") == ["SVT26000152"] and drill("sla_late", "response") == ["SVT26000151"] and drill("vip") == ["SVT26000151"]
    assert drill("technician", env.users["worker"]) == ["SVT26000151"]
    assert c.get("/api/service-calls/reports/tickets", headers=h["reporter"], params={**p, "metric": "nope"}).status_code == 422
    rows = c.get("/api/service-calls/reports/tickets", headers=h["reporter"], params={**p, "metric": "received"}).json()["rows"]
    assert all(r["contact_name"] is None for r in rows)                      # reports alone do not show contacts
    # the export: CSV, cells made safe, contacts hidden, audited
    r = c.get("/api/service-calls/reports/export", headers=h["reporter"], params={**p, "kind": "tickets", "metric": "received"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    body = r.content.decode("utf-8-sig")
    assert "SVT26000151" in body and "'=HYPERLINK" in body and "דנה" not in body
    t = c.get("/api/service-calls/reports/export", headers=h["reporter"], params={**p, "kind": "time"}).content.decode("utf-8-sig")
    assert "SVT26000151" in t and ",45," in t
    # channels (5a-4): from the portal's own records — Mail2Priority's ticket, a call tied just before, another bot (ODATA)
    fake.put("SVT26000154", CUSTNAME="SVT999", STARTDATE=_t(now - timedelta(days=20)), STATUSDATE=_t(now - timedelta(days=20)))
    c.portal.call(_run, "full", fake, now)

    async def channels():
        from app.models.mail2priority import Mail2PriorityEmail
        from app.models.pbx import PbxCall
        from app.models.service_calls import SvcCallLink, SvcTicketAsset
        async with AsyncSessionLocal() as db:
            t = {x.docno: x for x in (await db.execute(select(SvcTicket).where(SvcTicket.docno.like("SVT2600015%")))).scalars()}
            db.add(Mail2PriorityEmail(message_id="svt-msg-1", sender="x@example.com", subject="x", status="done", ticket_no="SVT26000151"))
            pc = PbxCall(linkedid="svt-chan-1", direction="in", state="ended", started_at=t["SVT26000152"].started_at - timedelta(minutes=10), source="sim")
            db.add(pc)
            await db.flush()
            db.add(SvcCallLink(ticket_id=t["SVT26000152"].id, call_id=pc.id))
            # the same device: SVT26000154 (20 days ago) and SVT26000153 → a repeat within 30 days
            for d in ("SVT26000154", "SVT26000153"):
                db.add(SvcTicketAsset(ticket_id=t[d].id, source="portal", key="svt-dev-1", serial="SVT-REP-1", label={"name": "PC"}))
            await db.commit()
    c.portal.call(channels)
    d = c.get("/api/service-calls/reports/summary", headers=h["reporter"], params=p).json()
    ch = {x["key"]: x["count"] for x in d["channels"]}
    assert ch == {"mail": 1, "phone": 1, "bots": 1} and d["totals"]["repeats"] == 1
    assert drill("channel", "phone") == ["SVT26000152"] and drill("repeat") == ["SVT26000153"]
    # Excel
    r = c.get("/api/service-calls/reports/export", headers=h["reporter"], params={**p, "kind": "tickets", "metric": "received", "format": "xlsx"})
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    import io
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws.cell(1, 1).value == "מספר" and ws.sheet_view.rightToLeft and {ws.cell(i, 1).value for i in range(2, ws.max_row + 1)} >= {"SVT26000151"}


def test_history_import_and_health(env, monkeypatch):
    from app.services.service_calls import history, sync as svc_sync
    c, h = env.client, env.h
    # «בריאות הסנכרון»: settings only, from our own state
    assert c.get("/api/service-calls/health", headers=h["tech"]).status_code == 403
    rep = c.get("/api/service-calls/health", headers=h["admin"]).json()
    keys = {x["key"]: x for x in rep["checks"]}
    assert {"connection", "monitor", "last", "outbox", "calls"} <= set(keys) and keys["monitor"]["level"] == "ok"
    assert keys["outbox"]["level"] == "info" and rep["level"] in ("ok", "info", "warn", "error")      # writes are off in the test
    # the import: only queued by a person (settings write), from «מעקב מתאריך» back
    assert c.post("/api/service-calls/history/start", headers=h["tech"], json={"months": 3}).status_code == 403
    d = c.post("/api/service-calls/history/start", headers=h["admin"], json={"months": 3}).json()
    assert d["history"]["state"] == "queued" and d["history"]["from"] == "2026-08-01" and d["history"]["to"] == "2026-11-01"
    assert c.post("/api/service-calls/history/start", headers=h["admin"], json={"months": 3}).status_code == 409
    fake = FakeClient()
    old = lambda days: _t(datetime(2026, 11, 1, 12, tzinfo=TZ) - timedelta(days=days))
    fake.put("SVT26000161", STARTDATE=old(10), STATUSDATE=old(9), ACTIVEFLAG="N", CALLSTATUSCODE="נסגרה")
    fake.put("SVT26000162", STARTDATE=old(40), STATUSDATE=old(38), ACTIVEFLAG="N", CALLSTATUSCODE="ביטול מהלקוח", CALLTYPECODE="VIP")
    fake.put("SVT26000163", STARTDATE=old(200), STATUSDATE=old(199), ACTIVEFLAG="N", CALLSTATUSCODE="נסגרה")    # before «from»
    fake.put("SVT26000164", STARTDATE=old(5), STATUSDATE=old(1), ACTIVEFLAG="Y")                                  # open: not the import's
    monkeypatch.setattr(svc_sync, "PAGE", 1)                 # one ticket a page: the cursor across ticks
    monkeypatch.setattr(history, "PAGES_PER_TICK", 1)

    async def tick(limit_used=0):
        async with AsyncSessionLocal() as db:
            return await history.step(db, svc_sync.Reader(fake, lambda op: None), used_today=limit_used)
    assert c.portal.call(tick)["imported"] == 1
    assert c.get("/api/service-calls/health", headers=h["admin"]).json()["history"]["state"] == "running"
    c.portal.call(tick)
    c.portal.call(tick)                                      # the third page is empty → done
    st = c.get("/api/service-calls/health", headers=h["admin"]).json()["history"]
    assert st["state"] == "done" and st["imported"] == 2 and st["calls"] == 3
    a, ev = c.portal.call(_ticket, "SVT26000161")
    b, _ = c.portal.call(_ticket, "SVT26000162")
    assert a.imported and a.state == "closed" and not a.prio_active and a.sla is None and ev == ["imported"]
    assert b.state == "cancelled" and b.vip
    assert c.portal.call(_ticket, "SVT26000163")[0] is None and c.portal.call(_ticket, "SVT26000164")[0] is None
    assert c.portal.call(tick) is None                       # done: nothing more is read
    assert all(m == "GET" for m in fake.methods)
    # an existing ticket is never touched; the daily limit makes it wait; cancel
    d = c.post("/api/service-calls/history/start", headers=h["admin"], json={"months": 3}).json()
    assert d["history"]["state"] == "queued"

    async def limited():
        async with AsyncSessionLocal() as db:
            row = await svc_sync.get_or_create(db)
            row.daily_call_limit = 100
            await db.commit()
    c.portal.call(limited)
    assert c.portal.call(tick, 100) == {"waiting": "daily limit"}
    before = c.portal.call(_ticket, "SVT26000161")[0].version
    c.portal.call(tick)
    assert c.portal.call(_ticket, "SVT26000161")[0].version == before
    assert c.post("/api/service-calls/history/cancel", headers=h["admin"]).json()["history"]["state"] == "cancelled"
    assert c.post("/api/service-calls/history/cancel", headers=h["admin"]).status_code == 409


def test_calls_in_tickets(env, monkeypatch):
    from app.models.pbx import PbxCall
    from app.models.service_calls import SvcTask, SvcTimeEntry
    from app.routers import service_calls as router
    from app.services.service_calls import calls as svc_calls
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)

    async def setup():
        from app.routers.backup import get_or_create_settings
        async with AsyncSessionLocal() as db:
            ss = await get_or_create_settings(db)
            ss.module_settings = {**(ss.module_settings or {}), "telephony": True}     # put back by the fixture
            for n, ext in (("phone", "98761"), ("phone2", "98762")):
                u = (await db.execute(select(User).where(User.username == f"{PREFIX}_{n}"))).scalars().first()
                u.pbx_extension = ext
            await db.commit()
    c.portal.call(setup)
    fake = FakeClient()
    fake.put("SVT26000171", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), PHONENUM="052-111-2233")
    fake.put("SVT26000172", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), PHONENUM="052-999-0000")
    fake.put("SVT26000173", CUSTNAME="SVT999", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), PHONENUM="0521112233")   # no company
    c.portal.call(_run, "full", fake, now)

    async def calls():
        async with AsyncSessionLocal() as db:
            ids = {}
            for name, ext, ans, dur, num in (("talk", "98761", True, 300, "0521112233"), ("other", "98762", True, 120, "0521112233"),
                                             ("missed", None, False, None, "+972-52-999-0000")):
                start = now - timedelta(hours=1) if name != "missed" else now - timedelta(minutes=20)
                pc = PbxCall(linkedid=f"svt-{name}", direction="in", state="ended", started_at=start,
                             answered_at=start + timedelta(seconds=5) if ans else None, ended_at=start + timedelta(seconds=(dur or 30) + 5),
                             duration_s=dur, external_number=num, number_key=svc_calls.pbx_calls.number_key(num), ext=ext,
                             rang_exts=[ext] if ext else ["98761"], disposition="answered" if ans else "missed", source="sim")
                db.add(pc)
                await db.flush()
                ids[name] = str(pc.id)
            await db.commit()
            return ids
    ids = c.portal.call(calls)
    # the card: only who may see calls in «טלפוניה», only his own calls (calls_own = his number)
    assert c.get("/api/service-calls/tickets/SVT26000171", headers=h["worker"]).json()["calls"] is None
    card = c.get("/api/service-calls/tickets/SVT26000171", headers=h["phone"]).json()
    assert [x["id"] for x in card["calls"]["suggested"]] == [ids["talk"]]                     # «other» is on another number
    # tie it; a call I may not see cannot be tied; the number alone never opens tickets (Т31)
    assert c.post(f"/api/service-calls/tickets/SVT26000171/calls/{ids['other']}", headers=h["phone"]).status_code == 404
    card = c.post(f"/api/service-calls/tickets/SVT26000171/calls/{ids['talk']}", headers=h["phone"]).json()
    assert card["calls"]["linked"][0]["id"] == ids["talk"] and card["calls"]["suggested"] == []
    assert any(e["kind"] == "call_linked" for e in card["events"])
    assert c.post(f"/api/service-calls/tickets/SVT26000171/calls/{ids['talk']}", headers=h["phone"]).status_code == 409
    # time: only who talked, not on top of counted time, once
    assert c.post(f"/api/service-calls/tickets/SVT26000171/calls/{ids['talk']}/time", headers=h["phone2"]).status_code == 404   # not his call

    async def timer_over(on):
        async with AsyncSessionLocal() as db:
            u = (await db.execute(select(User).where(User.username == f"{PREFIX}_phone"))).scalars().first()
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000172"))).scalars().first()
            if on:
                db.add(SvcTimeEntry(ticket_id=t.id, user_id=u.id, started_at=now - timedelta(hours=2), ended_at=now - timedelta(minutes=30), kind="remote", source="manual"))
            else:
                await db.execute(delete(SvcTimeEntry).where(SvcTimeEntry.user_id == u.id))
            await db.commit()
    c.portal.call(timer_over, True)
    r = c.post(f"/api/service-calls/tickets/SVT26000171/calls/{ids['talk']}/time", headers=h["phone"])
    assert r.status_code == 409 and "פעמיים" in r.json()["detail"]
    c.portal.call(timer_over, False)
    card = c.post(f"/api/service-calls/tickets/SVT26000171/calls/{ids['talk']}/time", headers=h["phone"]).json()
    entry = [e for e in card["time"] if e["kind"] == "phone"][0]
    assert entry["minutes"] == 5 and card["calls"]["linked"][0]["timed"]
    assert c.post(f"/api/service-calls/tickets/SVT26000171/calls/{ids['talk']}/time", headers=h["phone"]).status_code == 409
    assert c.delete(f"/api/service-calls/tickets/SVT26000171/calls/{ids['talk']}", headers=h["phone"]).status_code == 409   # time from it
    # the card of a call: the open tickets of its number, only for a call I may see
    tl = c.get(f"/api/service-calls/calls/{ids['talk']}/tickets", headers=h["phone"]).json()["tickets"]
    assert any(x["docno"] == "SVT26000171" and x["linked"] for x in tl) and any(x["docno"] == "SVT26000173" and not x["linked"] for x in tl)   # by its number
    assert c.get(f"/api/service-calls/calls/{ids['talk']}/tickets", headers=h["phone2"]).status_code == 404
    # a missed call of a ticket's contact → «לחזור» for the owner, once; done when called back
    card = c.get("/api/service-calls/tickets/SVT26000172", headers=h["phone"]).json()
    c.post("/api/service-calls/tickets/SVT26000172/take", headers=h["phone"], json={"version": card["version"]})

    async def tick():
        async with AsyncSessionLocal() as db:
            only = list((await db.execute(select(SvcTicket.id).where(SvcTicket.docno.like("SVT%")))).scalars())
            await svc_calls.missed_tasks(db, only=only)
            return [(k.title, k.done_at is not None, str(k.assignee_id)) for k in (await db.execute(select(SvcTask).where(SvcTask.call_id.isnot(None), SvcTask.ticket_id.in_(only)))).scalars()]
    tasks = c.portal.call(tick)
    assert len(tasks) == 1 and tasks[0][0].startswith("לחזור ל") and not tasks[0][1] and tasks[0][2] == env.users["phone"]
    assert c.portal.call(tick) == tasks                      # once per call

    async def called_back():
        async with AsyncSessionLocal() as db:
            pc = (await db.execute(select(PbxCall).where(PbxCall.linkedid == "svt-missed"))).scalars().first()
            pc.callback_at, pc.callback_by = datetime.now(timezone.utc), "svctest_phone"
            await db.commit()
    c.portal.call(called_back)
    assert c.portal.call(tick)[0][1]                          # done by itself
    card = c.get("/api/service-calls/tickets/SVT26000172", headers=h["phone"]).json()
    assert any(e["kind"] == "call_missed_task" for e in card["events"])


def test_devices_in_tickets(env, monkeypatch):
    from app.models.screenconnect import ScGroupLink, ScMachine
    from app.models.service_calls import SvcAsset
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)

    async def setup():
        from app.routers.backup import get_or_create_settings
        async with AsyncSessionLocal() as db:
            ss = await get_or_create_settings(db)
            ss.module_settings = {**(ss.module_settings or {}), "screenconnect": True}      # put back by the fixture
            db.add(SvcAsset(company_id=uuid_of(env.cid), kind="מחשב נייד", model="Latitude", serial="SVT-SER-1", name="PC-SVT-1"))
            db.add(ScGroupLink(group_key="svtgroup-alpha", company_id=uuid_of(env.cid), linked_by="test"))
            db.add(ScMachine(session_id="svt-sess-1", group_key="svtgroup-alpha", machine_name="SVT-LAPTOP", serial="SVT-SER-2", user_name="ALPHA\\dana", status="online"))
            db.add(ScMachine(session_id="svt-sess-9", group_key="svtgroup-other", machine_name="SVT-FOREIGN", serial="SVT-SER-9", status="online"))
            await db.commit()
    c.portal.call(setup)
    fake = FakeClient()
    fake.put("SVT26000181", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), SERNUM="SVT-SER-1")
    fake.put("SVT26000182", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)))
    c.portal.call(_run, "full", fake, now)
    # suggested by the ticket's serial (SERNUM); each source only with its own permission
    card = c.get("/api/service-calls/tickets/SVT26000181", headers=h["worker"]).json()
    assert [d["name"] for d in card["devices"]["suggested"]] == ["PC-SVT-1"] and card["devices"]["sources"] == ["portal"]
    w = c.get("/api/service-calls/tickets/SVT26000181/devices/search", headers=h["worker"]).json()["devices"]
    d = c.get("/api/service-calls/tickets/SVT26000181/devices/search", headers=h["devs"]).json()["devices"]
    assert {x["source"] for x in w} == {"portal"} and {x["name"] for x in d} == {"PC-SVT-1", "SVT-LAPTOP"}   # never another company's group
    portal = [x for x in d if x["source"] == "portal"][0]
    # tie: once; a source without the right is refused; another company's device is not found
    card = c.post("/api/service-calls/tickets/SVT26000181/devices", headers=h["worker"], json={"source": "portal", "key": portal["key"]}).json()
    assert card["devices"]["linked"][0]["name"] == "PC-SVT-1" and card["devices"]["suggested"] == [] and any(e["kind"] == "device_linked" for e in card["events"])
    assert c.post("/api/service-calls/tickets/SVT26000181/devices", headers=h["worker"], json={"source": "portal", "key": portal["key"]}).status_code == 409
    assert c.post("/api/service-calls/tickets/SVT26000181/devices", headers=h["worker"], json={"source": "sc", "key": "svt-sess-1"}).status_code == 403
    assert c.post("/api/service-calls/tickets/SVT26000181/devices", headers=h["devs"], json={"source": "sc", "key": "svt-sess-9"}).status_code == 404
    assert c.post("/api/service-calls/tickets/SVT26000181/devices", headers=h["devs"], json={"source": "sc", "key": "svt-sess-1"}).status_code == 200
    # the same device on another ticket: its history and «חוזרת» (another ticket within 30 days)
    card = c.post("/api/service-calls/tickets/SVT26000182/devices", headers=h["worker"], json={"source": "portal", "key": portal["key"]}).json()
    dev = card["devices"]["linked"][0]
    assert dev["history"] == {"total": 1, "recent": 1} and dev["repeat"]
    hist = c.get(f"/api/service-calls/tickets/SVT26000182/devices/{dev['id']}/tickets", headers=h["worker"]).json()["tickets"]
    assert {x["docno"] for x in hist} == {"SVT26000181", "SVT26000182"}
    assert c.get(f"/api/service-calls/tickets/SVT26000181/devices/{dev['id']}/tickets", headers=h["worker"]).status_code == 404   # not this ticket's
    card = c.delete(f"/api/service-calls/tickets/SVT26000182/devices/{dev['id']}", headers=h["worker"]).json()
    assert card["devices"]["linked"] == []

    # owner 2026-11-28, 2nd round: the page's «המחשב של …» is always there — why it is empty, guesses by the logged-in user,
    # the ScreenConnect computers tied to the ticket
    st = c.get("/api/service-calls/tickets/SVT26000181", headers=h["devs"]).json()["devices"]["computers"]
    assert st["why"] == "no_employee" and [m["key"] for m in st["ticket"]] == ["svt-sess-1"] and st["ticket"][0]["details"]["machine_name"] == "SVT-LAPTOP"
    assert c.get("/api/service-calls/tickets/SVT26000181", headers=h["worker"]).json()["devices"]["computers"]["why"] == "no_right"
    async def guess_emp():
        from sqlalchemy import select as sel
        from app.models.employee import Employee
        from app.models.service_calls import SvcTicket
        async with AsyncSessionLocal() as db:
            e = Employee(company_id=uuid_of(env.cid), full_name="דנה מנחשת SVT", username="dana", source="manual")
            db.add(e); await db.flush()
            (await db.execute(sel(SvcTicket).where(SvcTicket.docno == "SVT26000181"))).scalar_one().employee_id = e.id
            await db.commit()
    c.portal.call(guess_emp)
    st = c.get("/api/service-calls/tickets/SVT26000181", headers=h["devs"]).json()["devices"]["computers"]
    assert st["why"] == "no_link" and [m["key"] for m in st["guesses"]] == ["svt-sess-1"], st
    # owner 2026-11-28: the contact's own ScreenConnect computers («עובדים» → «מחשבים») come with the card, untied — only with
    # the ScreenConnect right; one tied to the ticket is marked
    async def contact():
        from sqlalchemy import select as sel
        from app.models.employee import Employee, EmployeeDevice
        from app.models.service_calls import SvcTicket
        async with AsyncSessionLocal() as db:
            e = Employee(company_id=uuid_of(env.cid), full_name="דנה SVT", source="manual")
            db.add(e); await db.flush()
            db.add(EmployeeDevice(company_id=uuid_of(env.cid), employee_id=e.id, sc_session_id="svt-sess-1", linked_by="test"))
            t = (await db.execute(sel(SvcTicket).where(SvcTicket.docno == "SVT26000182"))).scalar_one()
            t.employee_id = e.id
            await db.commit()
    c.portal.call(contact)
    card = c.get("/api/service-calls/tickets/SVT26000182", headers=h["devs"]).json()
    mine = card["devices"]["employee"]
    assert [(m["key"], m["name"], m["status"], m["linked"], m["removed"]) for m in mine] == [("svt-sess-1", "SVT-LAPTOP", "online", False, False)], mine
    assert c.get("/api/service-calls/tickets/SVT26000182", headers=h["worker"]).json()["devices"]["employee"] == []   # no ScreenConnect right
    # the ticket page's «מחשב» block (owner 2026-11-28): the details of our copy only
    det = mine[0]["details"]
    assert det["machine_name"] == "SVT-LAPTOP" and det["user"] == "ALPHA\\dana" and det["serial"] == "SVT-SER-2" and "notes" not in det
    card = c.post("/api/service-calls/tickets/SVT26000182/devices", headers=h["devs"], json={"source": "sc", "key": "svt-sess-1"}).json()
    assert card["devices"]["employee"][0]["linked"]
    # every phone of the contact (owner 2026-11-28): mobile, the ticket's, work, the company's own «טלפון» fields — each number once
    async def phones(on: bool):
        from sqlalchemy import select as sel
        from app.models.company import Company
        from app.models.employee import Employee
        from app.models.service_calls import SvcTicket
        async with AsyncSessionLocal() as db:
            co = await db.get(Company, uuid_of(env.cid))
            t = (await db.execute(sel(SvcTicket).where(SvcTicket.docno == "SVT26000182"))).scalar_one()
            if not on:
                co.employee_settings = phones.saved
                await db.commit()
                return
            phones.saved = co.employee_settings
            co.employee_settings = {"custom_fields": ["טלפון בבית", "טלפון נוסף"]}
            e = await db.get(Employee, t.employee_id)
            e.mobile_phone, e.work_phone = "050-1112233", "03-7654321"
            e.extra_data = {"טלפון בבית": "08-9998877", "טלפון נוסף": "+972-50-111-2233"}
            t.contact_phone = "03-7654321"
            await db.commit()
    c.portal.call(phones, True)
    try:
        got = c.get("/api/service-calls/tickets/SVT26000182", headers=h["devs"]).json()["contact_phones"]
        assert [(p["which"], p["number"]) for p in got] == [("employee_mobile", "050-1112233"), ("contact", "03-7654321"),
                                                           ("field:טלפון בבית", "08-9998877")], got
        assert got[2]["label"] == "טלפון בבית (עובדים)"
    finally:
        c.portal.call(phones, False)


def test_scrub_customer_data_and_secrets():
    from app.services.service_calls.knowledge import scrub
    text = ("דנה כהן מחברת Alpha Ltd התקשרה מ-052-123-4567, מייל dana@alpha.co.il. השרת 10.0.0.5, https://alpha.example/admin "
            "סיסמה: Qwerty123! password=abc ו-token AbCdEfGhIjKlMnOpQrStUvWxYz012345 בקריאה SVT26000999. דנה אישרה.")
    out, counts = scrub(text, ["Alpha Ltd", "דנה כהן", "דנה"], "SVT26000999")
    for bad in ("דנה", "Alpha Ltd", "052-123-4567", "dana@alpha", "10.0.0.5", "alpha.example", "Qwerty123", "abc ", "AbCdEfGh", "SVT26000999"):
        assert bad not in out, bad
    assert counts["names"] == 3 and counts["phones"] == 1 and counts["emails"] == 1 and counts["ips"] == 1 and counts["secrets"] == 2
    assert counts["urls"] == 1 and counts["tokens"] == 1 and counts["docno"] == 1 and "השרת" in out and "התקשרה" in out
    # a name with Hebrew prefix letters glued on (5c-2): «שדנה», «לדנה», «וכשדנה כהן» — the prefix stays, the name goes
    out, counts = scrub("אמרתי שדנה תחזור, נשלח לדנה וכשדנה כהן תגיע. הדנהלה לא שם.", ["דנה כהן", "דנה"])
    assert "דנה" not in out.replace("הדנהלה", "") and "ש[לקוח]" in out and "ל[לקוח]" in out and "וכש[לקוח]" in out and counts["names"] == 3
    assert "הדנהלה" in out                                   # a longer word that only contains the name stays


def test_kms_article_from_ticket(env, monkeypatch):
    from app.models.kms_article import KmsArticle
    from app.models.service_calls import SvcMessage
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)

    async def setup():
        from app.routers.backup import get_or_create_settings
        async with AsyncSessionLocal() as db:
            ss = await get_or_create_settings(db)
            ss.module_settings = {**(ss.module_settings or {}), "internal_kms": True}      # put back by the fixture
            await db.commit()
    c.portal.call(setup)
    fake = FakeClient()
    fake.put("SVT26000191", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), NAME="דנה לוי", DETAILS="Outlook לא נפתח אצל דנה לוי")
    c.portal.call(_run, "full", fake, now)

    async def msgs():
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000191"))).scalars().first()
            db.add(SvcMessage(ticket_id=t.id, kind="customer", source="priority", author="דנה לוי", text="שלום, זו דנה לוי, הטלפון שלי 054-7654321", at=now - timedelta(hours=2)))
            db.add(SvcMessage(ticket_id=t.id, kind="internal", source="internal", author="tech", text="התחברתי ל-192.168.1.20, סיסמת admin: Sup3rS3cret, תיקנתי פרופיל. דנה אישרה", at=now - timedelta(hours=1)))
            await db.commit()
    c.portal.call(msgs)
    assert c.post("/api/service-calls/tickets/SVT26000191/kms/draft", headers=h["tech"]).status_code == 403     # work write only
    d = c.post("/api/service-calls/tickets/SVT26000191/kms/draft", headers=h["worker"]).json()
    for bad in ("דנה", "לוי", "054-7654321", "192.168.1.20", "Sup3rS3cret", "SVT26000191", "svctest customer"):
        assert bad not in d["text"] and bad not in d["title"], bad
    assert "תיקנתי פרופיל" in d["text"] and "Outlook" in d["title"] and {r["key"] for r in d["removed"]} >= {"names", "phones", "ips", "secrets"}
    # save: only after «בדקתי»; scrubbed again on the server; a PERSONAL article of mine
    url = "/api/service-calls/tickets/SVT26000191/kms"
    assert c.post(url, headers=h["worker"], json={"title": d["title"], "text": d["text"]}).status_code == 422
    r = c.post(url, headers=h["worker"], json={"title": d["title"], "text": d["text"] + "\nהוספתי: הטלפון של דנה לוי 050-1112233", "checked": True}).json()
    assert r["link"].startswith("/internal-kms?open=") and r["removed"].get("phones") == 1

    async def article(aid):
        async with AsyncSessionLocal() as db:
            a = await db.get(KmsArticle, uuid_of(aid))
            return a.zone, str(a.owner_id), a.content, a.tags
    zone, owner, content, tags = c.portal.call(article, r["article_id"])
    assert zone == "personal" and owner == env.users["worker"] and tags == ["קריאות שירות"]
    assert "050-1112233" not in content and "דנה" not in content and "<h2>" in content
    card = c.get("/api/service-calls/tickets/SVT26000191", headers=h["worker"]).json()
    assert card["kms_on"] and any(e["kind"] == "kms_created" for e in card["events"])


def test_incidents(env, monkeypatch):
    from app.models.service_calls import SvcMessage, SvcOutbox
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000201", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), NAME="דנה")
    fake.put("SVT26000202", CUSTNAME="SVT999", CDES="Beta Corp", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), NAME="רון")
    fake.put("SVT26000203", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), NAME="מיכל")
    c.portal.call(_run, "full", fake, now)

    async def close_203():
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000203"))).scalars().first()
            t.state = "closed"
            await db.commit()
    c.portal.call(close_203)
    body = {"title": "SVT נפילת ספק אינטרנט", "notes": "פנימי: הספק X", "docnos": ["SVT26000201", "svt26000202", "SVT26000203", "NOPE1"]}
    assert c.post("/api/service-calls/incidents", headers=h["worker"], json=body).status_code == 403      # a manager only
    d = c.post("/api/service-calls/incidents", headers=h["lead"], json=body).json()
    inc = d["id"]
    assert sorted(d["result"]["added"]) == ["SVT26000201", "SVT26000202", "SVT26000203"] and d["result"]["skipped"][0]["docno"] == "NOPE1"
    d2 = c.post("/api/service-calls/incidents", headers=h["lead"], json={"title": "SVT another", "docnos": ["SVT26000201"]}).json()
    assert d2["result"]["skipped"][0]["why"].startswith("כבר בתקלה")                                       # one open incident per ticket
    up = f"/api/service-calls/incidents/{inc}/update"
    # no customer may be named in the base text — everybody gets it
    r = c.post(up, headers=h["lead"], json={"text": "התקלה אצל Beta Corp תוקנה", "dry_run": True})
    assert r.status_code == 422 and "Beta Corp" in r.json()["detail"]
    assert c.post(up, headers=h["worker"], json={"text": "x", "dry_run": True}).status_code == 403
    text = "שלום {contact}, יש תקלה אצל ספק האינטרנט ואנחנו מטפלים בה."
    pre = c.post(up, headers=h["lead"], json={"text": text, "dry_run": True}).json()
    assert pre["send"] == 2 and pre["skipped"] == [{"docno": "SVT26000203", "why": "הקריאה סגורה"}]
    texts = {p["docno"]: p["text"] for p in pre["preview"]}
    assert texts["SVT26000201"].startswith("שלום דנה") and texts["SVT26000202"].startswith("שלום רון")

    async def outbox_count():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(func.count()).select_from(SvcOutbox).join(SvcTicket, SvcTicket.id == SvcOutbox.ticket_id).where(SvcTicket.docno.like("SVT260002%")))).scalar()
    from sqlalchemy import func
    assert c.portal.call(outbox_count) == 0                                                               # the preview sends nothing
    res = c.post(up, headers=h["lead"], json={"text": text, "dry_run": False}).json()
    assert res["send"] == 2 and c.portal.call(outbox_count) == 2

    async def replies():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(SvcTicket.docno, SvcMessage.text).join(SvcMessage, SvcMessage.ticket_id == SvcTicket.id)
                                     .where(SvcTicket.docno.like("SVT260002%"), SvcMessage.kind == "reply"))).all()
            return dict(rows)
    rep = c.portal.call(replies)
    assert set(rep) == {"SVT26000201", "SVT26000202"} and "רון" not in rep["SVT26000201"] and "דנה" not in rep["SVT26000202"]
    card = c.get("/api/service-calls/tickets/SVT26000201", headers=h["worker"]).json()
    assert card["incident"]["title"].startswith("SVT") and card["incident"]["updates"][0]["text"] == text
    assert any(e["kind"] == "incident_update" for e in card["events"]) and "פנימי" not in str(card["incident"])
    det = c.get(f"/api/service-calls/incidents/{inc}", headers=h["tech"]).json()
    assert det["updates"][0]["sent"] == 2 and not det["can_manage"]
    # remove a ticket; close; no update after closing; the tickets stay open
    c.delete(f"/api/service-calls/incidents/{inc}/tickets/SVT26000203", headers=h["lead"])
    assert len(c.get(f"/api/service-calls/incidents/{inc}", headers=h["tech"]).json()["tickets"]) == 2
    c.post(f"/api/service-calls/incidents/{inc}/close", headers=h["lead"])
    assert c.post(up, headers=h["lead"], json={"text": text, "dry_run": True}).status_code == 409
    assert c.get("/api/service-calls/tickets/SVT26000201", headers=h["worker"]).json()["incident"] is None
    assert c.portal.call(_ticket, "SVT26000201")[0].state == "unassigned"


def test_dial_from_ticket(env, monkeypatch):
    """«התקשרות דרך המרכזייה» (owner 2026-11-21): the PBX rings MY phone and dials the ticket's contact — only the ticket's own numbers,
    the same rules as the journal (telephony rights, my number, no emergency / hidden / abroad), audited, an event on the ticket."""
    from app.routers import service_calls as router
    from app.routers import telephony_dial
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    rang = []

    class Pbx:
        async def call(self, op, args):
            rang.append((op, dict(args)))
    async def devices(db, ext):
        return Pbx(), 9, [{"ip": "10.0.0.50", "port": None}]
    monkeypatch.setattr(telephony_dial, "_my_devices", devices)

    async def setup():
        from app.routers.backup import get_or_create_settings
        async with AsyncSessionLocal() as db:
            ss = await get_or_create_settings(db)
            ss.module_settings = {**(ss.module_settings or {}), "telephony": True}      # put back by the fixture
            u = (await db.execute(select(User).where(User.username == f"{PREFIX}_phone"))).scalars().first()
            u.pbx_extension = "98761"
            await db.commit()
    c.portal.call(setup)
    fake = FakeClient()
    fake.put("SVT26000211", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), PHONENUM="+972-52-111-2233")
    fake.put("SVT26000212", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), PHONENUM="112")
    c.portal.call(_run, "full", fake, now)
    opts = c.get("/api/service-calls/tickets/SVT26000211/dial", headers=h["phone"]).json()
    assert opts["can"] and opts["numbers"][0]["which"] == "contact"
    assert c.get("/api/service-calls/tickets/SVT26000211/dial", headers=h["worker"]).json()["can"] is False        # no telephony rights
    assert c.post("/api/service-calls/tickets/SVT26000211/dial", headers=h["worker"], json={}).status_code == 403
    r = c.post("/api/service-calls/tickets/SVT26000211/dial", headers=h["phone"], json={"which": "contact"})
    assert r.status_code == 200 and rang[-1] == ("call.originate", {"ext": "98761", "number": "0521112233"})
    r = c.post("/api/service-calls/tickets/SVT26000211/dial", headers=h["phone"], json={"which": "contact", "device": "10.0.0.50:"})
    assert r.status_code == 200 and rang[-1][1]["contact"] == {"ip": "10.0.0.50", "port": None}
    assert c.post("/api/service-calls/tickets/SVT26000211/dial", headers=h["phone"], json={"which": "employee_mobile"}).status_code == 422   # no such number
    assert c.post("/api/service-calls/tickets/SVT26000212/dial", headers=h["phone"], json={"which": "contact"}).status_code == 422          # emergency
    assert c.get("/api/service-calls/tickets/SVT26000212/dial", headers=h["phone"]).json()["numbers"] == []
    assert len(rang) == 2
    card = c.get("/api/service-calls/tickets/SVT26000211", headers=h["phone"]).json()
    assert sum(1 for e in card["events"] if e["kind"] == "call_dialed") == 2

    async def audit():
        from sqlalchemy import text as sql
        async with AsyncSessionLocal() as db:
            return (await db.execute(sql("SELECT count(*) FROM audit_logs WHERE action = 'PBX_CALL_DIAL' AND target_id = 'SVT26000211'"))).scalar()
    assert c.portal.call(audit) >= 2


def test_vip_factor_manager_close_and_lab_parts(env, monkeypatch):
    """§5.3: for a VIP the rules fire at `vip_factor_pct` % of the threshold; §9: the manager of the day closes with an open required
    task (with a reason); §11: the lab's days do not count «ממתין לחלקים»."""
    from app.models.service_calls import SvcEvent, SvcLabJob, SvcRuleHit, SvcTask
    from app.routers import service_calls as router
    from app.services.service_calls import rules, sla
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    s = c.put("/api/service-calls/settings", headers=h["admin"], json={"auto_rules": {"vip_factor_pct": 50}, "unassigned_alert_min": 60}).json()
    assert s["auto_rules"]["vip_factor_pct"] == 50
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"auto_rules": {"vip_factor_pct": 5}}).status_code == 422
    fake = FakeClient()
    fake.put("SVT26000221", STARTDATE=_t(now - timedelta(minutes=40)), STATUSDATE=_t(now - timedelta(minutes=40)), TECHNICIANLOGIN="מעבדה", CALLTYPECODE="VIP")
    fake.put("SVT26000222", STARTDATE=_t(now - timedelta(minutes=40)), STATUSDATE=_t(now - timedelta(minutes=40)), TECHNICIANLOGIN="מעבדה")
    fake.put("SVT26000223", STARTDATE=_t(now - timedelta(days=2)), STATUSDATE=_t(now - timedelta(days=2)), CALLTYPECODE="VIP")
    fake.put("SVT26000224", STARTDATE=_t(now - timedelta(days=2)), STATUSDATE=_t(now - timedelta(days=2)))
    fake.put("SVT26000225", STARTDATE=_t(now - timedelta(days=6)), STATUSDATE=_t(now - timedelta(days=6)))
    c.portal.call(_run, "full", fake, now)
    for d in ("SVT26000223", "SVT26000224"):
        card = c.get(f"/api/service-calls/tickets/{d}", headers=h["worker"]).json()
        c.post(f"/api/service-calls/tickets/{d}/take", headers=h["worker"], json={"version": card["version"]})

    async def still(hours):
        async with AsyncSessionLocal() as db:
            for t in (await db.execute(select(SvcTicket).where(SvcTicket.docno.in_(["SVT26000223", "SVT26000224"])))).scalars():
                t.state_since = t.last_tech_at = datetime.now(timezone.utc) - timedelta(hours=hours)
            await db.commit()
    c.portal.call(still, 13)

    async def hits():
        async with AsyncSessionLocal() as db:
            only = list((await db.execute(select(SvcTicket.id).where(SvcTicket.docno.like("SVT2600022%")))).scalars())
            await rules.evaluate(db, only=only)
            return sorted((r, d) for r, d in (await db.execute(select(SvcRuleHit.rule, SvcTicket.docno).join(SvcTicket, SvcTicket.id == SvcRuleHit.ticket_id)
                                                                .where(SvcTicket.id.in_(only)))).all())
    got = c.portal.call(hits)
    assert ("unassigned_long", "SVT26000221") in got and ("unassigned_long", "SVT26000222") not in got     # VIP: 30 of 60 minutes
    assert ("stale", "SVT26000223") in got and ("stale", "SVT26000224") not in got                         # VIP: 12 of 24 hours
    # the manager's exception: an open required task blocks «נסגרה» — except the manager of the day, with a reason
    card = c.get("/api/service-calls/tickets/SVT26000224", headers=h["worker"]).json()
    c.post("/api/service-calls/tickets/SVT26000224/tasks", headers=h["worker"], json={"title": "SVT לגבות לפני", "required": True})
    body = {"version": card["version"], "state": "closed", "close_code": "solved"}
    r = c.post("/api/service-calls/tickets/SVT26000224/state", headers=h["worker"], json=body)
    assert r.status_code == 422 and "המנהל התורן" in r.json()["detail"]
    assert c.post("/api/service-calls/tickets/SVT26000224/state", headers=h["worker"], json={**body, "override_reason": "x"}).status_code == 403
    v = c.get("/api/service-calls/tickets/SVT26000224", headers=h["lead"]).json()["version"]
    card = c.post("/api/service-calls/tickets/SVT26000224/state", headers=h["lead"], json={**body, "version": v, "override_reason": "הלקוח ויתר על הגיבוי"}).json()
    assert card["state"] == "closed" and card["owner"] == f"{PREFIX}_worker"
    ev = [e for e in card["events"] if e["kind"] == "state"][0]
    assert ev["data"]["override"] == "הלקוח ויתר על הגיבוי" and ev["data"]["task"] == "SVT לגבות לפני"
    # the lab without «ממתין לחלקים»: 2 working days (24/7) from receiving, 4 of the 5 days waited for a part
    pol = {"hours": "24x7", "lab_days": 2}
    c.put("/api/service-calls/settings", headers=h["admin"], json={"sla": {"policies": {"default": pol}}})

    async def lab(stop):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000225"))).scalars().first()
            n = datetime.now(timezone.utc)
            if not (await db.execute(select(SvcLabJob).where(SvcLabJob.ticket_id == t.id))).scalars().first():
                db.add(SvcLabJob(ticket_id=t.id, step="external", received_at=n - timedelta(days=5), step_since=n - timedelta(days=1)))
                # an event of before 2026-11-25 (the old label, no key) still counts as «ממתין לחלקים»
                db.add(SvcEvent(ticket_id=t.id, kind="lab_step", source="portal", at=n - timedelta(days=4), data={"after": cfg.LAB_WAITING_OLD}))
                db.add(SvcEvent(ticket_id=t.id, kind="lab_step", source="portal", at=n - timedelta(days=1), data={"after": cfg.LAB_STEPS["external"], "step": "external"}))
            from sqlalchemy import null
            t.state, t.sla, t.sla_status = "lab", null(), null()          # SQL NULL (None would store JSON null)
            await db.commit()
            await sla.evaluate(db, only=[t.id])
            if not stop:
                t.sla = {**t.sla, "lab_stop_parts": False}
                t.sla_status = null()
                await db.commit()
                await sla.evaluate(db, only=[t.id])
            await db.refresh(t)
            return t.sla_status["lab"]
    held = c.portal.call(lab, True)
    assert not held["breached"] and held["due_at"]                     # 2 + 4 waited days → not late yet
    plain = c.portal.call(lab, False)
    assert plain["breached"]                                           # counting the waiting days it is late


def test_followers_and_mentions(env, monkeypatch):
    """Т16 (5a-3): a mention in an internal note — «לידיעה» (seen) / «נדרשת תשובה עד» (answered, late → the asker too); «מעקב»: changes by
    others since the follower last opened the card. Inside the portal only."""
    from app.models.service_calls import SvcMention
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h, u = env.client, env.h, env.users
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000231", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)))
    c.portal.call(_run, "full", fake, now)
    url = "/api/service-calls/tickets/SVT26000231/notes"
    soon = (now + timedelta(hours=2)).isoformat()
    assert c.post(url, headers=h["worker"], json={"text": "x", "mentions": [{"user_id": u["worker"], "kind": "info"}]}).status_code == 422   # not oneself
    assert c.post(url, headers=h["worker"], json={"text": "x", "mentions": [{"user_id": u["other"], "kind": "answer"}]}).status_code == 422   # a due time
    card = c.post(url, headers=h["worker"], json={"text": "מי מכיר את הראוטר הזה?", "mentions": [
        {"user_id": u["other"], "kind": "answer", "due_at": soon}, {"user_id": u["lead"], "kind": "info"}]}).json()
    assert len(card["team"]["mentions"]) == 2 and any(e["kind"] == "mention" for e in card["events"])
    bell = lambda who: [i["title"] for i in c.get("/api/notifications", headers=h[who]).json()["items"] if "SVT26000231" in i["title"]]   # noqa: E731
    assert "נדרשת תשובה ממך: SVT26000231" in bell("other") and "לידיעה: SVT26000231" in bell("lead") and bell("worker") == []
    other_card = c.get("/api/service-calls/tickets/SVT26000231", headers=h["other"]).json()
    ask = [m for m in other_card["team"]["mentions"] if m["to_me"]][0]
    info = [m for m in c.get("/api/service-calls/tickets/SVT26000231", headers=h["lead"]).json()["team"]["mentions"] if m["to_me"]][0]
    assert c.post(f"/api/service-calls/mentions/{ask['id']}/answer", headers=h["lead"], json={"text": "x"}).status_code == 404     # not his
    assert c.post(f"/api/service-calls/mentions/{ask['id']}/seen", headers=h["other"]).status_code == 409                         # an answer is answered
    card = c.post(f"/api/service-calls/mentions/{ask['id']}/answer", headers=h["other"], json={"text": "כן, צריך לאפס"}).json()
    assert any(m["kind"] == "internal" and m["text"].startswith("↩ תשובה ל-") for m in card["messages"]) and bell("other") == []
    c.post(f"/api/service-calls/mentions/{info['id']}/seen", headers=h["lead"])
    assert bell("lead") == []
    # late: the asker gets it too
    c.post(url, headers=h["worker"], json={"text": "דחוף", "mentions": [{"user_id": u["other"], "kind": "answer", "due_at": soon}]})

    async def overdue():
        async with AsyncSessionLocal() as db:
            m = (await db.execute(select(SvcMention).where(SvcMention.state == "open", SvcMention.to_id == uuid_of(u["other"])))).scalars().first()
            m.due_at = datetime.now(timezone.utc) - timedelta(minutes=5)
            await db.commit()
    c.portal.call(overdue)
    assert "לא נענית בזמן: SVT26000231" in bell("worker")
    # «מעקב»: a follower sees changes by others until he opens the card; his own do not count
    c.post("/api/service-calls/tickets/SVT26000231/follow", headers=h["lead"], json={"on": True})
    assert not any(x.startswith("עדכון בקריאה שבמעקב") for x in bell("lead"))
    async def event_by(who):                 # an action without opening the card (a mass action, a rule…)
        from app.models.service_calls import SvcEvent
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000231"))).scalars().first()
            db.add(SvcEvent(ticket_id=t.id, kind="note", source="portal", user_id=uuid_of(u[who]), at=datetime.now(timezone.utc) + timedelta(seconds=1), data={}))
            await db.commit()
    c.portal.call(event_by, "lead")
    assert not any(x.startswith("עדכון בקריאה שבמעקב") for x in bell("lead"))       # his own change is not news
    c.post(url, headers=h["worker"], json={"text": "שינוי של אחר"})
    assert "עדכון בקריאה שבמעקב: SVT26000231" in bell("lead")
    card = c.get("/api/service-calls/tickets/SVT26000231", headers=h["lead"]).json()
    assert card["team"]["following"] and not any(x.startswith("עדכון בקריאה שבמעקב") for x in bell("lead"))
    # a colleague adds me; only I stop following
    c.post("/api/service-calls/tickets/SVT26000231/follow", headers=h["worker"], json={"on": True, "user_id": u["other"]})
    assert c.post("/api/service-calls/tickets/SVT26000231/follow", headers=h["worker"], json={"on": False, "user_id": u["other"]}).status_code == 403
    c.post("/api/service-calls/tickets/SVT26000231/follow", headers=h["other"], json={"on": False})
    names = {f["name"] for f in c.get("/api/service-calls/tickets/SVT26000231", headers=h["worker"]).json()["team"]["followers"]}
    assert f"{PREFIX}_other" not in names and f"{PREFIX}_lead" in names


def test_tags_due_and_bulk(env, monkeypatch):
    """5a-5: labels (anyone who works on tickets), «מועד יעד» (the owner / the manager, the owner's bell once passed), both in mass
    actions — preview first, each ticket through its own function."""
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    for d in ("SVT26000241", "SVT26000242"):
        fake.put(d, STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)))
    c.portal.call(_run, "full", fake, now)
    card = c.get("/api/service-calls/tickets/SVT26000241", headers=h["worker"]).json()
    c.post("/api/service-calls/tickets/SVT26000241/take", headers=h["worker"], json={"version": card["version"]})
    # labels
    card = c.put("/api/service-calls/tickets/SVT26000241/tags", headers=h["other"], json={"add": ["  רשת ", "SVT-דחוף", "רשת"]}).json()
    assert card["tags"] == ["רשת", "SVT-דחוף"] and any(e["kind"] == "tags" for e in card["events"])
    card = c.put("/api/service-calls/tickets/SVT26000241/tags", headers=h["other"], json={"remove": ["רשת"]}).json()
    assert card["tags"] == ["SVT-דחוף"]
    assert c.put("/api/service-calls/tickets/SVT26000241/tags", headers=h["other"], json={"add": [f"t{i}" for i in range(10)]}).status_code == 422
    assert c.put("/api/service-calls/tickets/SVT26000241/tags", headers=h["tech"], json={"add": ["x"]}).status_code == 403
    q = c.get("/api/service-calls/tickets", headers=h["tech"], params={"tag": "SVT-דחוף"}).json()
    assert [r["docno"] for r in q["rows"]] == ["SVT26000241"] and q["rows"][0]["tags"] == ["SVT-דחוף"]
    assert "SVT-דחוף" in c.get("/api/service-calls/tags", headers=h["tech"]).json()["tags"]
    # «מועד יעד»: the owner or the manager; the owner's bell once it passed
    soon = (now + timedelta(hours=3)).isoformat()
    assert c.put("/api/service-calls/tickets/SVT26000241/due", headers=h["other"], json={"due_at": soon}).status_code == 403
    card = c.put("/api/service-calls/tickets/SVT26000241/due", headers=h["worker"], json={"due_at": soon}).json()
    assert card["due_at"] and card["can_due"]
    past = (now - timedelta(minutes=5)).isoformat()
    c.put("/api/service-calls/tickets/SVT26000241/due", headers=h["lead"], json={"due_at": past})
    bell = [i["title"] for i in c.get("/api/notifications", headers=h["worker"]).json()["items"]]
    assert "עבר מועד היעד: SVT26000241" in bell
    # mass actions: a label on both (preview, then run); a target date only on mine / by the manager
    docs = ["SVT26000241", "SVT26000242"]
    pre = c.post("/api/service-calls/bulk", headers=h["other"], json={"action": "tag_add", "docnos": docs, "tag": "SVT-מבצע", "dry_run": True}).json()
    assert pre["ok"] == 2 and all("תתווסף" in r["text"] for r in pre["rows"])
    assert c.get("/api/service-calls/tickets/SVT26000242", headers=h["tech"]).json()["tags"] == []        # a preview changes nothing
    c.post("/api/service-calls/bulk", headers=h["other"], json={"action": "tag_add", "docnos": docs, "tag": "SVT-מבצע", "dry_run": False})
    assert "SVT-מבצע" in c.get("/api/service-calls/tickets/SVT26000242", headers=h["tech"]).json()["tags"]
    again = c.post("/api/service-calls/bulk", headers=h["other"], json={"action": "tag_add", "docnos": docs, "tag": "SVT-מבצע", "dry_run": True}).json()
    assert again["ok"] == 0 and all(r["text"] == "כבר יש" for r in again["rows"])
    assert c.post("/api/service-calls/bulk", headers=h["other"], json={"action": "tag_add", "docnos": docs, "dry_run": True}).status_code == 422
    r = c.post("/api/service-calls/bulk", headers=h["worker"], json={"action": "due", "docnos": docs, "due_at": soon, "dry_run": False}).json()
    assert {x["docno"]: x["ok"] for x in r["rows"]} == {"SVT26000241": True, "SVT26000242": False}
    r = c.post("/api/service-calls/bulk", headers=h["lead"], json={"action": "due", "docnos": docs, "due_at": soon, "dry_run": False}).json()
    assert r["ok"] == 2 and c.get("/api/service-calls/tickets/SVT26000242", headers=h["tech"]).json()["due_at"]
    r = c.post("/api/service-calls/bulk", headers=h["other"], json={"action": "tag_remove", "docnos": docs, "tag": "SVT-מבצע", "dry_run": False}).json()
    assert r["ok"] == 2


def test_priority_attachments_list_and_open(env, monkeypatch, tmp_path):
    """Owner 2026-11-22: the ticket's attachments in Priority. The list comes with the body (no file content, no extra call); a file is
    read from Priority only when a person opens it (one call «svc_file» in the worker), then kept and served as an attachment."""
    import base64
    from app.routers import service_calls as router
    from app.services.service_calls import files as svc_files, prio_files
    monkeypatch.setattr(svc_files, "STORE", tmp_path)
    queued = []
    monkeypatch.setattr(router, "_queue_files", lambda: queued.append(1))
    monkeypatch.setattr(sync, "hot_now", lambda: {"SVT26000061"})
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    pdf = b"%PDF-1.4\n%svt\n"
    fake = FakeClient()
    fake.put("SVT26000061", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), _body="<p>שלום</p>", _files=[
        {"EXTFILENUM": 1, "EXTFILEDES": "דוח.pdf", "SUFFIX": "pdf", "FILESIZE": len(pdf), "UDATE": _t(now - timedelta(minutes=50)),
         "_data": "data:application/pdf;base64," + base64.b64encode(pdf).decode()},
        {"EXTFILENUM": 2, "EXTFILEDES": "scan.jpg", "SUFFIX": "jpg", "FILESIZE": 10, "UDATE": _t(now - timedelta(minutes=40)),
         "_data": "../../system/mail/202611/scan.jpg"}])
    res, ops = c.portal.call(_run, "full", fake, now)
    assert res["ok"] and "svc_file" not in ops
    card = c.get("/api/service-calls/tickets/SVT26000061", headers=h["worker"]).json()
    files = {f["name"]: f for f in card["prio_files"]}
    assert set(files) == {"דוח.pdf", "scan.jpg"} and files["דוח.pdf"]["size"] == len(pdf) and files["דוח.pdf"]["state"] is None
    url = f"/api/service-calls/tickets/SVT26000061/prio-files/{files['דוח.pdf']['id']}/fetch"
    assert c.post(url, headers=h["none"]).status_code == 403
    assert c.post(f"/api/service-calls/tickets/SVT26000060/prio-files/{files['דוח.pdf']['id']}/fetch", headers=h["worker"]).status_code == 404
    assert c.get(f"/api/service-calls/prio-files/{files['דוח.pdf']['id']}", headers=h["worker"]).status_code == 409
    r = c.post(url, headers=h["worker"]).json()
    assert r["state"] == "pending" and not r["ready"] and queued == [1]
    assert c.post(url, headers=h["worker"]).json()["state"] == "pending" and queued == [1]     # already on its way — not asked twice
    c.post(f"/api/service-calls/tickets/SVT26000061/prio-files/{files['scan.jpg']['id']}/fetch", headers=h["worker"])

    async def work():
        async with AsyncSessionLocal() as db:
            ops = []
            return await prio_files.fetch_pending(db, fake, ops.append), ops
    counts, ops = c.portal.call(work)
    assert ops == ["svc_file", "svc_file"] and counts == {"ready": 1, "unavailable": 1}
    r = c.post(url, headers=h["worker"]).json()
    assert r["ready"] and r["state"] == "ready" and queued == [1, 1]
    d = c.get(f"/api/service-calls/prio-files/{files['דוח.pdf']['id']}", headers=h["worker"])
    assert d.status_code == 200 and d.content == pdf and d.headers["content-type"] == "application/pdf"
    assert d.headers["content-disposition"].startswith("attachment;") and d.headers["x-content-type-options"] == "nosniff"
    assert c.get(f"/api/service-calls/prio-files/{files['דוח.pdf']['id']}", headers=h["none"]).status_code == 403
    card = c.get("/api/service-calls/tickets/SVT26000061", headers=h["worker"]).json()
    scan = [f for f in card["prio_files"] if f["name"] == "scan.jpg"][0]
    assert scan["state"] == "unavailable" and "Priority" in scan["error"]
    assert all(m == "GET" for m in fake.methods)                    # nothing is ever written to Priority
    # the next read: a new file → a timeline event; the removed one is hidden
    fake.rows["SVT26000061"]["_files"] = [fake.rows["SVT26000061"]["_files"][0],
                                          {"EXTFILENUM": 3, "EXTFILEDES": "image001.png", "SUFFIX": "png", "FILESIZE": 5, "UDATE": _t(now), "_data": ""}]
    c.portal.call(_run, "full", fake, now + timedelta(minutes=1))
    card = c.get("/api/service-calls/tickets/SVT26000061", headers=h["worker"]).json()
    assert sorted(f["name"] for f in card["prio_files"]) == ["image001.png", "דוח.pdf"]
    assert "נוסף קובץ לקריאה ב-Priority" in [e["text"] for e in card["events"]]
    # a data: URI is read, a path is not; a file that is not what its extension says is served as bytes
    assert prio_files.parse("../x.jpg") is None and prio_files.parse("data:text/plain;base64,aGk=") == ("text/plain", b"hi")
    assert prio_files.served_type("a.pdf", b"<html>") == "application/octet-stream" and prio_files.served_type("a.exe", b"MZ") == "application/octet-stream"


def test_files_internal_quote_agreement(env, monkeypatch, tmp_path):
    """5b-1: files kept by the portal — an internal file (anyone who works on tickets; removed only by the uploader or the manager,
    hidden, never deleted), the quote's PDF / approval, a signed agreement (its own permission). Type checked by extension AND
    content; served only as an attachment with the object's permission."""
    from app.routers import service_calls as router
    from app.services.service_calls import files as svc_files
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    assert "uploads" not in svc_files.STORE.parts          # never under data/uploads — nginx serves it as /static without a sign-in
    monkeypatch.setattr(svc_files, "STORE", tmp_path)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000251", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)))
    c.portal.call(_run, "full", fake, now)
    pdf = b"%PDF-1.4\n%test\n"
    up = lambda who, name, data, url="/api/service-calls/tickets/SVT26000251/files", **form: c.post(url, headers=h[who], files={"file": (name, data)}, data=form)
    # an internal file
    assert up("tech", "a.pdf", pdf).status_code == 403
    assert up("worker", "page.html", b"<html></html>").status_code == 422
    assert up("worker", "fake.pdf", b"<html><script>x</script>").status_code == 422          # extension says PDF, content does not
    assert up("worker", "notes.txt", b"<svg onload=alert(1)>").status_code == 422
    assert up("worker", "empty.txt", b"").status_code == 422
    monkeypatch.setattr(svc_files, "MAX_BYTES", 10)
    assert up("worker", "big.pdf", pdf).status_code == 413
    monkeypatch.setattr(svc_files, "MAX_BYTES", 25 * 1024 * 1024)
    card = up("worker", "../../etc/דוח בדיקה.pdf", pdf).json()
    f = card["files"][0]
    assert f["name"] == "דוח בדיקה.pdf" and f["kind"] == "internal" and f["can_remove"] and any(e["kind"] == "file" for e in card["events"])
    assert len(list(tmp_path.iterdir())) == 1 and oct(next(tmp_path.iterdir()).stat().st_mode & 0o777) == "0o600"
    r = c.get(f"/api/service-calls/files/{f['id']}", headers=h["tech"])
    assert r.status_code == 200 and r.content == pdf and r.headers["content-disposition"].startswith("attachment")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["content-type"].startswith("application/pdf")
    assert c.get(f"/api/service-calls/files/{f['id']}", headers=h["none"]).status_code == 404
    assert c.get(f"/api/service-calls/files/{f['id']}", headers=h["contract"]).status_code == 200    # service_calls.work read
    assert c.get("/api/service-calls/tickets/SVT26000251", headers=h["other"]).json()["files"][0]["can_remove"] is False
    assert c.delete(f"/api/service-calls/files/{f['id']}", headers=h["other"]).status_code == 403
    assert c.delete(f"/api/service-calls/files/{f['id']}", headers=h["tech"]).status_code == 404
    assert c.delete(f"/api/service-calls/files/{f['id']}", headers=h["lead"]).json()["ok"]              # the manager may
    card = c.get("/api/service-calls/tickets/SVT26000251", headers=h["worker"]).json()
    assert card["files"] == [] and any(e["kind"] == "file_removed" for e in card["events"])
    assert len(list(tmp_path.iterdir())) == 1                                                        # hidden, never deleted
    assert c.get(f"/api/service-calls/files/{f['id']}", headers=h["worker"]).status_code == 404
    # the quote's PDF and the approval
    card = c.post("/api/service-calls/tickets/SVT26000251/take", headers=h["worker"], json={"version": card["version"]}).json()
    card = c.post("/api/service-calls/tickets/SVT26000251/quote", headers=h["worker"], json={"version": card["version"], "description": "SVT"}).json()
    qid = card["quote"]["id"]
    qurl = f"/api/service-calls/quotes/{qid}/files"
    assert up("worker", "q.png", b"\x89PNG\r\n\x1a\n...", qurl, kind="quote").status_code == 422        # the quote itself: PDF only
    assert up("worker", "q.pdf", pdf, qurl, kind="internal").status_code == 422
    card = up("worker", "PQ26000123.pdf", pdf, qurl, kind="quote").json()
    assert up("other", "ok.png", b"\x89PNG\r\n\x1a\nxx", qurl, kind="quote_ok").status_code == 403     # not his ticket, no «הצעות מחיר»
    card = up("fieldrw", "ok.png", b"\x89PNG\r\n\x1a\nxx", qurl, kind="quote_ok").json()
    assert [x["kind"] for x in card["quote"]["files"]] == ["quote", "quote_ok"] and card["files"] == []
    # a signed agreement: only «service_calls.agreements»
    terms = {"hours": "24x7", "targets": {"normal": {"response_min": 120, "resolve_min": 1200}}}
    d = c.post("/api/service-calls/agreements", headers=h["contract"], json={"company_id": env.cid, "valid_from": "2026-11-01", "terms": terms}).json()
    ag = [a for a in d["agreements"] if a["company_id"] == env.cid][-1]
    aurl = f"/api/service-calls/agreements/{ag['id']}/files"
    assert up("worker", "signed.pdf", pdf, aurl).status_code == 403
    assert up("contract", "signed.zip", b"PK\x03\x04", aurl).status_code == 422
    d = up("contract", "signed.pdf", pdf, aurl).json()
    af = [a for a in d["agreements"] if a["id"] == ag["id"]][0]["files"][0]
    assert c.get(f"/api/service-calls/files/{af['id']}", headers=h["worker"]).status_code == 404        # work rights do not open an agreement
    assert c.get(f"/api/service-calls/files/{af['id']}", headers=h["contract"]).content == pdf
    assert c.delete(f"/api/service-calls/files/{af['id']}", headers=h["contract"]).json()["ok"]


def test_trip_assigns_and_delivery_note(env, monkeypatch, tmp_path):
    """Owner 2026-11-24: choosing who goes out on «יציאות לשטח» is «משויכת» to him — the former owner's timer stops, the timeline says
    «שובצה לטכנאי היוצא», he gets the pop-up; then the visit's technician (or the ticket's owner, or «יציאות לשטח» in writing) uploads
    the signed delivery note («תעודת משלוח חתומה» — a scan or a photo), kept with the visit."""
    from app.routers import service_calls as router
    from app.services.service_calls import files as svc_files
    from app.services.service_calls import routes
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    monkeypatch.setattr(svc_files, "STORE", tmp_path)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000261", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)))
    c.portal.call(_run, "full", fake, now)
    url = "/api/service-calls/tickets/SVT26000261"
    get = lambda who: c.get(url, headers=h[who]).json()
    c.post(f"{url}/take", headers=h["worker"], json={"version": get("worker")["version"]})
    card = c.post(f"{url}/onsite", headers=h["worker"], json={"version": get("worker")["version"], "what": "החלפת מדפסת", "address": "הרצל 1"}).json()
    vid = card["visit"]["id"]
    c.post(f"{url}/timer/start", headers=h["worker"], json={})               # the owner works on it while it waits for a trip
    assert c.get("/api/service-calls/timer", headers=h["worker"]).json()["docno"] == "SVT26000261"
    assert card["visit"]["can_upload"] is False and card["visit"]["files"] == []
    pdf = b"%PDF-1.4\n%test\n"
    up = lambda who, name="dn.pdf", data=pdf: c.post(f"/api/service-calls/visits/{vid}/files", headers=h[who], files={"file": (name, data)})
    assert up("worker").status_code == 409                                     # nobody chosen to go out yet
    today = routes.today_il().isoformat()
    assert c.post("/api/service-calls/field/plan", headers=h["fieldrw"], json={"day": today, "user_id": env.users["other"], "visit_ids": [vid]}).json() == {"planned": 1}
    card = get("other")
    assert card["owner"] == f"{PREFIX}_other" and card["mine"] and card["state"] == "onsite"
    assert any(e["kind"] == "trip_assigned" and e["text"] == "שובצה לטכנאי היוצא" for e in card["events"])
    assert c.get("/api/service-calls/timer", headers=h["worker"]).json() == {"running": False}   # the former owner's timer stopped
    pop = c.get("/api/service-calls/assigned/mine", headers=h["other"]).json()["items"]
    assert [i["docno"] for i in pop] == ["SVT26000261"] and pop[0]["note"].startswith("יציאה ללקוח")
    assert "SVT26000261" in [r["docno"] for r in c.get("/api/service-calls/tickets", headers=h["other"], params={"mine": True}).json()["rows"]]
    # the delivery note
    assert card["visit"]["can_upload"] is True and get("worker")["visit"]["can_upload"] is False
    assert up("worker").status_code == 403                                     # no longer his, no «יציאות לשטח»
    assert up("tech").status_code == 403                                       # read only
    assert up("other", "dn.zip", b"PK\x03\x04").status_code == 422             # a scan or a photo only
    v = up("other", "תעודה.jpg", b"\xff\xd8\xff\xe0xx").json()
    assert [(f["kind"], f["kind_label"]) for f in v["files"]] == [("delivery", "תעודת משלוח חתומה")] and v["can_upload"]
    assert up("fieldrw").status_code == 200
    my = c.get("/api/service-calls/field/my", headers=h["other"]).json()
    assert len(my["visits"][0]["files"]) == 2 and my["visits"][0]["can_upload"]
    board = c.get("/api/service-calls/field", headers=h["fieldrw"]).json()
    assert len([v for v in board["planned"] if v["id"] == vid][0]["files"]) == 2
    card = get("other")
    assert len(card["visit"]["files"]) == 2 and card["files"] == [] and any(e["kind"] == "file" for e in card["events"])
    fid = card["visit"]["files"][0]["id"]
    assert c.get(f"/api/service-calls/files/{fid}", headers=h["tech"]).status_code == 200
    # planning the same technician again is not a new assignment
    c.post(f"/api/service-calls/visits/{vid}/unplan", headers=h["fieldrw"])
    c.post("/api/service-calls/field/plan", headers=h["fieldrw"], json={"day": today, "user_id": env.users["other"], "visit_ids": [vid]})
    assert len([e for e in get("other")["events"] if e["kind"] == "trip_assigned"]) == 1
    # a visit added later the same day goes to the end of his lane (owner 2026-11-24: the order goes on, it does not start at 1 again)
    async def second_visit():
        from app.models.service_calls import SvcTicket as T, SvcVisit as V
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(T).where(T.docno == "SVT26000261"))).scalars().first()
            v = V(ticket_id=t.id, status="pool", address="הרצל 2", what="עוד ביקור")
            db.add(v)
            await db.commit()
            return v.id
    vid2 = c.portal.call(second_visit)
    c.post("/api/service-calls/field/plan", headers=h["fieldrw"], json={"day": today, "user_id": env.users["other"], "visit_ids": [vid2]})
    orders = {v["id"]: v["order_no"] for v in c.get("/api/service-calls/field/my", headers=h["other"]).json()["visits"]}
    assert orders[vid] == 1 and orders[vid2] == 2


def test_ai_assist_option(env, monkeypatch):
    """5c-2: Claude for a ticket is an option (off → 409); the text sent is scrubbed (names, phones, e-mails, passwords, the number);
    a summary / a draft (writers only) / similar closed tickets come back as suggestions — nothing stored or sent; audited."""
    import json as _json
    from types import SimpleNamespace as NS
    from app.routers import service_calls as router
    from app.services.service_calls import assist
    from app.services.voice_ai import brain
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    sent: list[dict] = []
    answers: dict = {}

    class FakeMessages:
        async def create(self, **kw):
            sent.append(kw)
            kind = "summary" if "problem" in kw["output_config"]["format"]["schema"]["properties"] else \
                   "draft" if "reply" in kw["output_config"]["format"]["schema"]["properties"] else "similar"
            return NS(content=[NS(type="text", text=_json.dumps(answers[kind], ensure_ascii=False))], stop_reason="end_turn",
                      usage=NS(input_tokens=100, output_tokens=20), model=kw["model"])

    spent: list = []
    monkeypatch.setattr(assist, "api_key", lambda: _async("sk-test"))
    monkeypatch.setattr(brain, "client_for", lambda key, timeout=25.0: NS(messages=FakeMessages()))
    monkeypatch.setattr(brain, "_answered", lambda model, msg, source, checked=False: _async(spent.append((model, source))))
    fake = FakeClient()
    fake.put("SVT26000261", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), DETAILS="מדפסת לא מדפיסה במשרד",
             NAME="דנה לוי", PHONENUM="050-1234567")
    fake.put("SVT26000262", STARTDATE=_t(now - timedelta(days=9)), STATUSDATE=_t(now - timedelta(days=8)), DETAILS="מדפסת לא מדפיסה בכלל")
    c.portal.call(_run, "full", fake, now)

    async def prep():
        async with AsyncSessionLocal() as db:
            from app.models.service_calls import SvcMessage
            t1 = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000261"))).scalars().one()
            t2 = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000262"))).scalars().one()
            t2.state, t2.closed_at = "closed", now - timedelta(days=8)
            db.add(SvcMessage(ticket_id=t1.id, kind="customer", source="bots", text="שלום, זו דנה לוי, 050-1234567, dana@example.com. סיסמה: Secret123! הקריאה SVT26000261",
                              at=now - timedelta(hours=1)))
            db.add(SvcMessage(ticket_id=t2.id, kind="reply", source="portal", text="הוחלף הטונר והמדפסת עובדת", at=now - timedelta(days=8)))
            await db.commit()
    c.portal.call(prep)
    url = "/api/service-calls/tickets/SVT26000261/assist/"
    assert c.post(url + "summary", headers=h["worker"]).status_code == 409                       # off by default
    assert c.get("/api/service-calls/tickets/SVT26000261", headers=h["worker"]).json()["ai_on"] is False
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"ai": {"enabled": True, "model": "gpt-4"}}}).status_code == 422
    st = c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"ai": {"enabled": True, "model": "claude-sonnet-5-5"}}}).json()
    assert st["options"]["ai"] == {"enabled": True, "model": "claude-sonnet-5-5"}
    assert c.get("/api/service-calls/tickets/SVT26000261", headers=h["worker"]).json()["ai_on"] is True
    answers["summary"] = {"problem": "המדפסת לא מדפיסה", "checked": "", "blocking": "", "now": "לבדוק טונר"}
    r = c.post(url + "summary", headers=h["tech"]).json()
    assert r["summary"]["problem"] == "המדפסת לא מדפיסה" and r["model"] == "claude-sonnet-5-5" and spent[-1] == ("claude-sonnet-5-5", "svc")
    text = sent[-1]["messages"][0]["content"]
    for leak in ("דנה", "050-1234567", "dana@example.com", "Secret123!", "SVT26000261", PREFIX + " Alpha"):
        assert leak not in text, leak
    assert "מדפסת" in text
    # a draft: only who may write; the instruction is scrubbed too; nothing goes to the outbox / messages
    assert c.post(url + "draft", headers=h["tech"]).status_code == 403
    answers["draft"] = {"reply": "שלום, נבדוק את הטונר ונחזור אליכם."}
    r = c.post(url + "draft", headers=h["worker"], json={"instruction": "לציין שדנה לוי תקבל טלפון"}).json()
    assert r["reply"].startswith("שלום") and "דנה" not in sent[-1]["messages"][0]["content"]
    card = c.get("/api/service-calls/tickets/SVT26000261", headers=h["worker"]).json()
    assert card["outbox"] == [] and not any(m["kind"] == "reply" for m in card["messages"])
    # similar: the portal finds closed tickets; Claude says which are relevant
    answers["similar"] = {"items": [{"ref": "T1", "relevant": True, "solution": "הוחלף הטונר"}, {"ref": "T9", "relevant": True, "solution": "x"}]}
    r = c.post(url + "similar", headers=h["tech"]).json()
    assert [i["docno"] for i in r["items"]] == ["SVT26000262"] and r["items"][0]["solution"] == "הוחלף הטונר"
    assert "הוחלף הטונר והמדפסת עובדת" in sent[-1]["messages"][0]["content"]
    answers["similar"] = {"items": [{"ref": "T1", "relevant": False, "solution": "לא קשור"}]}
    assert c.post(url + "similar", headers=h["tech"]).json()["items"] == []                       # Claude said: not relevant
    assert c.post(url + "nope", headers=h["worker"]).status_code == 404
    assert c.post(url + "summary", headers=h["none"]).status_code == 403


async def _async(v):
    return v


def test_notice_and_survey_options(env, monkeypatch):
    """5c-3: «עדכון ללקוח» — by hand, e-mail, only to the contact's e-mail in «עובדים», only the owner / the manager, option off → 409;
    the survey link only for a closed ticket, only the token's hash stored, answered once, 410 when expired; the public page needs no
    sign-in and exposes only the number and subject; a low rating rings the owner's bell."""
    import re as _re
    import uuid as _uuid
    from app.models.employee import Employee
    from app.models.service_calls import SvcSurvey
    from app.routers import service_calls as router
    from app.services.service_calls import notices
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    mails: list = []

    async def fake_deliver(db, to, subject, html_body, attachments=None):
        if "SMTP-FAIL" in subject:
            raise OSError("connection refused")
        mails.append((to, subject, html_body, attachments))
    monkeypatch.setattr(notices, "_deliver", fake_deliver)
    fake = FakeClient()
    fake.put("SVT26000271", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), DETAILS="אין אינטרנט", NAME="רונית")
    c.portal.call(_run, "full", fake, now)

    async def tie(email):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000271"))).scalars().one()
            e = Employee(company_id=_uuid.UUID(env.cid), full_name="רונית SVT", email=email)
            db.add(e)
            await db.flush()
            t.employee_id = e.id
            await db.commit()
    url = "/api/service-calls/tickets/SVT26000271/notice"
    card = c.get("/api/service-calls/tickets/SVT26000271", headers=h["worker"]).json()
    card = c.post("/api/service-calls/tickets/SVT26000271/take", headers=h["worker"], json={"version": card["version"]}).json()
    msg = {"subject": "עדכון", "body": "שלום <script>x</script>"}
    assert c.post(url, headers=h["worker"], json=msg).status_code == 409                                  # option off
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"survey": {"enabled": True, "public_url": "https://x.example"}}}).status_code == 422   # notify first
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"notify": {"enabled": True}, "survey": {"enabled": True, "public_url": "http://x.example"}}}).status_code == 422
    st = c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"notify": {"enabled": True}, "survey": {"enabled": True, "public_url": "https://portal.example.co.il/", "days": 14}}}).json()
    assert st["options"]["survey"]["public_url"] == "https://portal.example.co.il"
    assert c.post(url, headers=h["worker"], json=msg).status_code == 422                                  # no e-mail in «עובדים»
    c.portal.call(tie, "ronit@customer.example")
    pv = c.get(url, headers=h["worker"]).json()
    assert pv["to"] == "ronit@customer.example" and pv["can_send"] and "SVT26000271" in pv["subject"] and not pv["survey_possible"]
    assert c.post(url, headers=h["other"], json=msg).status_code == 403                                   # not his ticket
    assert c.post(url, headers=h["worker"], json={**msg, "survey": True}).status_code == 422             # the ticket is open
    card = c.post(url, headers=h["worker"], json={**msg, "to": "evil@x.example"}).json()                  # a typed address is ignored
    to, subj, body_html, _a = mails[-1]
    assert "צוות התמיכה" in pv["body"] and pv["signature"] == ""                                       # no own signature: as before
    # «חתימה למיילים» (owner 2026-11-28): the sender's own signature closes the e-mail, its picture inline (cid)
    from PIL import Image as _Image
    import io as _io
    pic = _io.BytesIO(); _Image.new("RGB", (500, 200), "navy").save(pic, "JPEG")
    c.put("/api/users/me/signature", headers=h["worker"], json={"text": "דני — תמיכה טכנית\n03-5551234"})
    c.post("/api/users/me/signature/image", headers=h["worker"], files={"file": ("logo.jpg", pic.getvalue(), "image/jpeg")})
    pv2 = c.get(url, headers=h["worker"]).json()
    assert "צוות התמיכה" not in pv2["body"] and "דני — תמיכה טכנית" in pv2["signature"] and "data:image/jpeg" in pv2["signature"]
    c.post(url, headers=h["worker"], json={"subject": "עדכון", "body": pv2["body"]})
    _to, _s, sig_html, sig_atts = mails[-1]
    assert "דני — תמיכה טכנית" in sig_html and sig_atts and f"cid:{sig_atts[0].content_id}" in sig_html and "data:" not in sig_html
    c.put("/api/users/me/signature", headers=h["worker"], json={"text": ""})
    c.delete("/api/users/me/signature/image", headers=h["worker"])
    assert c.get(url, headers=h["worker"]).json()["signature"] == ""
    assert to == "ronit@customer.example" and "&lt;script&gt;" in body_html and "<script>" not in body_html and "survey" not in body_html
    assert card["notify"]["notices"][0]["state"] == "sent" and any(e["kind"] == "notice" for e in card["events"])
    card = c.post(url, headers=h["lead"], json={"subject": "SMTP-FAIL", "body": "x"}).json()               # the manager may; a failure is recorded
    assert card["notify"]["notices"][0]["state"] == "failed" and "connection refused" in card["notify"]["notices"][0]["error"]
    # close it → the survey link
    card = c.post("/api/service-calls/tickets/SVT26000271/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "solved"}).json()
    assert card["state"] == "closed"
    assert c.get(url, headers=h["worker"]).json()["survey_possible"]
    c.post(url, headers=h["worker"], json={**msg, "survey": True})
    link = _re.search(r'href="(https://portal\.example\.co\.il/survey/([\w-]+))"', mails[-1][2])
    assert link, mails[-1][2]
    token = link.group(2)

    async def stored():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(SvcSurvey).join(SvcTicket, SvcTicket.id == SvcSurvey.ticket_id).where(SvcTicket.docno == "SVT26000271"))).scalars().one()
    sv = c.portal.call(stored)
    assert sv.token_hash != token and len(sv.token_hash) == 64                                            # only the hash
    # the public page: no sign-in
    pub = c.get(f"/api/public/survey/{token}").json()
    assert pub == {"docno": "SVT26000271", "details": "אין אינטרנט", "answered": False, "rating": None}
    assert c.get("/api/public/survey/" + "A" * 43).status_code == 404 and c.get("/api/public/survey/short").status_code == 404
    assert c.post(f"/api/public/survey/{token}", json={"rating": 9}).status_code == 422
    assert c.post(f"/api/public/survey/{token}", json={"rating": 2, "comment": "לקח הרבה זמן"}).json()["ok"]
    assert c.post(f"/api/public/survey/{token}", json={"rating": 5}).status_code == 409                   # once
    assert c.post(url, headers=h["worker"], json={**msg, "survey": True}).status_code == 409             # answered — no new link
    card = c.get("/api/service-calls/tickets/SVT26000271", headers=h["worker"]).json()
    assert card["notify"]["survey"]["rating"] == 2 and any(e["kind"] == "survey" for e in card["events"])
    bell = [i["title"] for i in c.get("/api/notifications", headers=h["worker"]).json()["items"]]
    assert "דירוג נמוך בסקר: SVT26000271 (2/5)" in bell
    # an expired link: 410; the option off: 404
    async def expire():
        async with AsyncSessionLocal() as db:
            row = await db.get(SvcSurvey, sv.id)
            row.answered_at, row.rating, row.expires_at = None, None, now - timedelta(days=1)
            await db.commit()
    c.portal.call(expire)
    assert c.get(f"/api/public/survey/{token}").status_code == 410
    c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"notify": {"enabled": True}, "survey": {"enabled": False}}})
    assert c.get(f"/api/public/survey/{token}").status_code == 404


def test_call_type_plan_and_settings():
    """Owner 2026-11-23: a move writes «סוג קריאה» (CALLTYPECODE) and the technician in ONE write — never the status; Priority's
    own rules move the status by the call type. What is written for each state / waiting reason / close code is a setting."""
    from app.services.service_calls.actions import SEND_FIELDS, _plan
    rules = cfg.normalize_rules(None)
    assert "CALLSTATUSCODE" not in SEND_FIELDS and "write_status" not in rules and "release_via" not in rules
    assert _plan("בטיפול", "svtw", "", "מעבדה") == {"CALLTYPECODE": "בטיפול", "TECHNICIANLOGIN": "svtw"}
    assert _plan("בטיפול", "svtw", "בטיפול", "svtw") == {}                    # nothing differs — nothing to write
    assert _plan(None, "svto", "בטיפול", "svtw") == {"TECHNICIANLOGIN": "svto"}
    assert _plan("לשיבוץ", "מעבדה", "בטיפול", "svtw") == {"CALLTYPECODE": "לשיבוץ", "TECHNICIANLOGIN": "מעבדה"}
    f = lambda st, **kw: cfg.call_type_for(rules, st, **kw)
    assert (f("unassigned"), f("assigned"), f("in_progress"), f("closed")) == ("לשיבוץ", "בטיפול", "בטיפול", "סגורה")
    assert f("waiting", wait_reason="customer") == "ממתין ללקוח" and f("waiting", wait_reason="no_answer") == "אין מענה"
    assert f("waiting", wait_reason="part") == "" and f("lab") == "" and f("onsite") == ""     # the portal's own: nothing in Priority
    assert f("closed", close_code="cancelled_by_customer") == "מבוטלת לקוח" and f("closed", close_code="duplicate") == "מבוטלת"
    assert f("closed", close_code="solved") == "סגורה"
    assert cfg.state_of_call_type("אין מענה", rules) == "waiting" and cfg.state_of_call_type("בטיפול", rules) == "in_progress"
    assert cfg.state_of_call_type("לשיבוץ", rules) == "unassigned" and cfg.state_of_call_type("VIP", rules) is None
    assert cfg.WAIT_REASONS["no_answer"] and {"ממתין ללקוח", "אין מענה", "VIP"} <= set(cfg.KNOWN_CALL_TYPES)
    own = cfg.validate_update({"rules": {"wait_call_type": {"part": "ממתין ללקוח"}, "close_call_type": {"duplicate": ""}}})["rules"]
    assert cfg.call_type_for(own, "waiting", wait_reason="part") == "ממתין ללקוח" and cfg.call_type_for(own, "closed", close_code="duplicate") == "סגורה"


def test_call_type_writes_cases(env, monkeypatch):
    """«שחרור» is one write; a write queued before 2026-11-23 (the status) is cancelled, never sent; a ticket closed in Priority
    meanwhile is a conflict; «שוב» after a conflict brings the portal's state back to what the person chose."""
    from app.models.service_calls import SvcOutbox
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    for n in ("41", "42", "43"):
        fake.put(f"SVT260000{n}", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now)
    assert c.put(f"/api/service-calls/technicians/{env.users['worker']}", headers=h["admin"], json={"priority_login": "svtw"}).status_code == 200
    card = lambda d: c.get(f"/api/service-calls/tickets/{d}", headers=h["worker"]).json()
    until = (now + timedelta(days=1)).isoformat()
    # take, wait, release: one write each; «שחרור» from «ממתין ללקוח» needs no detour any more
    c.post("/api/service-calls/tickets/SVT26000041/take", headers=h["worker"], json={"version": card("SVT26000041")["version"]})
    c.post("/api/service-calls/tickets/SVT26000041/state", headers=h["worker"], json={"version": card("SVT26000041")["version"], "state": "waiting", "wait_reason": "customer", "follow_up_at": until})
    assert c.portal.call(_push, fake, ["SVT26000041"])["sent"] == 2 and fake.rows["SVT26000041"]["CALLSTATUSCODE"] == "ממתין ללקוח"
    r = c.post("/api/service-calls/tickets/SVT26000041/release", headers=h["worker"], json={"version": card("SVT26000041")["version"]}).json()
    assert r["state"] == "unassigned" and [o["payload"] for o in r["outbox"][:1]] == [{"CALLTYPECODE": "לשיבוץ", "TECHNICIANLOGIN": "מעבדה"}]
    assert c.portal.call(_push, fake, ["SVT26000041"]) == {"sent": 1, "failed": 0, "conflict": 0, "retry": 0}
    assert fake.rows["SVT26000041"]["CALLSTATUSCODE"] == "החזרה לשיבוץ" and fake.rows["SVT26000041"]["TECHNICIANLOGIN"] == "מעבדה"
    assert card("SVT26000041")["state"] == "unassigned"

    # a write of the old kind (the status, queued before the change) is cancelled with the reason — nothing is sent
    async def legacy(docno):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalar_one()
            db.add(SvcOutbox(ticket_id=t.id, action="status", payload={"CALLSTATUSCODE": "לביצוע"}, expect_status=t.prio_status,
                             idem_key=f"svt-legacy-{docno}", state="pending", next_at=now))
            db.add(SvcOutbox(ticket_id=t.id, action="status_next", payload={"CALLSTATUSCODE": "הקפאה"}, idem_key=f"svt-legacy2-{docno}",
                             state="pending", next_at=now))
            await db.commit()
    c.portal.call(legacy, "SVT26000042")
    n = len(fake.patches)
    assert c.portal.call(_push, fake, ["SVT26000042"]) == {"sent": 0, "failed": 0, "conflict": 0, "retry": 0} and len(fake.patches) == n
    assert [o["state"] for o in card("SVT26000042")["outbox"]] == ["cancelled", "cancelled"] and "סוג קריאה" in card("SVT26000042")["outbox"][0]["error"]

    # closed in Priority meanwhile: a conflict, nothing is sent
    c.post("/api/service-calls/tickets/SVT26000043/take", headers=h["worker"], json={"version": card("SVT26000043")["version"]})
    fake.put("SVT26000043", CALLSTATUSCODE="נסגרה", ACTIVEFLAG=None)
    assert c.portal.call(_push, fake, ["SVT26000043"])["conflict"] == 1 and len(fake.patches) == n
    assert "סגורה ב-Priority" in card("SVT26000043")["outbox"][0]["error"]
    # reopened there; the read brings «החזרה לשיבוץ» → the portal's state follows Priority; «שוב» brings it back to «משויכת»'s call type
    fake.put("SVT26000043", CALLSTATUSCODE="החזרה לשיבוץ", ACTIVEFLAG="Y", STATUSDATE=_t(datetime.now(timezone.utc)))
    c.portal.call(_run, "full", fake, now + timedelta(minutes=5))
    oid = card("SVT26000043")["outbox"][0]["id"]
    assert c.post(f"/api/service-calls/tickets/SVT26000043/outbox/{oid}/retry", headers=h["worker"]).status_code == 200
    assert c.portal.call(_push, fake, ["SVT26000043"])["sent"] == 1
    assert fake.patches[-1] == ("SVT26000043", {"CALLTYPECODE": "בטיפול", "TECHNICIANLOGIN": "svtw"})
    got = card("SVT26000043")
    assert got["prio_status"] == "תחילת טיפול" and got["call_type"] == "בטיפול" and got["state"] in ("assigned", "in_progress")


def test_bulk_state_change(env, monkeypatch):
    """Owner 2026-11-22: several tickets → «נסגרה» / «ממתינה» at once, only with its own permission `service_calls.bulk_state`
    (not «שיבוץ וניהול», not the manager of the day) — also others' tickets and, for closing, tickets nobody took; preview first,
    each ticket through `actions.move(bulk=True)` (its owner and Priority technician stay, the status goes through the outbox)."""
    from app.models.service_calls import SvcOutbox
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    docs = ["SVT26000301", "SVT26000302", "SVT26000303"]
    for d in docs:
        fake.put(d, STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)))
    c.portal.call(_run, "full", fake, now)
    card = c.get("/api/service-calls/tickets/SVT26000302", headers=h["worker"]).json()
    c.post("/api/service-calls/tickets/SVT26000302/take", headers=h["worker"], json={"version": card["version"]})
    close = {"action": "state", "docnos": docs[:2], "state": "closed", "close_code": "duplicate", "dry_run": True}
    # its own permission: the worker and «שיבוץ וניהול» are refused
    assert c.post("/api/service-calls/bulk", headers=h["worker"], json=close).status_code == 403
    assert c.post("/api/service-calls/bulk", headers=h["lead"], json=close).status_code == 403
    assert c.post("/api/service-calls/bulk", headers=h["bulker"], json={**close, "close_code": None}).status_code == 422
    assert c.post("/api/service-calls/bulk", headers=h["bulker"], json={**close, "state": "in_progress"}).status_code == 422
    # the preview changes nothing and says whose ticket it is
    pv = c.post("/api/service-calls/bulk", headers=h["bulker"], json=close).json()
    assert pv["ok"] == 2 and all(r["text"].startswith("תיסגר — קריאה כפולה") for r in pv["rows"])
    assert "אצל svctest_worker" in {r["docno"]: r["text"] for r in pv["rows"]}["SVT26000302"]
    assert c.get("/api/service-calls/tickets/SVT26000301", headers=h["tech"]).json()["state"] == "unassigned"
    # «ממתינה»: also a ticket nobody has (owner 2026-11-23); a date, when given, in the future
    until = (now + timedelta(days=1)).isoformat()
    wait = {"action": "state", "docnos": docs[:2], "state": "waiting", "wait_reason": "customer", "follow_up_at": until, "dry_run": True}
    pv = c.post("/api/service-calls/bulk", headers=h["bulker"], json=wait).json()
    assert {r["docno"]: r["ok"] for r in pv["rows"]} == {"SVT26000301": True, "SVT26000302": True}
    past = (now - timedelta(hours=1)).isoformat()
    assert c.post("/api/service-calls/bulk", headers=h["bulker"], json={**wait, "follow_up_at": past}).status_code == 422
    # the bulk right is not a single-ticket right: someone else's ticket from its card still needs «קח אליי»
    t3 = c.get("/api/service-calls/tickets/SVT26000303", headers=h["bulker"]).json()
    assert c.post("/api/service-calls/tickets/SVT26000303/state", headers=h["bulker"],
                  json={"version": t3["version"], "state": "closed", "close_code": "duplicate"}).status_code in (409, 422)
    # run: both closed, the owner stays, the status goes to the outbox (no technician for the one nobody took)
    res = c.post("/api/service-calls/bulk", headers=h["bulker"], json={**close, "dry_run": False}).json()
    assert res["ok"] == 2 and res["queued"]
    t1, ev1 = c.portal.call(_ticket, "SVT26000301")
    t2, _ = c.portal.call(_ticket, "SVT26000302")
    assert t1.state == "closed" and t1.close_code == "duplicate" and t1.owner_id is None and "state" in ev1
    assert t2.state == "closed" and str(t2.owner_id) == env.users["worker"]

    async def outbox(tid):
        async with AsyncSessionLocal() as db:
            return [(o.action, o.payload) for o in (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == tid).order_by(SvcOutbox.id))).scalars()]

    async def bulk_event(tid):
        async with AsyncSessionLocal() as db:
            return [e.data for e in (await db.execute(select(SvcEvent).where(SvcEvent.ticket_id == tid, SvcEvent.kind == "state"))).scalars()]

    assert c.portal.call(outbox, t1.id) == [("status", {"CALLTYPECODE": "מבוטלת"})]          # «קריאה כפולה» → «מבוטלת»
    assert c.portal.call(bulk_event, t1.id)[-1].get("bulk") is True
    # closed ones are skipped next time — closed here, still open in Priority, the close already waits (owner 2026-11-25: it says so)
    again = c.post("/api/service-calls/bulk", headers=h["bulker"], json=close).json()
    assert again["ok"] == 0 and all("הסגירה כבר ממתינה" in r["text"] for r in again["rows"])


def test_priority_audit_script_read_only_and_marks():
    """docs/service_calls/PROMPT_PROD_PRIORITY_AUDIT.md: the production audit script only reads (GET, no write method) and
    marks the statuses the portal does not map or writes without having seen them."""
    import importlib.util
    import pathlib
    path = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "priority_audit.py"
    src = path.read_text(encoding="utf-8")
    assert not re.search(r'_request\(\s*"(POST|PATCH|PUT|DELETE)"', src) and ".add(" not in src and "commit(" not in src
    spec = importlib.util.spec_from_file_location("priority_audit", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rules = cfg.normalize_rules(None)
    p = {"version": "x", "connection": {"host": "h", "company_path": "/c/", "mock": False, "configured": True},
         "svc": {"exists": True, "writes_enabled": False, "auto_sync": True, "monitor_from": None, "daily_call_limit": None,
                 "last_sync": {}, "saved_status_map": {}},
         "rules": rules, "status_map": cfg.normalize_status_map(None), "statuses_all": {"שיבוץ טכנאי": 5, "סטטוס חדש": 2},
         "statuses_90": {}, "technicians": {"מעבדה": 3}, "mapped_logins": [], "outbox_30": {}, "outbox_fail": [],
         "wa_limit": {"priority_source": "m2p", "enabled": True, "statuses": ["שיבוץ טכנאי"]}}
    md = mod._md(p, [], {"fields": [("DOCUMENTS_Q", "ok", "")], "statuses": {"since": "2026-08-24", "counts": {"הקפאה": 1}, "complete": True},
                         "call_types": ["לשיבוץ", "בטיפול"], "budget_used": 3})
    assert "| סטטוס חדש | 2 / 0 | — | ⚠ НЕ СОПОСТАВЛЕН |" in md
    assert "write_call_type[closed] (נסגרה) | סגורה | ⚠ нет" in md and "write_call_type[in_progress] (בטיפול) | בטיפול | да" in md
    assert "wait_call_type[customer] (ממתין ללקוח) | ממתין ללקוח | ⚠ нет" in md and "write_status" not in md
    b = mod.Budget(2)
    assert b.take() and b.take() and not b.take() and b.used == 2


def test_priority_call_type_leads_and_live_card(env, monkeypatch):
    """Owner 2026-11-23 (production check of 2.46.0):
    * a call type changed in Priority by hand moves the portal's state («ממתין ללקוח» ↔ «בטיפול»);
    * Priority's own status after our write does not move the person's state, and the read after a write does not make the open
      card stale (no «הקריאה עודכנה בינתיים» on the next press) — only a change of the portal's state bumps the version;
    * «ממתינה» without a date (single and bulk);
    * «רענון מ-Priority» of one ticket: 2 counted GETs, at most once a minute;
    * full names instead of user names."""
    from app.routers import service_calls as router
    from app.tasks import service_calls_tasks as tasks
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    for n in ("51", "52"):
        fake.put(f"SVT260000{n}", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now)
    assert c.put(f"/api/service-calls/technicians/{env.users['worker']}", headers=h["admin"], json={"priority_login": "svtw"}).status_code == 200

    async def name_worker():
        async with AsyncSessionLocal() as db:
            u = await db.get(User, uuid_of(env.users["worker"]))
            u.full_name = "SVT ישראלה עובדת"
            await db.commit()
    c.portal.call(name_worker)
    card = lambda d: c.get(f"/api/service-calls/tickets/{d}", headers=h["worker"]).json()

    # take → the write; Priority's rule sets «תחילת טיפול» but the person's «משויכת» stays, and the read keeps the version
    r = c.post("/api/service-calls/tickets/SVT26000051/take", headers=h["worker"], json={"version": card("SVT26000051")["version"]}).json()
    assert r["owner"] == "SVT ישראלה עובדת"
    assert c.portal.call(_push, fake, ["SVT26000051"])["sent"] == 1 and fake.rows["SVT26000051"]["CALLSTATUSCODE"] == "תחילת טיפול"
    seen = card("SVT26000051")
    assert seen["technician_user"] == "SVT ישראלה עובדת"
    c.portal.call(_run, "full", fake, now + timedelta(minutes=1))
    after = card("SVT26000051")
    assert after["state"] == "assigned" and after["version"] == seen["version"]
    # the next press with the card the person had open goes through (it was a 409 after every write)
    r = c.post("/api/service-calls/tickets/SVT26000051/state", headers=h["worker"], json={"version": seen["version"], "state": "in_progress"})
    assert r.status_code == 200 and r.json()["state"] == "in_progress"
    # a status-only change in Priority while its call type agrees with the portal: the state and the version stay
    v = card("SVT26000051")["version"]
    fake.put("SVT26000051", CALLSTATUSCODE="הקפאה", STATUSDATE=_t(now + timedelta(minutes=2)))
    c.portal.call(_run, "full", fake, now + timedelta(minutes=2))
    got = card("SVT26000051")
    assert got["state"] == "in_progress" and got["version"] == v and got["prio_status"] == "הקפאה"

    # someone in Priority sets «ממתין ללקוח» → «ממתינה» (reason «ממתין ללקוח»); then back to «בטיפול» → «בטיפול»
    fake.put("SVT26000051", CALLTYPECODE="ממתין ללקוח", CALLSTATUSCODE="ממתין ללקוח", STATUSDATE=_t(now + timedelta(minutes=3)))
    c.portal.call(_run, "full", fake, now + timedelta(minutes=3))
    got = card("SVT26000051")
    assert got["state"] == "waiting" and got["wait_reason"] == "customer" and got["call_type"] == "ממתין ללקוח" and got["version"] > v
    fake.put("SVT26000051", CALLTYPECODE="בטיפול", CALLSTATUSCODE="תחילת טיפול", STATUSDATE=_t(now + timedelta(minutes=4)))
    c.portal.call(_run, "full", fake, now + timedelta(minutes=4))
    got = card("SVT26000051")
    assert got["state"] == "in_progress" and got["wait_reason"] is None
    _, ev = c.portal.call(_ticket, "SVT26000051")
    assert ev.count("call_type") == 2 and ev.count("state_from_priority") == 2
    # a stale version: the 409 names the current state and the full name
    r = c.post("/api/service-calls/tickets/SVT26000051/state", headers=h["worker"], json={"version": v, "state": "waiting", "wait_reason": "part"})
    assert r.status_code == 409 and "«בטיפול»" in r.json()["detail"] and "SVT ישראלה עובדת" in r.json()["detail"]

    # «ממתינה» without a date
    r = c.post("/api/service-calls/tickets/SVT26000051/state", headers=h["worker"],
               json={"version": card("SVT26000051")["version"], "state": "waiting", "wait_reason": "part"})
    assert r.status_code == 200 and r.json()["state"] == "waiting" and r.json()["follow_up_at"] is None
    past = (now - timedelta(hours=1)).isoformat()
    c.post("/api/service-calls/tickets/SVT26000052/take", headers=h["worker"], json={"version": card("SVT26000052")["version"]})
    assert c.post("/api/service-calls/tickets/SVT26000052/state", headers=h["worker"],
                  json={"version": card("SVT26000052")["version"], "state": "waiting", "wait_reason": "part", "follow_up_at": past}).status_code == 422
    pv = c.post("/api/service-calls/bulk", headers=h["bulker"], json={"action": "state", "docnos": ["SVT26000052"], "state": "waiting",
                                                                      "wait_reason": "other", "dry_run": True}).json()
    assert pv["ok"] == 1 and pv["rows"][0]["text"].startswith("תעבור ל«ממתינה» — אחר (") and "אצל SVT ישראלה עובדת" in pv["rows"][0]["text"]
    rows = c.get("/api/service-calls/tickets", headers=h["worker"], params={"mine": True, "q": "SVT26000052"}).json()["rows"]
    assert rows[0]["owner"] == "SVT ישראלה עובדת"

    # «רענון מ-Priority»: one ticket — 2 counted GETs, through the same apply as the scheduled read
    fake.put("SVT26000052", CALLTYPECODE="אין מענה", CALLSTATUSCODE="אין מענה", _body="לקוח: עדיין לא עובד")

    async def refresh():
        async with AsyncSessionLocal() as db:
            ops = []
            res = await sync.refresh_one(db, sync.Reader(fake, ops.append), "SVT26000052", now + timedelta(minutes=5))
            return res, ops
    res, ops = c.portal.call(refresh)
    assert res["ok"] and ops == ["svc_get", "svc_text"]
    got = card("SVT26000052")
    assert got["state"] == "waiting" and got["wait_reason"] == "no_answer" and got["call_type"] == "אין מענה"
    # the API only queues it, once a minute per ticket
    queued = []
    monkeypatch.setattr(tasks.service_calls_refresh_ticket, "delay", lambda d: queued.append(d))
    import redis as _redis
    from app.core.config import settings as app_settings
    try:
        _redis.from_url(app_settings.REDIS_URL, socket_timeout=2).delete("svc:refresh:SVT26000052")
    except Exception:  # pragma: no cover
        pytest.skip("no Redis")
    assert c.post("/api/service-calls/tickets/SVT26000052/refresh", headers=h["tech"]).status_code == 200
    assert c.post("/api/service-calls/tickets/SVT26000052/refresh", headers=h["tech"]).status_code == 429
    assert queued == ["SVT26000052"]
    assert c.post("/api/service-calls/tickets/SVT26000052/refresh", headers=h["none"]).status_code == 403


def test_owner_follows_priority_technician(env, monkeypatch):
    """Owner 2026-11-23: the technician changed in Priority changes the portal's owner (by «שם ב-Priority»); «מעבדה» / an
    unknown login = no owner; an ownerless ticket whose technician is a portal user gets them; a write of the portal still waiting
    wins; bulk «ממתינה» needs no owner."""
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    assert c.put(f"/api/service-calls/technicians/{env.users['worker']}", headers=h["admin"], json={"priority_login": "svtw"}).status_code == 200
    assert c.put(f"/api/service-calls/technicians/{env.users['other']}", headers=h["admin"], json={"priority_login": "svto"}).status_code == 200
    fake.put("SVT26000061", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="מעבדה")
    fake.put("SVT26000062", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="svtw")
    c.portal.call(_run, "full", fake, now)
    card = lambda d: c.get(f"/api/service-calls/tickets/{d}", headers=h["worker"]).json()
    a, b = card("SVT26000061"), card("SVT26000062")
    assert a["owner"] is None and a["state"] == "unassigned"
    assert b["owner"] and b["state"] == "assigned" and b["mine"]          # a new ticket of a portal user's login: theirs
    # someone in Priority gives 61 to «svto» → the owner follows, «ממתינה להקצאה» → «משויכת»
    v = a["version"]
    fake.put("SVT26000061", TECHNICIANLOGIN="svto")
    c.portal.call(_run, "full", fake, now + timedelta(minutes=1))
    a = card("SVT26000061")
    assert a["state"] == "assigned" and a["owner"] and not a["mine"] and a["version"] > v
    _, ev = c.portal.call(_ticket, "SVT26000061")
    assert "owner_from_priority" in ev
    # …then to «svtw»
    fake.put("SVT26000061", TECHNICIANLOGIN="svtw")
    c.portal.call(_run, "full", fake, now + timedelta(minutes=2))
    assert card("SVT26000061")["mine"]
    # …back to «מעבדה» → no owner, «ממתינה להקצאה»
    fake.put("SVT26000061", TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now + timedelta(minutes=3))
    a = card("SVT26000061")
    assert a["owner"] is None and a["state"] == "unassigned"
    # a write of the portal still waiting wins: «קח אליי» by «other» queued, Priority meanwhile says «svtw» — the owner stays
    ho = c.post("/api/service-calls/tickets/SVT26000061/take", headers=h["other"], json={"version": a["version"]})
    assert ho.status_code == 200
    fake.put("SVT26000061", TECHNICIANLOGIN="svtw", STATUSDATE=_t(now + timedelta(minutes=4)))
    c.portal.call(_run, "full", fake, now + timedelta(minutes=4))
    assert not card("SVT26000061")["mine"] and card("SVT26000061")["owner"] == ho.json()["owner"]
    # bulk «ממתינה» for a ticket nobody has (owner 2026-11-23: not required)
    fake.put("SVT26000063", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="ODATA")
    c.portal.call(_run, "full", fake, now + timedelta(minutes=5))
    assert card("SVT26000063")["owner"] is None
    body = {"action": "state", "docnos": ["SVT26000063"], "state": "waiting", "wait_reason": "other"}
    pv = c.post("/api/service-calls/bulk", headers=h["bulker"], json={**body, "dry_run": True}).json()
    assert pv["ok"] == 1, pv
    r = c.post("/api/service-calls/bulk", headers=h["bulker"], json={**body, "dry_run": False}).json()
    got = card("SVT26000063")
    assert r["ok"] == 1 and got["state"] == "waiting" and got["owner"] is None, (r, got["state"], got["events"][:3])


def test_quote_declined_again_and_lab_take(env, monkeypatch):
    """Owner 2026-11-25: the move to «הצעת מחיר» asks only what is offered; «נשלחה» — the amount, «בתוקף עד» a week unless chosen;
    «נדחתה» → a new quote «להכנה» (the declined one stays in the history); the lab's steps «הכנה / תיקון» / «ממתין לחלקים / ספק» /
    «מעבדה חיצונית» («בתיקון» is gone); who moves the device to «הכנה / תיקון» takes the ticket — «בטיפול» in Priority, still «מעבדה»."""
    from app.routers import service_calls as router
    from app.services.service_calls import routes
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    monkeypatch.setattr(router, "_queue_files", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    for n in ("341", "342"):
        fake.put(f"SVT26000{n}", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now)
    get = lambda d, who="worker": c.get(f"/api/service-calls/tickets/{d}", headers=h[who]).json()
    c.post("/api/service-calls/tickets/SVT26000341/take", headers=h["worker"], json={"version": get("SVT26000341")["version"]})

    # the move: only «מה מציעים»; «נשלחה» with the amount and a chosen «בתוקף עד»
    card = c.post("/api/service-calls/tickets/SVT26000341/quote", headers=h["worker"], json={"version": get("SVT26000341")["version"], "description": "מחשב חדש"}).json()
    q = card["quote"]
    assert card["state"] == "quote" and q["amount"] is None and q["due_date"] is None and card["route_history"] == []
    until = (routes.today_il() + timedelta(days=30)).isoformat()
    r = c.post(f"/api/service-calls/quotes/{q['id']}", headers=h["worker"], json={"step": "sent", "prio_number": "PQ1", "amount": "4,200", "valid_until": until}).json()
    assert r["amount"] == 4200.0 and r["valid_until"] == until
    # declined → a new quote «להכנה» with the reason in its notes; the ticket stays on the quotes board
    r = c.post(f"/api/service-calls/quotes/{q['id']}", headers=h["worker"], json={"step": "declined", "decline_reason": "יקר מדי", "answer_by": "דנה"})
    assert r.status_code == 200 and r.json()["step"] == "declined"
    card = get("SVT26000341")
    assert card["state"] == "quote" and card["quote"]["id"] != q["id"] and card["quote"]["step"] == "prepare"
    assert card["quote"]["description"] == "מחשב חדש" and "יקר מדי" in card["quote"]["notes"] and "PQ1" in card["quote"]["notes"]
    assert [(x["kind"], x["step"]) for x in card["route_history"]] == [("quote", "נדחתה")] and "יקר מדי" in card["route_history"][0]["text"]
    assert any(x["ticket"]["docno"] == "SVT26000341" and x["step"] == "prepare" for x in c.get("/api/service-calls/quotes", headers=h["fieldro"]).json()["quotes"])
    assert "ההצעה נדחתה — הצעה חדשה ב«להכנה»" in [e["text"] for e in card["events"]]

    # the lab: the steps by their new names; «הכנה / תיקון» takes the ticket (nobody had it)
    labels = c.get("/api/service-calls/lab", headers=h["fieldrw"]).json()["steps"]
    assert labels["diagnosis"] == "הכנה / תיקון" and labels["waiting_parts"] == "ממתין לחלקים / ספק" and labels["external"] == "מעבדה חיצונית" and "repair" not in labels
    c.put(f"/api/service-calls/technicians/{env.users['fieldrw']}", headers=h["admin"], json={"priority_login": "svtf"})
    card = get("SVT26000342")
    assert card["owner"] is None
    jid = c.post("/api/service-calls/tickets/SVT26000342/lab", headers=h["worker"], json={"version": card["version"], "kind": "מחשב"}).json()["lab"]["id"]
    assert c.post(f"/api/service-calls/lab/{jid}/step", headers=h["fieldrw"], json={"step": "diagnosis"}).json()["step"] == "diagnosis"
    card = get("SVT26000342")
    assert card["state"] == "lab" and card["owner"] == f"{PREFIX}_fieldrw"
    assert {"CALLTYPECODE": "בטיפול", "TECHNICIANLOGIN": "svtf"}.items() <= card["outbox"][0]["payload"].items()
    assert "נלקחה לטיפול" in [e["text"] for e in card["events"]]
    assert any(j["id"] == jid for j in c.get("/api/service-calls/lab", headers=h["fieldrw"]).json()["jobs"])   # still on the lab board
    # an optional step and back — the owner stays; another lab writer takes it at «הכנה / תיקון»
    assert c.post(f"/api/service-calls/lab/{jid}/step", headers=h["fieldrw"], json={"step": "external"}).json()["step_label"] == "מעבדה חיצונית"
    assert c.post(f"/api/service-calls/lab/{jid}/step", headers=h["fieldrw"], json={"step": "diagnosis"}).status_code == 200
    assert get("SVT26000342")["owner"] == f"{PREFIX}_fieldrw"


def test_owner_2026_11_25_queue_urgency_files(env, monkeypatch, tmp_path):
    """Owner 2026-11-25: (2/7) a ticket closed in the portal and still open in Priority is under «סגורות», marked, and «נסגרה» of the
    mass change / the card queues its close again when it never reached Priority; (3) «דחיפות» — SLA, VIP, the waiting time, by hand
    only with «קביעת דחיפות», the sort the same; (5) the contact's mobile; (1) «היציאה שלי» of any day, cancelled visits too;
    (6) files with a reply go to the ticket's attachments in Priority through the outbox, once."""
    import uuid
    from app.models.service_calls import SvcOutbox, SvcVisit
    from app.models.employee import Employee
    from app.routers import service_calls as router
    from app.services.service_calls import files as svc_files, urgency
    from app.services.service_calls import settings as cfg2
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    monkeypatch.setattr(svc_files, "STORE", tmp_path)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000351", STARTDATE=_t(now - timedelta(hours=1)), STATUSDATE=_t(now - timedelta(hours=1)), PHONENUM="03-5555555", NAME="דנה כהן")
    fake.put("SVT26000352", STARTDATE=_t(now - timedelta(hours=6)), STATUSDATE=_t(now - timedelta(hours=1)))
    fake.put("SVT26000353", STARTDATE=_t(now - timedelta(hours=30)), STATUSDATE=_t(now - timedelta(hours=1)))
    c.portal.call(_run, "full", fake, now)
    get = lambda d, who="worker": c.get(f"/api/service-calls/tickets/{d}", headers=h[who]).json()

    # ---- (3) urgency: green / yellow by the waiting time / red; VIP one up; by hand only with the right
    rows = {r["docno"]: r for r in c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT2600035", "state": ""}).json()["rows"]}
    assert {d: rows[d]["urgency"]["level"] for d in rows} == {"SVT26000351": 1, "SVT26000352": 2, "SVT26000353": 3}
    # owner 2026-11-26: «רגילה» (green) / «גבוהה» (brown) / «בהול» (red)
    assert {d: rows[d]["urgency"]["label"] for d in rows} == {"SVT26000351": "רגילה", "SVT26000352": "גבוהה", "SVT26000353": "בהול"}
    assert rows["SVT26000353"]["urgency"]["why"] == ["פתוחה 30 שעות"] and not rows["SVT26000353"]["urgency"]["manual"]
    srt = c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT2600035", "state": "", "sort": "urgency", "dir": "desc"}).json()["rows"]
    assert [r["docno"] for r in srt] == ["SVT26000353", "SVT26000352", "SVT26000351"]
    assert c.post("/api/service-calls/tickets/SVT26000351/urgency", headers=h["worker"], json={"level": 3}).status_code == 403
    card = c.post("/api/service-calls/tickets/SVT26000351/urgency", headers=h["urger"], json={"level": 3}).json()
    assert card["urgency"] == {**card["urgency"], "level": 3, "auto": 1, "manual": True, "by": f"{PREFIX}_urger"} and card["can_urgency"] is True
    assert "הדחיפות השתנתה" in [e["text"] for e in card["events"]]
    srt = c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT2600035", "state": "", "sort": "urgency", "dir": "desc"}).json()["rows"]
    assert srt[-1]["docno"] == "SVT26000352"                 # the manual red sorts with the reds
    assert c.post("/api/service-calls/tickets/SVT26000351/urgency", headers=h["urger"], json={"level": None}).json()["urgency"]["manual"] is False
    assert c.post("/api/service-calls/tickets/SVT26000351/urgency", headers=h["urger"], json={"level": 4}).status_code == 422
    t1, _ = c.portal.call(_ticket, "SVT26000351")
    opts = cfg2.normalize_options(None)["urgency"]
    t1.vip = True
    assert urgency.auto_level(t1, opts, 80, now)[0] == 2                                  # VIP: green → yellow
    t1.sla_status = {"resolve": {"pct": 85, "breached": False, "met_at": None, "final": False, "due_at": None}}
    assert urgency.auto_level(t1, opts, 80, now)[0] == 3                                  # SLA at risk (yellow) + VIP
    assert urgency.auto_level(t1, {**opts, "vip": False, "sla": False}, 80, now)[0] == 1
    assert cfg2.normalize_options({"urgency": {"yellow_hours": 2, "red_hours": 8}})["urgency"]["red_hours"] == 8
    with pytest.raises(cfg2.SettingsError):
        cfg2.normalize_options({"urgency": {"yellow_hours": 10, "red_hours": 5}}, strict=True)

    # ---- (5) the contact's mobile from «עובדים», first among the numbers to dial
    async def add_emp():
        async with AsyncSessionLocal() as db:
            e = Employee(company_id=uuid.UUID(env.cid), full_name="דנה כהן", work_phone="03-5555555", mobile_phone="052-1234567")
            db.add(e)
            await db.flush()
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000351"))).scalars().first()
            t.employee_id = e.id
            await db.commit()
    c.portal.call(add_emp)
    card = get("SVT26000351")
    assert card["contact_mobile"] == "052-1234567" and card["contact_phone"] == "03-5555555"

    # ---- (6) a reply with files: only the owner, every file checked first; then the text and each file go to Priority once
    pdf = b"%PDF-1.4 svt"
    up = lambda who, files, text="": c.post("/api/service-calls/tickets/SVT26000351/reply-files", headers=h[who], data={"text": text},
                                             files=[("files", (n, b, "application/octet-stream")) for n, b in files])
    assert up("worker", [("a.pdf", pdf)], "שלום").status_code == 409                       # not his ticket yet
    c.post("/api/service-calls/tickets/SVT26000351/take", headers=h["worker"], json={"version": get("SVT26000351")["version"]})
    assert up("worker", [("a.pdf", pdf), ("x.exe", b"MZ")], "שלום").status_code == 422      # all or nothing
    assert up("worker", [("a.pdf", b"not a pdf")]).status_code == 422
    card = up("worker", [("הצעה.pdf", pdf), ("תמונה.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20)], "מצורפים הקבצים").json()
    msg = next(m for m in card["messages"] if m["kind"] == "reply")
    assert msg["text"] == "מצורפים הקבצים" and [f["name"] for f in msg["files"]] == ["הצעה.pdf", "תמונה.png"]
    assert all(f["send_state"] == "ממתין" for f in msg["files"])
    assert [o["payload"].get("des") for o in card["outbox"] if o["payload"].get("file_id")] == ["תמונה.png", "הצעה.pdf"]
    assert c.delete(f"/api/service-calls/files/{msg['files'][0]['id']}", headers=h["worker"]).status_code == 409
    fake.lose_answer = 1                                    # the APPEND goes, its answer is lost
    c.portal.call(_push, fake, ["SVT26000351"])
    c.portal.call(_push, fake, ["SVT26000351"])
    c.portal.call(_push, fake, ["SVT26000351"])
    sent = [p for d, p in fake.patches if d == "SVT26000351"]
    assert sent.count({"APPEND": True}) == 1 and [p["FILE"] for p in sent if "FILE" in p] == ["הצעה.pdf", "תמונה.png"]
    assert all(f["send_state"] == "נשלח" for f in next(m for m in get("SVT26000351")["messages"] if m["kind"] == "reply")["files"])
    # a lost answer of a file POST: the next attempt finds it by its name and does not send it again
    card = up("worker", [("log.txt", b"line one")])
    fake.lose_answer = 1
    c.portal.call(_push, fake, ["SVT26000351"])
    c.portal.call(_push, fake, ["SVT26000351"])
    assert [p["FILE"] for d, p in fake.patches if d == "SVT26000351" and "FILE" in p].count("log.txt") == 1
    assert fake.rows["SVT26000351"]["_files"][-1]["_data"].startswith("data:text/plain;base64,")

    # ---- (2/7) closed here, open in Priority: «סגורות», marked; the card and the mass «נסגרה» queue the close again
    card = get("SVT26000352")
    c.post("/api/service-calls/tickets/SVT26000352/take", headers=h["worker"], json={"version": card["version"]})
    card = get("SVT26000352")
    c.post("/api/service-calls/tickets/SVT26000352/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "solved"})

    async def cancel_writes(docno):        # as a write of the old kind was cancelled (`LEGACY`) — the close never reached Priority
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalars().first()
            for o in (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == t.id))).scalars():
                o.state = "cancelled"
            await db.commit()
    c.portal.call(cancel_writes, "SVT26000352")
    lst = lambda active: [r["docno"] for r in c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT2600035", "state": "", "active": active}).json()["rows"]]
    assert "SVT26000352" in lst("false") and "SVT26000352" not in lst("true")
    row = next(r for r in c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT26000352", "state": "", "active": "false"}).json()["rows"])
    assert row["prio_open"] is True and row["urgency"] is None
    card = get("SVT26000352")
    assert card["close_resend"] == {"why": None, "can": True}
    assert get("SVT26000352", "other")["close_resend"]["can"] is False
    assert c.post("/api/service-calls/tickets/SVT26000352/resend-close", headers=h["other"]).status_code == 403
    close = {"action": "state", "docnos": ["SVT26000352"], "state": "closed", "close_code": "solved", "dry_run": True}
    pv = c.post("/api/service-calls/bulk", headers=h["bulker"], json=close).json()
    assert pv["ok"] == 1 and "הסגירה תישלח שוב ל-Priority" in pv["rows"][0]["text"]
    res = c.post("/api/service-calls/bulk", headers=h["bulker"], json={**close, "dry_run": False}).json()
    assert res["ok"] == 1 and res["rows"][0]["text"] == "הסגירה נשלחה שוב"
    card = get("SVT26000352")
    assert card["outbox"][0]["state"] == "pending" and card["outbox"][0]["payload"] == {"CALLTYPECODE": "סגורה"}
    assert "הסגירה כבר ממתינה" in card["close_resend"]["why"] and "הסגירה נשלחה שוב ל-Priority" in [e["text"] for e in card["events"]]
    assert c.post("/api/service-calls/tickets/SVT26000352/resend-close", headers=h["worker"]).status_code == 409
    c.portal.call(_push, fake, ["SVT26000352"])
    assert fake.rows["SVT26000352"]["CALLTYPECODE"] == "סגורה"

    # ---- (1) «היציאה שלי» of another day, a cancelled visit too
    async def visits():
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000353"))).scalars().first()
            day = now.date() - timedelta(days=40)
            db.add(SvcVisit(ticket_id=t.id, status="done", technician_id=uuid.UUID(env.users["worker"]), trip_date=day, order_no=1, what="svt done"))
            db.add(SvcVisit(ticket_id=t.id, status="cancelled", technician_id=uuid.UUID(env.users["worker"]), trip_date=day, order_no=None, what="svt cancelled"))
            await db.commit()
            return day.isoformat()
    day = c.portal.call(visits)
    my = c.get("/api/service-calls/field/my", headers=h["worker"], params={"day": day}).json()
    assert my["day"] == day and [v["status"] for v in my["visits"]] == ["done", "cancelled"] and my["visits"][1]["can_edit"] is False
    assert c.get("/api/service-calls/field/my", headers=h["worker"]).json()["visits"] == []


def test_owner_2026_11_26_cancelled_label_and_kept(env):
    """Owner 2026-11-26: a ticket Priority cancelled shows Priority's own status («ביטול מהלקוח»), not «בוטלה» — the queue, the card,
    the timeline; and tickets are kept forever — the database refuses to delete one."""
    from sqlalchemy.exc import DBAPIError
    from app.services.service_calls import settings as cfg2
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000361", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)))
    c.portal.call(_run, "full", fake, now)
    fake.put("SVT26000361", CALLSTATUSCODE="ביטול מהלקוח", ACTIVEFLAG="N", STATUSDATE=_t(now - timedelta(minutes=1)))
    res, _ = c.portal.call(_run, "delta", fake, now + timedelta(minutes=3))
    assert res["ok"]
    t, ev = c.portal.call(_ticket, "SVT26000361")
    assert t.state == "cancelled" and not t.prio_active and "state_from_priority" in ev
    card = c.get("/api/service-calls/tickets/SVT26000361", headers=h["worker"]).json()
    assert card["state"] == "cancelled" and card["state_label"] == "ביטול מהלקוח"
    rows = c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT26000361", "state": "", "active": "false"}).json()["rows"]
    assert [r["state_label"] for r in rows] == ["ביטול מהלקוח"]

    async def moved():
        async with AsyncSessionLocal() as db:
            e = (await db.execute(select(SvcEvent).where(SvcEvent.ticket_id == t.id, SvcEvent.kind == "state_from_priority"))).scalars().first()
            return e.data
    assert c.portal.call(moved)["after"] == "ביטול מהלקוח"
    assert cfg2.state_label("cancelled", "מבוטלת", False) == "מבוטלת" and cfg2.state_label("cancelled", None, False) == "בוטלה"
    assert cfg2.state_label("cancelled", "ביטול מהלקוח", True) == "בוטלה" and cfg2.state_label("closed", "נסגרה", False) == "נסגרה"

    async def try_delete():
        async with AsyncSessionLocal() as db:
            try:
                await db.execute(delete(SvcTicket).where(SvcTicket.docno == "SVT26000361"))
                await db.commit()
                return "deleted"
            except DBAPIError as exc:
                await db.rollback()
                return str(exc)
    assert "kept forever" in c.portal.call(try_delete)
    assert c.portal.call(_ticket, "SVT26000361")[0] is not None


def test_reply_also_by_mail(env, monkeypatch):
    """Owner 2026-11-28: «שליחה כמייל ללקוח» with a reply — only the owner, only to the contact's e-mail in «עובדים», the subject
    carries the ticket number and Reply-To is the Mail2Priority mailbox (the customer's answer comes back into the ticket); checked
    before the reply is saved; an SMTP failure is recorded and the reply stays."""
    import uuid as _uuid
    from app.models.employee import Employee
    from app.routers import service_calls as router
    from app.services import system_mail
    from app.services.service_calls import notices
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h = env.client, env.h
    now = datetime.now(timezone.utc)
    mails: list = []

    async def fake_deliver(db, to, subject, html_body, reply_to, files, inline=None):
        if "FAIL" in html_body:
            raise OSError("connection refused")
        mails.append((to, subject, html_body, reply_to, [n for n, _ in files], inline))
    monkeypatch.setattr(notices, "_deliver_reply", fake_deliver)
    monkeypatch.setattr(system_mail, "is_server", lambda cfg: True)
    box: list = [None]

    async def mailbox(db):
        return box[0]
    monkeypatch.setattr(notices, "m2p_mailbox", mailbox)
    fake = FakeClient()
    fake.put("SVT26000291", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), DETAILS="המדפסת לא מדפיסה", NAME="יעל")
    c.portal.call(_run, "full", fake, now)

    async def tie(email):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000291"))).scalars().one()
            e = Employee(company_id=_uuid.UUID(env.cid), full_name="יעל SVT", email=email)
            db.add(e)
            await db.flush()
            t.employee_id = e.id
            await db.commit()
    url = "/api/service-calls/tickets/SVT26000291/reply"
    card = c.get("/api/service-calls/tickets/SVT26000291", headers=h["worker"]).json()
    card = c.post("/api/service-calls/tickets/SVT26000291/take", headers=h["worker"], json={"version": card["version"]}).json()
    assert "אין מייל" in card["notify"]["reply_mail"]["why"]
    n_before = len(card["messages"])
    assert c.post(url, headers=h["worker"], json={"text": "שלום", "email": True}).status_code == 422          # no e-mail: nothing saved
    assert len(c.get("/api/service-calls/tickets/SVT26000291", headers=h["worker"]).json()["messages"]) == n_before
    c.portal.call(tie, "yael@customer.example")
    info = c.get("/api/service-calls/tickets/SVT26000291", headers=h["worker"]).json()["notify"]["reply_mail"]
    assert info["to"] == "yael@customer.example" and "Mail2Priority" in info["why"]                       # no mailbox → the answer would be lost
    assert c.post(url, headers=h["worker"], json={"text": "שלום", "email": True}).status_code == 422
    box[0] = "support@cloudapps.example"
    assert c.post(url, headers=h["other"], json={"text": "שלום", "email": True}).status_code in (403, 409)   # not his ticket
    r = c.post(url, headers=h["worker"], json={"text": "שלום <b>יעל</b>\nהמדפסת תוקנה", "email": True}).json()
    assert r["mail"] == {"state": "sent", "to": "yael@customer.example", "error": None}
    to, subject, body_html, reply_to, files, _inline = mails[-1]
    assert "בברכה" in body_html                                                                         # no own signature: «בברכה, <name>»
    assert to == "yael@customer.example" and subject.startswith("[SVT26000291] המדפסת") and reply_to == "support@cloudapps.example"
    assert "&lt;b&gt;" in body_html and "<b>יעל" not in body_html and "SVT26000291" in body_html and not files
    assert any(e["kind"] == "reply_mail" for e in r["events"]) and r["messages"][-1]["kind"] == "reply"
    r = c.post(url, headers=h["worker"], json={"text": "בלי מייל"}).json()                                 # no box ticked: no mail
    assert "mail" not in r and len(mails) == 1
    r = c.post(url, headers=h["worker"], json={"text": "FAIL", "email": True}).json()                       # SMTP failure: recorded, the reply stays
    assert r["mail"]["state"] == "failed" and "connection refused" in r["mail"]["error"] and r["notify"]["notices"][0]["state"] == "failed"
    r = c.post("/api/service-calls/tickets/SVT26000291/reply-files", headers=h["worker"], data={"text": "מצורף", "email": "true"},
               files=[("files", ("report.pdf", b"%PDF-1.4 x", "application/pdf"))]).json()
    assert r["mail"]["state"] == "sent" and mails[-1][4] == ["report.pdf"]
    # the own signature replaces «בברכה, <name>» and its picture goes inline (owner 2026-11-28)
    from PIL import Image as _Image
    import io as _io
    pic = _io.BytesIO(); _Image.new("RGB", (300, 120), "teal").save(pic, "PNG")
    c.put("/api/users/me/signature", headers=h["worker"], json={"text": "דני\nwww.cloudapps.example", "image_place": "above"})
    c.post("/api/users/me/signature/image", headers=h["worker"], files={"file": ("logo.png", pic.getvalue(), "image/png")})
    c.post(url, headers=h["worker"], json={"text": "עם חתימה", "email": True})
    body_html, inline = mails[-1][2], mails[-1][5]
    assert "בברכה" not in body_html and 'href="https://www.cloudapps.example"' in body_html and inline and inline[0].content_id
    assert body_html.index("data-signature") < body_html.index("להמשך הטיפול")                          # the signature, then the footer
    c.put("/api/users/me/signature", headers=h["worker"], json={"text": ""})
    c.delete("/api/users/me/signature/image", headers=h["worker"])


def test_task_center(env, monkeypatch):
    """«משימות» (owner 2026-11-28): a task on the portal for any user (also one without «קריאות שירות» — he sees only his); «המתנה»
    with its description becomes a task of the ticket's owner, shown in «היום שלי»; the sweep makes tasks of the important reasons
    once and closes them when the reason is gone; «טופל» → the archive, optionally closing the ticket through the normal close; a
    task is never deleted (the database refuses it); «ביטול» / «פתיחה מחדש»."""
    from sqlalchemy import text as sql
    from app.models.service_calls import SvcQuote, SvcTask
    from app.routers import service_calls as router
    from app.services.service_calls import tasks
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h, u = env.client, env.h, env.users
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    fake.put("SVT26000401", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), DETAILS="אין חיבור לשרת", NAME="רונן", CUSTNAME="SVT001")
    fake.put("SVT26000402", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), DETAILS="הצעה למחשב", NAME="מיה", CUSTNAME="SVT001")
    c.portal.call(_run, "full", fake, now)
    get = lambda d, who="worker": c.get(f"/api/service-calls/tickets/{d}", headers=h[who]).json()
    T = "/api/service-calls/tasks"
    # ---- a task on the portal: work write only; any active user, also one without the module's rights
    assert c.post(T, headers=h["tech"], json={"title": "SVT x"}).status_code == 403
    assert c.post(T, headers=h["worker"], json={"title": "  "}).status_code == 422
    assert c.post(T, headers=h["worker"], json={"title": "SVT x", "docno": "SVT99999999"}).status_code == 422
    people = c.get(f"{T}/people", headers=h["worker"]).json()
    assert {p["id"]: p["access"] for p in people}[u["none"]] is False and {p["id"]: p["access"] for p in people}[u["worker"]] is True
    k = c.post(T, headers=h["worker"], json={"title": "SVT להזמין טונר", "description": "שני טונרים שחורים", "assignee_id": u["none"],
                                              "priority": "high", "due_at": (now - timedelta(minutes=5)).isoformat()}).json()
    assert k["kind"] == "manual" and k["assignee_id"] == u["none"] and k["priority"] == "high" and k["late"] and k["ticket"] is None
    mine_none = c.get(T, headers=h["none"], params={"scope": "mine"}).json()
    assert [x["id"] for x in mine_none["items"]] == [k["id"]] and mine_none["full"] is False and mine_none["can_create"] is False
    assert any(i["key"] == f"svc:task:{k['id']}" for i in c.get("/api/notifications", headers=h["none"]).json()["items"])   # his bell
    assert all(x["id"] != k["id"] for x in c.get(T, headers=h["tech"], params={"scope": "mine"}).json()["items"])
    assert any(x["id"] == k["id"] for x in c.get(T, headers=h["tech"], params={"scope": "open"}).json()["items"])          # «כל הפתוחות»
    assert c.post(f"{T}/{k['id']}/resolve", headers=h["other"], json={}).status_code == 403                                 # not his
    r = c.post(f"{T}/{k['id']}/resolve", headers=h["none"], json={"note": "הוזמן"}).json()
    assert r["outcome"] == "done" and r["resolution"] == "הוזמן" and r["done_at"]
    assert any(x["id"] == k["id"] for x in c.get(T, headers=h["worker"], params={"scope": "archive"}).json()["items"])
    assert c.post(f"{T}/{k['id']}/reopen", headers=h["worker"]).json()["done_at"] is None                                    # who made it
    assert c.post(f"{T}/{k['id']}/cancel", headers=h["worker"], json={"reason": "לא צריך"}).json()["outcome"] == "cancelled"

    async def try_delete(kid):
        async with AsyncSessionLocal() as db:
            try:
                await db.execute(delete(SvcTask).where(SvcTask.id == kid))
                await db.commit()
                return "deleted"
            except Exception as e:
                await db.rollback()
                return str(e)
    assert "never deleted" in c.portal.call(try_delete, k["id"])
    # ---- «המתנה» with a description → a task of the ticket's owner, in «היום שלי»
    card = get("SVT26000401")
    card = c.post("/api/service-calls/tickets/SVT26000401/take", headers=h["worker"], json={"version": card["version"]}).json()
    card = c.post("/api/service-calls/tickets/SVT26000401/state", headers=h["worker"], json={"version": card["version"], "state": "waiting",
                  "wait_reason": "customer", "wait_note": "הלקוח שולח צילום של הודעת השגיאה"}).json()
    assert card["state"] == "waiting" and card["wait_note"] == "הלקוח שולח צילום של הודעת השגיאה"
    wt = [x for x in card["tasks"] if x["kind"] == "wait"]
    assert len(wt) == 1 and wt[0]["description"] == "הלקוח שולח צילום של הודעת השגיאה" and wt[0]["mine"] and wt[0]["assignee_how"] == "owner"
    day = c.get("/api/service-calls/my-day", headers=h["worker"]).json()
    assert any(x["kind"] == "wait" and x["docno"] == "SVT26000401" for x in day["tasks"])
    # the sweep does not make it twice; back to work → closed by itself (the archive keeps it)
    tid = card["id"] if "id" in card else None

    async def ids_of(*docnos):
        async with AsyncSessionLocal() as db:
            return [x for (x,) in (await db.execute(select(SvcTicket.id).where(SvcTicket.docno.in_(docnos)))).all()]
    tids = c.portal.call(ids_of, "SVT26000401", "SVT26000402")

    async def sweep(at=None):
        async with AsyncSessionLocal() as db:
            return await tasks.sweep(db, now=at or datetime.now(timezone.utc), since=now - timedelta(days=1), only=tids)
    assert c.portal.call(sweep)["made"] == 0
    card = c.post("/api/service-calls/tickets/SVT26000401/state", headers=h["worker"], json={"version": get("SVT26000401")["version"], "state": "in_progress"}).json()
    assert c.portal.call(sweep)["closed"] >= 1
    wt = [x for x in get("SVT26000401")["tasks"] if x["kind"] == "wait"][0]
    assert wt["outcome"] == "auto" and wt["resolution"] == "הקריאה כבר לא ממתינה"
    # ---- the customer answered and nobody replied for half an hour → «הלקוח השיב»; a late quote → its preparer
    async def setup_reasons():
        async with AsyncSessionLocal() as db:
            t1, t2 = [(await db.execute(select(SvcTicket).where(SvcTicket.docno == d))).scalar_one() for d in ("SVT26000401", "SVT26000402")]
            t1.last_customer_at, t1.last_tech_at = now - timedelta(hours=1), now - timedelta(hours=2)
            t2.state = "quote"
            db.add(SvcQuote(ticket_id=t2.id, step="prepare", description="SVT מחשב נייד", preparer_id=__import__("uuid").UUID(u["other"]),
                            due_date=(now - timedelta(days=2)).date()))
            await db.commit()
    c.portal.call(setup_reasons)
    assert c.portal.call(sweep)["made"] == 2
    assert c.portal.call(sweep)["made"] == 0                                                                    # once per reason
    rep = [x for x in get("SVT26000401")["tasks"] if x["kind"] == "replied" and not x["done_at"]]
    assert len(rep) == 1 and rep[0]["mine"]
    other_mine = c.get(T, headers=h["other"], params={"scope": "mine", "kind": "quote_late"}).json()["items"]
    assert len(other_mine) == 1 and other_mine[0]["ticket"]["docno"] == "SVT26000402"
    # a switched-off source closes its open tasks
    c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"auto": {"quote_late": False}}}})
    c.portal.call(sweep)
    assert c.get(T, headers=h["other"], params={"scope": "mine", "kind": "quote_late"}).json()["items"] == []
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"auto": {"nope": True}}}}).status_code == 422
    c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"auto": {}}}})
    # ---- «טופל» with closing the ticket: the normal close (its owner only, «איך נסגרה»); refused → nothing changes
    kid = rep[0]["id"]
    assert c.post(f"{T}/{kid}/resolve", headers=h["lead"], json={"close_ticket": True, "close_code": "solved"}).status_code == 409   # not his ticket
    assert get("SVT26000401")["state"] != "closed" and not [x for x in get("SVT26000401")["tasks"] if x["id"] == kid][0]["done_at"]
    r = c.post(f"{T}/{kid}/resolve", headers=h["worker"], json={"note": "נפתר בטלפון", "close_ticket": True, "close_code": "solved"}).json()
    assert r["outcome"] == "done" and r["ticket"]["closed"]
    card = get("SVT26000401")
    assert card["state"] == "closed" and any(e["kind"] == "task_done" for e in card["events"])
    # the archive: everything stays
    arch = c.get(T, headers=h["worker"], params={"scope": "archive", "docno": "SVT26000401"}).json()["items"]
    assert {x["outcome"] for x in arch} >= {"auto", "done"}


def test_task_center_more(env, monkeypatch):
    """«משימות», 2nd round (owner 2026-11-28: every proposal, everything configurable): the task's window with comments / history /
    checklist / sub-tasks / files, the board's columns, «פעולה על כמה משימות», templates, recurring tasks, escalation, the morning
    e-mail, reports, the company's tasks for «תיק לקוח», the other modules' problems as tasks, a task given to someone on the card;
    a part switched off in the settings is refused."""
    from uuid import UUID as U
    from app.models.service_calls import SvcTask, SvcTaskRecurrence
    from app.routers import service_calls as router
    from app.services.service_calls import task_digest, task_recurring, tasks
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h, u = env.client, env.h, env.users
    now = datetime.now(timezone.utc)
    T = "/api/service-calls/tasks"
    fake = FakeClient()
    fake.put("SVT26000501", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), DETAILS="מדפסת", NAME="רונן", CUSTNAME="SVT001")
    c.portal.call(_run, "full", fake, now)
    # ---- a task given to someone right on the ticket card, with a description
    card = c.post("/api/service-calls/tickets/SVT26000501/tasks", headers=h["worker"],
                  json={"title": "SVT לבדוק את הטונר", "assignee_id": u["other"], "description": "בקומה 2", "priority": "high"}).json()
    ct = [x for x in card["tasks"] if x["title"] == "SVT לבדוק את הטונר"][0]
    assert ct["description"] == "בקומה 2" and ct["assignee_id"] == u["other"]
    # ---- the window: checklist, column, comment, history, sub-task, file
    k = c.post(T, headers=h["worker"], json={"title": "SVT להתקין שרת", "assignee_id": u["none"], "checklist": ["לפרוק", {"text": "לחבר"}]}).json()
    assert [i["text"] for i in k["checklist"]] == ["לפרוק", "לחבר"] and k["status"] == "new" and k["checklist_done"] == 0
    items = k["checklist"]
    items[0]["done"] = True
    k2 = c.put(f"{T}/{k['id']}", headers=h["none"], json={"checklist": items, "status": "doing"}).json()
    assert k2["checklist_done"] == 1 and k2["checklist"][0]["by"] and k2["status"] == "doing"
    assert c.put(f"{T}/{k['id']}", headers=h["none"], json={"status": "nope"}).status_code == 422
    d = c.post(f"{T}/{k['id']}/comments", headers=h["none"], json={"text": "התחלתי"}).json()
    assert [n["text"] for n in d["notes"] if n["kind"] == "comment"] == ["התחלתי"]
    assert any("«בעבודה»" in (n["text"] or "") for n in d["notes"] if n["kind"] == "change")       # history: who moved it
    sub = c.post(T, headers=h["worker"], json={"title": "SVT לקנות כבלים", "parent_id": k["id"]}).json()
    assert sub["parent_id"] == k["id"]
    assert c.post(T, headers=h["worker"], json={"title": "SVT נכד", "parent_id": sub["id"]}).status_code == 422      # one level
    d = c.get(f"{T}/{k['id']}", headers=h["none"]).json()
    assert [x["id"] for x in d["subtasks_list"]] == [sub["id"]] and d["subtasks"] == 1 and d["subtasks_open"] == 1
    d = c.post(f"{T}/{k['id']}/files", headers=h["none"], files={"file": ("readme.txt", b"hello", "text/plain")}).json()
    fid = d["files"][0]["id"]
    assert c.get(f"/api/service-calls/files/{fid}", headers=h["none"]).content == b"hello"
    assert c.get(f"/api/service-calls/files/{fid}", headers=h["folio"]).status_code == 404       # not his task, no «קריאות שירות»
    assert c.post(f"{T}/{k['id']}/files", headers=h["none"], files={"file": ("x.html", b"<html>", "text/html")}).status_code == 422
    assert c.get(f"{T}/{k['id']}", headers=h["folio"]).status_code == 404
    # ---- bulk: each through its own checks
    k3 = c.post(T, headers=h["other"], json={"title": "SVT של אחר", "assignee_id": u["other"]}).json()
    r = c.post(f"{T}/bulk", headers=h["none"], json={"ids": [k["id"], k3["id"]], "action": "priority", "value": "high"})
    assert r.status_code == 403                                                    # no work write
    r = c.post(f"{T}/bulk", headers=h["tech"], json={"ids": [k["id"]], "action": "priority", "value": "high"}).status_code == 403
    r = c.post(f"{T}/bulk", headers=h["worker"], json={"ids": [k["id"], k3["id"]], "action": "status", "value": "waiting"}).json()
    assert r["done"] == [k["id"]] and [x["id"] for x in r["refused"]] == [k3["id"]]        # k3 is someone else's, made by another
    r = c.post(f"{T}/bulk", headers=h["lead"], json={"ids": [k3["id"]], "action": "assign", "value": u["worker"]}).json()
    assert r["done"] == [k3["id"]]
    assert c.post(f"{T}/bulk", headers=h["worker"], json={"ids": [k3["id"]], "action": "drop"}).status_code == 422
    # ---- templates: edited only with settings write; the active ones offered to who works
    assert c.post(f"{T}/templates", headers=h["worker"], json={"name": "SVT התקנה", "title": "x"}).status_code == 403
    tpl = c.post(f"{T}/templates", headers=h["admin"], json={"name": "SVT התקנה", "title": "SVT התקנת עמדה", "due_hours": 24,
                                                               "checklist": ["Windows", "Office"]}).json()
    assert tpl["checklist"][1]["text"] == "Office"
    assert [x["name"] for x in c.get(f"{T}/templates", headers=h["worker"]).json()["items"] if x["name"].startswith("SVT")] == ["SVT התקנה"]
    c.put(f"{T}/templates/{tpl['id']}", headers=h["admin"], json={**tpl, "active": False, "checklist": []})
    assert not [x for x in c.get(f"{T}/templates", headers=h["worker"]).json()["items"] if x["name"].startswith("SVT")]
    # ---- recurring: made once per occurrence, the next counted from now
    rec = c.post(f"{T}/recurring", headers=h["worker"], json={"title": "SVT בדיקת גיבויים", "every": "day", "at_time": "07:00",
                                                                "assignee_id": u["other"], "checklist": ["Acronis"]}).json()
    rid = [x for x in rec["items"] if x["title"] == "SVT בדיקת גיבויים"][0]["id"]
    assert c.post(f"{T}/recurring", headers=h["worker"], json={"title": "SVT x", "every": "week", "weekdays": []}).status_code == 422
    assert c.put(f"{T}/recurring/{rid}", headers=h["other"], json={"title": "SVT בדיקת גיבויים", "every": "day"}).status_code == 403

    async def due_now():
        async with AsyncSessionLocal() as db:
            r = await db.get(SvcTaskRecurrence, rid)
            r.next_at = now - timedelta(minutes=1)
            await db.commit()

    async def run_rec():
        async with AsyncSessionLocal() as db:
            return await task_recurring.run(db, now=now, only=[rid])
    c.portal.call(due_now)
    assert c.portal.call(run_rec) == 1
    assert c.portal.call(run_rec) == 0                                        # next_at moved on
    made = [x for x in c.get(T, headers=h["other"], params={"scope": "mine", "kind": "recurring"}).json()["items"] if x["recurrence_id"] == rid]
    assert len(made) == 1 and made[0]["checklist"][0]["text"] == "Acronis" and made[0]["due_at"]
    # ---- escalation: off by default; on → once, to the chosen user, reassigned; the bell tells him
    late = c.post(T, headers=h["worker"], json={"title": "SVT באיחור", "assignee_id": u["other"], "due_at": (now - timedelta(hours=6)).isoformat()}).json()

    async def esc():
        async with AsyncSessionLocal() as db:
            return await task_digest.escalate(db, now=now, only=[late["id"]])
    monkeypatch.setattr(tasks, "_since", lambda _now: _async(now - timedelta(days=1)))
    assert c.portal.call(esc) == 0
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"escalation": {"enabled": True, "hours": 2, "to": u["lead"], "reassign": True}}}}).status_code == 200
    assert c.portal.call(esc) == 1 and c.portal.call(esc) == 0
    e = c.get(f"{T}/{late['id']}", headers=h["lead"]).json()
    assert e["escalated_at"] and e["assignee_id"] == u["lead"] and any("הוסלמה" in (n["text"] or "") for n in e["notes"])
    assert any(i["key"] == f"svc:task:{late['id']}:esc" or i["key"] == f"svc:task:{late['id']}" for i in c.get("/api/notifications", headers=h["lead"]).json()["items"])
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"escalation": {"to": "nobody"}}}}).status_code == 422
    # ---- the morning e-mail: only the chosen users (tests), late / today / new; the user may turn it off
    sent = []

    async def fake_send(db, to, subject, body):
        sent.append((to, subject, body))
        return True, None
    monkeypatch.setattr(task_digest, "_send", fake_send)

    async def dig():
        async with AsyncSessionLocal() as db:
            return await task_digest.digest(db, now=now, only=[U(u["lead"])], force=True)
    assert c.portal.call(dig)["sent"] == 1 and "SVT באיחור" in sent[0][2] and sent[0][0].endswith("@example.com")
    assert c.put(f"{T}/prefs", headers=h["lead"], json={"digest": False}).json()["digest"] is False
    sent.clear()

    async def dig_tick():
        async with AsyncSessionLocal() as db:
            return await task_digest.digest(db, now=now, only=[U(u["lead"])])
    assert c.portal.call(dig_tick)["sent"] == 0 and not sent                   # off in the settings: not due
    # ---- reports: «דוחות» or a manager
    assert c.get(f"{T}/report", headers=h["tech"]).status_code == 403
    rep = c.get(f"{T}/report", headers=h["lead"], params={"days": 30}).json()
    assert rep["total"]["made"] >= 4 and any(p["id"] == u["lead"] for p in rep["people"]) and any(x["kind"] == "recurring" for x in rep["kinds"])
    # ---- «תיק לקוח»: the company's tasks
    assert c.get(f"{T}/company/{env.cid}", headers=h["none"]).status_code == 403
    co = c.get(f"{T}/company/{env.cid}", headers=h["folio"]).json()
    assert any(x["title"] == "SVT לבדוק את הטונר" for x in co["open"]) and co["can_create"] is False
    # ---- the other modules: a company's SSL certificate that expires → a task of the manager of the day; renewed → closed
    async def domain(days_left):
        from app.models.domain import Domain
        async with AsyncSessionLocal() as db:
            d = (await db.execute(select(Domain).where(Domain.url == "svt-tasks.example"))).scalar_one_or_none()
            if d is None:
                d = Domain(url="svt-tasks.example", company_id=U(env.cid))
                db.add(d)
            d.ssl_expiry_date = (now + timedelta(days=days_left)).replace(tzinfo=None)
            await db.commit()

    async def sweep_co():
        async with AsyncSessionLocal() as db:
            return await tasks.sweep(db, now=now, since=now - timedelta(days=1), companies=[U(env.cid)])
    c.portal.call(domain, 5)
    assert c.portal.call(sweep_co)["made"] == 0                                # off by default
    c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"auto": {"ssl_expiry": True}, "sources": {"domains": {"days": 10, "assignee": u["worker"]}}}}})
    assert c.portal.call(sweep_co)["made"] == 1 and c.portal.call(sweep_co)["made"] == 0
    st = c.get(T, headers=h["worker"], params={"scope": "mine", "kind": "ssl_expiry"}).json()["items"]
    assert len(st) == 1 and "svt-tasks.example" in st[0]["title"] and st[0]["link"]["to"].endswith("/domains") and st[0]["company_id"] == env.cid
    c.portal.call(domain, 200)
    assert c.portal.call(sweep_co)["closed"] == 1
    arch = c.get(T, headers=h["worker"], params={"scope": "archive", "kind": "ssl_expiry"}).json()["items"]
    assert arch and arch[0]["outcome"] == "auto" and arch[0]["resolution"].startswith("התעודה חודשה")
    # ---- a part switched off is refused, not only hidden
    c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"features": {"comments": False, "reports": False}}}})
    assert c.post(f"{T}/{k['id']}/comments", headers=h["none"], json={"text": "x"}).status_code == 403
    assert c.get(f"{T}/report", headers=h["lead"]).status_code == 403
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"features": {"nope": True}}}}).status_code == 422


def test_task_reminders(env, monkeypatch):
    """«תזכורת» (owner 2026-11-28, 3rd round): a pop-up at an exact date and time — of whose the task / ticket is, or everyone who works
    on tickets when nobody is; it stays until that person's «אישור»; «ממתינה» until then and back to the column when the time comes;
    a ticket's «המתנה» with «חלון תזכורת»; a main task carries its sub-tasks in the list."""
    from app.models.service_calls import SvcReminder
    from app.routers import service_calls as router
    from app.services.service_calls import task_reminders
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h, u = env.client, env.h, env.users
    now = datetime.now(timezone.utc)
    T = "/api/service-calls/tasks"
    M = f"{T}/reminders/mine"
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"features": {"reminders": True}}}}).status_code == 200

    async def past(rid):
        async with AsyncSessionLocal() as db:
            r = await db.get(SvcReminder, rid)
            r.remind_at = now - timedelta(minutes=1)
            await db.commit()

    async def fire(rid):
        async with AsyncSessionLocal() as db:
            return await task_reminders.fire(db, only={rid})

    def ids(who, part="due"):
        return [x["id"] for x in c.get(M, headers=h[who]).json()[part]]
    # ---- a task of «other»: «ממתינה» until the time; the time is in «next» (the browser's timer), then «due» — only for him
    k = c.post(T, headers=h["worker"], json={"title": "SVT להתקשר בשעה מדויקת", "assignee_id": u["other"]}).json()
    assert c.put(f"{T}/{k['id']}/reminder", headers=h["worker"], json={"at": (now - timedelta(hours=1)).isoformat()}).status_code == 422   # past
    assert c.put(f"{T}/{k['id']}/reminder", headers=h["tech"], json={"at": (now + timedelta(hours=2)).isoformat()}).status_code == 403
    r = c.put(f"{T}/{k['id']}/reminder", headers=h["worker"], json={"at": (now + timedelta(hours=2)).isoformat(), "note": "לפני הפגישה"}).json()
    assert r["status"] == "waiting" and r["reminder"]["note"] == "לפני הפגישה"
    rid = r["reminder"]["id"]
    assert rid in ids("other", "next") and rid not in ids("other") and rid not in ids("worker", "next")
    c.portal.call(past, rid)
    assert rid in ids("other") and rid not in ids("worker") and rid not in ids("lead")
    due = [x for x in c.get(M, headers=h["other"]).json()["due"] if x["id"] == rid][0]
    assert due["kind"] == "task" and due["task"]["title"] == "SVT להתקשר בשעה מדויקת" and not due["nobody"] and due["open"].endswith(f"open={k['id']}")
    assert c.portal.call(fire, rid) == 1 and c.portal.call(fire, rid) == 0
    d = c.get(f"{T}/{k['id']}", headers=h["other"]).json()
    assert d["status"] == "new" and d["reminder"] is None and any("הגיע מועד התזכורת" in (n["text"] or "") for n in d["notes"])
    assert rid in ids("other")                                         # fired, still not confirmed — it keeps popping up
    assert c.post(f"{T}/reminders/{rid}/ack", headers=h["other"], json={}).json()["ok"]
    assert rid not in ids("other")
    # ---- a new reminder replaces the old one; removing it brings the column back
    r1 = c.put(f"{T}/{k['id']}/reminder", headers=h["other"], json={"at": (now + timedelta(hours=1)).isoformat(), "wait": False}).json()
    assert r1["status"] == "new"
    r2 = c.put(f"{T}/{k['id']}/reminder", headers=h["other"], json={"at": (now + timedelta(hours=3)).isoformat()}).json()
    assert r2["reminder"]["id"] != r1["reminder"]["id"] and r2["status"] == "waiting"
    assert r1["reminder"]["id"] not in ids("other", "next")
    r3 = c.delete(f"{T}/{k['id']}/reminder", headers=h["other"]).json()
    assert r3["reminder"] is None and r3["status"] == "new"
    assert c.delete(f"{T}/{k['id']}/reminder", headers=h["other"]).status_code == 404
    # ---- nobody responsible: everyone who works on tickets gets it; «לקחת אליי» makes it his and the others' pop-up goes
    n = c.post(T, headers=h["worker"], json={"title": "SVT בלי אחראי"}).json()
    rn = c.put(f"{T}/{n['id']}/reminder", headers=h["worker"], json={"at": (now + timedelta(minutes=30)).isoformat()}).json()["reminder"]["id"]
    c.portal.call(past, rn)
    assert rn in ids("worker") and rn in ids("lead") and rn not in ids("none")      # «none» has no «קריאות שירות»
    item = [x for x in c.get(M, headers=h["lead"]).json()["due"] if x["id"] == rn][0]
    assert item["nobody"] and item["can_take"]
    assert c.post(f"{T}/reminders/{rn}/ack", headers=h["lead"], json={"take": True}).json()["taken"]
    assert c.get(f"{T}/{n['id']}", headers=h["lead"]).json()["assignee_id"] == u["lead"]
    assert rn not in ids("worker") and rn not in ids("lead")
    # ---- a closed task: no pop-up
    x = c.post(T, headers=h["worker"], json={"title": "SVT תיסגר", "assignee_id": u["worker"]}).json()
    rx = c.put(f"{T}/{x['id']}/reminder", headers=h["worker"], json={"at": (now + timedelta(minutes=5)).isoformat()}).json()["reminder"]["id"]
    c.post(f"{T}/{x['id']}/resolve", headers=h["worker"], json={})
    c.portal.call(past, rx)
    assert rx not in ids("worker")
    # ---- a ticket: «המתנה» with «חלון תזכורת» → its owner; out of «ממתינה» before the time — nothing pops up
    fake = FakeClient()
    fake.put("SVT26000601", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), DETAILS="שרת", NAME="דנה", CUSTNAME="SVT001")
    c.portal.call(_run, "full", fake, now)
    card = c.get("/api/service-calls/tickets/SVT26000601", headers=h["worker"]).json()
    card = c.post("/api/service-calls/tickets/SVT26000601/take", headers=h["worker"], json={"version": card["version"]}).json()
    card = c.post("/api/service-calls/tickets/SVT26000601/state", headers=h["worker"],
                  json={"version": card["version"], "state": "waiting", "wait_reason": "customer", "remind": True, "wait_note": "הלקוח יחזור",
                        "follow_up_at": (now + timedelta(hours=1)).isoformat()}).json()
    assert card["reminder"] and card["reminder"]["note"] == "הלקוח יחזור"
    rt = card["reminder"]["id"]
    c.portal.call(past, rt)
    tk = [x for x in c.get(M, headers=h["worker"]).json()["due"] if x["id"] == rt]
    assert tk and tk[0]["kind"] == "ticket" and tk[0]["ticket"]["docno"] == "SVT26000601" and rt not in ids("other")
    c.post("/api/service-calls/tickets/SVT26000601/state", headers=h["worker"], json={"version": card["version"], "state": "in_progress"})
    assert rt not in ids("worker") and c.portal.call(fire, rt) == 0
    # ---- the list: a main task carries its sub-tasks (whatever the tab)
    p = c.post(T, headers=h["worker"], json={"title": "SVT ראשית", "assignee_id": u["worker"]}).json()
    s1 = c.post(T, headers=h["worker"], json={"title": "SVT תת של אחר", "parent_id": p["id"], "assignee_id": u["other"]}).json()
    row = [x for x in c.get(T, headers=h["worker"], params={"scope": "mine"}).json()["items"] if x["id"] == p["id"]][0]
    assert [x["id"] for x in row["children"]] == [s1["id"]] and row["children"][0]["parent"]["title"] == "SVT ראשית"
    sub = [x for x in c.get(T, headers=h["other"], params={"scope": "mine"}).json()["items"] if x["id"] == s1["id"]][0]
    assert sub["parent"] == {"id": p["id"], "title": "SVT ראשית"}
    # ---- switched off: refused, and nothing pops up
    c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"features": {"reminders": False}}}})
    assert c.put(f"{T}/{p['id']}/reminder", headers=h["worker"], json={"at": (now + timedelta(hours=1)).isoformat()}).status_code == 403
    assert c.get(M, headers=h["worker"]).json() == {"due": [], "next": [], "enabled": False}
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"reminders": {"nobody": "x"}}}}).status_code == 422



def test_task_fixed_time(env, monkeypatch):
    """«מועד קבוע מראש» (owner 2026-11-28): a task done AT an exact date and time (e.g. restart the terminal server on 10.12 at 18:30) —
    not «until»: it pops up at that moment for whose it is (an `auto` reminder kept equal to the due), a person's own «תזכורת» does not
    replace it; «עד תאריך» drops it; from the ticket card, the bulk «מועד…» and a ticket's «המתנה» too."""
    from app.models.service_calls import SvcReminder
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h, u = env.client, env.h, env.users
    now = datetime.now(timezone.utc)
    T = "/api/service-calls/tasks"
    M = f"{T}/reminders/mine"
    c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"features": {"reminders": True}}}})
    at = (now + timedelta(days=2)).replace(microsecond=0)

    async def autos(kid):
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(SvcReminder).where(SvcReminder.task_id == kid, SvcReminder.auto.is_(True),
                                                               SvcReminder.cancelled_at.is_(None)))).scalars().all()

    async def past(kid):
        async with AsyncSessionLocal() as db:
            for r in (await db.execute(select(SvcReminder).where(SvcReminder.task_id == kid, SvcReminder.cancelled_at.is_(None)))).scalars():
                r.remind_at = now - timedelta(minutes=1)
            await db.commit()
    k = c.post(T, headers=h["worker"], json={"title": "SVT לאתחל את שרת הטרמינל", "assignee_id": u["other"], "due_at": at.isoformat(), "due_mode": "at"}).json()
    assert k["due_mode"] == "at" and k["reminder"] is None                     # the fixed moment is the due, not a «תזכורת» pill
    rs = c.portal.call(autos, k["id"])
    assert len(rs) == 1 and rs[0].remind_at == at
    assert c.post(T, headers=h["worker"], json={"title": "SVT x", "due_mode": "zz", "due_at": at.isoformat()}).status_code == 422
    assert c.post(T, headers=h["worker"], json={"title": "SVT בלי מועד", "due_mode": "at"}).json()["due_mode"] == "by"   # no date → «עד»
    # a new moment moves the pop-up; a person's «תזכורת» an hour before stays beside it
    at2 = at + timedelta(hours=1)
    c.put(f"{T}/{k['id']}", headers=h["other"], json={"due_at": at2.isoformat()})
    rs = c.portal.call(autos, k["id"])
    assert len(rs) == 1 and rs[0].remind_at == at2
    r = c.put(f"{T}/{k['id']}/reminder", headers=h["other"], json={"at": (at2 - timedelta(hours=1)).isoformat(), "wait": False}).json()
    assert r["reminder"] and len(c.portal.call(autos, k["id"])) == 1
    d = c.get(f"{T}/{k['id']}", headers=h["other"]).json()
    assert any("מועד קבוע מראש" in (n["text"] or "") for n in d["notes"])
    # at the moment: the pop-up for whose it is, marked «fixed»
    c.portal.call(past, k["id"])
    due = [x for x in c.get(M, headers=h["other"]).json()["due"] if x["task"] and x["task"]["id"] == k["id"]]
    assert any(x["fixed"] for x in due) and not [x for x in c.get(M, headers=h["worker"]).json()["due"] if x["task"] and x["task"]["id"] == k["id"]]
    # «עד תאריך» → no pop-up of its own
    k2 = c.post(T, headers=h["worker"], json={"title": "SVT עד תאריך", "assignee_id": u["worker"], "due_at": at.isoformat(), "due_mode": "at"}).json()
    assert c.put(f"{T}/{k2['id']}", headers=h["worker"], json={"due_mode": "by"}).json()["due_mode"] == "by"
    assert not c.portal.call(autos, k2["id"])
    # bulk «מועד…» with «מועד קבוע מראש»
    r = c.post(f"{T}/bulk", headers=h["worker"], json={"ids": [k2["id"]], "action": "due", "value": at.isoformat(), "mode": "at"}).json()
    assert r["done"] == [k2["id"]] and len(c.portal.call(autos, k2["id"])) == 1
    # closed → no pop-up; reopened → it is back
    c.post(f"{T}/{k2['id']}/resolve", headers=h["worker"], json={})
    assert not c.portal.call(autos, k2["id"])
    c.post(f"{T}/{k2['id']}/reopen", headers=h["worker"])
    assert len(c.portal.call(autos, k2["id"])) == 1
    # the ticket card and a ticket's «המתנה»
    fake = FakeClient()
    fake.put("SVT26000701", STARTDATE=_t(now - timedelta(hours=2)), STATUSDATE=_t(now - timedelta(hours=2)), DETAILS="טרמינל", NAME="רון", CUSTNAME="SVT001")
    c.portal.call(_run, "full", fake, now)
    card = c.post("/api/service-calls/tickets/SVT26000701/tasks", headers=h["worker"],
                  json={"title": "SVT לאתחל בערב", "due_at": at.isoformat(), "due_mode": "at", "assignee_id": u["worker"]}).json()
    ct = [x for x in card["tasks"] if x["title"] == "SVT לאתחל בערב"][0]
    assert len(c.portal.call(autos, ct["id"])) == 1
    card = c.post("/api/service-calls/tickets/SVT26000701/take", headers=h["worker"], json={"version": card["version"]}).json()
    card = c.post("/api/service-calls/tickets/SVT26000701/state", headers=h["worker"],
                  json={"version": card["version"], "state": "waiting", "wait_reason": "agreed_date", "due_mode": "at", "follow_up_at": at.isoformat()}).json()
    assert card["reminder"] and card["reminder"]["at"].startswith(at.isoformat()[:16])
    wt = [x for x in c.get(T, headers=h["worker"], params={"scope": "open", "docno": "SVT26000701", "kind": "wait"}).json()["items"]]
    assert wt and wt[0]["due_mode"] == "at"


def test_cancel_unassigns_and_helpers(env, monkeypatch):
    """Owner 2026-11-29: (1) a ticket cancelled in the portal while Priority has technicians on it — Priority refuses («לקריאה זו שובצו
    טכנאים ולכן יש לבטל את השיבוץ לפני ביטול הקריאה»): the outbox clears TECHNICIANLOGIN / 2 / 3 first, then cancels (also after the
    refusal, for a call type not in `unassign_call_types`, and on «שוב» of a write that failed before); (2) «טכנאים נוספים» — up to two
    more technicians: TECHNICIANLOGIN2 / 3 both ways, «הקריאות שלי», the pop-up, only the owner / a manager."""
    from app.models.service_calls import SvcEvent, SvcOutbox
    from app.routers import service_calls as router
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h, u = env.client, env.h, env.users
    now = datetime.now(timezone.utc)
    for who, lg in (("worker", "svtw"), ("other", "svto"), ("lead", "svtl")):
        assert c.put(f"/api/service-calls/technicians/{u[who]}", headers=h["admin"], json={"priority_login": lg}).status_code == 200
    fake = FakeClient()
    fake.cancel_types = ("מבוטלת", "מבוטלת לקוח")
    fake.put("SVT26000801", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), DETAILS="ביטול", TECHNICIANLOGIN="svtw",
             TECHNICIANLOGIN2="svto")
    c.portal.call(_run, "full", fake, now)
    get = lambda d, who="worker": c.get(f"/api/service-calls/tickets/{d}", headers=h[who]).json()   # noqa: E731
    card = get("SVT26000801")
    # the portal follows Priority: worker owns it, «other» is a helper
    assert card["owner_id"] == u["worker"] and [x["id"] for x in card["helpers"]] == [u["other"]]
    assert any(r["docno"] == "SVT26000801" for r in c.get("/api/service-calls/tickets", headers=h["other"], params={"mine": True, "state": ""}).json()["rows"])
    # ---- helpers from the portal: only the owner / a manager; at most two; never the owner himself
    assert c.post("/api/service-calls/tickets/SVT26000801/helpers", headers=h["other"], json={"user_ids": [u["lead"]]}).status_code == 403
    assert c.post("/api/service-calls/tickets/SVT26000801/helpers", headers=h["worker"],
                  json={"user_ids": [u["other"], u["lead"], u["admin"]]}).status_code == 422
    card = c.post("/api/service-calls/tickets/SVT26000801/helpers", headers=h["worker"], json={"user_ids": [u["lead"], u["worker"], u["other"]]}).json()
    assert [x["id"] for x in card["helpers"]] == [u["lead"], u["other"]]                       # the owner was dropped
    assert c.portal.call(_push, fake, ["SVT26000801"])["sent"] == 1
    assert fake.rows["SVT26000801"]["TECHNICIANLOGIN2"] == "svtl" and fake.rows["SVT26000801"]["TECHNICIANLOGIN3"] == "svto"
    pop = c.get("/api/service-calls/assigned/mine", headers=h["lead"]).json()["items"]
    assert any(x["docno"] == "SVT26000801" and x["helper"] for x in pop)                         # «שובצת לקריאה» for the new helper
    card = c.post("/api/service-calls/tickets/SVT26000801/helpers", headers=h["worker"], json={"user_ids": [u["lead"]]}).json()
    c.portal.call(_push, fake, ["SVT26000801"])
    assert fake.rows["SVT26000801"]["TECHNICIANLOGIN3"] == ""                                    # a removed helper clears his slot
    # ---- Priority changes the helpers → the portal follows
    fake.put("SVT26000801", TECHNICIANLOGIN2="svto", TECHNICIANLOGIN3="", STATUSDATE=_t(now))
    c.portal.call(_run, "full", fake, now + timedelta(minutes=2))
    assert [x["id"] for x in get("SVT26000801")["helpers"]] == [u["other"]]
    # ---- the cancel: technicians cleared first, then «מבוטלת»
    card = get("SVT26000801")
    c.post("/api/service-calls/tickets/SVT26000801/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "duplicate"})
    fake.patches.clear()
    assert c.portal.call(_push, fake, ["SVT26000801"])["sent"] == 1
    assert fake.patches[0][1] == {"TECHNICIANLOGIN": "מעבדה", "TECHNICIANLOGIN2": "", "TECHNICIANLOGIN3": "", "EDATE": "1988-01-01T00:00:00+02:00"}   # «לטיפול» is required
    assert fake.patches[1][1] == {"CALLTYPECODE": "מבוטלת"} and fake.rows["SVT26000801"]["CALLSTATUSCODE"] == "מבוטלת"
    card = get("SVT26000801")
    assert any(e["kind"] == "priority_unassigned" for e in card["events"]) and card["owner_id"] == u["worker"]   # the portal keeps who worked on it
    # ---- a call type not in the list: the refusal → cleared and sent once more
    c.put("/api/service-calls/settings", headers=h["admin"], json={"rules": {"unassign_call_types": []}})
    fake.put("SVT26000802", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), DETAILS="ביטול 2", TECHNICIANLOGIN="svtw")
    c.portal.call(_run, "full", fake, now + timedelta(minutes=4))
    card = get("SVT26000802")
    c.post("/api/service-calls/tickets/SVT26000802/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "cancelled_by_customer"})
    fake.patches.clear()
    assert c.portal.call(_push, fake, ["SVT26000802"])["sent"] == 1
    assert [p[1] for p in fake.patches] == [{"TECHNICIANLOGIN": "מעבדה", "TECHNICIANLOGIN2": "", "TECHNICIANLOGIN3": "", "EDATE": "1988-01-01T00:00:00+02:00"}, {"CALLTYPECODE": "מבוטלת לקוח"}]
    # ---- a write that failed before (the refusal) goes on «שוב»
    async def failed_row():
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000803"))).scalar_one()
            return (await db.execute(select(SvcOutbox).where(SvcOutbox.ticket_id == t.id).order_by(SvcOutbox.id.desc()))).scalars().first()
    fake.put("SVT26000803", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), DETAILS="ביטול 3", TECHNICIANLOGIN="svtw")
    c.portal.call(_run, "full", fake, now + timedelta(minutes=6))
    card = get("SVT26000803")
    fake.refuse = {"מבוטלת": "HTTP 503 something else"}
    c.post("/api/service-calls/tickets/SVT26000803/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "duplicate"})
    c.portal.call(_push, fake, ["SVT26000803"])
    row = c.portal.call(failed_row)
    assert row.state == "failed"
    fake.refuse = {}
    assert c.post(f"/api/service-calls/tickets/SVT26000803/outbox/{row.id}/retry", headers=h["worker"]).status_code == 200
    assert c.portal.call(_push, fake, ["SVT26000803"])["sent"] == 1 and fake.rows["SVT26000803"]["CALLSTATUSCODE"] == "מבוטלת"
    assert fake.rows["SVT26000803"]["TECHNICIANLOGIN"] == "מעבדה"
    # ---- already «מעבדה» and no helpers: nothing to take off — only the cancel goes (no extra paid call)
    c.put("/api/service-calls/settings", headers=h["admin"], json={"rules": {"unassign_call_types": ["מבוטלת"]}})
    fake.put("SVT26000804", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), DETAILS="ביטול 4", TECHNICIANLOGIN="מעבדה")
    c.portal.call(_run, "full", fake, now + timedelta(minutes=8))

    async def own(docno):                  # the owner in the portal only (no write to Priority) — so he can close it
        from uuid import UUID as U
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalar_one()
            t.owner_id, t.state = U(u["worker"]), "in_progress"
            await db.commit()
    c.portal.call(own, "SVT26000804")
    card = get("SVT26000804")
    c.post("/api/service-calls/tickets/SVT26000804/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "duplicate"})
    fake.patches.clear()
    assert c.portal.call(_push, fake, ["SVT26000804"])["sent"] == 1 and [p[1] for p in fake.patches] == [{"CALLTYPECODE": "מבוטלת"}]
    # ---- «מעבדה», no helpers, but «שיבוץ עד תאריך» set (production 2026-12-01, SC26001362 after 2.56.1): Priority refuses the
    # cancel until EDATE is emptied — with 1988-01-01, its empty date
    fake.put("SVT26000806", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), DETAILS="ביטול 6", TECHNICIANLOGIN="מעבדה",
             PDATE="2026-11-15T00:00:00+02:00", EDATE="2026-11-15T00:00:00+02:00")
    c.portal.call(_run, "full", fake, now + timedelta(minutes=9))
    c.portal.call(own, "SVT26000806")
    card = get("SVT26000806")
    c.post("/api/service-calls/tickets/SVT26000806/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "duplicate"})
    fake.patches.clear(); fake.methods.clear()
    assert c.portal.call(_push, fake, ["SVT26000806"])["sent"] == 1
    assert fake.methods.count("PATCH") == 2              # seen in the GET — never a refused cancel first (each call is paid)
    assert [p[1] for p in fake.patches] == [{"TECHNICIANLOGIN": "מעבדה", "TECHNICIANLOGIN2": "", "TECHNICIANLOGIN3": "", "EDATE": "1988-01-01T00:00:00+02:00"}, {"CALLTYPECODE": "מבוטלת"}]
    assert fake.rows["SVT26000806"]["EDATE"] is None and fake.rows["SVT26000806"]["CALLSTATUSCODE"] == "מבוטלת"
    ev = [e for e in get("SVT26000806")["events"] if e["kind"] == "priority_unassigned"]
    assert ev
    # ---- no «nobody yet» login in the settings: nothing is sent, the reason is said
    c.put("/api/service-calls/settings", headers=h["admin"], json={"rules": {"unassign_call_types": ["מבוטלת"], "unassigned_logins": []}})
    fake.put("SVT26000805", STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), DETAILS="ביטול 5", TECHNICIANLOGIN="svtw")
    c.portal.call(_run, "full", fake, now + timedelta(minutes=10))
    card = get("SVT26000805")
    c.post("/api/service-calls/tickets/SVT26000805/state", headers=h["worker"], json={"version": card["version"], "state": "closed", "close_code": "duplicate"})
    fake.patches.clear()
    assert c.portal.call(_push, fake, ["SVT26000805"])["failed"] == 1 and not fake.patches
    assert "עוד לא שובץ" in [x for x in get("SVT26000805")["outbox"]][-1]["error"]
    c.put("/api/service-calls/settings", headers=h["admin"], json={"rules": {}})
    _ = SvcEvent


def test_wait_mail_and_return(env, monkeypatch):
    """Owner 2026-12-01: (1) «המתנה» with «אין מענה מהלקוח» → «שליחת מייל ללקוח»: the «תיאור» goes as a reply (the conversation +
    the Priority body) and by e-mail with the signature; the contact's e-mail is offered, may be replaced or typed for this one send
    only; only the reasons of the settings; checked before anything is saved. (2) a ticket in «ממתינה» more than `hours` (from its
    own date when later) goes back to «ממתינה להקצאה» by itself — «לשיבוץ» + «מעבדה» in Priority, the mark «הייתה בהמתנה», and the
    pop-up only at the manager of the day (everyone who is a manager while nobody is on duty)."""
    import uuid as _uuid
    from app.models.employee import Employee
    from app.models.service_calls import SvcDuty, SvcNotice
    from app.routers import service_calls as router
    from app.services import system_mail
    from app.services.service_calls import notices, wait_return
    from app.services.service_calls.routes import today_il
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h, u = env.client, env.h, env.users
    now = datetime.now(timezone.utc)
    mails: list = []

    async def fake_deliver(db, to, subject, html_body, reply_to, files, inline=None):
        mails.append((to, subject, html_body, reply_to))
    monkeypatch.setattr(notices, "_deliver_reply", fake_deliver)
    monkeypatch.setattr(system_mail, "is_server", lambda cfg: True)

    async def mailbox(db):
        return "support@cloudapps.example"
    monkeypatch.setattr(notices, "m2p_mailbox", mailbox)
    fake = FakeClient()
    for d in ("SVT26000901", "SVT26000902", "SVT26000903", "SVT26000904", "SVT26000905"):
        fake.put(d, STARTDATE=_t(now - timedelta(hours=40)), STATUSDATE=_t(now - timedelta(hours=40)), DETAILS="אין מענה " + d[-1], NAME="יעל")
    c.portal.call(_run, "full", fake, now)
    get = lambda d, who="worker": c.get(f"/api/service-calls/tickets/{d}", headers=h[who]).json()   # noqa: E731
    state = lambda d, card, **kw: c.post(f"/api/service-calls/tickets/{d}/state", headers=h["worker"],   # noqa: E731
                                         json={"version": card["version"], "state": "waiting", **kw})
    for d in ("SVT26000901", "SVT26000902", "SVT26000903", "SVT26000904", "SVT26000905"):
        c.post(f"/api/service-calls/tickets/{d}/take", headers=h["worker"], json={"version": get(d)["version"]})
    # ---- (1) the e-mail
    card = get("SVT26000901")
    wm = card["wait_mail"]
    assert wm["enabled"] and wm["reasons"] == ["no_answer"] and wm["to"] is None and wm["why"] is None
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"wait": {"hours": 0}}}).status_code == 422
    n_msgs = len(card["messages"])
    assert state("SVT26000901", card, wait_reason="customer", wait_note="שלום", mail=True, mail_to="a@b.example").status_code == 422  # not a mail reason
    assert state("SVT26000901", card, wait_reason="no_answer", wait_note=" ", mail=True, mail_to="a@b.example").status_code == 422   # no text
    assert state("SVT26000901", card, wait_reason="no_answer", wait_note="שלום", mail=True).status_code == 422                      # no address at all
    assert state("SVT26000901", card, wait_reason="no_answer", wait_note="שלום", mail=True, mail_to="not-an-email").status_code == 422
    assert c.post("/api/service-calls/tickets/SVT26000901/state", headers=h["other"], json={"version": card["version"], "state": "waiting",
                  "wait_reason": "no_answer", "wait_note": "x", "mail": True, "mail_to": "a@b.example"}).status_code in (403, 409)
    card = get("SVT26000901")
    assert card["state"] != "waiting" and len(card["messages"]) == n_msgs and not mails                  # nothing half-done
    r = state("SVT26000901", card, wait_reason="no_answer", wait_note="ניסינו להשיג אותך <b>היום</b>", mail=True, mail_to=" typed@customer.example ").json()
    assert r["state"] == "waiting" and r["mail"] == {"state": "sent", "to": "typed@customer.example", "error": None}
    assert r["messages"][-1]["kind"] == "reply" and "ניסינו להשיג אותך" in r["messages"][-1]["text"]   # in the conversation, like a reply
    to, subject, body_html, reply_to = mails[-1]
    assert to == "typed@customer.example" and subject.startswith("[SVT26000901]") and reply_to == "support@cloudapps.example"
    assert "&lt;b&gt;" in body_html and "בברכה" in body_html
    assert any(o["payload"].get("TEXT") for o in r["outbox"])                                            # the APPEND to Priority's body

    async def typed_event():
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000901"))).scalar_one()
            ev = (await db.execute(select(SvcEvent).where(SvcEvent.ticket_id == t.id, SvcEvent.kind == "reply_mail"))).scalars().one()
            n = (await db.execute(select(SvcNotice).where(SvcNotice.ticket_id == t.id))).scalars().one()
            return ev.data, n.to_email
    data, sent_to = c.portal.call(typed_event)
    assert data.get("typed") is True and sent_to == "typed@customer.example"

    async def tie(docno, email):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalars().one()
            e = Employee(company_id=_uuid.UUID(env.cid), full_name="יעל SVT", email=email)
            db.add(e)
            await db.flush()
            t.employee_id = e.id
            await db.commit()
            return e.id
    emp_id = c.portal.call(tie, "SVT26000902", "yael@customer.example")
    card = get("SVT26000902")
    assert card["wait_mail"]["to"] == "yael@customer.example"
    r = state("SVT26000902", card, wait_reason="no_answer", wait_note="שלום יעל", mail=True).json()
    assert r["mail"]["to"] == "yael@customer.example" and mails[-1][0] == "yael@customer.example"
    card = get("SVT26000903")
    c.portal.call(tie, "SVT26000903", "yael2@customer.example")
    r = state("SVT26000903", get("SVT26000903"), wait_reason="no_answer", wait_note="שלום", mail=True, mail_to="other@customer.example").json()
    assert r["mail"]["to"] == "other@customer.example"

    async def emp_mail(eid):
        async with AsyncSessionLocal() as db:
            return (await db.get(Employee, eid)).email
    assert c.portal.call(emp_mail, emp_id) == "yael@customer.example"                                    # never saved to «עובדים»
    n_mails = len(mails)
    state("SVT26000904", get("SVT26000904"), wait_reason="no_answer", wait_note="בלי מייל")              # no box: no mail, no reply
    assert len(mails) == n_mails
    # ---- (2) back to the pool
    async def age(docno, hours, follow_up=None):
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == docno))).scalar_one()
            t.state_since = now - timedelta(hours=hours)
            t.follow_up_at = follow_up
            await db.commit()
            return t.id
    ids = [c.portal.call(age, "SVT26000901", 25), c.portal.call(age, "SVT26000902", 30, now + timedelta(days=2)),   # its own date is later
           c.portal.call(age, "SVT26000903", 2), c.portal.call(age, "SVT26000904", 50, now - timedelta(hours=30))]
    state("SVT26000905", get("SVT26000905"), wait_reason="customer")
    ids.append(c.portal.call(age, "SVT26000905", 26))

    async def run(**kw):
        async with AsyncSessionLocal() as db:
            return await wait_return.run(db, only=ids, **kw)

    async def duty(who):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(SvcDuty).where(SvcDuty.day == today_il()))
            if who:
                db.add(SvcDuty(day=today_il(), user_id=_uuid.UUID(u[who]), set_by="test"))
            await db.commit()
    c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"wait": {"return": False}}})
    assert c.portal.call(run) == {"returned": 0}                                                         # switched off: nothing moves
    c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"wait": {"return": True, "hours": 24}}})
    c.portal.call(duty, "other")
    assert c.portal.call(run)["returned"] == 3                                                           # 901, 904, 905 — not 902 / 903
    assert get("SVT26000902")["state"] == "waiting" and get("SVT26000903")["state"] == "waiting"
    card = get("SVT26000901")
    assert card["state"] == "unassigned" and card["owner_id"] is None
    assert card["wait_returned"]["reason_label"] == "אין מענה מהלקוח" and card["wait_returned"]["owner"] and card["wait_returned"]["hours"] == 24
    assert any(e["kind"] == "wait_returned" for e in card["events"])
    assert card["outbox"][0]["payload"] == {"CALLTYPECODE": "לשיבוץ", "TECHNICIANLOGIN": "מעבדה"}        # the same write as «שחרור» (newest first)
    rows = c.get("/api/service-calls/tickets", headers=h["lead"], params={"state": "unassigned"}).json()["rows"]
    assert next(x for x in rows if x["docno"] == "SVT26000905")["wait_returned"]["reason_label"] == "ממתין ללקוח"
    pop = lambda who: [x for x in c.get("/api/service-calls/assigned/mine", headers=h[who]).json()["items"] if x.get("returned")]   # noqa: E731
    assert {x["docno"] for x in pop("other")} == {"SVT26000901", "SVT26000904", "SVT26000905"}           # the manager of the day
    assert pop("lead") == [] and pop("worker") == []                                                     # a manager not on duty: no
    c.portal.call(duty, None)
    assert len(pop("lead")) == 3 and pop("other") == [] and pop("worker") == []                          # nobody on duty → the managers
    assert c.portal.call(run)["returned"] == 0                                                           # once
    # taken again: the mark and the pop-up end; the timeline keeps the event
    c.post("/api/service-calls/tickets/SVT26000901/take", headers=h["other"], json={"version": get("SVT26000901", "other")["version"]})
    card = get("SVT26000901", "other")
    assert card["wait_returned"] is None and any(e["kind"] == "wait_returned" for e in card["events"])
    assert "SVT26000901" not in {x["docno"] for x in pop("lead")}
    c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {}})


def test_duplicate_presence_right_and_new_messages(env, monkeypatch):
    """Owner 2026-12-04: (1) «קריאה כפולה» on «נסגרה» with the original's number (optional — another ticket of the portal; both
    tickets point to each other; Priority gets «מבוטלת»). (2) «שינוי נוכחות של אחרים» (`service_calls.presence`): «התחלת יום» /
    the availability / where / «סיום יום» of someone else with a reason; today's «מנהל תורן» has it for his day without the right.
    (3) an open ticket with a new customer message is first in the queue whatever the sort — until a technician does something."""
    from sqlalchemy import update
    from app.models.service_calls import SvcDuty
    from app.routers import service_calls as router
    from app.services.service_calls.routes import today_il
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h, u = env.client, env.h, env.users
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    for d in ("SVT26000921", "SVT26000922", "SVT26000923", "SVT26000924"):
        fake.put(d, STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), DETAILS="כפולה " + d[-1], NAME="יעל")
    c.portal.call(_run, "full", fake, now)
    get = lambda d: c.get(f"/api/service-calls/tickets/{d}", headers=h["worker"]).json()   # noqa: E731
    for d in ("SVT26000921", "SVT26000922"):
        assert c.post(f"/api/service-calls/tickets/{d}/take", headers=h["worker"], json={"version": get(d)["version"]}).status_code == 200
    # ---- (1) «קריאה כפולה»
    close = lambda d, **kw: c.post(f"/api/service-calls/tickets/{d}/state", headers=h["worker"],   # noqa: E731
                                   json={"version": get(d)["version"], "state": "closed", "close_code": "duplicate", **kw})
    assert get("SVT26000922")["close_codes"]["duplicate"] == "קריאה כפולה"
    assert close("SVT26000922", duplicate_of="SVT26000922").status_code == 422         # not itself
    assert close("SVT26000922", duplicate_of="SVT29999999").status_code == 422         # not in the portal
    assert close("SVT26000922", duplicate_of="not a number").status_code == 422
    assert get("SVT26000922")["state"] != "closed"                                     # nothing half-done
    assert close("SVT26000922", duplicate_of=" svt26000921 ").status_code == 200
    card = get("SVT26000922")
    ev = next(e for e in card["events"] if e["kind"] == "state" and e["data"].get("dup_of"))
    assert card["state"] == "closed" and ev["data"]["dup_of"] == "SVT26000921" and ev["data"]["code"] == "קריאה כפולה"
    assert any(o["state"] == "pending" and "מבוטלת" in str(o["payload"]) for o in card["outbox"])
    orig = get("SVT26000921")
    assert any(e["kind"] == "duplicate" and "SVT26000922" in e["data"]["note"] for e in orig["events"]) and orig["state"] != "closed"
    # ---- (2) someone else's presence
    today = today_il()

    async def duty(user_id):
        async with AsyncSessionLocal() as db:
            row = await db.get(SvcDuty, today)
            saved = (row.user_id, row.set_by) if row else None
            await db.execute(delete(SvcDuty).where(SvcDuty.day == today))
            if user_id:
                db.add(SvcDuty(day=today, user_id=uuid_of(user_id), set_by="test"))
            await db.commit()
            return saved

    async def restore(saved):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(SvcDuty).where(SvcDuty.day == today))
            if saved:
                db.add(SvcDuty(day=today, user_id=saved[0], set_by=saved[1]))
            await db.commit()
    saved = c.portal.call(duty, None)
    try:
        fix = lambda who, target, **kw: c.put(f"/api/service-calls/presence/{u[target]}", headers=h[who], json=kw)   # noqa: E731
        c.put("/api/service-calls/presence/me", headers=h["worker"], json={"shift": "end"})          # whatever an earlier test left
        assert fix("other", "worker", shift="start", reason="שכח").status_code == 403
        assert fix("presencer", "worker", shift="start").status_code == 422                          # a reason
        me = fix("presencer", "worker", shift="start", reason="שכח להתחיל").json()
        assert me["on_shift"] and me["status"] == "available"
        assert fix("presencer", "worker", place="field", status="onsite", reason="יצא ללקוח").json()["place"] == "field"
        hist = c.get(f"/api/service-calls/presence/{u['worker']}/history", headers=h["presencer"]).json()["events"]
        assert hist[-3]["kind"] == "shift_start" and hist[-3]["by"] == f"{PREFIX}_presencer" and hist[-3]["source"] == "manager"
        assert c.get("/api/service-calls/dashboard", headers=h["presencer"]).json()["can_fix_presence"] is True
        assert c.get("/api/service-calls/dashboard", headers=h["presencer"]).json()["is_manager"] is False     # the right is only this
        assert c.get("/api/service-calls/dashboard", headers=h["other"]).json()["can_fix_presence"] is False
        assert c.get("/api/service-calls/dashboard", headers=h["lead"]).json()["can_fix_presence"] is True
        c.portal.call(duty, u["other"])                                      # today's «מנהל תורן» — for his day
        assert c.get("/api/service-calls/dashboard", headers=h["other"]).json()["can_fix_presence"] is True
        assert fix("other", "worker", shift="end", reason="סיים מוקדם").json()["status"] == "done"
        c.portal.call(duty, None)
        assert fix("other", "worker", shift="start", reason="x").status_code == 403
    finally:
        c.portal.call(restore, saved)
    # ---- (3) a new customer message → first in the queue, whatever the sort
    async def times(docno, customer, tech):
        async with AsyncSessionLocal() as db:
            await db.execute(update(SvcTicket).where(SvcTicket.docno == docno).values(last_customer_at=customer, last_tech_at=tech))
            await db.commit()
    c.portal.call(times, "SVT26000923", now - timedelta(minutes=5), now - timedelta(hours=1))      # new: after the technician
    c.portal.call(times, "SVT26000924", now - timedelta(hours=2), now - timedelta(minutes=30))     # answered already

    def order(**params):
        rows = c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT2600092", **params}).json()["rows"]
        return [r["docno"] for r in rows], {r["docno"]: r["replied"] for r in rows}
    for params in ({}, {"sort": "docno", "dir": "desc"}, {"sort": "started_at", "dir": "asc"}):
        docs, replied = order(**params)
        assert docs[0] == "SVT26000923" and replied["SVT26000923"], (params, docs)
        assert "SVT26000922" not in docs and docs.index("SVT26000924") > 0                     # «סגורות» is another list
    assert c.post("/api/service-calls/tickets/SVT26000923/take", headers=h["worker"], json={"version": get("SVT26000923")["version"]}).status_code == 200
    docs, replied = order(sort="docno", dir="desc")
    assert not replied["SVT26000923"] and docs[0] != "SVT26000923"                                # a technician acted


def test_owner_2026_12_04_second_round(env, monkeypatch):
    """Owner 2026-12-04, 2nd round: (2) «בעבודה עכשיו» tells who may fix someone else's presence (`can_fix_presence`); (4) a reply that
    also went by e-mail is marked on its message; (7) the queue's «מטפל» filter — several people and «ללא מטפל»; (8) the search finds a
    ticket by its customer as «תיק לקוח» does — a tag / a field of «דף הבית» and a linked domain; (9–11) a task of several people, sub-tasks
    made with it, and the e-mail to whom a task was given (off by default, never to who gave it)."""
    import uuid as _uuid
    from app.models.domain import Domain
    from app.models.employee import Employee
    from app.models.service_calls import SvcTask
    from app.routers import service_calls as router
    from app.services import system_mail
    from app.services.service_calls import company_search, notices, task_digest
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h, u = env.client, env.h, env.users
    now = datetime.now(timezone.utc)
    fake = FakeClient()
    for d in ("SVT26000931", "SVT26000932", "SVT26000933"):
        fake.put(d, STARTDATE=_t(now - timedelta(hours=3)), STATUSDATE=_t(now - timedelta(hours=3)), DETAILS="סבב שני " + d[-1], NAME="יעל", CUSTNAME="SVT001")
    c.portal.call(_run, "full", fake, now)
    get = lambda d: c.get(f"/api/service-calls/tickets/{d}", headers=h["worker"]).json()   # noqa: E731
    # ---- (2) «בעבודה עכשיו»
    assert c.get("/api/service-calls/presence", headers=h["presencer"]).json()["can_fix_presence"] is True
    assert c.get("/api/service-calls/presence", headers=h["worker"]).json()["can_fix_presence"] is False
    # ---- (7) «מטפל»: several people, «ללא מטפל»
    assert c.post("/api/service-calls/tickets/SVT26000931/take", headers=h["worker"], json={"version": get("SVT26000931")["version"]}).status_code == 200
    assert c.post("/api/service-calls/tickets/SVT26000932/take", headers=h["other"], json={"version": get("SVT26000932")["version"]}).status_code == 200

    def docs(**params):
        return sorted(r["docno"] for r in c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT2600093", **params}).json()["rows"])
    assert docs(owners=u["worker"]) == ["SVT26000931"]
    assert docs(owners=f"{u['worker']},{u['other']}") == ["SVT26000931", "SVT26000932"]
    assert docs(owners="none") == ["SVT26000933"]
    assert docs(owners=f"none,{u['other']}") == ["SVT26000932", "SVT26000933"]
    assert len(docs(owners="garbage")) == 3                                                  # nothing valid → no filter
    from app.services.service_calls.queue import normalize_view
    assert normalize_view({"owners": [u["worker"], "none", "x"]})["owners"] == [u["worker"], "none"]
    # ---- (8) the search finds the customer by a tag / a «דף הבית» field / its domain
    tag, field, host = "svttag" + _uuid.uuid4().hex[:6], "svtfield" + _uuid.uuid4().hex[:6], f"svt-{_uuid.uuid4().hex[:6]}.example"

    async def mark(on: bool):
        async with AsyncSessionLocal() as db:
            co = await db.get(Company, uuid_of(env.cid))
            pd = dict(co.portfolio_data or {})
            if on:
                pd["tags"] = [*(pd.get("tags") or []), tag]
                pd["general"] = [*(pd.get("general") or []), {"label": "שרת", "value": field}]
                db.add(Domain(url=host, company_id=co.id))
            else:
                pd["tags"] = [x for x in pd.get("tags") or [] if x != tag]
                pd["general"] = [x for x in pd.get("general") or [] if x.get("value") != field]
                await db.execute(delete(Domain).where(Domain.url == host))
            co.portfolio_data = pd
            await db.commit()
        company_search.forget()
    search = lambda q: sorted(r["docno"] for r in c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": q, "state": ""}).json()["rows"]  # noqa: E731
                              if r["docno"].startswith("SVT2600093"))
    c.portal.call(mark, True)
    try:
        for q in (tag, field.upper(), host):
            assert search(q) == ["SVT26000931", "SVT26000932", "SVT26000933"], q
    finally:
        c.portal.call(mark, False)
    assert search(tag) == []
    assert company_search.portfolio_text({"sections": [{"title": "רשת", "fields": [{"label": "IP", "value": "10.0.0.1"}],
                                                        "contacts": [{"name": "רון", "email": "Ron@X.example"}]}]}).count("ron@x.example") == 1
    # ---- (4) a reply that also went by e-mail is marked on its message
    mails: list = []

    async def fake_deliver(db, to, subject, html_body, reply_to, files, inline=None):
        mails.append(to)
    monkeypatch.setattr(notices, "_deliver_reply", fake_deliver)
    monkeypatch.setattr(system_mail, "is_server", lambda cfg: True)

    async def mailbox(db):
        return "support@cloudapps.example"
    monkeypatch.setattr(notices, "m2p_mailbox", mailbox)

    async def tie():
        async with AsyncSessionLocal() as db:
            t = (await db.execute(select(SvcTicket).where(SvcTicket.docno == "SVT26000931"))).scalars().one()
            e = Employee(company_id=uuid_of(env.cid), full_name="יעל סבב שני", email="yael2@customer.example")
            db.add(e)
            await db.flush()
            t.employee_id = e.id
            await db.commit()
    c.portal.call(tie)
    url = "/api/service-calls/tickets/SVT26000931/reply"
    c.post(url, headers=h["worker"], json={"text": "בלי מייל"})
    r = c.post(url, headers=h["worker"], json={"text": "גם במייל", "email": True}).json()
    by_text = {m["text"]: m for m in r["messages"]}
    assert by_text["גם במייל"]["mail"] == {"to": "yael2@customer.example", "state": "sent", "error": None} and by_text["בלי מייל"]["mail"] is None
    assert mails == ["yael2@customer.example"]
    # ---- (9–11) tasks: several people, sub-tasks with the task, the e-mail
    T = "/api/service-calls/tasks"
    sent: list = []

    async def fake_send(db, to, subject, body):
        sent.append((to, subject, body))
        return True, None
    monkeypatch.setattr(task_digest, "_send", fake_send)
    body = {"title": "SVT משימה של כמה", "assignee_id": u["other"], "co_assignee_ids": [u["lead"], u["other"], u["lead"]],
            "subtasks": [{"title": "SVT חלק א", "assignee_id": u["lead"]}, {"title": "SVT חלק ב", "co_assignee_ids": [u["worker"], u["other"]]},
                         {"title": "  "}]}
    k = c.post(T, headers=h["worker"], json=body).json()
    assert [x["id"] for x in k["co_assignees"]] == [u["lead"]] and k["co_assignees"][0]["name"] and k["subtasks"] == 2
    assert sent == []                                                                        # off by default
    detail = c.get(f"{T}/{k['id']}", headers=h["worker"]).json()
    subs = {s["title"]: s for s in detail["subtasks_list"]}
    assert subs["SVT חלק א"]["assigned_id"] == u["lead"]
    assert subs["SVT חלק ב"]["assigned_id"] == u["worker"] and [x["id"] for x in subs["SVT חלק ב"]["co_assignees"]] == [u["other"]]   # the first is the main one
    assert any(x["id"] == k["id"] for x in c.get(T, headers=h["lead"], params={"scope": "mine"}).json()["items"])     # «שלי» for «עוד אחראי»
    # all or nothing: a bad sub-task leaves no task behind
    bad = c.post(T, headers=h["worker"], json={"title": "SVT לא תישמר", "subtasks": [{"title": "x", "assignee_id": str(_uuid.uuid4())}]})
    assert bad.status_code == 422

    async def count(title):
        async with AsyncSessionLocal() as db:
            return len((await db.execute(select(SvcTask).where(SvcTask.title == title))).scalars().all())
    assert c.portal.call(count, "SVT לא תישמר") == 0
    # «עוד אחראי» may act; the e-mail goes only to whom it was given now, never to who gave it
    assert c.put(f"{T}/{k['id']}", headers=h["presencer"], json={"priority": "high"}).status_code == 403     # not his (yet)
    assert c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"mail": {"enabled": True, "nope": 1}}}}).status_code == 200
    r = c.put(f"{T}/{k['id']}", headers=h["worker"], json={"co_assignee_ids": [u["lead"], u["worker"], u["presencer"]]}).json()
    assert [x["id"] for x in r["co_assignees"]] == [u["lead"], u["worker"], u["presencer"]]
    assert len(sent) == 1 and f"{PREFIX}_presencer" in sent[0][0] and "SVT משימה של כמה" in sent[0][1] + sent[0][2]
    assert c.put(f"{T}/{k['id']}", headers=h["presencer"], json={"priority": "normal"}).status_code == 200      # «עוד אחראי» may act
    c.post(T, headers=h["worker"], json={"title": "SVT לעצמי", "assignee_id": u["worker"], "subtasks": [{"title": "SVT לליד", "assignee_id": u["lead"]}]})
    assert len(sent) == 2 and f"{PREFIX}_lead" in sent[1][0] and "SVT לליד" in sent[1][1]
    r = c.put(f"{T}/{k['id']}", headers=h["worker"], json={"assignee_id": None}).json()                # the main one gone → the first «עוד»
    assert r["assigned_id"] == u["lead"] and [x["id"] for x in r["co_assignees"]] == [u["worker"], u["presencer"]]
    c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {"tasks": {"mail": {"enabled": False}}}})


def test_owner_2026_12_05_standing_duty_closed_tv(env, monkeypatch):
    """Owner 2026-12-05: (1) «מנהל תורן קבוע» with a «מחליף» while he is not on shift — a day set in «לוח המנהל» wins; (2) «סגורות»
    shows when and who closed (a person / «Priority»), the last closed first; (3) «מסך טלוויזיה»: every open ticket (what needs
    someone first), the open ones by state, today / the week, today's trips — never a contact."""
    import copy
    from app.models.service_calls import SvcDuty, SvcPresence
    from app.routers import service_calls as router
    from app.services.service_calls import routes
    monkeypatch.setattr(router, "_queue_push", lambda: None)
    c, h, u = env.client, env.h, env.users
    today = routes.today_il()

    async def stash():
        async with AsyncSessionLocal() as db:
            row = await db.get(SvcDuty, today)
            saved = (row.user_id, row.set_by) if row else None
            await db.execute(delete(SvcDuty).where(SvcDuty.day == today))
            srow = await db.get(SvcSettings, 1)
            opts = copy.deepcopy(srow.options)
            pres = {}
            for k in ("worker", "other"):
                p = await db.get(SvcPresence, uuid_of(u[k]))
                pres[k] = (p.shift_started_at, p.shift_ended_at, p.status, p.place) if p else None
                if p is not None:
                    p.shift_started_at = p.shift_ended_at = p.status = p.place = None
            await db.commit()
            return saved, opts, pres

    async def restore(saved, opts, pres):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(SvcDuty).where(SvcDuty.day == today))
            if saved:
                db.add(SvcDuty(day=today, user_id=saved[0], set_by=saved[1]))
            (await db.get(SvcSettings, 1)).options = opts
            for k, v in pres.items():
                p = await db.get(SvcPresence, uuid_of(u[k]))
                if p is not None:
                    p.shift_started_at, p.shift_ended_at, p.status, p.place = v if v else (None, None, None, None)
            await db.commit()
    saved = c.portal.call(stash)
    try:
        # ---- (1) the standing manager and his «מחליף»
        opts = c.get("/api/service-calls/settings", headers=h["admin"]).json()["options"]
        assert opts["duty"] == {"user_id": None, "backup_id": None}
        put = lambda duty: c.put("/api/service-calls/settings", headers=h["admin"], json={"options": {**opts, "duty": duty}})   # noqa: E731
        assert put({"user_id": "nope", "backup_id": None}).status_code == 422
        assert put({"user_id": u["worker"], "backup_id": u["worker"]}).status_code == 422
        assert put({"user_id": None, "backup_id": u["other"]}).status_code == 422
        assert put({"user_id": "00000000-0000-0000-0000-000000000001", "backup_id": None}).status_code == 422     # no such user
        assert c.put("/api/service-calls/settings", headers=h["worker"], json={"options": {**opts, "duty": {"user_id": u["worker"]}}}).status_code == 403
        assert put({"user_id": u["worker"], "backup_id": None}).json()["options"]["duty"] == {"user_id": u["worker"], "backup_id": None}
        d = c.get("/api/service-calls/duty", headers=h["worker"]).json()
        assert d["now"]["user_id"] == u["worker"] and d["now"]["source"] == "standing" and d["is_manager"]     # no «מחליף» — always him
        assert d["standing"]["main"]["user_id"] == u["worker"] and d["standing"]["backup"] is None
        assert put({"user_id": u["worker"], "backup_id": u["other"]}).status_code == 200
        d = c.get("/api/service-calls/duty", headers=h["other"]).json()
        assert d["now"]["user_id"] == u["other"] and d["now"]["source"] == "backup" and d["is_manager"]        # the standing one is not on shift
        assert not c.get("/api/service-calls/duty", headers=h["worker"]).json()["is_manager"]
        assert c.put("/api/service-calls/presence/me", headers=h["worker"], json={"shift": "start"}).status_code == 200
        d = c.get("/api/service-calls/duty", headers=h["worker"]).json()
        assert d["now"]["user_id"] == u["worker"] and d["now"]["source"] == "standing" and d["is_manager"]
        assert not c.get("/api/service-calls/duty", headers=h["other"]).json()["is_manager"]
        assert c.get("/api/service-calls/dashboard", headers=h["lead"]).json()["duty"]["user_id"] == u["worker"]
        # a day set in «לוח המנהל» wins; «ביטול» brings the standing one back
        d = c.put("/api/service-calls/duty", headers=h["lead"], json={"user_id": u["other"]}).json()
        assert d["now"]["user_id"] == u["other"] and d["now"]["source"] == "day"
        assert c.get("/api/service-calls/tv", headers=h["tv"]).json()["duty_source"] == "day"
        d = c.delete("/api/service-calls/duty", headers=h["lead"]).json()
        assert d["now"]["user_id"] == u["worker"] and d["now"]["source"] == "standing"
        # «סיום יום» → the «מחליף» again
        assert c.put("/api/service-calls/presence/me", headers=h["worker"], json={"status": "done"}).status_code == 200
        assert c.get("/api/service-calls/duty", headers=h["lead"]).json()["now"]["source"] == "backup"

        # ---- (2) «סגורות»: when and who
        now = datetime.now(timezone.utc)
        fake = FakeClient()
        for dn in ("SVT26000951", "SVT26000952", "SVT26000953"):
            fake.put(dn, STARTDATE=_t(now - timedelta(minutes=30)), STATUSDATE=_t(now - timedelta(minutes=30)), DETAILS="סגירה " + dn[-1],
                     NAME="דנה כהן", PHONENUM="050-7654321", CUSTNAME="SVT001")
        c.portal.call(_run, "full", fake, now)
        card = c.get("/api/service-calls/tickets/SVT26000951", headers=h["worker"]).json()
        card = c.post("/api/service-calls/tickets/SVT26000951/take", headers=h["worker"], json={"version": card["version"]}).json()
        assert c.post("/api/service-calls/tickets/SVT26000951/state", headers=h["worker"],
                      json={"version": card["version"], "state": "closed", "close_code": "solved"}).status_code == 200
        later = now + timedelta(minutes=2)
        fake.put("SVT26000952", CALLSTATUSCODE="נסגרה", ACTIVEFLAG="N", STATUSDATE=_t(later - timedelta(minutes=1)))
        assert c.portal.call(_run, "delta", fake, later)[0]["ok"]
        t52 = c.portal.call(_ticket, "SVT26000952")[0]
        assert t52.closed_at is not None and t52.closed_by_id is None                     # the sync keeps the moment it closed in Priority
        rows = [r for r in c.get("/api/service-calls/tickets", headers=h["worker"], params={"active": False, "q": "SVT2600095"}).json()["rows"]]
        assert [r["docno"] for r in rows] == ["SVT26000952", "SVT26000951"]                 # the last closed first
        p, me = rows
        assert me["closed_by_id"] == u["worker"] and me["closed_by"] and me["closed_at"]
        assert p["closed_by_id"] is None and p["closed_by"] is None and p["closed_at"].startswith(later.isoformat()[:16])   # «Priority»
        assert "closed_at" not in c.get("/api/service-calls/tickets", headers=h["worker"], params={"q": "SVT26000953"}).json()["rows"][0]
        asc = c.get("/api/service-calls/tickets", headers=h["worker"], params={"active": False, "q": "SVT2600095", "sort": "closed_at", "dir": "asc"}).json()["rows"]
        assert [r["docno"] for r in asc] == ["SVT26000951", "SVT26000952"]

        # ---- (3) «מסך טלוויזיה»
        tv = c.get("/api/service-calls/tv", headers=h["tv"]).json()
        assert {"tickets", "states", "state_labels", "today", "week", "visits", "duty_source"} <= set(tv)
        assert len(tv["week"]) == 7 and tv["week"][-1]["day"] == today.isoformat() and tv["today"]["closed"] >= 2 and tv["today"]["opened"] >= 3
        row = [t for t in tv["tickets"] if t["docno"] == "SVT26000953"][0]
        assert row["free"] and row["owner"] is None and row["state"] == "unassigned" and row["new"] is False and row["age_min"] >= 29
        assert set(row) == {"docno", "company", "details", "vip", "state", "state_label", "owner", "age_min", "sla", "replied", "new", "free"}
        assert not any(t["docno"] in ("SVT26000951", "SVT26000952") for t in tv["tickets"])        # closed ones are not there
        assert tv["states"].get("unassigned", 0) >= 1 and tv["state_labels"]["unassigned"] == "ממתינה להקצאה"
        assert "דנה כהן" not in str(tv) and "050-7654321" not in str(tv)
        ranks = [0 if t["free"] and t["vip"] else 1 if t["sla"] == "breached" else 2 if t["free"] else 3 if t["replied"] else 4 for t in tv["tickets"]]
        assert ranks == sorted(ranks)                                                          # what needs someone first
    finally:
        c.portal.call(restore, *saved)
