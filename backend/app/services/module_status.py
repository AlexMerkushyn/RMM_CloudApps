"""
State of every module for «ניהול» → «מודולים ואינטגרציות» (docs/MODULES_HUB.md): is it on, is it set up, does it work,
a few numbers and what it depends on. Read only from our DB / Redis — never a call to an external service — so the page
is fast and costs nothing. Every module is computed on its own; a failure of one shows as «unknown», never breaks the page.

state:  off (the switch is off) | setup (not configured yet — the wizard) | idle (configured, but paused / its own switch
        off) | warn (works, something needs attention) | error | ok
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import module_enabled

log = logging.getLogger(__name__)

# key → the switch in system_settings.module_settings (portfolio is a dict with its own «enabled»)
MODULE_KEYS = ("priority", "smtp", "mail2priority", "whatsapp", "wa_relay", "firewall", "priority_sync", "m365", "acronis", "ad", "screenconnect", "telephony", "voice_ai", "service_calls", "cdata", "domain_tracking",
               "documents", "internal_kms", "portfolio")
SHARED = ("priority", "smtp")          # shared connections: no switch, used by several modules (2026-10-09)
PORTFOLIO_SUBMODULES = ("employees", "kb", "network_map", "diagram")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(d: Optional[datetime]) -> Optional[datetime]:
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _iso(d) -> Optional[str]:
    if d is None:
        return None
    if isinstance(d, str):
        return d
    return _aware(d).isoformat()


def _out(state: str, message: str = "", metrics: Optional[list] = None, configured: bool = True, last_activity=None,
         next_step: str = "", needs: Optional[list] = None, updated=None, updated_by: Optional[str] = None) -> dict:
    return {"state": state, "message": message, "metrics": metrics or [], "configured": configured,
            "last_activity": _iso(last_activity), "next_step": next_step, "needs": needs or [],
            "updated_at": _iso(updated), "updated_by": updated_by}


async def _count(db: AsyncSession, q) -> int:
    return (await db.execute(q)).scalar() or 0


# ---------------------------------------------------------------- Priority (the Mail2Priority connection)

async def priority_connection(db: AsyncSession) -> bool:
    from app.models.mail2priority import Mail2PrioritySettings
    s = await db.get(Mail2PrioritySettings, 1)
    return bool(s and s.priority_base_url and s.priority_api_user and s.priority_api_pass_enc)


NEED_PRIORITY = {"key": "priority", "label": "חיבור ל-Priority (חיבורים משותפים)"}


async def _priority(db: AsyncSession) -> dict:
    """The shared Priority connection (routers/priority_connection.py)."""
    from app.models.mail2priority import Mail2PrioritySettings
    from app.routers.priority_connection import users_of
    s = await db.get(Mail2PrioritySettings, 1)
    used = [u for u in await users_of(db) if u["on"]]
    metrics = [{"label": "מודולים משתמשים", "value": len(used)}]
    try:                                 # the Priority API is paid per call (counted by priority_sync/port.py)
        from app.services.priority_sync.port import usage
        today = (await asyncio.to_thread(usage, 1))[0]
        metrics.append({"label": "קריאות API היום", "value": today.get("total", 0)})
    except Exception:
        pass
    upd = dict(updated=s.updated_at if s else None)
    if not (s and s.priority_base_url and s.priority_api_user and s.priority_api_pass_enc):
        return _out("setup", "לא הוגדר — " + (", ".join(u["label"] for u in used) + " צריכים אותו" if used else "אף מודול לא משתמש בו כרגע"),
                    metrics, configured=False, next_step="להזין כתובת API, משתמש וסיסמה ולבדוק", **upd)
    if s.is_mock_mode:
        return _out("warn", "מצב MOCK — שום דבר לא נכתב ב-Priority באמת", metrics, next_step="לעבור ל-LIVE כשהכול נבדק", **upd)
    return _out("ok", "LIVE · " + (s.priority_base_url or "")[:60], metrics, **upd)


async def _smtp(db: AsyncSession) -> dict:
    """The system mail server («ניהול» → «דואר יוצא»): all portal mail goes through it."""
    from app.services import system_mail
    cfg = await system_mail.system_config(db)
    if not system_mail.is_server(cfg):
        return _out("setup", "לא הוגדר — מיילים מהפורטל לא יישלחו", configured=False, next_step="«ניהול» ← «דואר יוצא»")
    return _out("ok", f"{cfg.host} · {cfg.sender_email or ''}")


async def _mail2priority(db: AsyncSession) -> dict:
    from app.models.mail2priority import Mail2PriorityEmail, Mail2PrioritySettings
    from app.services.mail2priority import state
    s = await db.get(Mail2PrioritySettings, 1)
    prio = bool(s and s.priority_base_url and s.priority_api_user and s.priority_api_pass_enc)
    mail = bool(s and s.imap_server and s.imap_email and s.imap_password_enc)
    if not (prio and mail):
        missing = [x for x, ok in (("חיבור ל-Priority", prio), ("תיבת דואר (IMAP)", mail)) if not ok]
        return _out("setup", "חסר: " + ", ".join(missing), configured=False, next_step="אשף ההגדרה ידריך שלב אחר שלב",
                    updated=s.updated_at if s else None)
    st = await asyncio.to_thread(state.get_state)
    week = await _count(db, select(func.count()).select_from(Mail2PriorityEmail).where(Mail2PriorityEmail.created_at >= datetime.utcnow() - timedelta(days=7)))
    tickets = await _count(db, select(func.count()).select_from(Mail2PriorityEmail).where(
        Mail2PriorityEmail.created_at >= datetime.utcnow() - timedelta(days=7), Mail2PriorityEmail.action == "ticket_created"))
    metrics = [{"label": "מיילים בשבוע", "value": week}, {"label": "קריאות שנפתחו", "value": tickets}]
    last = st.get("last_run_at")
    if not s.scanning_enabled:
        return _out("idle", "הסריקה מושהית", metrics, last_activity=last, next_step="לחדש את הסריקה בלוח של Mail2Priority", updated=s.updated_at)
    if st.get("last_run_status") == "error":
        tail = (st.get("last_run_log") or "").strip().splitlines()[-1:] or [""]
        return _out("error", f"הסריקה האחרונה נכשלה: {tail[0][:160]}", metrics, last_activity=last, updated=s.updated_at)
    if s.is_mock_mode:
        return _out("warn", "מצב MOCK — קריאות לא נפתחות באמת ב-Priority", metrics, last_activity=last,
                    next_step="לכבות MOCK בהגדרות כשהכול נבדק", updated=s.updated_at)
    if last:
        try:
            age = _now() - _aware(datetime.fromisoformat(last))
            if age > timedelta(seconds=max(3600, 10 * (s.poll_interval_seconds or 60))):
                return _out("warn", "אין סריקה כבר זמן רב — בדקו את שירות הרקע", metrics, last_activity=last, updated=s.updated_at)
        except ValueError:
            pass
    return _out("ok", "סורק ופותח קריאות", metrics, last_activity=last, updated=s.updated_at)


async def _whatsapp(db: AsyncSession) -> dict:
    from app.models.whatsapp import WhatsAppConversation, WhatsAppSettings
    from app.services.whatsapp import state
    s = await db.get(WhatsAppSettings, 1)
    if s is None or s.provider not in ("meta", "green"):
        return _out("setup", "לא נבחר ספק WhatsApp (כרגע סימולטור בלבד)", configured=False, next_step="אשף ההגדרה: Meta או Green-API",
                    updated=s.updated_at if s else None, updated_by=s.updated_by if s else None)
    creds = (s.meta_phone_number_id and s.meta_access_token_enc) if s.provider == "meta" else (s.green_api_url and s.green_id_instance and s.green_api_token_enc)
    needs = []
    if s.priority_source == "m2p":
        needs.append({**NEED_PRIORITY, "ok": await priority_connection(db)})
    if not creds:
        return _out("setup", "חסרים פרטי הספק", configured=False, needs=needs, updated=s.updated_at, updated_by=s.updated_by)
    week = await _count(db, select(func.count()).select_from(WhatsAppConversation).where(WhatsAppConversation.started_at >= _now() - timedelta(days=7)))
    tickets = await _count(db, select(func.count()).select_from(WhatsAppConversation).where(
        WhatsAppConversation.started_at >= _now() - timedelta(days=7), WhatsAppConversation.ticket_no.isnot(None)))
    metrics = [{"label": "שיחות בשבוע", "value": week}, {"label": "קריאות שנפתחו", "value": tickets}]
    st = await asyncio.to_thread(state.get_state)
    last = st.get("last_webhook_at") or st.get("last_poll_at")
    if last and str(last).isdigit():
        last = datetime.fromtimestamp(int(last), timezone.utc)
    if not s.enabled:
        return _out("idle", "הבוט כבוי בהגדרות — לא עונה להודעות", metrics, needs=needs, next_step="להפעיל בהגדרות WhatsApp",
                    updated=s.updated_at, updated_by=s.updated_by)
    if any(n.get("ok") is False for n in needs):
        return _out("error", "אין חיבור ל-Priority", metrics, needs=needs, updated=s.updated_at, updated_by=s.updated_by)
    if st.get("last_error"):
        return _out("warn", f"שגיאה אחרונה: {str(st['last_error'])[:160]}", metrics, last_activity=last, needs=needs, updated=s.updated_at, updated_by=s.updated_by)
    if s.is_mock_mode:
        return _out("warn", "Priority במצב MOCK — קריאות לא נפתחות באמת", metrics, last_activity=last, needs=needs,
                    next_step="לכבות MOCK כשהכול נבדק", updated=s.updated_at, updated_by=s.updated_by)
    return _out("ok", f"פעיל דרך {'Meta' if s.provider == 'meta' else 'Green-API'}", metrics, last_activity=last, needs=needs,
                updated=s.updated_at, updated_by=s.updated_by)


async def _wa_relay(db: AsyncSession) -> dict:
    from app.models.wa_relay import WrSession, WrSettings, WrTechnician
    from app.services.wa_relay import state
    s = await db.get(WrSettings, 1)
    techs = await _count(db, select(func.count()).select_from(WrTechnician).where(WrTechnician.active.is_(True)))
    week = await _count(db, select(func.count()).select_from(WrSession).where(WrSession.started_at >= _now() - timedelta(days=7),
                                                                              WrSession.simulated.is_(False)))
    open_now = await _count(db, select(func.count()).select_from(WrSession).where(WrSession.status.in_(("collecting", "open")),
                                                                                  WrSession.simulated.is_(False)))
    metrics = [{"label": "טכנאים", "value": techs}, {"label": "פניות בשבוע", "value": week}, {"label": "ערוצים פתוחים", "value": open_now}]
    upd = {"updated": s.updated_at if s else None, "updated_by": s.updated_by if s else None}
    if s is None or s.provider != "meta":
        return _out("setup", "לא חובר מספר WhatsApp (כרגע סימולטור בלבד)", metrics, configured=False,
                    next_step="אשף ההגדרה: מספר נפרד ב-Meta וטכנאים", **upd)
    if not s.meta_phone_number_id or not (s.meta_access_token_enc or s.meta_reuse_ticket_bot):
        return _out("setup", "חסרים פרטי Meta", metrics, configured=False, **upd)
    if not techs:
        return _out("setup", "אין טכנאים פעילים", metrics, configured=False, next_step="להוסיף טכנאים בהגדרות", **upd)
    if not s.enabled:
        return _out("idle", "הבוט כבוי בהגדרות — לא עונה להודעות", metrics, next_step="להפעיל בהגדרות", **upd)
    st = await asyncio.to_thread(state.get_state)
    if st.get("last_error"):
        return _out("warn", f"שגיאה אחרונה: {str(st['last_error'])[:160]}", metrics, **upd)
    return _out("ok", "מעביר תמונות והודעות בין לקוחות לטכנאים", metrics, **upd)


async def _firewall(db: AsyncSession) -> dict:
    from app.models.firewall import FwDevice, FwSource
    devs = (await db.execute(select(FwDevice))).scalars().all()
    from app.models.firewall import FwLink
    tokens = len(set((await db.execute(select(FwSource.company_id).where(FwSource.token_hash.isnot(None)))).scalars().all())
                 | set((await db.execute(select(FwLink.company_id).where(FwLink.token_hash.isnot(None)))).scalars().all()))
    online = [d for d in devs if (d.last_status_at or d.last_config_at) and _aware(d.last_status_at or d.last_config_at) > _now() - timedelta(hours=26)]
    metrics = [{"label": "פיירוולים", "value": len(devs)}, {"label": "מדווחים", "value": len(online)}, {"label": "חברות מחוברות", "value": tokens}]
    if not tokens:
        return _out("setup", "עוד לא חובר אף FortiGate", metrics, configured=False, next_step="בחברה: «פיירוול» ← יצירת הגדרות FortiOS")
    if len(online) < len(devs):
        return _out("warn", f"{len(devs) - len(online)} פיירוולים לא דיווחו יותר מיממה", metrics)
    return _out("ok", "הפיירוולים מדווחים", metrics)


async def _telephony(db: AsyncSession) -> dict:
    from app.models.pbx import PbxSettings
    row = await db.get(PbxSettings, 1)
    if not row or not (row.simulate or (row.host and row.host_key and row.private_key_enc)):
        return _out("setup", "עוד לא הוגדר חיבור לשרת הטלפוניה", configured=False,
                    next_step="ליצור מפתח פורטל, להעביר אותו למנהל המרכזייה ולהזין כתובת ומפתח שרת", updated=row.updated_at if row else None)
    st = row.last_status or {}
    metrics = [{"label": "קבצי הגדרות", "value": st.get("files", 0)}, {"label": "טלפונים לא מוכרים", "value": len(st.get("unknown_macs") or [])}]
    upd = {"updated": row.updated_at, "updated_by": row.updated_by, "last_activity": row.last_check_at}
    if row.simulate:
        return _out("warn", "מצב הדגמה — נתונים מדומים, אין חיבור למרכזייה", metrics, **upd)
    if row.last_check_ok is False:
        return _out("error", f"הבדיקה האחרונה נכשלה: {str(row.last_error or '')[:160]}", metrics, **upd)
    if not row.enabled:
        return _out("idle", "החיבור מוגדר — המודול כבוי", metrics, **upd)
    from app.services.pbx import cert as pbx_cert, monitor as pbx_monitor
    if row.enabled and (row.check_fails or 0) >= pbx_monitor.FAILS_TO_ALERT:
        return _out("error", f"אין חיבור לשרת הטלפוניה ({row.check_fails} בדיקות נכשלו)", metrics, **upd)
    left = pbx_cert.days_left((st.get("cert") or {}).get("not_after"))
    if (row.cert_last or {}).get("ok") is False and left is not None and left < pbx_cert.RENEW_BEFORE_DAYS:
        return _out("error", f"חידוש התעודה נכשל: {str((row.cert_last or {}).get('error') or '')[:140]}", metrics, **upd)
    if left is not None and left < pbx_cert.WARN_DAYS:
        return _out("warn", f"תעודת ה-SSL של המרכזייה תפוג בעוד {max(left, 0)} ימים", metrics, **upd)
    return _out("ok", "המרכזייה מחוברת (ניהול הקצאת טלפונים בלבד)", metrics, **upd)


async def _voice_ai(db: AsyncSession) -> dict:
    """«עוזר קולי» (docs/asterisc/VOICE_AI.md): keys, token, the voice service's heartbeat (Redis), today's calls."""
    import json as _json
    from app.models.voice_ai import VoiceAiCall
    from app.services.voice_ai import config as va_config, store as va_store
    row = await va_store.get_or_create(db)
    ready = va_store.readiness(row)
    missing = [r["label"] for r in ready if not r["ok"]]
    since = _now() - timedelta(days=1)
    day = await _count(db, select(func.count()).select_from(VoiceAiCall).where(VoiceAiCall.started_at >= since, VoiceAiCall.source == "pbx"))
    tickets = await _count(db, select(func.count()).select_from(VoiceAiCall).where(VoiceAiCall.started_at >= since, VoiceAiCall.ticket_status.in_(("created", "merged"))))
    metrics = [{"label": "שיחות ב-24 שעות", "value": day}, {"label": "קריאות שנפתחו", "value": tickets}]
    upd = {"updated": row.updated_at, "updated_by": row.updated_by}
    if missing:
        return _out("setup", "חסר: " + ", ".join(missing), metrics, configured=False, next_step="אשף ההגדרה: מפתחות, טוקן ומשימה לסוכן המרכזייה", **upd)
    hb = None
    try:
        from app.services.voice_ai.store import redis
        async with redis() as r:
            raw = await r.get("voice_ai:hb")
        hb = _json.loads(raw) if raw else None
    except Exception:
        hb = None
    if hb is None:
        return _out("error" if row.enabled else "idle", "שירות הקול (servicedesk-voice) לא פועל — שיחות הולכות לשידורית", metrics, **upd)
    if not row.enabled:
        return _out("idle", "מוגדר, כבוי — כל השיחות הולכות לשידורית כמו קודם", metrics, **upd)
    cfg = va_config.normalize(row.config)
    mode = "C — שיחה חיה" if row.mode == "C" else "D — הודעה קולית"
    if cfg["ticket"]["dry_run"]:
        return _out("warn", f"פעיל, מצב {mode} — מצב בדיקה: קריאות לא נפתחות ב-Priority", metrics, next_step="לכבות «מצב בדיקה» כשהכול נבדק", **upd)
    return _out("ok", f"פעיל — מצב {mode}", metrics, **upd)


async def _screenconnect(db: AsyncSession) -> dict:
    from app.models.screenconnect import ScGroupLink, ScMachine, ScSettings
    row = await db.get(ScSettings, 1)
    if not row or not row.base_url or not row.secret_enc:
        return _out("setup", "עוד לא הוגדר חיבור ל-ScreenConnect", configured=False,
                    next_step="להתקין בשרת ScreenConnect את RESTful API Manager ולהזין כתובת וסוד", updated=row.updated_at if row else None)
    active = ScMachine.removed_at.is_(None)
    total = await _count(db, select(func.count()).select_from(ScMachine).where(active))
    online = await _count(db, select(func.count()).select_from(ScMachine).where(active, ScMachine.status == "online"))
    linked = await _count(db, select(func.count()).select_from(ScGroupLink))
    unlinked = await _count(db, select(func.count()).select_from(ScMachine).where(active, ScMachine.group_key.notin_(select(ScGroupLink.group_key))))
    metrics = [{"label": "מחשבים", "value": total}, {"label": "מחוברים", "value": online}, {"label": "קבוצות משויכות", "value": linked},
               {"label": "בלי חברה", "value": unlinked}]
    last = row.last_sync or {}
    upd = {"updated": row.updated_at, "updated_by": row.updated_by, "last_activity": last.get("at")}
    if last and last.get("ok") is False:
        return _out("error", f"הסנכרון האחרון נכשל: {str(last.get('error') or '')[:160]}", metrics, **upd)
    if not row.enabled:
        return _out("idle", "החיבור מוגדר — הסנכרון האוטומטי כבוי", metrics, next_step="להפעיל «סנכרון אוטומטי» בהגדרות", **upd)
    if not row.full_minutes and not row.delta_minutes:
        return _out("idle", "הסנכרון רק ידני — «סנכרון עכשיו»", metrics, **upd)
    full_every = timedelta(minutes=int(row.full_minutes or 0))
    if full_every and (not row.last_full_at or _aware(row.last_full_at) < _now() - 3 * full_every):
        return _out("warn", "אין רשימה מלאה עדכנית מ-ScreenConnect", metrics, **upd)
    if (last.get("counts") or {}).get("guard"):
        return _out("warn", "הרשימה האחרונה קצרה בהרבה מהקודמת — מחשבים לא סומנו כמחוקים עד לבדיקה", metrics, **upd)
    return _out("ok", "המחשבים של הלקוחות מתעדכנים מ-ScreenConnect (קריאה בלבד)", metrics, **upd)


async def _service_calls(db: AsyncSession) -> dict:
    """«קריאות שירות»: our copy of the Priority tickets (svc_*), never a Priority call."""
    from app.models.service_calls import SvcSettings, SvcTicket
    row = await db.get(SvcSettings, 1)
    upd = {"updated": row.updated_at if row else None, "updated_by": row.updated_by if row else None}
    if not row or not row.monitor_from:
        return _out("setup", "עוד לא נקבע מאיזה תאריך לעקוב אחרי קריאות", configured=False,
                    next_step="לקבוע «מעקב מתאריך» בהגדרות המודול", **upd)
    active = await _count(db, select(func.count()).select_from(SvcTicket).where(SvcTicket.prio_active.is_(True)))
    unassigned = await _count(db, select(func.count()).select_from(SvcTicket).where(SvcTicket.prio_active.is_(True), SvcTicket.state == "unassigned"))
    metrics = [{"label": "קריאות פתוחות", "value": active}, {"label": "ממתינות להקצאה", "value": unassigned}]
    last = row.last_sync or {}
    upd["last_activity"] = last.get("at")
    if last and last.get("ok") is False:
        return _out("error", f"הסנכרון האחרון נכשל: {str(last.get('error') or '')[:160]}", metrics, **upd)
    if not row.auto_sync:
        return _out("idle", "הסנכרון האוטומטי כבוי", metrics, next_step="להפעיל «סנכרון אוטומטי» בהגדרות", **upd)
    if not (row.calendar or {}).get("saved"):
        return _out("warn", "שעות העבודה עוד לא נקבעו — פועל לפי ברירת המחדל (א׳–ה׳ 08:00–17:00)", metrics,
                    next_step="לקבוע שעות עבודה בהגדרות", **upd)
    if not row.last_full_at or _aware(row.last_full_at) < _now() - timedelta(minutes=3 * (row.full_minutes or 60)):
        return _out("warn", "אין קריאה מלאה עדכנית מ-Priority", metrics, **upd)
    return _out("ok", "הקריאות מתעדכנות מ-Priority (קריאה בלבד בשלב זה)", metrics, **upd)


async def _cdata(db: AsyncSession) -> dict:
    from app.models.cdata import CdCustomer, CdLink, CdSettings, CdSubscription
    row = await db.get(CdSettings, 1)
    if not row or not row.base_url or not row.username or not row.password_enc:
        return _out("setup", "עוד לא הוגדר חיבור ל-C-Data", configured=False, next_step="להזין את כתובת ה-API, משתמש וסיסמה ולבדוק חיבור",
                    updated=row.updated_at if row else None)
    customers = await _count(db, select(func.count()).select_from(CdCustomer).where(CdCustomer.removed_at.is_(None)))
    linked = await _count(db, select(func.count()).select_from(CdLink))
    subs = await _count(db, select(func.count()).select_from(CdSubscription).where(CdSubscription.removed_at.is_(None), CdSubscription.kind == "licence",
                                                                                  CdSubscription.state == "Active"))
    metrics = [{"label": "לקוחות", "value": customers}, {"label": "משויכים", "value": linked}, {"label": "מנויי רישיונות", "value": subs},
               {"label": "שינויים", "value": "מותרים" if row.writes_enabled else "חסומים"}]
    last = row.last_sync or {}
    upd = {"updated": row.updated_at, "updated_by": row.updated_by, "last_activity": max((p.get("at") or "" for p in last.values()), default=None)}
    failed = [k for k, p in last.items() if p.get("ok") is False]
    if failed:
        return _out("error", f"הסנכרון נכשל ({', '.join(failed)}): {str(last[failed[0]].get('error') or '')[:140]}", metrics, **upd)
    if not row.sync_enabled:
        return _out("idle", "החיבור מוגדר — הסנכרון האוטומטי כבוי", metrics, next_step="להפעיל «סנכרון אוטומטי» בהגדרות", **upd)
    if row.writes_enabled:
        return _out("warn", "שינויים בחשבון C-Data החי מותרים (המתג דלוק)", metrics, **upd)
    return _out("ok", "הרישיונות מתעדכנים מ-C-Data — שינויים חסומים", metrics, **upd)


async def _priority_sync(db: AsyncSession) -> dict:
    from app.models.priority_sync import PrioritySyncCompany, PrioritySyncDeletion, PrioritySyncSettings
    row = (await db.execute(select(PrioritySyncSettings).limit(1))).scalars().first()
    opts = (row.options if row else None) or {}
    needs = [{**NEED_PRIORITY, "ok": await priority_connection(db)}]
    if not needs[0]["ok"]:
        return _out("setup", "צריך קודם חיבור ל-Priority", configured=False, needs=needs,
                    next_step="להגדיר חיבור Priority ב-Mail2Priority", updated=row.updated_at if row else None)
    companies = (await db.execute(select(PrioritySyncCompany))).scalars().all()
    errors = [c for c in companies if c.last_status == "error"]
    waiting = await _count(db, select(func.count()).select_from(PrioritySyncDeletion).where(PrioritySyncDeletion.status == "pending"))
    last = max((c.last_run_at for c in companies if c.last_run_at), default=None)
    if opts.get("companies") == "all":              # every company with a Priority customer number
        from app.models.company import Company
        from app.services import portfolio_home as ph
        pages = (await db.execute(select(Company.portfolio_data))).scalars().all()
        in_sync = sum(1 for p in pages if ph.custname_of(p))
    else:
        in_sync = len([c for c in companies if c.enabled])
    metrics = [{"label": "חברות בסנכרון", "value": in_sync}, {"label": "מחיקות ממתינות", "value": waiting}]
    upd = (row.updated_at if row else None, row.updated_by if row else None)
    if not opts.get("enabled"):
        return _out("idle", "הסנכרון האוטומטי כבוי — רק הרצה ידנית", metrics, needs=needs, last_activity=last,
                    next_step="להפעיל «סנכרון פעיל» בהגדרות", updated=upd[0], updated_by=upd[1])
    if errors:
        return _out("warn", f"{len(errors)} חברות נכשלו בסנכרון האחרון", metrics, needs=needs, last_activity=last, updated=upd[0], updated_by=upd[1])
    return _out("ok", f"כל {opts.get('interval_hours', 48)} שעות", metrics, needs=needs, last_activity=last, updated=upd[0], updated_by=upd[1])


async def _m365(db: AsyncSession) -> dict:
    from app.models.m365 import M365Settings, M365Tenant
    s = await db.get(M365Settings, 1)
    if s is None or not (s.client_id and s.client_secret_enc):
        return _out("setup", "צריך לרשום אפליקציה ב-Microsoft Entra", configured=False, next_step="האשף מסביר כל שלב ב-Entra",
                    updated=s.updated_at if s else None, updated_by=s.updated_by if s else None)
    tenants = (await db.execute(select(M365Tenant).where(M365Tenant.mode != "demo"))).scalars().all()
    bad = [t for t in tenants if t.status in ("error", "revoked")]
    last = max((t.last_sync_at for t in tenants if t.last_sync_at), default=None)
    metrics = [{"label": "לקוחות מחוברים", "value": len(tenants)}, {"label": "עם שגיאה", "value": len(bad)}]
    upd = dict(updated=s.updated_at, updated_by=s.updated_by)
    days = (_aware(s.secret_expires) - _now()).days if s.secret_expires else None
    if days is not None and days < 0:
        return _out("error", "תוקף ה-Client secret הסתיים — צרו secret חדש ב-Entra", metrics, last_activity=last, **upd)
    if not s.enabled:
        return _out("idle", "החיבור כבוי בהגדרות", metrics, last_activity=last, next_step="להפעיל בהגדרות", **upd)
    if days is not None and days <= 30:
        return _out("warn", f"תוקף ה-Client secret מסתיים בעוד {days} ימים", metrics, last_activity=last, **upd)
    if bad:
        return _out("warn", f"{len(bad)} לקוחות בשגיאה: " + ", ".join(t.display_name or t.tenant_id for t in bad[:3]), metrics, last_activity=last, **upd)
    if not tenants:
        return _out("ok", "מוכן — עוד לא חובר לקוח", metrics, next_step="לחבר לקוח ראשון: Microsoft 365 ← חברות", **upd)
    return _out("ok", "מסנכרן כל לילה", metrics, last_activity=last, **upd)


async def _acronis(db: AsyncSession) -> dict:
    from app.models.acronis import AcrDevice, AcronisSettings, AcrSyncRun, AcrTenant
    conns = (await db.execute(select(AcronisSettings).order_by(AcronisSettings.id))).scalars().all()
    ready = [c for c in conns if c.client_id and c.client_secret_enc and c.datacenter_url]
    if not ready:
        return _out("setup", "צריך API client מ-Acronis", configured=False, next_step="האשף מסביר איך ליצור API client")
    upd = dict(updated=max((c.updated_at for c in conns if c.updated_at), default=None), updated_by=conns[0].updated_by)
    metrics = [{"label": "לקוחות", "value": await _count(db, select(func.count()).select_from(AcrTenant))},
               {"label": "מכשירים", "value": await _count(db, select(func.count()).select_from(AcrDevice))}]
    run = (await db.execute(select(AcrSyncRun).where(AcrSyncRun.status != "running").order_by(AcrSyncRun.id.desc()).limit(1))).scalars().first()
    last = run.finished_at if run else None
    active = [c for c in ready if c.enabled and c.tenant_id]
    if not active:
        return _out("idle", "אין חיבור פעיל שנבדק", metrics, next_step="לבדוק חיבור ולהפעיל אותו בהגדרות", **upd)
    failed = [c for c in active if c.last_check_ok is False]
    if run and run.status == "error":
        return _out("error", "הסנכרון האחרון נכשל", metrics, last_activity=last, **upd)
    if failed:
        return _out("warn", "בדיקת חיבור נכשלה: " + ", ".join(c.name or c.datacenter_url for c in failed), metrics, last_activity=last, **upd)
    stale = (active[0].options or {}).get("sync_minutes") or 60
    if last and _now() - _aware(last) > timedelta(minutes=max(180, 3 * int(stale))):
        return _out("warn", "אין סנכרון כבר זמן רב — בדקו את שירות הרקע", metrics, last_activity=last, **upd)
    return _out("ok", f"{len(active)} חיבורים פעילים", metrics, last_activity=last, **upd)


async def _ad(db: AsyncSession) -> dict:
    from app.models.ad_sync import AdSyncSource
    from app.services.ad_sync.settings import normalize
    rows = (await db.execute(select(AdSyncSource).where(AdSyncSource.token_hash.isnot(None)))).scalars().all()
    metrics = [{"label": "חברות מחוברות", "value": len(rows)}]
    if not rows:
        return _out("ok", "מוכן — אין עדיין חברה מחוברת", metrics, next_step="תיק לקוח ← Active Directory של החברה: יצירת טוקן והורדת סקריפט")
    stale = [r for r in rows if not r.last_push_at or (_now() - _aware(r.last_push_at)).total_seconds() > normalize(r.options)["stale_hours"] * 3600]
    errors = [r for r in rows if r.last_error]
    last = max((r.last_push_at for r in rows if r.last_push_at), default=None)
    metrics.append({"label": "בלי דחיפה", "value": len(stale)})
    if errors:
        return _out("warn", f"{len(errors)} חברות עם שגיאה בדחיפה", metrics, last_activity=last)
    if stale:
        return _out("warn", f"{len(stale)} חברות לא שלחו נתונים בזמן", metrics, last_activity=last)
    return _out("ok", "כל השרתים שולחים", metrics, last_activity=last)


async def _domains(db: AsyncSession) -> dict:
    from app.models.domain import Domain
    from app.models.domain_scan import DomainIntegration
    domains = await _count(db, select(func.count()).select_from(Domain))
    integrations = (await db.execute(select(DomainIntegration))).scalars().all()
    failed = [i for i in integrations if i.enabled and i.last_test_ok is False]
    metrics = [{"label": "דומיינים", "value": domains}, {"label": "שירותים מחוברים", "value": len([i for i in integrations if i.enabled])}]
    if failed:
        return _out("warn", f"{len(failed)} שירותים חיצוניים נכשלו בבדיקה", metrics)
    if not domains:
        return _out("ok", "מוכן — אין עדיין דומיינים", metrics, next_step="להוסיף דומיין במעקב דומיינים")
    return _out("ok", "בודק דומיינים ותעודות SSL", metrics)


async def _kms(db: AsyncSession) -> dict:
    """«מאגר מידע פנימי» (routers/internal_kms.py): general articles, users with a personal zone, requests waiting."""
    from app.models.kms_article import KmsArticle
    from app.models.kms_promotion import KmsPromotion
    general = await _count(db, select(func.count()).select_from(KmsArticle).where(KmsArticle.zone == "general", KmsArticle.deleted_at.is_(None)))
    writers = await _count(db, select(func.count(func.distinct(KmsArticle.owner_id))).where(KmsArticle.zone == "personal", KmsArticle.deleted_at.is_(None)))
    pending = await _count(db, select(func.count()).select_from(KmsPromotion).where(KmsPromotion.status == "pending"))
    metrics = [{"label": "מאמרים כלליים", "value": general}, {"label": "משתמשים עם ידע אישי", "value": writers},
               {"label": "בקשות ממתינות", "value": pending}]
    if pending:
        return _out("warn", f"{pending} בקשות להעברה לאזור הכללי ממתינות לאישור", metrics, next_step="«מאגר מידע פנימי» ← «בקשות»")
    return _out("ok", "ידע כללי של הארגון וידע אישי של כל משתמש", metrics)


async def _documents(db: AsyncSession) -> dict:
    """«ספריית מסמכים» (routers/documents.py): documents, folders and the space the originals take."""
    from app.models.documents import DocFile, DocFolder
    docs = await _count(db, select(func.count()).select_from(DocFile))
    folders = await _count(db, select(func.count()).select_from(DocFolder))
    size = await _count(db, select(func.coalesce(func.sum(DocFile.orig_size), 0)))
    return _out("ok", "מסמכים להעלאה, עריכה וצירוף למיילים", [{"label": "מסמכים", "value": docs}, {"label": "תיקיות", "value": folders},
                                                           {"label": "נפח קבצים (MB)", "value": round(size / 1048576, 1)}])


async def _portfolio(db: AsyncSession) -> dict:
    from app.models.company import Company
    return _out("ok", "תיק לקוח לכל חברה", [{"label": "חברות", "value": await _count(db, select(func.count()).select_from(Company))}])


COMPUTE: dict[str, Callable] = {
    "priority": _priority, "smtp": _smtp,
    "mail2priority": _mail2priority, "whatsapp": _whatsapp, "wa_relay": _wa_relay, "firewall": _firewall, "priority_sync": _priority_sync, "m365": _m365, "acronis": _acronis,
    "ad": _ad, "screenconnect": _screenconnect, "telephony": _telephony, "voice_ai": _voice_ai, "service_calls": _service_calls, "cdata": _cdata, "documents": _documents, "domain_tracking": _domains, "internal_kms": _kms, "portfolio": _portfolio,
}


def is_on(ms: dict, key: str) -> bool:
    if key in SHARED:
        return True
    if key == "portfolio":
        return (ms.get("portfolio") or {}).get("enabled", True) is not False
    return module_enabled(ms, key)


async def status(db: AsyncSession, ms: dict, keys: Any = MODULE_KEYS) -> dict:
    out: dict[str, Any] = {}
    for key in keys:
        on = is_on(ms, key)
        try:
            res = await COMPUTE[key](db)
        except Exception as e:                      # one module never breaks the page
            log.exception("module status %s", key)
            await db.rollback()
            res = _out("warn", f"לא ניתן לבדוק את המצב ({type(e).__name__})")
        res["enabled"] = on
        if not on:
            res["running_state"], res["state"] = res["state"], "off"
        out[key] = res
    return out
