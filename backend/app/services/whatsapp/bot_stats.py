"""
The two WhatsApp bots («WhatsApp → Priority» and «בוט טכנאים») — counters, messaging limits and the files kept
(owner 2026-10-17).

- `counts`: messages the bot sent (wa_events / wr_events, direction «out», delivered to the provider) — the last 24 hours,
  today, 7 / 30 days, all; the failed ones of 24 h; the business-initiated ones (templates) and the distinct people they went
  to in 24 h — that is what Meta's limit counts.
- limits: Meta's own data of the phone number (`MetaProvider.account_info`, read only, a person's button — stored in
  `<settings>.meta_info`): `messaging_limit_tier` = how many different people the number may start conversations with in a
  rolling 24 hours, quality, throughput. Where Meta does not tell (Green-API, the simulator) or a person wants another
  number: `<settings>.limits` typed by hand (daily people / daily messages / monthly messages). `limits_view` = the limit
  in force and how much of it is used.
- files: every attachment is kept with its content (both bots, since 2026-10-17); «ניקוי קבצים» removes the content of the
  files received before a date — the rows (name, size, status) and the whole conversation stay.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

TZ = ZoneInfo("Asia/Jerusalem")
TIERS = {"TIER_50": 50, "TIER_250": 250, "TIER_1K": 1000, "TIER_2K": 2000, "TIER_10K": 10000, "TIER_100K": 100000, "TIER_UNLIMITED": None}
TIER_HE = {"TIER_50": "50 אנשים ביממה", "TIER_250": "250 אנשים ביממה", "TIER_1K": "1,000 אנשים ביממה", "TIER_2K": "2,000 אנשים ביממה",
           "TIER_10K": "10,000 אנשים ביממה", "TIER_100K": "100,000 אנשים ביממה", "TIER_UNLIMITED": "ללא הגבלה"}
QUALITY_HE = {"GREEN": "גבוהה", "YELLOW": "בינונית", "RED": "נמוכה", "UNKNOWN": "לא ידועה"}


def normalize_limits(raw) -> dict:
    r = raw if isinstance(raw, dict) else {}

    def n(k):
        try:
            v = int(r.get(k) or 0)
        except (TypeError, ValueError):
            v = 0
        return max(0, min(v, 10_000_000)) or None
    return {"daily_people": n("daily_people"), "daily_messages": n("daily_messages"), "monthly_messages": n("monthly_messages"),
            "note": str(r.get("note") or "")[:300]}


async def counts(db: AsyncSession, event_model, sim_filter=None) -> dict:
    """Messages the bot sent. `sim_filter`: a condition that leaves out the simulator's conversations."""
    E = event_model
    now = datetime.now(timezone.utc)
    today = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    month = datetime.now(TZ).replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    base = [E.direction == "out", E.ok.is_(True)]
    if sim_filter is not None:
        base.append(sim_filter)

    async def n(*cond):
        return (await db.execute(select(func.count()).select_from(E).where(*base, *cond))).scalar() or 0
    day = now - timedelta(hours=24)
    out = {"h24": await n(E.created_at >= day), "today": await n(E.created_at >= today), "d7": await n(E.created_at >= now - timedelta(days=7)),
           "d30": await n(E.created_at >= now - timedelta(days=30)), "month": await n(E.created_at >= month), "total": await n()}
    out["failed_24h"] = (await db.execute(select(func.count()).select_from(E).where(
        E.direction.in_(("out", "error")), E.ok.is_(False), E.created_at >= day, *( [sim_filter] if sim_filter is not None else [])))).scalar() or 0
    tpl = [*base, E.created_at >= day, E.kind.like("template%")]
    out["templates_24h"] = (await db.execute(select(func.count()).select_from(E).where(*tpl))).scalar() or 0
    out["template_people_24h"] = (await db.execute(select(func.count(func.distinct(E.phone))).where(*tpl))).scalar() or 0
    out["people_24h"] = (await db.execute(select(func.count(func.distinct(E.phone))).where(*base, E.created_at >= day))).scalar() or 0
    return out


