"""
Why a FortiGate «לא מדווח» (owner 2026-10-22: two FortiGates were silent for a day after their token changed, and the
card only said «לא מדווח»). Everything comes from our own copy — the device, its connection (fw_links / fw_sources),
what arrived (fw_pushes) and what was refused (fw_push_rejects); nothing is asked from the FortiGate.

explain() → {"online", "connection", "rejects", "reasons": [{"level": error|warning|info|success, "title", "text"}], …}
"""
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.firewall import FwDevice, FwLink, FwPush, FwPushReject, FwSource

IL = ZoneInfo("Asia/Jerusalem")


def _iso(v):
    return v.isoformat() if v else None


def _when(v: Optional[datetime]) -> str:
    return v.astimezone(IL).strftime("%d.%m.%Y %H:%M") if v else "—"


def _host(url: Optional[str]) -> str:
    return (url or "").split("://", 1)[-1].split("/", 1)[0].lower()


async def connection_of(db: AsyncSession, d: FwDevice) -> tuple[Optional[FwSource], Optional[FwLink]]:
    """The token the FortiGate pushes with: its own fw_links row, else the company's first connection."""
    link = (await db.execute(select(FwLink).where(FwLink.device_id == d.id))).scalars().first()
    return await db.get(FwSource, d.company_id), link


