"""
What needs a look in C-Data (owner 2026-10-22) — computed from our copy only, never a call to C-Data:
  renewal       an NCE term ends in N days (store.normalize alerts.renewal_days) — decide the quantity / renew or not
  refund        a subscription still inside its full-refund window (FullRefundEndDate) — the last days to undo a mistake
  provisioning  a subscription whose delivery failed
  credit        a customer used ≥ credit_percent of its credit limit
  protection    the price protection of a subscription ends in N days
  outside       a change in the account no portal operation explains (services/cdata/changes.py) — until a person marks it
                checked; e-mailed right after the read that found it (send_new(kinds={"outside"}) from tasks/cdata_tasks.py)
  unused        licences bought through C-Data and not assigned in the tenant (reconcile.unused_all) — the key holds the
                number, so a new count alerts again
The bell shows them (services/notifications.py, kind «cdata»); a daily e-mail sends what is new (cdata_alert_log — once).
"""
import html
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cdata import CdAlertLog, CdChange, CdCustomer, CdSubscription
from app.services.cdata import changes, reconcile, store

log = logging.getLogger(__name__)


async def recipients(db: AsyncSession) -> list[str]:
    row = await store.get_or_create(db)
    a = store.normalize(row.options)["alerts"]
    mails = [x.strip().lower() for x in a["recipients"].replace(";", ",").split(",") if "@" in x]
    if mails:
        return list(dict.fromkeys(mails))
    from app.services.user_groups import creator_emails
    return await creator_emails(db)