def limits_view(provider: str, meta_info: dict, manual: dict, c: dict) -> dict:
    """The limits in force and their use: Meta's tier (if read) for the people a day, else the typed one; the typed
    message limits always (Meta has none per message — the throughput is per second)."""
    m = normalize_limits(manual)
    tier = (meta_info or {}).get("messaging_limit_tier")
    out = {"provider": provider, "meta": None, "rows": []}
    if meta_info and meta_info.get("at"):
        out["meta"] = {"tier": tier, "tier_he": TIER_HE.get(tier, tier), "quality": meta_info.get("quality_rating"),
                       "quality_he": QUALITY_HE.get(meta_info.get("quality_rating") or "", meta_info.get("quality_rating")),
                       "throughput": (meta_info.get("throughput") or {}).get("level") if isinstance(meta_info.get("throughput"), dict) else meta_info.get("throughput"),
                       "name_status": meta_info.get("name_status"), "verified_name": meta_info.get("verified_name"),
                       "display_phone": meta_info.get("display_phone_number"), "at": meta_info.get("at"), "error": meta_info.get("error")}
    people_limit = TIERS.get(tier) if tier in TIERS else m["daily_people"]
    source = "meta" if tier in TIERS else ("manual" if m["daily_people"] else None)

    def row(key, label, used, limit, src, hint):
        pct = round(100 * used / limit, 1) if limit else None
        out["rows"].append({"key": key, "label": label, "used": used, "limit": limit, "pct": pct, "source": src, "hint": hint})
    if source or tier == "TIER_UNLIMITED":
        row("daily_people", "אנשים שהבוט פנה אליהם ראשון (24 שעות)", c.get("template_people_24h", 0), people_limit,
            "meta" if tier in TIERS else "manual",
            "Meta סופרת אנשים שונים שהעסק פתח איתם שיחה (תבנית) ב-24 השעות האחרונות; תשובות ללקוח שכתב קודם לא נספרות")
    if m["daily_messages"]:
        row("daily_messages", "הודעות שנשלחו (24 שעות)", c.get("h24", 0), m["daily_messages"], "manual", "מגבלה שהוגדרה ידנית")
    if m["monthly_messages"]:
        row("monthly_messages", "הודעות שנשלחו החודש", c.get("month", 0), m["monthly_messages"], "manual", "מגבלה שהוגדרה ידנית (למשל מנוי Green-API)")
    out["manual"] = m
    return out


async def files_usage(db: AsyncSession, file_model) -> dict:
    F = file_model
    total = (await db.execute(select(func.count()).select_from(F))).scalar() or 0
    kept, size = (await db.execute(select(func.count(), func.coalesce(func.sum(func.octet_length(F.data)), 0)).where(F.data.isnot(None)))).one()
    oldest = (await db.execute(select(func.min(F.created_at)).where(F.data.isnot(None)))).scalar()
    return {"files": total, "with_content": kept, "bytes": int(size or 0), "oldest": oldest.isoformat() if oldest else None}


async def purge_before(db: AsyncSession, file_model, before: datetime) -> dict:
    """The content of the files received before `before` goes; the rows and the conversations stay."""
    F = file_model
    n, size = (await db.execute(select(func.count(), func.coalesce(func.sum(func.octet_length(F.data)), 0))
                                .where(F.data.isnot(None), F.created_at < before))).one()
    await db.execute(update(F).where(F.data.isnot(None), F.created_at < before).values(data=None))
    return {"files": int(n or 0), "bytes": int(size or 0)}


async def refresh_meta(snap: dict) -> dict:
    """Reads the phone number's data from Meta (one GET). Raises ProviderError with Meta's message."""
    import asyncio
    from app.services.whatsapp.providers import MetaProvider
    p = MetaProvider(snap.get("meta_phone_number_id") or "", snap.get("meta_access_token") or "", snap.get("meta_api_version") or "v21.0")
    try:
        info = await asyncio.to_thread(p.account_info)
    finally:
        p.close()
    return {**info, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def parse_before(value: str) -> Optional[datetime]:
    """«YYYY-MM-DD» = the files received before that day (Israel time)."""
    try:
        d = datetime.strptime(value[:10], "%Y-%m-%d")
    except (TypeError, ValueError):
        return None
    return d.replace(tzinfo=TZ).astimezone(timezone.utc)
