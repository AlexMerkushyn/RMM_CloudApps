"""
«בריאות הסנכרון» (CONCEPT.md §14, stage 3d) — is the copy of Priority fresh and are the writes getting through? Computed only
from our own state (svc_settings, svc_tickets, svc_outbox, the Redis call counters, the task lock) — never a call to Priority.
Every check: key, label, level (ok / info / warn / error), text. The overall level is the worst one.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcOutbox, SvcTicket
from app.services.service_calls import history
from app.services.service_calls import settings as cfg
from app.services.service_calls import sync

RANK = {"ok": 0, "info": 1, "warn": 2, "error": 3}


def calls_by_day(days: int = 7, now: Optional[datetime] = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    out = []
    try:
        import redis
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2, decode_responses=True)
        for i in range(days - 1, -1, -1):
            d = (now - timedelta(days=i)).strftime("%Y%m%d")
            h = r.hgetall("prio:api:" + d)
            ops = {k: int(v) for k, v in h.items() if k.startswith("svc_")}
            out.append({"day": f"{d[:4]}-{d[4:6]}-{d[6:]}", "calls": sum(ops.values()), "ops": ops})
    except Exception:
        return []
    return out


def _ago(d: Optional[datetime], now: datetime) -> str:
    if not d:
        return "אף פעם"
    m = int((now - d).total_seconds() // 60)
    return "עכשיו" if m < 1 else f"לפני {m} דק׳" if m < 120 else f"לפני {m // 60} שעות" if m < 48 * 60 else f"לפני {m // 1440} ימים"


async def report(db: AsyncSession, connection: dict, running: bool, now: Optional[datetime] = None) -> dict:
    now = now or datetime.now(timezone.utc)
    row = await sync.get_or_create(db)
    checks: list[dict] = []

    def add(key: str, label: str, level: str, text: str) -> None:
        checks.append({"key": key, "label": label, "level": level, "text": text})

    if not connection.get("configured"):
        add("connection", "חיבור ל-Priority", "error", "החיבור המשותף ל-Priority לא הוגדר")
    elif connection.get("mock"):
        add("connection", "חיבור ל-Priority", "warn", "החיבור במצב הדגמה (MOCK) — שום דבר לא נקרא")
    else:
        add("connection", "חיבור ל-Priority", "ok", "מוגדר")
    if not row.monitor_from:
        add("monitor", "מעקב מתאריך", "error", "לא נקבע — שום דבר לא נקרא מ-Priority")
    else:
        add("monitor", "מעקב מתאריך", "ok", row.monitor_from.strftime("%d/%m/%Y"))
    last = row.last_sync or {}
    expected = timedelta(seconds=cfg.interval_s(row, now) * 3 + 120)
    if not row.auto_sync:
        add("auto", "סנכרון אוטומטי", "warn", "כבוי — הקריאות מתעדכנות רק ב«סנכרון עכשיו»")
    if last.get("ok") is False:
        add("last", "הקריאה האחרונה", "error", f"נכשלה {_ago(sync._when(last.get('at')), now)}: {last.get('error') or ''}".strip())
    elif row.last_list_at and row.auto_sync and now - row.last_list_at > expected:
        add("last", "הקריאה האחרונה", "warn", f"הצליחה {_ago(row.last_list_at, now)} — יותר מהצפוי; ייתכן שהשירות לא רץ")
    else:
        add("last", "הקריאה האחרונה", "ok" if row.last_list_at else "info", f"הצליחה {_ago(row.last_list_at, now)}")
    full_late = row.last_full_at is None or now - row.last_full_at > timedelta(minutes=(row.full_minutes or 60) * 2 + 10)
    add("full", "רשימה מלאה", "warn" if (full_late and row.auto_sync and row.monitor_from) else "ok", f"{_ago(row.last_full_at, now)} (כל {row.full_minutes} דק׳)")
    if row.monitor_from:
        border = cfg.day_start(row.monitor_from)
        inside = or_(SvcTicket.started_at >= border, SvcTicket.prio_status_at >= border)
        stale = (await db.execute(select(func.count()).select_from(SvcTicket).where(
            SvcTicket.prio_active.is_(True), inside, SvcTicket.imported.is_(False),
            or_(SvcTicket.synced_at.is_(None), SvcTicket.synced_at < now - timedelta(minutes=(row.full_minutes or 60) * 3))))).scalar() or 0
        add("stale", "קריאות שלא רועננו", "warn" if stale else "ok", f"{stale} קריאות פתוחות לא נקראו יותר משלוש רשימות מלאות" if stale else "כל הקריאות הפתוחות רועננו")
        nobody = (await db.execute(select(func.count()).select_from(SvcTicket).where(SvcTicket.prio_active.is_(True), inside, SvcTicket.body_read_at.is_(None)))).scalar() or 0
        add("bodies", "טקסט הקריאות", "info" if nobody else "ok", f"ל-{nobody} קריאות פתוחות הטקסט עוד לא נקרא" if nobody else "נקרא לכל הקריאות הפתוחות")
    out_rows = dict((await db.execute(select(SvcOutbox.state, func.count()).group_by(SvcOutbox.state))).all())
    oldest = (await db.execute(select(func.min(SvcOutbox.created_at)).where(SvcOutbox.state == "pending"))).scalar()
    bad = (out_rows.get("failed", 0) or 0) + (out_rows.get("conflict", 0) or 0)
    pending = out_rows.get("pending", 0) or 0
    if bad:
        add("outbox_bad", "עדכונים ל-Priority שנכשלו", "error", f"{out_rows.get('failed', 0)} נכשלו, {out_rows.get('conflict', 0)} התנגשויות — בכרטיס הקריאה")
    if not row.writes_enabled:
        add("outbox", "כתיבה ל-Priority", "info", f"כבויה — {pending} עדכונים ממתינים בפורטל" if pending else "כבויה — הפעולות נשמרות בפורטל")
    elif pending and oldest and now - oldest > timedelta(minutes=15):
        add("outbox", "כתיבה ל-Priority", "warn", f"{pending} עדכונים ממתינים, הוותיק {_ago(oldest, now)}")
    else:
        add("outbox", "כתיבה ל-Priority", "ok", f"{pending} ממתינים" if pending else "אין עדכונים ממתינים")
    days = calls_by_day(7, now)
    today = days[-1]["calls"] if days else sync.calls_today()
    lim = row.daily_call_limit
    level = "warn" if lim and today >= lim * 0.9 else "ok"
    add("calls", "קריאות API היום", level, f"{today}" + (f" מתוך {lim}" if lim else " (ללא מגבלה)"))
    h = history.public(row)
    if h["state"] == "failed":
        add("history", "ייבוא היסטוריה", "error", f"נכשל: {h.get('error') or ''}")
    elif h["state"] in ("queued", "running"):
        wait = "" if row.auto_sync else " — ממתין: הסנכרון האוטומטי כבוי"
        add("history", "ייבוא היסטוריה", "warn" if wait else "info", f"{h['state_label']} — נקלטו {h.get('imported', 0)}{wait}")
    worst = max((c["level"] for c in checks), key=lambda x: RANK[x], default="ok")
    return {"level": worst, "checks": checks, "calls": days, "running": running, "history": h,
            "outbox": {k: v for k, v in out_rows.items()}, "at": now.isoformat()}