async def compute(db: AsyncSession, now=None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    row = await store.get_or_create(db)
    a = store.normalize(row.options)["alerts"]
    names = {c.account_id: c.name for c in (await db.execute(select(CdCustomer))).scalars()}
    subs = (await db.execute(select(CdSubscription).where(CdSubscription.removed_at.is_(None), CdSubscription.state == "Active"))).scalars().all()
    out = []
    horizon = max(a["renewal_days"] or [0])
    for s in subs:
        who = names.get(s.customer_id, "")
        monthly = s.commitment_months == 1 or (s.billing_type or "").endswith("P1M")
        if s.kind == "licence" and s.contract_end and horizon and now < s.contract_end <= now + timedelta(days=horizon) and (a["renewal_monthly"] or not monthly):
            days = (s.contract_end - now).days
            step = min((d for d in a["renewal_days"] if days <= d), default=horizon)
            out.append({"kind": "renewal", "key": f"renewal:{s.account_id}:{s.contract_end.date()}:{step}", "account_id": s.account_id,
                        "severity": "error" if days <= 7 else "warn", "title": f"מתחדש בעוד {days} ימים: {s.display_name}",
                        "text": f"{who} · {s.quantity or ''} רישיונות · {'יחודש' if (s.end_action or 'Renew') == 'Renew' else 'לא יחודש'} ב-{s.contract_end.date().isoformat()}"})
        if a["refund_window"] and s.full_refund_end and now < s.full_refund_end:
            out.append({"kind": "refund", "key": f"refund:{s.account_id}:{s.full_refund_end.date()}", "account_id": s.account_id, "severity": "warn",
                        "title": f"בחלון הביטול עם החזר: {s.display_name}",
                        "text": f"{who} · עד {s.full_refund_end.astimezone().strftime('%d/%m %H:%M')} אפשר עוד לבטל או להקטין עם החזר מלא"})
        if a["failed_provisioning"] and (s.provisioning or "").lower() not in ("", "completed", "none"):
            out.append({"kind": "provisioning", "key": f"prov:{s.account_id}:{s.provisioning}", "account_id": s.account_id, "severity": "error",
                        "title": f"האספקה לא הושלמה: {s.display_name}", "text": f"{who} · {s.provisioning}: {(s.error or '')[:160]}"})
        days_pp = a["price_protection_days"]
        if days_pp and s.price_protection_end and now < s.price_protection_end <= now + timedelta(days=days_pp) and \
                (not s.contract_end or s.price_protection_end < s.contract_end - timedelta(days=1)):
            out.append({"kind": "protection", "key": f"pp:{s.account_id}:{s.price_protection_end.date()}", "account_id": s.account_id, "severity": "warn",
                        "title": f"הגנת המחיר מסתיימת: {s.display_name}", "text": f"{who} · {s.price_protection_end.date().isoformat()}"})
    if a["credit_percent"]:
        for c in (await db.execute(select(CdCustomer).where(CdCustomer.removed_at.is_(None)))).scalars():
            cr = c.credit or {}
            lim, rem = cr.get("Limit"), cr.get("RemainingCreditLimit")
            if cr.get("HasCreditLimit") and lim and rem is not None and lim > 0 and (lim - rem) / lim * 100 >= a["credit_percent"]:
                out.append({"kind": "credit", "key": f"credit:{c.account_id}:{int((lim - rem) / lim * 10)}", "customer_id": c.account_id, "severity": "warn",
                            "title": f"מסגרת האשראי כמעט נוצלה: {c.name}", "text": f"נותרו {rem:,.0f} מתוך {lim:,.0f} {cr.get('Currency') or ''}"})
    if a["outside_changes"]:
        q = (select(CdChange).where(CdChange.source == "outside", CdChange.reviewed_at.is_(None), CdChange.at >= now - timedelta(days=30))
             .order_by(CdChange.id.desc()).limit(100))
        for ch in (await db.execute(q)).scalars():
            out.append({"kind": "outside", "key": f"outside:{ch.id}", "account_id": ch.account_id if ch.entity == "subscription" else None,
                        "customer_id": ch.customer_id, "change_id": ch.id, "severity": "error", "title": f"שינוי שלא נעשה מהפורטל: {ch.name}",
                        "text": f"{ch.customer_name or ''} · {changes.describe(ch)} · {ch.at.astimezone().strftime('%d/%m %H:%M')}"})
    if a["unused_licences"]:
        for r in (await reconcile.unused_all(db))["rows"]:
            hint = r["reduce"] or {}
            out.append({"kind": "unused", "key": f"unused:{r['customer_id']}:{r['sku_id']}:{r['licences']}", "account_id": hint.get("account_id"),
                        "customer_id": r["customer_id"], "severity": "warn", "title": f"{r['licences']} רישיונות פנויים: {r['name']}",
                        "text": f"{r['company'] or ''} · נקנו ולא מוקצים ב-Microsoft 365"
                                + (f" · {r['monthly']:,.2f} {r['currency'] or ''} בחודש" if r["monthly"] else "") + (f" · {hint['text']}" if hint.get("text") else "")})
    return out


async def send_new(db: AsyncSession, kinds: Optional[set] = None) -> dict:
    """the daily e-mail (every kind, while «מייל יומי» is on), or only `kinds` (the outside changes right after a read —
    their own switch alerts.outside_changes, compute() leaves them out when it is off)"""
    row = await store.get_or_create(db)
    if kinds is None and not store.normalize(row.options)["alerts"]["enabled"]:
        return {"skipped": "off"}
    items = [i for i in await compute(db) if kinds is None or i["kind"] in kinds]
    sent_keys = set((await db.execute(select(CdAlertLog.key).where(CdAlertLog.key.in_([i["key"] for i in items] or ["-"])))).scalars())
    fresh = [i for i in items if i["key"] not in sent_keys]
    to = await recipients(db)
    if not fresh or not to:
        return {"items": len(items), "new": len(fresh), "sent": False}
    from app.services.domain_email_service import SmtpNotConfigured, resolve_any_smtp, send_html
    e = html.escape
    rows = "".join(f'<tr><td style="padding:6px 10px;border-bottom:1px solid #eee"><b>{e(i["title"])}</b><br><span style="color:#555">{e(i["text"])}</span></td></tr>'
                   for i in fresh)
    outside = kinds == {"outside"}
    head = "C-Data — שינויים בחשבון שלא נעשו מהפורטל" if outside else "C-Data — מה דורש תשומת לב"
    note = ('<p>אם אף אחד מאיתנו לא עשה את השינוי באתר של C-Data — בדקו מי נכנס לחשבון, החליפו את הסיסמה ובדקו את המנוי. '
            'אחרי הבדיקה סמנו «נבדק» בלשונית «שינויים» במודול C-Data.</p>') if outside else ""
    body = (f'<div dir="rtl" style="font-family:Arial,sans-serif;font-size:14px"><h2 style="margin:0 0 8px">{head}</h2>{note}'
            f'<table style="border-collapse:collapse;width:100%;max-width:760px">{rows}</table>'
            '<p style="color:#888;font-size:12px">מהעותק של הפורטל (מודול C-Data ← הגדרות ← התראות).</p></div>')
    subject = f"C-Data: {len(fresh)} שינויים שלא נעשו מהפורטל" if outside else f"C-Data: {len(fresh)} פריטים לטיפול"
    try:
        ok, err = await send_html(await resolve_any_smtp(db), to, subject, body)
    except SmtpNotConfigured as ex:
        ok, err = False, str(ex)
    from app.services.cdata import activity
    await activity.record(db, category="system", action="מייל על שינויים שלא נעשו מהפורטל" if outside else "מייל התראות",
                          detail=f"{len(fresh)} פריטים ל-{len(to)} נמענים" + ("" if ok else f" — לא נשלח: {err}"), status=200 if ok else 502, commit=False)
    if ok:
        for i in fresh:
            db.add(CdAlertLog(key=i["key"][:255]))
    else:
        log.warning("cdata alerts mail: %s", err)
    await db.commit()
    return {"items": len(items), "new": len(fresh), "sent": ok}
