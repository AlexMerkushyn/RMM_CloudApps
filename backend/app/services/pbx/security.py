"""PBX security monitoring, stage B (docs/asterisc/SECURITY_PLAN.md §4). The watcher lives in the portal, not on the PBX — whoever breaks into the PBX cannot
switch off what is not there. Two sources, both already read-only: the journal of calls (`pbx_calls`, filled by the AMI listener) and the registrations of
the `status` answer (who is registered from which IP with which device). Pure functions here (`classify`, `normalize`, `agent_family`, `mask`); the DB part
is `scan_calls` / `scan_registrations`, which only INSERT events (once per `key`) and mail the serious new ones.

Rules (every one can be switched off, thresholds are settings):
  international   an outgoing call abroad                                   critical (the PBX lets it through only with a PIN; any such call is shown)
  premium         an outgoing call to a premium 1-9xx number                critical (the PBX routes must refuse it — a call means the routes changed)
  new_caller      an extension that has not called out in `new_days` days   high (only once the journal is a week old, so a fresh install is quiet)
  off_hours       an outgoing call outside the working hours                high
  burst           ≥ `burst_calls` outgoing calls of one extension in `burst_minutes`    high
  long_call       an outgoing call longer than `long_minutes`               medium
  channels        ≥ `channels` outgoing calls open at once                  medium (the trunks are limited to 8 each)
  new_device      a desk-phone number registered from a new IP / a number registered with a new device family   high / medium
  many_devices    more devices on a number than `max_devices`               medium
From `security.status` of the helper (v4, read-only, every 5 minutes; the first fill is silent):
  bans            fail2ban banned an address                                medium (SIP / M7 files) / high (SSH, admin web)
  our_bans        fail2ban (or the PBX firewall, when the helper reports it) banned OUR address — the owner's list `known_ips` or an address
                  our numbers registered from in the last 14 days (devices.our_addresses)   critical: e-mail at once + its own bell item while
                  it lasts (owner 2026-11-18: the office was banned and nobody knew for 30 minutes). Checked every minute (pbx_bans_tick).
  config_drift    a hash of the configuration changed (extensions, trunks, routes, PIN sets, SIP settings, admins, sshd, fail2ban)   critical (admins) / high / medium
  new_port        a new non-local listening port                            high — shown on the tab, NOT mailed one by one: one short e-mail a day
                  (`ports_digest`, owner 2026-11-19: a mail every few minutes with a long port list). The RTP media ports of Asterisk (UDP 10000–20000,
                  a new one for every call) and UDP client sockets of the ephemeral range are not «listening ports» (`noise_port`). While the PBX
                  firewall is off (INPUT ACCEPT, no FreePBX firewall) the daily mail only says so — every port is open then, a list says nothing.
  new_admin       a new FreePBX admin, or SSH passwords turned on          critical / high
  (fail2ban not running                                                     critical, always)
A scan looks only at what happened in the last `WINDOW_MIN` minutes, so switching it on never floods the bell with history. Numbers are stored as a
prefix and a length only (the journal has the rest for who may open it)."""
import hashlib
import logging
import re
from datetime import datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.pbx import PbxCall, PbxPhone, PbxRegSeen, PbxSecurityEvent

log = logging.getLogger(__name__)
TZ = ZoneInfo("Asia/Jerusalem")
WINDOW_MIN = 45                      # how far back a scan looks (the tick runs every minute; the rest is margin for a stopped worker)
BASELINE_DAYS = 7                    # the journal must be at least this old before «new caller» can fire
KEEP_DAYS = 365
SEV_RANK = {"critical": 3, "high": 2, "medium": 1}
DEFAULT = {
    "enabled": True, "emails": [],
    "start": "07:00", "end": "20:00", "days": [6, 0, 1, 2, 3, 4],                 # Sun–Fri (python weekday: Mon 0 … Sun 6)
    "international": True, "premium": True, "new_caller": True, "off_hours": True, "burst": True, "long_call": True, "channels": True,
    "new_device": True, "many_devices": True, "bans": True, "our_bans": True, "config_drift": True, "new_port": True, "new_admin": True, "known_ips": [],
    "new_days": 30, "burst_calls": 8, "burst_minutes": 10, "long_minutes": 60, "channels_open": 6, "max_devices": 2,
}
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_MAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
_INTS = {"new_days": (7, 365), "burst_calls": (3, 100), "burst_minutes": (1, 120), "long_minutes": (5, 600), "channels_open": (2, 30), "max_devices": (1, 10)}
_FLAGS = ("international", "premium", "new_caller", "off_hours", "burst", "long_call", "channels", "new_device", "many_devices", "bans", "our_bans", "config_drift",
          "new_port", "new_admin")
