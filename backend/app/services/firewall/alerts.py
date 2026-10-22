"""
E-mail alerts of the firewalls (docs/FIREWALL.md «התראות»): checked by Celery every 10 minutes (tasks/firewall_tasks.py)
from the local copy only. Settings in fw_settings.alerts (`normalize`): recipients and a switch + threshold per kind.
fw_alert_log keeps what was sent (device / kind / item): an item goes once, or again after the kind's repeat period.
One e-mail per device, through the system SMTP. An «לא מדווח» item carries why (diagnose.explain — the same reasons as the
portal's window: a replaced / refused token, …; owner 2026-10-22) and the e-mail links to the company's firewall page.
"""
import html
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.firewall import FwAdvisory, FwAlertLog, FwDevice, FwEvent, FwFirmware, FwSettings, FwSource
from app.services.firewall import catalog, psirt

log = logging.getLogger(__name__)
ONLINE_HOURS = 26         # as routers/firewall.ONLINE_HOURS («מדווח» on the screens)

DEFAULTS = {
    "recipients": "",
    "offline": {"enabled": True, "hours": 30},          # no report for N hours
    "license": {"enabled": True, "days": 30},           # a FortiGuard contract ends within N days
    "vpn_down": {"enabled": True},                      # an IPsec tunnel is down in the last status
    "vulns": {"enabled": True, "min_cvss": 7.0},        # the firmware has advisories ≥ CVSS (exploited ones always)
    "backup": {"enabled": True, "days": 2},             # SFTP on, but no backup for N days
    "config_change": {"enabled": False},                # every configuration change
    "reboot": {"enabled": True},                        # reboot / HA failover events
    "checks_high": {"enabled": False},                  # a high finding in the configuration
    "firmware_update": {"enabled": True},               # a recommended FortiOS release (catalog.advise) newer than the device's
}
REPEAT = {"offline": 1, "license": 7, "vpn_down": 1, "vulns": 0, "backup": 2, "config_change": 0, "reboot": 0, "checks_high": 0, "firmware_update": 0}
LABEL = {"offline": "לא מדווח", "license": "רישיון מסתיים", "vpn_down": "מנהרת VPN למטה", "vulns": "קושחה פגיעה",
         "backup": "אין גיבוי", "config_change": "התצורה שונתה", "reboot": "אתחול / HA", "checks_high": "בעיית אבטחה בתצורה",
         "firmware_update": "עדכון קושחה"}


def normalize(saved) -> dict:
    out = {"recipients": str((saved or {}).get("recipients") or "")[:2000]}
    for k, d in DEFAULTS.items():
        if k == "recipients":
            continue
        v = {**d, **((saved or {}).get(k) or {})}
        v["enabled"] = bool(v.get("enabled"))
        for n in ("hours", "days"):
            if n in d:
                try:
                    v[n] = max(1, min(int(v[n]), 365 * 24))
                except (TypeError, ValueError):
                    v[n] = d[n]
        if "min_cvss" in d:
            try:
                v["min_cvss"] = max(0.0, min(float(v["min_cvss"]), 10.0))
            except (TypeError, ValueError):
                v["min_cvss"] = d["min_cvss"]
        out[k] = v
    return out


