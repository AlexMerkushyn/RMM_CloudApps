"""
The bell next to the profile (owner 2026-10-17): what needs a look, for this user only — instead of a number on «ניהול».
Computed on request from our DB (services/module_status.py, the firewall copy) — never an external call.

  firewall   a FortiGate that has not reported for more than a day (one item per device → its company)
             firewall.view (the module page) or portfolio.firewall (the company tab)
  module     a switched-on module in «warn» / «error» → its page in «מודולים ואינטגרציות»; system.modules
             (the firewall module's own «N not reporting» is left out — the devices above say it better)
  domains    domains that joined «מעקב דומיינים» by themselves from the companies' «בית» pages in the last 7 days
             (owner 2026-10-22, services/home_domains.notice); domains:read, the domain_tracking module on
  employees  employees already on «עובדים» that the M365 / AD sync changed and that wait for «סנכרון ... ל-Priority»
             (owner 2026-10-18; one item per company → its «עובדים»); portfolio.employees, the priority_sync module on

  service_calls  «קריאות שירות» (stage 1B2b): on MY tickets — a customer answered after my last action, the follow-up
             time of a waiting ticket came, a write to Priority failed / conflicted; for everyone who works on tickets — a VIP
             ticket nobody took for `auto_rules.vip_untaken_min` minutes (default 15); a ticket the manager assigned to me (a day).
             service_calls.work, the module on

Each item: {key, kind, severity warn|error, title, text, link, at}. `key` changes when the condition changes (another
day, another message), so the page can tell new ones from those already seen (kept per browser).
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

# the names of «מודולים ואינטגרציות» (frontend components/Modules/catalog.tsx) — the header does not load the catalog
MODULE_TITLES = {
    "priority": "חיבור ל-Priority", "smtp": "דואר יוצא (SMTP)", "mail2priority": "Mail2Priority", "whatsapp": "WhatsApp", "wa_relay": "בוט טכנאים",
    "firewall": "פיירוולים (FortiGate)", "priority_sync": "סנכרון עובדים ↔ Priority", "m365": "Microsoft 365", "acronis": "Acronis",
    "ad": "Active Directory מקומי", "domain_tracking": "מעקב דומיינים", "service_calls": "קריאות שירות", "internal_kms": "מאגר מידע פנימי",
    "portfolio": "תיק לקוח", "cdata": "C-Data — רישיונות Microsoft", "voice_ai": "עוזר קולי",
}
OFFLINE_HOURS = 26          # = routers/firewall.ONLINE_HOURS: a daily report a little late is not «offline»


def _aware(d):
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


async def for_user(db: AsyncSession, user) -> list[dict]:
    from app.dependencies import get_module_settings, user_can
    from app.core.permissions import module_enabled
    ms = await get_module_settings(db)
    out: list[dict] = []
    fw_full = user_can(user, "firewall.view", "read")
    fw_tab = user_can(user, "portfolio.firewall", "read")
    if module_enabled(ms, "firewall") and (fw_full or fw_tab):
        from app.models.company import Company
        from app.models.firewall import FwDevice
        now = datetime.now(timezone.utc)
        names = {c.id: c.name for c in (await db.execute(select(Company))).scalars()}
        for d in (await db.execute(select(FwDevice))).scalars():
            last = _aware(d.last_status_at or d.last_config_at)
            if last is None or last > now - timedelta(hours=OFFLINE_HOURS):
                continue
            hours = int((now - last).total_seconds() // 3600)
            ago = f"{hours // 24} ימים" if hours >= 48 else "יותר מיממה"
            out.append({"key": f"fw:{d.id}:{last.date().isoformat()}", "kind": "firewall", "severity": "error" if hours >= 72 else "warn",
                        "title": f"פיירוול לא מדווח: {d.name}",
                        "text": f"{names.get(d.company_id, '')} · דיווח אחרון לפני {ago}".strip(" ·"),
                        "link": f"/firewall/companies/{d.company_id}" if fw_full else f"/portfolio/{d.company_id}/firewall",
                        "at": last.isoformat()})
    if module_enabled(ms, "priority_sync") and module_enabled(ms, "employees") and user_can(user, "portfolio.employees", "read"):
        from app.models.company import Company
        from app.models.employee import Employee
        from app.services.employee_identity import priority_changes
        per: dict = {}
        rows = (await db.execute(select(Employee).where(Employee.priority_fields.has_key("_auto"), Employee.delete_due_at.is_(None),
                                                        Employee.hidden_at.is_(None)))).scalars().all()
        from app.services.employee_identity import annotate
        companies = {c.id: c for c in (await db.execute(select(Company).where(Company.id.in_({e.company_id for e in rows})))).scalars()} if rows else {}
        for cid, c in companies.items():
            await annotate(db, c, [e for e in rows if e.company_id == cid])
        for e in rows:
            auto = (e.priority_fields or {}).get("_auto") or {}
            if not priority_changes(e):
                continue
            p = per.setdefault(e.company_id, {"n": 0, "at": "", "src": set()})
            p["n"] += 1
            p["at"] = max(p["at"], auto.get("at") or "")
            p["src"].add(auto.get("src"))
        if per:
            names = {c.id: c.name for c in (await db.execute(select(Company).where(Company.id.in_(list(per))))).scalars()}
            for cid, p in per.items():
                src = " / ".join(x for x in (("Microsoft 365" if "m365" in p["src"] else ""), ("Active Directory" if "ad" in p["src"] else "")) if x)
                out.append({"key": f"emp:{cid}:{p['at']}", "kind": "employees", "severity": "warn",
                            "title": f"עובדים עודכנו מ-{src or 'Microsoft 365 / AD'}",
                            "text": f"{names.get(cid, '')} · {p['n']} עובדים ממתינים לשליחה ל-Priority".strip(" ·"),
                            "link": f"/portfolio/{cid}/employees", "at": p["at"] or None})
        # «הצעות קישור» (owner 2026-10-19): rows that look like the same person wait for a person's decision
        from app.models.employee import EmployeeLinkSuggestion
        sug = (await db.execute(select(EmployeeLinkSuggestion.company_id, func.count(), func.max(EmployeeLinkSuggestion.created_at))
                                .where(EmployeeLinkSuggestion.status == "open").group_by(EmployeeLinkSuggestion.company_id))).all()
        if sug:
            names = {c.id: c.name for c in (await db.execute(select(Company).where(Company.id.in_([r[0] for r in sug])))).scalars()}
            for cid, n, at in sug:
                out.append({"key": f"empsug:{cid}:{n}", "kind": "employees", "severity": "warn", "title": "הצעות קישור לעובדים",
                            "text": f"{names.get(cid, '')} · {n} עובדים / אנשי קשר שנראים כמו אותו אדם — ממתינים להחלטה".strip(" ·"),
                            "link": f"/portfolio/{cid}/employees?suggestions=1", "at": at.isoformat() if at else None})
    if module_enabled(ms, "service_calls") and user_can(user, "service_calls.work", "read"):
        out += await _service_calls(db, user)
    elif module_enabled(ms, "service_calls"):          # a task may go to any user of the portal (owner 2026-11-28)
        out += await task_items(db, user)
    if user_can(user, "portfolio.work_procedures", "read"):
        # «נהלי עבודה» waiting for my approval (routers/work_procedures.py, 2026-10-21) — one item per company
        from app.models.company import Company as _Co
        from app.models.work_procedure import WorkProcedure, WorkProcedureConfirmation
        rows = (await db.execute(select(WorkProcedure.company_id, _Co.name, func.count(), func.min(WorkProcedure.confirm_due_at))
                                 .join(WorkProcedureConfirmation, WorkProcedureConfirmation.procedure_id == WorkProcedure.id)
                                 .join(_Co, _Co.id == WorkProcedure.company_id)
                                 .where(WorkProcedureConfirmation.user_id == user.id, WorkProcedureConfirmation.status == "pending")
                                 .group_by(WorkProcedure.company_id, _Co.name))).all()
        for cid, cname, n, due in rows:
            late = bool(due and due < datetime.now(timezone.utc).date())
            out.append({"key": f"wp:{cid}:{n}", "kind": "procedures", "severity": "error" if late else "warn",
                        "title": "נהלי עבודה לקריאה ואישור", "text": f"{cname} · {n} נהלים ממתינים לאישור שלך" + (" — באיחור" if late else ""),
                        "link": f"/portfolio/{cid}/procedures", "at": None})
    if module_enabled(ms, "cdata") and user_can(user, "cdata.view", "read"):
        from app.services.cdata import alerts as cd_alerts
        items = await cd_alerts.compute(db)
        groups: dict = {}
        for a in items:
            groups.setdefault(a["kind"], []).append(a)
        TITLES = {"renewal": "מנויי C-Data מתחדשים בקרוב", "refund": "מנויים בחלון הביטול עם החזר", "provisioning": "אספקה שלא הושלמה ב-C-Data",
                  "credit": "מסגרות אשראי כמעט מנוצלות", "protection": "הגנת מחיר מסתיימת",
                  "outside": "שינויים ב-C-Data שלא נעשו מהפורטל", "unused": "רישיונות שנקנו ב-C-Data ולא מוקצים"}
        for kind, rows in groups.items():
            out.append({"key": f"cdata:{kind}:{':'.join(sorted(r['key'] for r in rows))[:200]}", "kind": "cdata",
                        "severity": "error" if any(r["severity"] == "error" for r in rows) else "warn",
                        "title": f"{TITLES.get(kind, kind)} ({len(rows)})", "text": " · ".join(r["title"].split(": ", 1)[-1] for r in rows[:3]),
                        "link": "/cdata/changes" if kind == "outside" else "/cdata", "at": None})
    if module_enabled(ms, "voice_ai") and (user_can(user, "voice_ai.calls", "read") or user_can(user, "voice_ai.settings", "read")):
        # «עוזר קולי»: no credit on the Anthropic account (services/voice_ai/credit.py) — the assistant cannot talk, calls go to Shidurit
        from app.services.voice_ai import credit as _credit
        cst = await _credit.read()
        if cst["state"] == "empty":
            from app.models.voice_ai import VoiceAiSettings as _VaS
            from app.services.voice_ai import config as _vacfg
            _row = await db.get(_VaS, 1)
            stops = await _credit.stops_calls(db, _vacfg.normalize(_row.config if _row else None))
            out.append({"key": f"vai:credit:{cst.get('since') or ''}", "kind": "voice_ai", "severity": "error" if stops else "warn",
                        "title": "עוזר קולי: נגמר הקרדיט בחשבון Anthropic",
                        "text": ("השיחות הולכות לשידורית. " if stops else "השיחה החיה ממשיכה דרך Vapi; Claude של הפורטל לא זמין להודעות קוליות ולסימולטור. ")
                                + "לטעון קרדיט ב-console.anthropic.com ← Plans & Billing, ואז «בדיקה» בהגדרות",
                        "link": "/admin/modules/voice_ai", "at": cst.get("since")})
    if module_enabled(ms, "voice_ai") and user_can(user, "voice_ai.calls", "read"):
        # «עוזר קולי»: urgent calls and calls that need a person (no customer found / the ticket failed) — until «טופל» (services/voice_ai)
        from app.models.voice_ai import VoiceAiCall
        rows = (await db.execute(select(VoiceAiCall).where(VoiceAiCall.ack_at.is_(None), VoiceAiCall.started_at >= datetime.now(timezone.utc) - timedelta(days=3),
                                                           (VoiceAiCall.urgent.is_(True)) | (VoiceAiCall.ticket_status.in_(("review", "failed"))))
                                 .order_by(VoiceAiCall.started_at.desc()).limit(20))).scalars().all()
        for c in rows:
            f = c.fields or {}
            who = " · ".join(x for x in (f.get("caller_name"), f.get("company") or (c.known or {}).get("company"), c.caller) if x)
            state = {"review": "לטיפול ידני — לא נפתחה קריאה", "failed": "פתיחת הקריאה נכשלה", "created": f"קריאה {c.ticket_no}",
                     "merged": f"קריאה {c.ticket_no}", "dry_run": "מצב בדיקה"}.get(c.ticket_status, "")
            out.append({"key": f"vai:{c.id}:{c.ticket_status}", "kind": "voice_ai", "severity": "error" if c.urgent else "warn",
                        "title": ("שיחה דחופה לעוזר הקולי" if c.urgent else "שיחה לעוזר הקולי לטיפול ידני") + (f": {f.get('subject')}" if f.get("subject") else ""),
                        "text": " · ".join(x for x in (who, state) if x), "link": f"/telephony?tab=voice&call={c.id}", "at": c.started_at.isoformat() if c.started_at else None})
    if module_enabled(ms, "telephony") and user_can(user, "telephony.view", "read"):
        # desk phones that are not on the PBX (services/pbx/monitor.py, stage 5) and a PBX that does not answer
        from app.models.pbx import PbxExtState, PbxPhone, PbxSettings as _Ps
        from app.services.pbx import monitor as pbx_monitor
        prow = await db.get(_Ps, 1)
        cfg = pbx_monitor.normalize(prow.monitor if prow else None)
        if prow and prow.enabled and not prow.simulate and cfg["enabled"]:
            if (prow.check_fails or 0) >= pbx_monitor.FAILS_TO_ALERT:
                out.append({"key": f"tpdown:{prow.check_fails // pbx_monitor.FAILS_TO_ALERT}", "kind": "telephony", "severity": "error", "title": "אין חיבור לשרת הטלפוניה",
                            "text": f"{prow.last_error or ''} · {prow.check_fails} בדיקות רצופות נכשלו", "link": "/admin/modules/telephony", "at": prow.last_check_at.isoformat() if prow.last_check_at else None})
            else:
                now_ = datetime.now(timezone.utc)
                states = {s_.ext: s_ for s_ in (await db.execute(select(PbxExtState))).scalars().all()}
                desk = {p_.ext for p_ in (await db.execute(select(PbxPhone))).scalars().all()}
                for a in pbx_monitor.alerts(states, desk, cfg, now_):
                    h, m = divmod(a["offline_min"], 60)
                    out.append({"key": f"tpoff:{a['ext']}:{a['since'].date().isoformat()}", "kind": "telephony", "severity": "warn",
                                "title": f"טלפון {a['ext']} לא מחובר למרכזייה",
                                "text": f"לא רשום כבר {f'{h} שעות ' if h else ''}{m} דקות בשעות העבודה", "link": "/telephony?tab=numbers", "at": a["since"].isoformat()})
    if module_enabled(ms, "telephony") and (user_can(user, "telephony.calls_all", "read") or (user.pbx_extension and user_can(user, "telephony.calls_own", "read"))):
        # missed customer calls of the last 24 h nobody called back (stage 7, idea D): «mine» = the number rang on this person's extension; who sees all calls sees all
        from sqlalchemy import or_
        from app.models.pbx import PbxCall
        from app.services.pbx import calls as pbx_calls
        cond = [*pbx_calls.missed_cond(), PbxCall.callback_at.is_(None), PbxCall.started_at >= datetime.now(timezone.utc) - timedelta(hours=24)]
        if not user_can(user, "telephony.calls_all", "read"):
            cond.append(or_(PbxCall.ext == user.pbx_extension, PbxCall.rang_exts.contains([user.pbx_extension])))
        n, last_at, last_id = (await db.execute(select(func.count(), func.max(PbxCall.started_at), func.max(PbxCall.linkedid)).where(*cond))).one()
        if n:
            out.append({"key": f"tpmissed:{n}:{last_id}", "kind": "telephony", "severity": "warn", "title": f"{n} שיחות שלא נענו ב-24 השעות האחרונות",
                        "text": "אפשר לסמן «חזרנו ללקוח» ביומן השיחות", "link": "/telephony", "at": last_at.isoformat() if last_at else None})
    if module_enabled(ms, "telephony") and user_can(user, "telephony.settings", "read"):
        # every Linphone QR (a link = a SIP password) that was made in the last 24 h (routers/telephony.py, owner 2026-11-08) — who, for which number
        from app.models.audit_log import AuditLog
        since = datetime.now(timezone.utc) - timedelta(hours=24)
        rows = (await db.execute(select(AuditLog.user_name, AuditLog.details, AuditLog.timestamp).where(
            AuditLog.action == "PBX_LINPHONE_QR", AuditLog.status == 200, AuditLog.timestamp >= since).order_by(AuditLog.timestamp.desc()))).all()
        from app.models.pbx import PbxSettings
        from app.services.pbx import cert as pbx_cert
        prow = await db.get(PbxSettings, 1)
        if prow and prow.enabled and not prow.simulate:
            left = pbx_cert.days_left(((prow.last_status or {}).get("cert") or {}).get("not_after"))
            last = prow.cert_last or {}
            if left is not None and left < pbx_cert.WARN_DAYS:
                out.append({"key": f"tpcert:{left}", "kind": "telephony", "severity": "error" if left < 7 else "warn",
                            "title": f"תעודת ה-SSL של המרכזייה תפוג בעוד {max(left, 0)} ימים",
                            "text": "ללא תעודה תקפה קישורי Linphone לא ייפתחו" + ("" if prow.cert_auto else " · החידוש האוטומטי כבוי"), "link": "/admin/modules/telephony?tab=cert", "at": None})
            if last.get("ok") is False and last.get("at"):
                try:
                    recent = datetime.fromisoformat(last["at"]) > datetime.now(timezone.utc) - timedelta(days=3)
                except ValueError:
                    recent = False
                if recent:
                    out.append({"key": f"tpcertfail:{last['at']}", "kind": "telephony", "severity": "error", "title": "חידוש תעודת המרכזייה נכשל",
                                "text": str(last.get("error") or "")[:200], "link": "/admin/modules/telephony?tab=cert", "at": last["at"]})
        # the call listener is switched on but does not work (stage 6): no report from the service, or an error — real calls are not reaching the journal
        arow = await db.get(PbxSettings, 1)
        if arow is not None and arow.ami_enabled and not arow.simulate:
            from app.services.pbx import ami as pbx_ami
            ast = await pbx_ami.get_status()
            if ast is None or ast.get("state") == "error":
                out.append({"key": f"tpami:{(ast or {}).get('error', 'down')}", "kind": "telephony", "severity": "error", "title": "ההאזנה לשיחות במרכזייה לא פועלת",
                            "text": "השירות servicedesk-pbx לא רץ" if ast is None else f"שגיאה: {ast.get('error')}", "link": "/admin/modules/telephony", "at": ast.get("at") if ast else None})
        from app.services.pbx import security as pbx_sec
        lock = ((arow.security_state if arow is not None else None) or {}).get("lockdown") or {}
        if lock.get("on"):
            out.append({"key": f"tplock:{lock.get('since')}", "kind": "telephony", "severity": "error", "title": "כפתור אדום פעיל — השיחות היוצאות במרכזייה חסומות",
                        "text": "שיחות נכנסות ופנימיות פועלות; שיחות חירום תמיד פתוחות. לביטול: «טלפוניה» ← «אבטחה»", "link": "/telephony?tab=security", "at": lock.get("since")})
        chk = ((arow.security_state if arow is not None else None) or {}).get("check") or {}
        if chk.get("at") and not chk.get("ok") and chk.get("reason") and chk.get("reason") not in pbx_sec.CHECK_CHOSEN:
            from datetime import datetime as _dt
            last = chk.get("last_ok")
            stale = last is None or (datetime.now(timezone.utc) - _dt.fromisoformat(last)).total_seconds() > 900
            if stale:                                                          # the minute check of bans has not succeeded for 15 minutes
                out.append({"key": f"tpcheck:{chk.get('reason')}", "kind": "telephony", "severity": "warn",
                            "title": "בדיקת ההגנה של המרכזייה (חסימות, fail2ban) לא רצה",
                            "text": f"{chk.get('reason')} · בדיקה מוצלחת אחרונה: {last or 'אף פעם'}", "link": "/telephony?tab=security", "at": chk.get("at")})
        for b in (((arow.security_state if arow is not None else None) or {}).get("our_bans") or [])[:3]:   # while it lasts (pbx_bans_tick, every minute)
            out.append({"key": f"tpourban:{b.get('ip')}:{b.get('since')}", "kind": "telephony", "severity": "error",
                        "title": f"המרכזייה חוסמת כתובת שלנו: {b.get('ip')}", "text": f"{b.get('label') or ''} · {b.get('jail') or ''} — המכשירים מהכתובת הזאת "
                        "לא יכולים להתקשר. לשחרור: «טלפוניה» ← «אבטחה» ← «הגבלות»", "link": "/telephony?tab=security", "at": b.get("since")})
        evs = await pbx_sec.open_events(db)
        if evs:
            top = max(evs, key=lambda e_: (pbx_sec.SEV_RANK.get(e_.severity, 0), e_.created_at))
            out.append({"key": f"tpsec:{len(evs)}:{top.id}", "kind": "telephony", "severity": "error" if pbx_sec.SEV_RANK.get(top.severity, 0) >= 2 else "warn",
                        "title": f"{len(evs)} התראות אבטחה במרכזייה" if len(evs) > 1 else "התראת אבטחה במרכזייה", "text": top.title, "link": "/telephony?tab=security",
                        "at": top.created_at.isoformat() if top.created_at else None})
        if rows:
            who, det, at = rows[0]
            out.append({"key": f"tpqr:{len(rows)}:{at.isoformat()}", "kind": "telephony", "severity": "warn",
                        "title": f"הונפקו {len(rows)} קודי QR ל-Linphone ב-24 השעות האחרונות",
                        "text": f"האחרון: מספר {(det or {}).get('ext', '?')} · {who}", "link": "/telephony", "at": at.isoformat()})
    if module_enabled(ms, "domain_tracking") and user_can(user, "domains", "read"):
        from app.services import home_domains
        item = await home_domains.notice(db)
        if item:
            out.append(item)
    if user_can(user, "system.modules", "read"):
        from app.routers.backup import get_or_create_settings
        from app.routers.system import ModuleSettings
        from app.services import module_status
        switches = ModuleSettings.model_validate((await get_or_create_settings(db)).module_settings or {}).model_dump()
        for key, m in (await module_status.status(db, switches)).items():
            if not m.get("enabled") or m.get("state") not in ("warn", "error"):
                continue
            if key == "firewall" and any(i["kind"] == "firewall" for i in out):
                continue
            out.append({"key": f"mod:{key}:{m.get('state')}:{m.get('message')}", "kind": "module", "module": key, "severity": m["state"],
                        "title": MODULE_TITLES.get(key, key), "text": m.get("message") or "", "link": f"/admin/modules/{key}", "at": m.get("last_activity")})
    out.sort(key=lambda i: (i["severity"] != "error", i["kind"] != "firewall"))
    return out




async def _service_calls(db: AsyncSession, user) -> list[dict]:
    from sqlalchemy import or_
    from app.models.service_calls import SvcOutbox, SvcTicket
    from app.models.service_calls import SvcSettings
    from app.services.service_calls import settings as svc_cfg
    now = datetime.now(timezone.utc)
    out: list[dict] = []
    srow = await db.get(SvcSettings, 1)
    auto = svc_cfg.normalize_auto_rules(srow.auto_rules if srow else None)     # stage 2g: a switched-off rule does not notify either
    mine = (await db.execute(select(SvcTicket).where(SvcTicket.owner_id == user.id, SvcTicket.prio_active.is_(True)))).scalars().all()
    for t in mine:
        link = f"/service-calls?t={t.docno}"
        if t.last_customer_at and (not t.last_tech_at or t.last_customer_at > t.last_tech_at):
            out.append({"key": f"svc:reply:{t.docno}:{t.last_customer_at.isoformat()}", "kind": "service_calls", "severity": "warn",
                        "title": f"הלקוח השיב בקריאה {t.docno}", "text": f"{t.cust_des or ''} · {t.details or ''}".strip(" ·"),
                        "link": link, "at": t.last_customer_at.isoformat()})
        if auto["follow_up_due"] and t.state == "waiting" and t.follow_up_at and t.follow_up_at <= now:
            out.append({"key": f"svc:due:{t.docno}:{t.follow_up_at.isoformat()}", "kind": "service_calls", "severity": "warn",
                        "title": f"מועד המעקב הגיע: {t.docno}", "text": f"{t.cust_des or ''} · {t.details or ''}".strip(" ·"),
                        "link": link, "at": t.follow_up_at.isoformat()})
    # the satisfaction survey (stage 5c-3): a low rating (1–3) on a ticket of mine, for 7 days after the answer
    from app.models.service_calls import SvcSurvey
    for sv, t in (await db.execute(select(SvcSurvey, SvcTicket).join(SvcTicket, SvcTicket.id == SvcSurvey.ticket_id)
                                   .where(SvcTicket.owner_id == user.id, SvcSurvey.rating <= 3, SvcSurvey.answered_at >= now - timedelta(days=7)))).all():
        out.append({"key": f"svc:survey:{sv.id}", "kind": "service_calls", "severity": "warn",
                    "title": f"דירוג נמוך בסקר: {t.docno} ({sv.rating}/5)", "text": (sv.comment or t.details or "")[:160],
                    "link": f"/service-calls/ticket/{t.docno}", "at": sv.answered_at.isoformat()})
    # «מועד יעד» (stage 5a-5): my open tickets whose internal target date passed
    for t in mine:
        if t.due_at and t.due_at <= now and t.state not in ("closed", "final", "cancelled"):
            out.append({"key": f"svc:due-at:{t.docno}:{t.due_at.isoformat()}", "kind": "service_calls", "severity": "warn",
                        "title": f"עבר מועד היעד: {t.docno}", "text": f"{t.cust_des or ''} · {t.details or ''}".strip(" ·"),
                        "link": f"/service-calls?t={t.docno}", "at": t.due_at.isoformat()})
    # mentions (stage 5a-3): asked of me; my questions not answered in time
    from app.models.service_calls import SvcEvent, SvcFollower, SvcMention
    for m, t in (await db.execute(select(SvcMention, SvcTicket).join(SvcTicket, SvcTicket.id == SvcMention.ticket_id)
                                  .where(SvcMention.to_id == user.id, SvcMention.state == "open"))).all():
        late = bool(m.due_at and m.due_at < now)
        out.append({"key": f"svc:mention:{m.id}", "kind": "service_calls", "severity": "error" if late else "warn",
                    "title": (f"נדרשת תשובה ממך: {t.docno}" if m.kind == "answer" else f"לידיעה: {t.docno}"),
                    "text": (f"עד {m.due_at.astimezone(svc_cfg.TZ).strftime('%d/%m %H:%M')}" + (" — עבר המועד" if late else "")) if m.due_at else (t.details or ""),
                    "link": f"/service-calls?t={t.docno}", "at": m.created_at.isoformat()})
    for m, t in (await db.execute(select(SvcMention, SvcTicket).join(SvcTicket, SvcTicket.id == SvcMention.ticket_id)
                                  .where(SvcMention.from_id == user.id, SvcMention.state == "open", SvcMention.kind == "answer", SvcMention.due_at < now))).all():
        out.append({"key": f"svc:mention-late:{m.id}", "kind": "service_calls", "severity": "warn", "title": f"לא נענית בזמן: {t.docno}",
                    "text": "השאלה בהערה הפנימית עוד מחכה לתשובה", "link": f"/service-calls?t={t.docno}", "at": m.due_at.isoformat()})
    # followed tickets: changes by others since I last opened the card
    for f, t in (await db.execute(select(SvcFollower, SvcTicket).join(SvcTicket, SvcTicket.id == SvcFollower.ticket_id).where(SvcFollower.user_id == user.id))).all():
        last = (await db.execute(select(SvcEvent).where(SvcEvent.ticket_id == t.id, SvcEvent.at > (f.seen_at or f.at),
                                                        or_(SvcEvent.user_id.is_(None), SvcEvent.user_id != user.id))
                                 .order_by(SvcEvent.at.desc()).limit(1))).scalars().first()
        if last is not None:
            out.append({"key": f"svc:follow:{t.docno}:{last.id}", "kind": "service_calls", "severity": "warn",
                        "title": f"עדכון בקריאה שבמעקב: {t.docno}", "text": f"{t.cust_des or ''} · {t.details or ''}".strip(" ·"),
                        "link": f"/service-calls?t={t.docno}", "at": last.at.isoformat()})
    # SLA (stage 3a): my tickets past a warning threshold / past the target — the status the tick keeps (never computed here)
    sla_cfg = svc_cfg.normalize_sla(srow.sla if srow else None)
    for t in mine:
        warn = sla_cfg["vip_warn_pct"] if t.vip else sla_cfg["warn_pct"]
        for key, st in (t.sla_status or {}).items():
            if not isinstance(st, dict) or st.get("met_at") or st.get("final"):
                continue
            label = svc_cfg.SLA_TARGETS.get(key, key)
            if st.get("breached"):
                out.append({"key": f"svc:sla:{t.docno}:{key}:100", "kind": "service_calls", "severity": "error",
                            "title": f"חריגה מ-SLA ({label}): {t.docno}", "text": f"{t.cust_des or ''} · {t.details or ''}".strip(" ·"),
                            "link": f"/service-calls?t={t.docno}", "at": None})
            elif passed := [p for p in warn if st.get("pct", 0) >= p]:
                out.append({"key": f"svc:sla:{t.docno}:{key}:{passed[-1]}", "kind": "service_calls", "severity": "warn",
                            "title": f"SLA: {st['pct']}% מיעד «{label}» — {t.docno}",
                            "text": (f"עד {datetime.fromisoformat(st['due_at']).astimezone(svc_cfg.TZ).strftime('%d/%m %H:%M')}" if st.get("due_at") else ""),
                            "link": f"/service-calls?t={t.docno}", "at": None})
    if mine:
        bad = (await db.execute(select(SvcOutbox.ticket_id, func.count(), func.max(SvcOutbox.created_at))
                                .where(SvcOutbox.ticket_id.in_([t.id for t in mine]), SvcOutbox.state.in_(("failed", "conflict")))
                                .group_by(SvcOutbox.ticket_id))).all()
        by_id = {t.id: t for t in mine}
        for tid, n, at in bad:
            t = by_id[tid]
            out.append({"key": f"svc:out:{t.docno}:{n}:{at.isoformat() if at else ''}", "kind": "service_calls", "severity": "error",
                        "title": f"עדכון ל-Priority לא עבר: {t.docno}", "text": "לפרטים — «עדכונים ל-Priority» בכרטיס הקריאה",
                        "link": f"/service-calls?t={t.docno}", "at": at.isoformat() if at else None})
    # «הצעת מחיר» / «מעבדה» reminders (stage 2a)
    from app.models.service_calls import SvcLabJob, SvcQuote
    from app.services.service_calls import settings as svc_cfg
    today = datetime.now(svc_cfg.TZ).date()
    for q, t in (await db.execute(select(SvcQuote, SvcTicket).join(SvcTicket, SvcTicket.id == SvcQuote.ticket_id)
                                  .where(SvcQuote.step.in_(("prepare", "sent")), SvcTicket.prio_active.is_(True)))).all():
        if q.step == "prepare" and q.preparer_id == user.id and q.due_date and q.due_date < today:
            out.append({"key": f"svc:qprep:{q.id}", "kind": "service_calls", "severity": "warn", "title": f"הצעת מחיר לא נשלחה: {t.docno}",
                        "text": f"היה צריך לשלוח עד {q.due_date.strftime('%d/%m/%Y')}", "link": f"/service-calls?t={t.docno}", "at": None})
        if q.step == "sent" and t.owner_id == user.id and q.sent_at and q.sent_at < now - timedelta(days=svc_cfg.QUOTE_NO_ANSWER_DAYS):
            out.append({"key": f"svc:qwait:{q.id}", "kind": "service_calls", "severity": "warn", "title": f"אין תשובה להצעת מחיר: {t.docno}",
                        "text": f"נשלחה {q.sent_at.astimezone(svc_cfg.TZ).strftime('%d/%m/%Y')}" + (f" · {q.prio_number}" if q.prio_number else ""),
                        "link": f"/service-calls?t={t.docno}", "at": q.sent_at.isoformat()})
    for j, t in (await db.execute(select(SvcLabJob, SvcTicket).join(SvcTicket, SvcTicket.id == SvcLabJob.ticket_id)
                                  .where(SvcLabJob.step.not_in(("returned", "out")), SvcTicket.owner_id == user.id))).all():
        if j.step == "waiting_parts" and j.part_eta and j.part_eta <= today:
            out.append({"key": f"svc:part:{j.id}:{j.part_eta.isoformat()}", "kind": "service_calls", "severity": "warn",
                        "title": f"הגיע מועד החלק: {t.docno}", "text": (j.part or "")[:80], "link": f"/service-calls?t={t.docno}", "at": None})
        elif j.step not in ("waiting_parts", "ready") and j.step_since and j.step_since < now - timedelta(days=svc_cfg.LAB_STUCK_DAYS):
            out.append({"key": f"svc:labstuck:{j.id}:{j.step}", "kind": "service_calls", "severity": "warn",
                        "title": f"מכשיר במעבדה בלי התקדמות: {t.docno}", "text": f"«{svc_cfg.LAB_STEPS.get(j.step)}» כבר {(now - j.step_since).days} ימים",
                        "link": f"/service-calls?t={t.docno}", "at": j.step_since.isoformat()})
    # my tasks («משימות», owner 2026-11-28 — also those of my tickets / the manager's): the time came, or new from someone else
    out += await task_items(db, user)
    # the manager of the day (stage 2b): tickets nobody took for `unassigned_alert_min`; with no manager today — those with
    # «שיבוץ וניהול», plus a reminder to set one during working hours
    from app.dependencies import user_can as _can
    from app.services.service_calls.manager import duty_of as _duty_of
    duty = await _duty_of(db, today)          # the day's, else the standing one / his «מחליף» (owner 2026-12-05)
    holder = _can(user, "service_calls.assign", "write")
    from app.services.service_calls import rules as svc_rules_u
    if auto["unassigned_long"] and ((duty and duty.id == user.id) or (duty is None and holder)):
        mins = (srow.unassigned_alert_min if srow else 60) or 60
        n, oldest = (await db.execute(select(func.count(), func.min(SvcTicket.started_at)).where(
            SvcTicket.prio_active.is_(True), SvcTicket.owner_id.is_(None), SvcTicket.state == "unassigned",
            svc_rules_u.unassigned_cond(now, mins, auto["vip_factor_pct"]), SvcTicket.started_at >= now - timedelta(days=30)))).one()
        if n:
            out.append({"key": f"svc:unassigned:{today.isoformat()}:{n}", "kind": "service_calls", "severity": "warn",
                        "title": f"{n} קריאות בלי מטפל יותר מ-{mins} דקות", "text": "לשבץ מ«לוח המנהל»",
                        "link": "/service-calls/dashboard", "at": oldest.isoformat() if oldest else None})
    if (duty and duty.id == user.id) or (duty is None and holder):          # open breaches of SLA — the manager of the day
        from app.services.service_calls import sla as svc_sla
        n = (await db.execute(select(func.count()).where(SvcTicket.prio_active.is_(True), svc_sla.queue_cond("breached")))).scalar() or 0
        if n:
            out.append({"key": f"svc:slab:{today.isoformat()}:{n}", "kind": "service_calls", "severity": "error",
                        "title": f"{n} קריאות בחריגה מ-SLA", "text": "הרשימה בתור — «חריגה מ-SLA»", "link": "/service-calls?sla=breached", "at": None})
    if duty is None and holder and srow and svc_cfg.is_work_time(svc_cfg.normalize_calendar(srow.calendar)):
        out.append({"key": f"svc:noduty:{today.isoformat()}", "kind": "service_calls", "severity": "warn", "title": "לא הוגדר מנהל תורן להיום",
                    "text": "ההתראות של המנהל מגיעות לכל מי שיש לו «שיבוץ וניהול»", "link": "/service-calls/dashboard", "at": None})
    # the manager gave me a ticket (owner 2026-11-22; the pop-up is components/ServiceCalls/SvcAssignWatcher.tsx) — for a day
    from app.services.service_calls import manager as svc_manager
    for a in await svc_manager.assigned_to(db, user, now, hours=24):
        out.append({"key": f"svc:assigned:{a['id']}", "kind": "service_calls", "severity": "warn", "title": f"שובצה אליך קריאה: {a['docno']}",
                    "text": " · ".join(x for x in (a["company"], a["details"], f"הערה: {a['note']}" if a["note"] else "", f"שיבץ: {a['by']}" if a["by"] else "") if x)[:200],
                    "link": f"/service-calls?t={a['docno']}", "at": a["at"]})
    # hand-overs (stage 2e): offered to me; declined (mine, the last day); nobody accepted — the manager of the day
    from app.models.service_calls import SvcTransfer
    from app.models.user import User
    tmin = (srow.transfer_accept_min if srow else 30) or 30
    for tr, t in (await db.execute(select(SvcTransfer, SvcTicket).join(SvcTicket, SvcTicket.id == SvcTransfer.ticket_id)
                                   .where(SvcTransfer.state == "pending", SvcTransfer.to_id == user.id))).all():
        out.append({"key": f"svc:trin:{tr.id}", "kind": "service_calls", "severity": "warn", "title": f"הועברה אליך קריאה — לקבל? {t.docno}",
                    "text": f"{t.cust_des or ''} · {tr.reason[:80]}".strip(" ·"), "link": f"/service-calls?t={t.docno}", "at": tr.created_at.isoformat()})
    for tr, t in (await db.execute(select(SvcTransfer, SvcTicket).join(SvcTicket, SvcTicket.id == SvcTransfer.ticket_id)
                                   .where(SvcTransfer.state == "declined", SvcTransfer.from_id == user.id,
                                          SvcTransfer.decided_at >= now - timedelta(days=1)))).all():
        out.append({"key": f"svc:trno:{tr.id}", "kind": "service_calls", "severity": "warn", "title": f"ההעברה נדחתה: {t.docno}",
                    "text": f"{tr.decided_by or ''}: {(tr.answer or '')[:80]}".strip(": "), "link": f"/service-calls?t={t.docno}", "at": tr.decided_at.isoformat()})
    if (duty and duty.id == user.id) or (duty is None and holder):
        for tr, t in (await db.execute(select(SvcTransfer, SvcTicket).join(SvcTicket, SvcTicket.id == SvcTransfer.ticket_id)
                                       .where(SvcTransfer.state == "pending", SvcTransfer.created_at <= now - timedelta(minutes=tmin)))).all():
            who = {u.id: (u.full_name or u.username) for u in (await db.execute(select(User).where(User.id.in_([x for x in (tr.from_id, tr.to_id) if x])))).scalars()}
            out.append({"key": f"svc:trlate:{tr.id}", "kind": "service_calls", "severity": "warn", "title": f"העברה לא התקבלה {tmin}+ דקות: {t.docno}",
                        "text": f"{who.get(tr.from_id, '?')} ← {who.get(tr.to_id, '?')}", "link": f"/service-calls?t={t.docno}", "at": tr.created_at.isoformat()})
    # a forgotten «אצל לקוח» (stage 2d): to the technician, and to the manager of the day (no manager — «שיבוץ וניהול»)
    from app.models.service_calls import SvcPresence
    from app.services.service_calls import presence as svc_presence
    omin = (srow.onsite_alert_min if srow else 180) or 180
    is_mgr = (duty and duty.id == user.id) or (duty is None and holder)
    for p in (await db.execute(select(SvcPresence).where(SvcPresence.status == "onsite", SvcPresence.status_since <= now - timedelta(minutes=omin),
                                                         *([] if is_mgr else [SvcPresence.user_id == user.id])))).scalars().all():
        if not svc_presence.on_shift(p, now):
            continue
        hours = f"{(now - p.status_since).total_seconds() / 3600:.1f}"
        if p.user_id == user.id:
            out.append({"key": f"svc:onsite:{p.status_since.isoformat()}", "kind": "service_calls", "severity": "warn",
                        "title": f"עדיין «אצל לקוח» — {hours} שעות", "text": "אם חזרת — «חזרתי למענה» בתפריט הנוכחות למעלה",
                        "link": "/service-calls/my-day", "at": p.status_since.isoformat()})
        else:
            who = await db.get(User, p.user_id)
            if who is None or not who.is_active:
                continue
            out.append({"key": f"svc:onsite:{p.user_id}:{p.status_since.isoformat()}", "kind": "service_calls", "severity": "warn",
                        "title": f"{who.full_name or who.username} «אצל לקוח» כבר {hours} שעות", "text": "לבדוק — אפשר לתקן את הנוכחות מ«לוח המנהל»",
                        "link": "/service-calls/dashboard", "at": p.status_since.isoformat()})
    # automatic rules (stage 2g): thresholds / switches from the settings; «בלי תנועה» — the owner, and a count to the manager
    from app.services.service_calls import rules as svc_rules
    if auto["stale"]:
        hours = auto["stale_hours"]
        for t, at in (await db.execute(svc_rules.stale_query(now, hours, auto["vip_factor_pct"]).where(SvcTicket.owner_id == user.id))).all():
            out.append({"key": f"svc:stale:{t.docno}:{at.isoformat()}", "kind": "service_calls", "severity": "warn",
                        "title": f"קריאה בלי תנועה {hours}+ שעות: {t.docno}", "text": f"{t.cust_des or ''} · {t.details or ''}".strip(" ·"),
                        "link": f"/service-calls?t={t.docno}", "at": at.isoformat()})
        if is_mgr:
            n = (await db.execute(select(func.count()).select_from(svc_rules.stale_query(now, hours, auto["vip_factor_pct"]).subquery()))).scalar() or 0
            if n:
                out.append({"key": f"svc:stale-all:{today.isoformat()}:{n}", "kind": "service_calls", "severity": "warn",
                            "title": f"{n} קריאות בלי תנועה {hours}+ שעות", "text": "«יומן כללים» ב«לוח המנהל»",
                            "link": "/service-calls/dashboard", "at": None})
    if auto["vip_untaken"]:
        vip_rows = (await db.execute(select(SvcTicket).where(SvcTicket.prio_active.is_(True), SvcTicket.vip.is_(True), SvcTicket.owner_id.is_(None),
                                                    SvcTicket.state == "unassigned",
                                                    or_(SvcTicket.started_at.is_(None), SvcTicket.started_at <= now - timedelta(minutes=auto["vip_untaken_min"])),
                                                    SvcTicket.started_at >= now - timedelta(days=30)))).scalars().all()
    else:
        vip_rows = []
    for t in vip_rows:
        out.append({"key": f"svc:vip:{t.docno}", "kind": "service_calls", "severity": "error",
                    "title": f"קריאת VIP בלי מטפל: {t.docno}", "text": f"{t.cust_des or ''} · {t.details or ''}".strip(" ·"),
                    "link": f"/service-calls?t={t.docno}", "at": t.started_at.isoformat() if t.started_at else None})
    return out


async def task_items(db: AsyncSession, user) -> list[dict]:
    """«משימות» (owner 2026-11-28): my open tasks whose time came, and the ones someone else gave me in the last 3 days."""
    from app.models.service_calls import SvcTask, SvcTicket
    from app.services.service_calls import tasks as task_center
    now = datetime.now(timezone.utc)
    duty = await task_center.duty_id(db)
    out = []
    rows = (await db.execute(select(SvcTask, SvcTicket).outerjoin(SvcTicket, SvcTicket.id == SvcTask.ticket_id)
                             .where(SvcTask.done_at.is_(None), task_center.mine_cond(user.id, duty),
                                    or_(SvcTask.due_at <= now, and_(SvcTask.assignee_id == user.id, SvcTask.created_by.isnot(None),
                                                                    SvcTask.created_by != user.id, SvcTask.created_at >= now - timedelta(days=3))))
                             .order_by(SvcTask.due_at.asc().nullslast()).limit(30))).all()
    for k, t in rows:
        late = bool(k.due_at and k.due_at <= now)
        out.append({"key": f"svc:task:{k.id}" + ("" if late else ":new"), "kind": "service_calls", "severity": "warn",
                    "title": f"משימה: {k.title[:60]}", "text": (f"קריאה {t.docno} · " if t else "") + ("הזמן עבר" if late else "משימה חדשה בשבילך"),
                    "link": f"/service-calls/tasks?open={k.id}", "at": (k.due_at if late else k.created_at).isoformat()})
    # escalated to me (owner 2026-11-28, task_digest.escalate) — while the task is open, for 3 days
    from app.models.service_calls import SvcTaskNote
    seen = {k.id for k, _ in rows}
    esc = (await db.execute(select(SvcTask, SvcTaskNote.at).join(SvcTaskNote, SvcTaskNote.task_id == SvcTask.id)
                            .where(SvcTask.done_at.is_(None), SvcTaskNote.kind == "change", SvcTaskNote.at >= now - timedelta(days=3),
                                   SvcTaskNote.data["escalated_to"].astext == str(user.id)).limit(20))).all()
    for k, at in esc:
        if k.id in seen:
            continue
        seen.add(k.id)
        out.append({"key": f"svc:task:{k.id}:esc", "kind": "service_calls", "severity": "error", "title": f"משימה הוסלמה אליך: {k.title[:60]}",
                    "text": "עבר המועד שלה", "link": f"/service-calls/tasks?open={k.id}", "at": at.isoformat()})
    return out