ISRAEL_SERVICE = ("1800", "1801", "1700", "1599", "1222")                         # the free / service numbers of Israeli companies (owner 2026-11-11)


def normalize(raw) -> dict:
    r = raw if isinstance(raw, dict) else {}
    from app.services.pbx.devices import normalize_known
    out = {**DEFAULT, "emails": [], "days": list(DEFAULT["days"]), "known_ips": normalize_known(r.get("known_ips") if isinstance(raw, dict) else None)}
    out["enabled"] = bool(r.get("enabled", True))
    for k in _FLAGS:
        out[k] = bool(r.get(k, True))
    for k, (lo, hi) in _INTS.items():
        try:
            out[k] = min(max(int(r.get(k, DEFAULT[k])), lo), hi)
        except (TypeError, ValueError):
            pass
    start, end = str(r.get("start", DEFAULT["start"])), str(r.get("end", DEFAULT["end"]))
    if _HHMM.match(start) and _HHMM.match(end) and start < end:
        out["start"], out["end"] = start, end
    days = r.get("days")
    if isinstance(days, list):
        d = sorted({int(x) for x in days if isinstance(x, (int, str)) and str(x).isdigit() and 0 <= int(x) <= 6})
        if d:
            out["days"] = d
    mails = r.get("emails")
    if isinstance(mails, list):
        out["emails"] = sorted({str(m).strip().lower() for m in mails if _MAIL.match(str(m).strip())})[:20]
    return out


def classify(raw: Optional[str]) -> str:
    """israel | service (Israeli 1-8xx / 1-7xx / 1-5xx) | premium (1-9xx) | international | other. Only the dialled number is looked at."""
    v = re.sub(r"[\s\-()]", "", (raw or "").strip())
    if not v or v.lower() in ("anonymous", "unknown"):
        return "other"
    if v.startswith(("+972", "00972", "972")):
        return "israel"
    if v.startswith("+") or (v.startswith("00") and len(v) > 4):
        return "international"
    d = re.sub(r"\D", "", v)
    if d.startswith("19") and len(d) >= 4:
        return "premium"
    if d.startswith(ISRAEL_SERVICE):
        return "service"
    if d.startswith("0"):
        return "israel"
    return "other"


def mask(raw: Optional[str]) -> str:
    """«0044… (13 digits)» — the prefix is what tells the country; the rest stays in the journal."""
    d = re.sub(r"[^\d+]", "", raw or "")
    n = len(d.lstrip("+"))
    return f"{d[:4]}… ({n})" if d else ""