def _aware(d):
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def evaluate(d: FwDevice, cfg: dict, advisories: list, seen: list[str], sftp_on: bool, events: list, now: datetime,
             releases: dict | None = None) -> list[dict]:
    """[{kind, key, title, detail}] of one FortiGate. `releases` = {model code: FwFirmware}."""
    out = []
    row = (releases or {}).get(catalog.model_code(d.serial))
    if cfg["firmware_update"]["enabled"] and d.version and row and row.versions:
        a = catalog.advise(d.version, row.versions, advisories)
        r = a["recommended"]
        if a["update"] and r:
            out.append({"kind": "firmware_update", "key": f"fw:{d.version}>{r['version']}",
                        "title": f"מומלץ לעדכן FortiOS {d.version} ← {r['version']}" + (f" (build {r['build']})" if r.get("build") else ""),
                        "detail": f"{a['reason']} · לפני העדכון: לבדוק את מסלול השדרוג ואת ה-Release Notes (בפורטל, לשונית «עדכוני קושחה»)"})
    last = _aware(d.last_status_at or d.last_config_at)
    if cfg["offline"]["enabled"] and last and last < now - timedelta(hours=cfg["offline"]["hours"]):
        out.append({"kind": "offline", "key": f"offline:{last.date()}", "title": "הפיירוול לא דיווח",
                    "detail": f"דיווח אחרון: {last.astimezone().strftime('%d/%m/%Y %H:%M')}"})
    if cfg["license"]["enabled"]:
        seen_dates = set()
        for l in d.licenses or []:
            e = l.get("expires")
            if e and e not in seen_dates and datetime.fromisoformat(e).replace(tzinfo=timezone.utc) <= now + timedelta(days=cfg["license"]["days"]):
                seen_dates.add(e)
                left = (datetime.fromisoformat(e).replace(tzinfo=timezone.utc) - now).days
                out.append({"kind": "license", "key": f"license:{e}", "title": f"רישיון FortiGuard {'פג' if left < 0 else 'מסתיים'}: {l.get('name')}",
                            "detail": f"{datetime.fromisoformat(e).strftime('%d/%m/%Y')} — {'כבר פג' if left < 0 else f'בעוד {left} ימים'}"})
    if cfg["vpn_down"]["enabled"]:
        for t in d.vpn or []:
            if t.get("status") != "up":
                out.append({"kind": "vpn_down", "key": f"vpn:{t.get('name')}:{(d.last_status_at or now).date()}", "title": f"מנהרת VPN «{t.get('name')}» למטה",
                            "detail": f"צד שני {t.get('remote')} · {t.get('up')}/{t.get('selectors')} selectors"})
    if cfg["vulns"]["enabled"] and d.version:
        fw = psirt.firmware(d.version, advisories, seen)
        for v in fw["vulns"]:
            if v["exploited"] or (v["cvss"] or 0) >= cfg["vulns"]["min_cvss"]:
                out.append({"kind": "vulns", "key": f"vuln:{v['id']}:{d.version}", "title": f"FortiOS {d.version} פגיע: {v['id']} (CVSS {v['cvss']})"
                            + (" — מנוצל בפועל!" if v["exploited"] else ""),
                            "detail": f"{v['title']} · " + (f"לעדכן ל-{v['fix']} ומעלה" if v["fix"] and v["fix"] != "migrate" else
                                                             f"לעבור לענף חדש{(' — ' + fw['migrate_to']) if fw.get('migrate_to') else ''}")})
    if cfg["backup"]["enabled"] and sftp_on:
        lb = _aware(d.last_config_at)
        if not lb or lb < now - timedelta(days=cfg["backup"]["days"]):
            out.append({"kind": "backup", "key": f"backup:{now.date()}", "title": "לא התקבל גיבוי תצורה",
                        "detail": f"גיבוי אחרון: {lb.astimezone().strftime('%d/%m/%Y') if lb else 'אף פעם'} — בדקו את ה-SFTP ב-FortiGate"})
    for e in events:
        if e.device_id != d.id:
            continue
        if e.kind == "config_change" and cfg["config_change"]["enabled"]:
            out.append({"kind": "config_change", "key": f"event:{e.id}", "title": "התצורה שונתה", "detail": _aware(e.received_at).astimezone().strftime('%d/%m/%Y %H:%M')})
        if e.kind in ("reboot", "ha") and cfg["reboot"]["enabled"]:
            out.append({"kind": "reboot", "key": f"event:{e.id}", "title": e.title or e.kind, "detail": _aware(e.received_at).astimezone().strftime('%d/%m/%Y %H:%M')})
    if cfg["checks_high"]["enabled"]:
        for c in d.checks or []:
            if c.get("severity") == "high":
                out.append({"kind": "checks_high", "key": f"check:{c.get('key')}", "title": c.get("title"), "detail": c.get("detail") or ""})
    return out


async def run(db: AsyncSession, now=None, send: bool = True) -> list[dict]:
    """Every FortiGate: what is new (not in fw_alert_log, or past its repeat period) → one e-mail per device."""
    from app.services.system_mail import split_recipients
    now = now or datetime.now(timezone.utc)
    st = await db.get(FwSettings, 1)
    cfg = normalize(st.alerts if st else {})
    to = split_recipients(cfg["recipients"])
    if not to:
        return []
    sftp_on = bool(st and st.sftp_enabled and st.sftp_port)
    advisories = (await db.execute(select(FwAdvisory))).scalars().all()
    devices = (await db.execute(select(FwDevice))).scalars().all()
    seen = [d.version for d in devices if d.version]
    events = (await db.execute(select(FwEvent).where(FwEvent.received_at >= now - timedelta(days=2)))).scalars().all()
    names = {c.id: c.name for c in (await db.execute(select(Company))).scalars()}
    releases = {r.model: r for r in (await db.execute(select(FwFirmware))).scalars()}
    srcs = {s.company_id: s for s in (await db.execute(select(FwSource))).scalars()}
    from app.routers.internal_kms import _portal_url
    portal = await _portal_url(db)
    from app.models.firewall import FwLink
    linked = {x.company_id for x in (await db.execute(select(FwLink).where(FwLink.token_hash.isnot(None), FwLink.enabled.is_(True)))).scalars()}
    out = []
    for d in devices:
        src = srcs.get(d.company_id)
        if src is None or not (src.token_hash or d.company_id in linked):     # disconnected companies are not watched
            continue
        items = evaluate(d, cfg, advisories, seen, sftp_on, events, now, releases)
        if not items:
            continue
        sent = {(r.kind, r.item_key): r for r in (await db.execute(select(FwAlertLog).where(FwAlertLog.device_id == d.id))).scalars()}
        fresh = [i for i in items if (i["kind"], i["key"]) not in sent
                 or (REPEAT[i["kind"]] and _aware(sent[(i["kind"], i["key"])].sent_at) <= now - timedelta(days=REPEAT[i["kind"]]))]
        if not fresh:
            continue
        for i in fresh:
            if i["kind"] == "offline":
                i["reasons"] = await _why(db, d)
        company = names.get(d.company_id, "")
        res = await _send(db, to, company, d, fresh, portal) if send else {"ok": True, "items_out": fresh}
        if res["ok"]:
            for i in fresh:
                row = sent.get((i["kind"], i["key"]))
                if row:
                    row.sent_at = now
                else:
                    db.add(FwAlertLog(device_id=d.id, kind=i["kind"], item_key=i["key"][:255], sent_at=now))
        out.append({"device": d.hostname or d.serial, "company": company, "items": len(fresh), **res})
    await db.commit()
    return out