async def explain(db: AsyncSession, d: FwDevice, online: bool, online_hours: int, module_on: bool, base_url: Optional[str]) -> dict:
    src, link = await connection_of(db, d)
    conn = link or src
    token_set = bool(conn and conn.token_hash and (link is None or link.enabled) and (src is None or src.enabled))
    last_ok = max((t for t in (d.last_status_at, d.last_config_at, d.last_event_at) if t), default=None)
    ips = {x for x in (d.last_ip, conn.last_ip if conn else None) if x}
    q = select(FwPushReject).where(or_(FwPushReject.serial == d.serial,
                                       FwPushReject.serial.is_(None) & FwPushReject.ip.in_(ips or {"-"})))
    if last_ok:
        q = q.where(FwPushReject.last_at > last_ok)
    rejects = (await db.execute(q.order_by(FwPushReject.last_at.desc()))).scalars().all()
    since = last_ok or d.first_seen
    bad_pushes = (await db.execute(select(FwPush).where(FwPush.company_id == d.company_id, FwPush.ok.is_(False),
                                                         or_(FwPush.device_id == d.id, FwPush.device_id.is_(None)),
                                                         FwPush.received_at > since).order_by(FwPush.id.desc()).limit(5))).scalars().all()
    replaced = bool(conn and conn.token_created_at and last_ok and conn.token_created_at > last_ok)
    who = f"{_when(conn.token_created_at)}{' ע״י ' + conn.token_created_by if conn and conn.token_created_by else ''}" if conn else ""
    name = d.hostname or d.serial
    reasons: list[dict] = []

    def add(level, title, text):
        reasons.append({"level": level, "title": title, "text": text})

    if not module_on:
        add("error", "מודול הפיירוולים כבוי", "כל עוד המודול כבוי («ניהול» ← «מודולים ואינטגרציות»), הפורטל דוחה כל דיווח של FortiGate.")
    if not token_set:
        add("error", "לחיבור הזה אין טוקן פעיל",
            "הטוקן בוטל או נמחק, ולכן הפורטל דוחה את הדיווחים. «טוקן» ← «טוקן והגדרות חדשים», ואז מדביקים את הבלוק החדש ב-FortiGate.")
    for r in rejects:
        if r.reason == "bad_token":
            sent = f" (נשלח טוקן שמתחיל ב-«{r.token_hint}…»" + (f", הנוכחי מתחיל ב-«{conn.token_hint}…»)" if conn and conn.token_hint else ")") if r.token_hint else ""
            add("error", "ה-FortiGate שולח עם טוקן ישן או לא נכון",
                f"{r.count} דיווחים נדחו מאז {_when(r.first_at)}, האחרון ב-{_when(r.last_at)} מ-{r.ip or '—'}{sent}. "
                + (f"הטוקן של החיבור הוחלף ב-{who} — " if replaced else "")
                + f"צריך להדביק ב-{name} את הבלוק עם הטוקן הנוכחי. הבלוק מוצג רק פעם אחת, ולכן אם הוא לא נשמר: «טוקן» ← «טוקן והגדרות חדשים», "
                  "קודם בלוק ההסרה ואחר כך הבלוק החדש.")
        elif r.reason == "other_company":
            other = await db.get(Company, r.company_id) if r.company_id else None
            add("error", "ה-FortiGate שולח עם טוקן של חברה אחרת",
                f"{r.count} דיווחים נדחו, האחרון ב-{_when(r.last_at)} מ-{r.ip or '—'}: הטוקן שייך ל«{other.name if other else 'חברה אחרת'}», "
                f"והפיירוול הזה רשום כאן. מדביקים ב-{name} את הבלוק של החברה הזו, או מסירים אותו מהפורטל אם עבר ללקוח אחר.")
    if replaced and not any(r.reason == "bad_token" for r in rejects) and token_set:
        add("warning", "הטוקן הוחלף אחרי הדיווח האחרון",
            f"טוקן חדש נוצר ב-{who}, והדיווח האחרון מהפיירוול היה ב-{_when(last_ok)}. כנראה ב-{name} עדיין הבלוק עם הטוקן הקודם — "
            "מדביקים בו את הבלוק החדש. (דיווחים שנדחו נרשמים מגרסה 2.24.0; לפני כן הפורטל לא שמר אותם.)")
    for p in (bad_pushes[:2] if not online else []):
        add("warning", "דיווח הגיע אבל לא נקלט", f"{_when(p.received_at)} ({p.kind}, מ-{p.ip or '—'}): {p.result}")
    if (d.last_event_at or d.last_config_at) and d.last_status_at and not online and \
            max(t for t in (d.last_event_at, d.last_config_at) if t) > d.last_status_at + timedelta(hours=online_hours):
        add("warning", "מגיעים רק אירועים או גיבויים, בלי הדיווח היומי",
            "ה-Stitch היומי (cloudapps-daily) כנראה נמחק או נכשל ב-FortiGate. מריצים בו את פקודת הבדיקה, ואם צריך מדביקים את הבלוק מחדש.")
    portal = _host(base_url)
    sent_to = (src.portal_host or "").lower() if src else ""
    if not online and sent_to and portal and sent_to.split(":")[0] != portal.split(":")[0]:     # Host may be an IP / NAT name: only a hint
        add("info", "כתובת הפורטל שונה מזו שה-FortiGate שלח אליה",
            f"ה-FortiGate שלח לאחרונה אל {sent_to}, והכתובת של הפורטל לחיבורים חיצוניים היא {portal}. "
            "אם הכתובת הישנה כבר לא פעילה, צריך בלוק חדש.")
    if not online and not reasons:
        add("info", "שום דיווח לא הגיע מאז " + _when(last_ok),
            f"הפורטל לא קיבל מ-{name} בקשה — גם לא נדחתה. בודקים: (1) שה-FortiGate מגיע ב-HTTPS אל {portal or 'כתובת הפורטל'} "
            "(DNS, ניתוב, חסימה ביציאה); (2) שכתובת ה-IP של הלקוח"
            + (f" ({', '.join(sorted(ips))})" if ips else "")
            + " נמצאת בקבוצה Clients IP Address for portal בחומת האש של האחסון; (3) שה-FortiGate דלוק ושה-Automation Stitch קיים — "
              "מריצים בו «diagnose automation test cloudapps-daily» ובודקים ב«מה הגיע».")
    if online and not reasons:
        add("success", "מדווח כרגיל", f"הדיווח האחרון: {_when(last_ok)}.")
    return {
        "online": online, "online_hours": online_hours, "last_status_at": _iso(d.last_status_at), "last_config_at": _iso(d.last_config_at),
        "last_event_at": _iso(d.last_event_at), "last_ip": d.last_ip, "portal": portal or None, "sent_to": sent_to or None,
        "connection": {"kind": "link" if link else "main", "id": link.id if link else None, "label": link.label if link else None,
                       "token_set": token_set, "token_hint": conn.token_hint if conn else None,
                       "token_created_at": _iso(conn.token_created_at) if conn else None, "token_created_by": conn.token_created_by if conn else None,
                       "last_push_at": _iso(conn.last_push_at) if conn else None, "last_ip": conn.last_ip if conn else None},
        "rejects": [{"reason": r.reason, "count": r.count, "first_at": _iso(r.first_at), "last_at": _iso(r.last_at), "ip": r.ip,
                     "token_hint": r.token_hint, "kind": r.kind} for r in rejects],
        "reasons": reasons,
    }


async def cleanup(db: AsyncSession, days: int = 30) -> int:
    from sqlalchemy import delete
    res = await db.execute(delete(FwPushReject).where(FwPushReject.last_at < datetime.now(timezone.utc) - timedelta(days=days)))
    return res.rowcount or 0