def agent_family(ua: Optional[str]) -> str:
    """The User-Agent without versions / serials: «ALE M7 2.14.26.000.2646 3c28a620dc74» → «ALE M7»; a firmware update is not a new device."""
    s = re.sub(r"\b[0-9a-fA-F]{12}\b", " ", ua or "")
    s = re.sub(r"/?\b\d+(?:\.\d+)+\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()[:64] or "unknown"


def in_hours(when: datetime, cfg: dict) -> bool:
    local = when.astimezone(TZ)
    return local.weekday() in cfg["days"] and time.fromisoformat(cfg["start"]) <= local.time().replace(second=0, microsecond=0) < time.fromisoformat(cfg["end"])


def _aware(v: datetime) -> datetime:
    return v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v


async def _emit(db: AsyncSession, key: str, kind: str, severity: str, ext: Optional[str], title: str, detail: dict, now: datetime) -> bool:
    """Inserts the event once (by key). True when it is new."""
    res = await db.execute(insert(PbxSecurityEvent).values(key=key[:160], kind=kind, severity=severity, ext=ext, title=title[:200], detail=detail, created_at=now)
                           .on_conflict_do_nothing(index_elements=["key"]).returning(PbxSecurityEvent.id))
    return res.first() is not None


async def scan_calls(db: AsyncSession, cfg: dict, now: Optional[datetime] = None) -> int:
    """Looks at the outgoing calls of the last WINDOW_MIN minutes. Returns how many NEW events were written (the caller commits)."""
    if not cfg["enabled"]:
        return 0
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(minutes=WINDOW_MIN)
    rows = (await db.execute(select(PbxCall).where(PbxCall.direction == "out", PbxCall.source == "ami", PbxCall.started_at >= since).order_by(PbxCall.started_at))).scalars().all()
    new = 0
    first = (await db.execute(select(func.min(PbxCall.started_at)).where(PbxCall.source == "ami"))).scalar()
    journal_old = bool(first and _aware(first) <= now - timedelta(days=BASELINE_DAYS))
    for c in rows:
        ext, kls, tag = c.ext or "?", classify(c.external_number), c.linkedid
        base = {"number": mask(c.external_number), "trunk": c.trunk, "at": _aware(c.started_at).isoformat()}
        if cfg["international"] and kls == "international":
            new += await _emit(db, f"call:{tag}:intl", "international", "critical", c.ext, f"שיחה לחו״ל ממספר {ext}", base, now)
        if cfg["premium"] and kls == "premium":
            new += await _emit(db, f"call:{tag}:premium", "premium", "critical", c.ext, f"שיחה למספר בתשלום (1-9xx) ממספר {ext}", base, now)
        if cfg["off_hours"] and kls != "other" and not in_hours(_aware(c.started_at), cfg):
            new += await _emit(db, f"call:{tag}:hours", "off_hours", "high", c.ext, f"שיחה יוצאת מחוץ לשעות העבודה ממספר {ext}", base, now)
        if cfg["new_caller"] and journal_old and c.ext and kls != "other":
            before = (await db.execute(select(func.count()).select_from(PbxCall).where(
                PbxCall.direction == "out", PbxCall.ext == c.ext, PbxCall.started_at < c.started_at, PbxCall.started_at >= c.started_at - timedelta(days=cfg["new_days"])))).scalar()
            if not before:
                new += await _emit(db, f"call:{tag}:newcaller", "new_caller", "high", c.ext,
                                   f"מספר {ext} חייג החוצה לראשונה ב-{cfg['new_days']} הימים האחרונים", base, now)
        if cfg["long_call"] and c.duration_s and c.duration_s >= cfg["long_minutes"] * 60:
            new += await _emit(db, f"call:{tag}:long", "long_call", "medium", c.ext, f"שיחה יוצאת ארוכה ({c.duration_s // 60} דקות) ממספר {ext}", {**base, "minutes": c.duration_s // 60}, now)
    if cfg["burst"]:
        win = now - timedelta(minutes=cfg["burst_minutes"])
        for ext, n in (await db.execute(select(PbxCall.ext, func.count()).where(PbxCall.direction == "out", PbxCall.source == "ami", PbxCall.started_at >= win, PbxCall.ext.is_not(None))
                                         .group_by(PbxCall.ext).having(func.count() >= cfg["burst_calls"]))).all():
            new += await _emit(db, f"burst:{ext}:{now.astimezone(TZ):%Y%m%d%H}", "burst", "high", ext, f"{n} שיחות יוצאות ב-{cfg['burst_minutes']} דקות ממספר {ext}", {"calls": n, "minutes": cfg["burst_minutes"]}, now)
    if cfg["channels"]:
        open_n = (await db.execute(select(func.count()).select_from(PbxCall).where(PbxCall.direction == "out", PbxCall.source == "ami", PbxCall.state != "ended", PbxCall.started_at >= now - timedelta(hours=4)))).scalar() or 0
        if open_n >= cfg["channels_open"]:
            new += await _emit(db, f"chan:{now.astimezone(TZ):%Y%m%d%H}", "channels", "medium", None, f"{open_n} שיחות יוצאות פתוחות בו-זמנית (מגבלת הקווים 8 לכל קו)", {"open": open_n}, now)
    return new


async def scan_registrations(db: AsyncSession, status: dict, cfg: dict, now: Optional[datetime] = None) -> int:
    """From one `status` answer: a desk-phone number registered from a new IP (high), a number registered with a new device family (medium), too many
    devices on a number (medium). The very first fill of the baseline is silent. The caller commits."""
    if not cfg["enabled"]:
        return 0
    now = now or datetime.now(timezone.utc)
    regs = [r for r in (status.get("registrations") or []) if str(r.get("ext") or "")]
    desk = {p for (p,) in (await db.execute(select(PbxPhone.ext))).all()}
    known: dict[str, set] = {}
    for ext, ip, agent in (await db.execute(select(PbxRegSeen.ext, PbxRegSeen.ip, PbxRegSeen.agent))).all():
        known.setdefault(ext, set()).add((ip, agent))
    silent = not known                                                                  # an empty baseline: learn, do not alert
    new = 0
    for r in regs:
        ext, contacts = str(r["ext"]), r.get("contacts") or []
        for ct in contacts:
            ip, fam = str(ct.get("ip") or "")[:64], agent_family(ct.get("user_agent"))
            if not ip:
                continue
            pair = (ip, fam)
            if pair in known.get(ext, set()):
                await db.execute(PbxRegSeen.__table__.update().where(PbxRegSeen.ext == ext, PbxRegSeen.ip == ip, PbxRegSeen.agent == fam).values(last_seen=now))
                continue
            before = set(known.get(ext, set()))
            await db.execute(insert(PbxRegSeen).values(ext=ext, ip=ip, agent=fam, first_seen=now, last_seen=now).on_conflict_do_nothing())
            known.setdefault(ext, set()).add(pair)
            if silent or not cfg["new_device"]:
                continue
            new_ip = ip not in {i for i, _ in before}
            new_fam = fam not in {f for _, f in before}
            digest = hashlib.sha1(f"{ip}|{fam}".encode()).hexdigest()[:10]
            if ext in desk and new_ip:
                new += await _emit(db, f"dev:{ext}:{digest}", "new_device", "high", ext, f"טלפון שולחני {ext} נרשם מכתובת חדשה", {"ip": ip, "device": fam, "known_before": len(before)}, now)
            elif new_fam:
                new += await _emit(db, f"dev:{ext}:{digest}", "new_device", "medium", ext, f"מספר {ext} נרשם עם סוג מכשיר חדש", {"ip": ip, "device": fam, "known_before": len(before)}, now)
        if cfg["many_devices"] and len(contacts) > cfg["max_devices"]:
            new += await _emit(db, f"many:{ext}:{now.astimezone(TZ):%Y%m%d}", "many_devices", "medium", ext, f"{len(contacts)} מכשירים רשומים על מספר {ext}", {"devices": len(contacts), "max": cfg["max_devices"]}, now)
    return new


async def open_events(db: AsyncSession, days: int = 7) -> list[PbxSecurityEvent]:
    """Unacknowledged events of the last `days` days — what the bell shows."""
    return list((await db.execute(select(PbxSecurityEvent).where(PbxSecurityEvent.ack_at.is_(None), PbxSecurityEvent.created_at >= datetime.now(timezone.utc) - timedelta(days=days))
                                  .order_by(PbxSecurityEvent.created_at.desc()))).scalars().all())


def render_mail(events: list[PbxSecurityEvent], link: str) -> tuple[str, str]:
    import html
    sev = {"critical": "קריטי", "high": "גבוה", "medium": "בינוני"}
    top = max((SEV_RANK.get(e.severity, 0) for e in events), default=0)
    subject = f"[מרכזייה] התראת אבטחה{' קריטית' if top == 3 else ''}: {events[0].title}" + (f" (+{len(events) - 1})" if len(events) > 1 else "")
    rows = "".join(f"<li><b>{html.escape(sev.get(e.severity, e.severity))}</b> — {html.escape(e.title)}"
                   f"{' · ' + html.escape(str((e.detail or {}).get('number'))) if (e.detail or {}).get('number') else ''}</li>" for e in events[:30])
    body = (f"<div dir='rtl' style='font-family:Arial,sans-serif'><p>זוהו אירועי אבטחה חדשים במרכזייה:</p><ul>{rows}</ul>"
            f"<p>אם זה לא אתם — בדקו מיד את המרכזייה, והחליפו סיסמה למספר הרלוונטי.</p><p><a href='{html.escape(link)}'>פתיחה בפורטל</a></p></div>")
    return subject, body


async def mail_new(db: AsyncSession, cfg: dict, link: str) -> dict:
    """One e-mail for the serious (critical / high) events not mailed yet — through the system SMTP. Without recipients nothing is sent and the events stay
    unmailed (they are in the bell either way). A failed send is retried by the next tick."""
    if not cfg["emails"]:
        return {"sent": 0, "reason": "no recipients"}
    rows = list((await db.execute(select(PbxSecurityEvent).where(PbxSecurityEvent.mailed_at.is_(None), PbxSecurityEvent.severity.in_(("critical", "high")),
                                                                  PbxSecurityEvent.kind.not_in(DIGEST_KINDS), PbxSecurityEvent.created_at >= datetime.now(timezone.utc) - timedelta(hours=6)).order_by(PbxSecurityEvent.created_at))).scalars().all())
    if not rows:
        return {"sent": 0}
    from app.services.domain_email_service import SmtpNotConfigured, resolve_any_smtp, send_html
    subject, body = render_mail(rows, link)
    try:
        ok, err = await send_html(await resolve_any_smtp(db), cfg["emails"], subject, body)
    except SmtpNotConfigured as e:
        ok, err = False, str(e)
    if ok:
        now = datetime.now(timezone.utc)
        for e in rows:
            e.mailed_at = now
    else:
        log.warning("PBX security mail not sent: %s", err)
    return {"sent": len(rows) if ok else 0, "error": None if ok else err}


async def settle_noise(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Open «new port» events of ports that are not services (`noise_port` — the RTP ports every call opened before 2.38.2) are marked checked by the
    portal itself; they stay in the history."""
    now = now or datetime.now(timezone.utc)
    rows = (await db.execute(select(PbxSecurityEvent).where(PbxSecurityEvent.kind == "new_port", PbxSecurityEvent.ack_at.is_(None)))).scalars().all()
    n = 0
    for e in rows:
        proto, _, port = str((e.detail or {}).get("port") or "").partition("/")
        if noise_port(proto, port):
            e.ack_at, e.ack_by = now, "הפורטל (פורט שמע / זמני)"
            n += 1
    return n


def render_ports_mail(fw_off: bool, ports: int, new_ports: int, link: str) -> tuple[str, str]:
    """The daily e-mail about ports — no list (the tab has it): either «the firewall is off» or «N new ports opened»."""
    import html
    if fw_off:
        subject = "[מרכזייה] חומת האש של המרכזייה כבויה — הפורטים שלה פתוחים"
        text = (f"חומת האש של המרכזייה כבויה (מדיניות INPUT: ACCEPT, חומת האש של FreePBX לא פועלת), ולכן כל {ports} הפורטים שהמרכזייה מאזינה להם פתוחים "
                "לכל מי שמגיע אליה דרך ה-FortiGate. כל עוד חומת האש כבויה הפורטים לא מפורטים במייל — מה שמגן כרגע הוא ה-FortiGate ו-fail2ban.")
        if new_ports:
            text += f" מאז הבדיקה האחרונה נוספו {new_ports} פורטים חדשים."
    else:
        subject = f"[מרכזייה] נפתחו פורטים חדשים במרכזייה ({new_ports})"
        text = f"במרכזייה נפתחו {new_ports} פורטים חדשים שלא היו פתוחים קודם. אם זה לא שינוי מתוכנן — בדקו מיד."
    body = (f"<div dir='rtl' style='font-family:Arial,sans-serif'><p>{html.escape(text)}</p>"
            f"<p>הפרטים — בפורטל: «טלפוניה» ← «אבטחה». <a href='{html.escape(link)}'>פתיחה בפורטל</a></p>"
            "<p style='color:#888;font-size:12px'>מייל זה נשלח לכל היותר פעם ביום.</p></div>")
    return subject, body


async def ports_digest(db: AsyncSession, cfg: dict, state: dict, link: str, now: Optional[datetime] = None) -> Optional[str]:
    """At most one e-mail a day about ports (owner 2026-11-19), from the start of the working day: while the PBX firewall is off, or while «new port»
    events wait for a person. Returns the day it was sent (the caller keeps it in `security_state.ports_mail`), or None. A failed send is retried by
    the next tick."""
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(TZ)
    day = f"{local:%Y%m%d}"
    if not cfg["enabled"] or not cfg["emails"] or state.get("ports_mail") == day or f"{local:%H:%M}" < cfg["start"]:
        return None
    fw_off = firewall_off(state.get("firewall"))
    new_ports = (await db.execute(select(func.count()).select_from(PbxSecurityEvent).where(PbxSecurityEvent.kind == "new_port", PbxSecurityEvent.ack_at.is_(None)))).scalar() or 0
    if not fw_off and not (cfg["new_port"] and new_ports):
        return None
    from app.services.domain_email_service import SmtpNotConfigured, resolve_any_smtp, send_html
    subject, body = render_ports_mail(fw_off, len(state.get("ports") or []), new_ports, link)
    try:
        ok, err = await send_html(await resolve_any_smtp(db), cfg["emails"], subject, body)
    except SmtpNotConfigured as e:
        ok, err = False, str(e)
    if not ok:
        log.warning("PBX ports mail not sent: %s", err)
        return None
    now_mailed = datetime.now(timezone.utc)
    for e in (await db.execute(select(PbxSecurityEvent).where(PbxSecurityEvent.kind == "new_port", PbxSecurityEvent.mailed_at.is_(None)))).scalars().all():
        e.mailed_at = now_mailed
    return day


async def purge(db: AsyncSession) -> int:
    from sqlalchemy import delete
    cutoff = datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)
    return (await db.execute(delete(PbxSecurityEvent).where(PbxSecurityEvent.created_at < cutoff))).rowcount or 0


# why the minute check of the protection state did not run, when it is a person's choice (not a fault for the bell) — tasks/pbx_tasks._bans
CHECK_CHOSEN = ("מודול הטלפוניה כבוי", "החיבור לשרת הטלפוניה לא הוגדר או כבוי", "מצב הדגמה", "מעקב האבטחה כבוי")
BAN_MEDIUM = ("asterisk-iptables", "ale-prov-auth")
DRIFT = {"ampusers": ("critical", "רשימת מנהלי FreePBX או ההרשאות שלהם"), "outbound_routes": ("high", "ניתובי השיחות היוצאות"), "trunks": ("high", "הקווים (טראנקים)"),
         "pinsets": ("high", "קודי ה-PIN (מספרם או הגדרתם)"), "sshd": ("high", "הגדרות SSH"), "fail2ban": ("high", "הגדרות fail2ban"),
         "pjsip_settings": ("medium", "הגדרות SIP כלליות"), "extensions": ("medium", "המספרים הפנימיים והגדרותיהם")}


def _local(bind: str) -> bool:
    return bind.startswith("127.") or bind in ("::1", "[::1]")


RTP_UDP = (10000, 20000)             # the PBX's RTP range (PBX_REPORT_2026-11-02 §8.1): Asterisk opens one of these for every call
EPHEMERAL_UDP = (32768, 60999)       # Linux's ephemeral range: unconnected UDP client sockets (DNS lookups and the like), not services
DIGEST_KINDS = ("new_port",)         # kinds e-mailed once a day in a summary (ports_digest), never one by one (mail_new)


def noise_port(proto: str, port) -> bool:
    """A UDP port that `ss -lu` lists but that is not a service someone opened: Asterisk's RTP media ports and ephemeral client sockets.
    TCP is always a real listener."""
    try:
        n = int(port)
    except (TypeError, ValueError):
        return False
    return str(proto).startswith("udp") and (RTP_UDP[0] <= n <= RTP_UDP[1] or EPHEMERAL_UDP[0] <= n <= EPHEMERAL_UDP[1])


def firewall_off(fw) -> bool:
    """The PBX firewall summary (`summarize_status`.firewall, helper v8) says nothing filters INPUT: policy ACCEPT and the FreePBX firewall not running."""
    return isinstance(fw, dict) and str(fw.get("input_policy") or "").upper() == "ACCEPT" and not (fw.get("freepbx") or {}).get("running")


def summarize_status(data: dict) -> dict:
    """What is kept as the baseline of a `security.status` answer: listening ports, hashes, admins, the SSH posture."""
    ports = sorted({f"{p.get('proto')}/{p.get('port')}" for p in (data.get("ports") or [])
                    if isinstance(p, dict) and not _local(str(p.get("bind") or "")) and not noise_port(p.get("proto"), p.get("port"))})
    ssh = data.get("ssh") if isinstance(data.get("ssh"), dict) else {}
    f2b = data.get("fail2ban") if isinstance(data.get("fail2ban"), dict) else {}
    f2b_keep = {"jails": [{k: j.get(k) for k in ("name", "enabled", "currently_banned", "total_banned", "bantime_s", "findtime_s", "maxretry")} for j in (f2b.get("jails") or [])[:50] if isinstance(j, dict)],
                "bans": [{k: b.get(k) for k in ("jail", "ip", "since")} for b in (f2b.get("bans") or [])[:100] if isinstance(b, dict)], "ignoreip": [str(i) for i in (f2b.get("ignoreip") or [])[:50]],
                "running": f2b.get("running")}
    fw = data.get("firewall") if isinstance(data.get("firewall"), dict) else None          # helper v8: the PBX firewall (read only)
    fw_keep = None if fw is None else {"input_policy": str(fw.get("input_policy") or ""), "input_policy6": str(fw.get("input_policy6") or ""),
                                       "freepbx": {k: (fw.get("freepbx") or {}).get(k) for k in ("installed", "enabled", "running")},
                                       "blocked": len(fw.get("blocked") or [])}
    return {"fail2ban": f2b_keep, "firewall": fw_keep, "ports": ports, "hash": {str(k): str(v) for k, v in (data.get("config_hash") or {}).items()}, "admins": sorted(str(a) for a in (data.get("admins") or [])),
            "password_auth": str(ssh.get("password_auth") or "")}


def blocked(data: dict) -> list[dict]:
    """Every banned address of a `security.status` answer: fail2ban's bans, and the PBX firewall's blocked list when the helper reports one
    (`firewall.blocked`: [{ip, source, since}] — asked of the PBX agent 2026-11-18; until then only fail2ban)."""
    f2b = data.get("fail2ban") if isinstance(data.get("fail2ban"), dict) else {}
    out = [{"jail": str(b.get("jail") or ""), "ip": str(b.get("ip") or ""), "since": b.get("since")} for b in (f2b.get("bans") or [])[:200] if isinstance(b, dict)]
    fw = data.get("firewall") if isinstance(data.get("firewall"), dict) else {}
    out += [{"jail": "firewall" + (f":{b.get('source')}" if b.get("source") else ""), "ip": str(b.get("ip") or ""), "since": b.get("since")}
            for b in (fw.get("blocked") or [])[:200] if isinstance(b, dict)]
    return [b for b in out if b["ip"]]


async def scan_status(db: AsyncSession, data: dict, cfg: dict, state: dict, now: Optional[datetime] = None, ours: Optional[dict] = None) -> tuple[int, dict]:
    """Compares one `security.status` answer with the last baseline. Returns (new events, the new baseline). The first fill (empty `state`) is silent
    except for bans and a stopped fail2ban, which are facts of now. The caller commits and stores the baseline."""
    now = now or datetime.now(timezone.utc)
    if not cfg["enabled"]:
        return 0, state
    cur, new = summarize_status(data), 0
    first = not (state.get("hash") or state.get("ports") or state.get("admins"))               # a baseline that only holds the lockdown flag is still empty
    day = f"{now.astimezone(TZ):%Y%m%d}"
    f2b = data.get("fail2ban") if isinstance(data.get("fail2ban"), dict) else {}
    if f2b.get("running") is False:
        new += await _emit(db, f"f2b-down:{day}", "protection", "critical", None, "fail2ban לא פועל במרכזייה", {}, now)
    from app.services.pbx.devices import ip_kind
    our_bans = []
    for b in blocked(data):
        jail, ip = b["jail"], b["ip"]
        mine = ip_kind(ip, ours or {}) if cfg["our_bans"] else {"kind": ""}
        if mine["kind"] == "ours":
            our_bans.append({**b, "label": mine["label"]})
            who = "חומת האש של המרכזייה" if jail.startswith("firewall") else "fail2ban"
            new += await _emit(db, f"ourban:{jail}:{ip}:{b['since'] or day}", "our_ban", "critical", None,
                               f"{who} חסם כתובת שלנו: {ip} ({mine['label']}) — המכשירים משם לא יכולים להתקשר", {"ip": ip, "jail": jail, "since": b["since"],
                                                                                                                  "label": mine["label"]}, now)
        elif cfg["bans"] and not jail.startswith("firewall"):
            sev = "medium" if jail in BAN_MEDIUM else "high"
            new += await _emit(db, f"ban:{jail}:{ip}:{b['since'] or day}", "ban", sev, None, f"fail2ban חסם את הכתובת {ip} ({jail})", {"ip": ip, "jail": jail, "since": b["since"]}, now)
    cur["our_bans"] = our_bans                                                     # the bell shows them while they last
    if not first:
        if cfg["new_port"]:
            for p in sorted(set(cur["ports"]) - set(state.get("ports") or [])):
                proc = next((str(x.get("process") or "") for x in (data.get("ports") or []) if f"{x.get('proto')}/{x.get('port')}" == p), "")
                new += await _emit(db, f"port:{p}", "new_port", "high", None, f"פורט חדש פתוח במרכזייה: {p}" + (f" ({proc})" if proc else ""), {"port": p, "process": proc}, now)
        if cfg["config_drift"]:
            old = state.get("hash") or {}
            for name, h in sorted(cur["hash"].items()):
                if name in old and old[name] != h:
                    sev, label = DRIFT.get(name, ("medium", name))
                    new += await _emit(db, f"drift:{name}:{h[:10]}", "config_drift", sev, None, f"השתנו {label} במרכזייה", {"part": name}, now)
        if cfg["new_admin"]:
            for a in sorted(set(cur["admins"]) - set(state.get("admins") or [])):
                new += await _emit(db, f"admin:{a}", "new_admin", "critical", None, f"נוסף מנהל חדש ב-FreePBX: {a}", {"admin": a}, now)
            if cur["password_auth"] == "yes" and state.get("password_auth") != "yes":
                new += await _emit(db, f"ssh:pw:{day}", "new_admin", "high", None, "כניסת SSH בסיסמה נפתחה לכל הכתובות", {"password_auth": "yes"}, now)
    return new, cur