async def _why(db: AsyncSession, d: FwDevice) -> list[dict]:
    """Why it does not report — diagnose.explain on our own records (the tick runs only while the module is on)."""
    from app.services.firewall import diagnose
    from app.services.portal_address import direct_base
    try:
        res = await diagnose.explain(db, d, False, ONLINE_HOURS, True, await direct_base(db))
        return [r for r in res["reasons"] if r["level"] != "success"]
    except Exception as e:          # an e-mail without the reasons is better than none
        log.warning("firewall alert reasons for %s: %s", d.serial, type(e).__name__)
        return []


REASON_COLOR = {"error": "#c62828", "warning": "#b26a00", "info": "#1565c0"}


def _reasons_html(reasons: list[dict]) -> str:
    if not reasons:
        return ('<br><span style="color:#555">הפורטל לא קיבל ממנו שום בקשה — גם לא נדחתה: בדקו שהוא דולק, מחובר לאינטרנט '
                'ומגיע לפורטל ב-HTTPS.</span>')
    return "".join(f'<div style="margin-top:6px;padding:6px 8px;border-right:3px solid {REASON_COLOR.get(r["level"], "#555")};background:#fafafa">'
                   f'<b style="color:{REASON_COLOR.get(r["level"], "#555")}">{html.escape(r["title"])}</b><br>'
                   f'<span style="color:#333">{html.escape(r["text"])}</span></div>' for r in reasons)


async def _send(db, to, company: str, d: FwDevice, items: list, portal: str = "") -> dict:
    from app.services.domain_email_service import SmtpNotConfigured, resolve_any_smtp, send_html
    rows = "".join(f'<tr><td style="padding:6px 10px;border-bottom:1px solid #eee;white-space:nowrap;color:#555;vertical-align:top">{html.escape(LABEL[i["kind"]])}</td>'
                   f'<td style="padding:6px 10px;border-bottom:1px solid #eee"><b>{html.escape(i["title"])}</b><br>'
                   f'<span style="color:#555">{html.escape(i["detail"])}</span>'
                   + (_reasons_html(i.get("reasons") or []) if i["kind"] == "offline" else "") + '</td></tr>' for i in items)
    link = (f'<p style="margin-top:14px"><a href="{html.escape(portal)}/firewall/companies/{d.company_id}">פתיחה בפורטל</a> — '
            'בכרטיס הפיירוול: «לא מדווח» מציג את הסיבה, «טוקן» — הטוקן והבלוק</p>') if portal else ""
    name = d.hostname or d.serial
    subject = f"FortiGate · {company} · {name}: {len(items)} התראות"
    body = (f'<div dir="rtl" style="font-family:Arial,sans-serif;font-size:14px"><h2 style="margin:0 0 4px">{html.escape(name)}</h2>'
            f'<div style="color:#555;margin-bottom:12px">{html.escape(company)} · {html.escape(d.model or "")} · FortiOS {html.escape(d.version or "")} · {html.escape(d.serial)}</div>'
            f'<table style="border-collapse:collapse;width:100%;max-width:760px">{rows}</table>{link}'
            '<p style="color:#888;font-size:12px;margin-top:20px">התראה אוטומטית מפורטל השירות (פיירוולים ← הגדרות ← התראות).</p></div>')
    try:
        ok, err = await send_html(await resolve_any_smtp(db), to, subject, body)
    except SmtpNotConfigured as e:
        ok, err = False, str(e)
    if not ok:
        log.warning("firewall alert for %s: %s", name, err)
    return {"ok": ok, "error": err}
