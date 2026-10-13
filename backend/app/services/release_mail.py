"""
The release e-mail (owner 2026-10-13): when a new version of the portal is deployed, ONE e-mail in Hebrew with everything
it brings — new features, improvements, fixed bugs, security fixes, what an administrator has to do. The owner forwards
it to the management and to every user, so it must look good in any mail client (table layout, inline styles, RTL).

The text of every release lives in the repository: app/release_notes/<version>.json (written at release time, CLAUDE.md
«Releases»). Celery `release_mail_tick` (every 15 minutes) compares app/version.VERSION with the last version e-mailed
(system_settings.release_mail.last_version) and sends once per version through the system SMTP (resolve_any_smtp).
Settings («ניהול» → «דואר יוצא» → «דוח גרסה»): on/off, recipients (empty = the Creator users), preview, send now, history.

Notes file:
{"version": "2.18.0", "date": "2026-10-20", "title": "...", "summary": "...",
 "highlights": [{"icon": "✨", "title": "...", "text": "..."}],
 "sections": {"features": [ITEM], "improvements": [ITEM], "fixes": [ITEM], "security": [ITEM]},
 "admin": ["what an administrator has to do after the upgrade"]}
ITEM = {"title": "...", "text": "...", "area": "מעקב דומיינים"}
"""
import html
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger(__name__)
NOTES_DIR = Path(__file__).resolve().parent.parent / "release_notes"
SECTIONS = [  # key, Hebrew title, accent colour, light background
    ("features", "חדש בגרסה", "#0f9d58", "#e8f6ee"),
    ("improvements", "שיפורים", "#1a73e8", "#e8f0fe"),
    ("fixes", "תקלות שתוקנו", "#e37400", "#fef3e2"),
    ("security", "אבטחה", "#c5221f", "#fce8e6"),
]
DEFAULTS = {"enabled": True, "recipients": "", "last_version": None, "last_at": None, "history": []}


def normalize(raw) -> dict:
    out = {**DEFAULTS, **(raw if isinstance(raw, dict) else {})}
    out["enabled"] = bool(out["enabled"])
    out["recipients"] = str(out["recipients"] or "")[:2000]
    out["history"] = list(out["history"] or [])[-30:]
    return out


def _vkey(v: str) -> tuple:
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError:
        return (0,)


def versions() -> list[str]:
    return sorted((p.stem for p in NOTES_DIR.glob("*.json")), key=_vkey, reverse=True)


def load(version: str) -> Optional[dict]:
    p = NOTES_DIR / f"{version}.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        log.exception("release notes %s are not valid JSON", version)
        return None


def _e(s) -> str:
    return html.escape(str(s or ""))


def _date(d: str) -> str:
    try:
        return datetime.fromisoformat(d).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return _e(d)


def counts(n: dict) -> dict:
    sec = n.get("sections") or {}
    return {k: len(sec.get(k) or []) for k, *_ in SECTIONS}


def render(n: dict, portal: str = "") -> tuple[str, str]:
    """(subject, html) of one release."""
    ver, title = _e(n.get("version")), _e(n.get("title"))
    c = counts(n)
    font = "font-family:Segoe UI,Arial,Helvetica,sans-serif"
    stat_labels = {"features": "חידושים", "improvements": "שיפורים", "fixes": "תיקונים", "security": "אבטחה"}
    stats = " &nbsp;·&nbsp; ".join(f"<b>{c[k]}</b> {stat_labels[k]}" for k, *_ in SECTIONS if c[k])

    hl = n.get("highlights") or []
    cards = ""
    for i in range(0, len(hl), 2):
        cells = ""
        for h in hl[i:i + 2]:
            cells += (f"<td width='50%' valign='top' class='hl' style='padding:6px'><table role='presentation' width='100%' cellpadding='0' cellspacing='0' "
                      f"style='background:#f6f8fc;border:1px solid #e3e8f0;border-radius:12px'><tr><td style='padding:16px 18px;{font}'>"
                      f"<div style='font-size:22px;line-height:1'>{_e(h.get('icon') or '✨')}</div>"
                      f"<div style='font-size:15px;font-weight:700;color:#1f2a44;margin:8px 0 4px'>{_e(h.get('title'))}</div>"
                      f"<div style='font-size:13px;line-height:1.65;color:#4a5568'>{_e(h.get('text'))}</div></td></tr></table></td>")
        if len(hl[i:i + 2]) == 1:
            cells += "<td width='50%'></td>"
        cards += f"<tr>{cells}</tr>"

    blocks = ""
    for key, label, color, light in SECTIONS:
        items = (n.get("sections") or {}).get(key) or []
        if not items:
            continue
        rows = ""
        for it in items:
            area = f"<span style='display:inline-block;background:{light};color:{color};font-size:11px;font-weight:700;border-radius:10px;padding:2px 9px;margin-inline-start:6px'>{_e(it.get('area'))}</span>" if it.get("area") else ""
            rows += (f"<tr><td style='padding:10px 0;border-bottom:1px solid #eef1f6;{font}'>"
                     f"<div style='font-size:14px;font-weight:700;color:#1f2a44'><span style='color:{color}'>●</span>&nbsp; {_e(it.get('title'))}{area}</div>"
                     + (f"<div style='font-size:13px;line-height:1.7;color:#4a5568;margin-top:3px;padding-inline-start:18px'>{_e(it.get('text'))}</div>" if it.get("text") else "")
                     + "</td></tr>")
        blocks += (f"<tr><td style='padding:22px 32px 4px'><table role='presentation' width='100%' cellpadding='0' cellspacing='0'>"
                   f"<tr><td style='border-right:4px solid {color};padding:2px 12px;{font}'><span style='font-size:18px;font-weight:800;color:{color}'>{label}</span>"
                   f"<span style='font-size:13px;color:#8a94a6'> &nbsp;({len(items)})</span></td></tr></table>"
                   f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' style='margin-top:6px'>{rows}</table></td></tr>")

    admin = n.get("admin") or []
    admin_block = ""
    if admin:
        lis = "".join(f"<li style='margin:4px 0'>{_e(a)}</li>" for a in admin)
        admin_block = (f"<tr><td style='padding:22px 32px 4px'><table role='presentation' width='100%' cellpadding='0' cellspacing='0' "
                       f"style='background:#fff8e1;border:1px solid #ffe08a;border-radius:12px'><tr><td style='padding:14px 18px;{font}'>"
                       f"<div style='font-size:15px;font-weight:800;color:#8a6100'>לתשומת לב מנהלי המערכת</div>"
                       f"<ul style='margin:8px 0 0;padding-inline-start:20px;font-size:13px;line-height:1.7;color:#5c4400'>{lis}</ul></td></tr></table></td></tr>")

    link = (f"<a href='{_e(portal)}' style='display:inline-block;background:#1a73e8;color:#ffffff;text-decoration:none;font-weight:700;"
            f"font-size:14px;border-radius:24px;padding:11px 26px;{font}'>כניסה לפורטל</a>") if portal else ""
    body = f"""<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>גרסה {ver}</title>
<style>@media (max-width:540px){{.hl{{display:block!important;width:100%!important;box-sizing:border-box}}.px{{padding-left:18px!important;padding-right:18px!important}}}}</style></head>
<body style="margin:0;padding:0;background:#eef2f7" dir="rtl">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef2f7"><tr><td align="center" style="padding:28px 12px">
<table role="presentation" width="680" cellpadding="0" cellspacing="0" style="max-width:680px;width:100%;background:#ffffff;border-radius:16px;overflow:hidden;box-shadow:0 2px 12px rgba(16,24,40,.08)" dir="rtl">
<tr><td style="background:#0b57d0;background-image:linear-gradient(135deg,#0b57d0 0%,#1e88e5 60%,#26a69a 100%);padding:30px 32px 26px;{font}">
  <div style="font-size:13px;letter-spacing:.5px;color:#d6e6ff;font-weight:600">CloudApps · פורטל השירות</div>
  <div style="font-size:30px;font-weight:800;color:#ffffff;margin-top:6px">גרסה {ver}</div>
  <div style="font-size:17px;color:#ffffff;margin-top:4px;line-height:1.5">{title}</div>
  <div style="font-size:12px;color:#d6e6ff;margin-top:10px">{_date(n.get('date'))}{(' &nbsp;·&nbsp; ' + stats) if stats else ''}</div>
</td></tr>
<tr><td class="px" style="padding:26px 32px 6px;{font};font-size:15px;line-height:1.8;color:#2d3748">{_e(n.get('summary'))}</td></tr>
{f'<tr><td style="padding:10px 26px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">{cards}</table></td></tr>' if cards else ''}
{blocks}
{admin_block}
<tr><td align="center" style="padding:28px 32px 10px">{link}</td></tr>
<tr><td style="padding:14px 32px 26px;{font};font-size:11px;line-height:1.6;color:#8a94a6;text-align:center;border-top:1px solid #eef1f6">
  מייל זה נשלח אוטומטית עם עליית גרסה {ver} של פורטל השירות של CloudApps.<br>אפשר להעביר אותו כמו שהוא לכל המשתמשים.
</td></tr>
</table></td></tr></table></body></html>"""
    subject = f"פורטל השירות CloudApps — גרסה {n.get('version')}: {n.get('title')}"
    return subject, body


async def _row(db: AsyncSession):
    from app.models.system_settings import SystemSettings
    return (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()


async def recipients(db: AsyncSession, cfg: dict) -> list[str]:
    """The recipients of the settings, or (empty) the e-mails of the active Creator users."""
    from app.services.system_mail import split_recipients
    to = split_recipients(cfg["recipients"])
    if to:
        return to
    from app.models.user import User
    from app.models.user_group import UserGroup
    rows = (await db.execute(select(User.email).join(UserGroup, UserGroup.id == User.group_id)
                             .where(UserGroup.is_superuser.is_(True), User.is_active.is_(True), User.email.isnot(None)))).scalars().all()
    return sorted({e.strip().lower() for e in rows if e and "@" in e})


async def send(db: AsyncSession, version: str, to: Optional[list[str]] = None, record: bool = True) -> dict:
    """Sends the notes of `version`; `record` = it is THE release mail (last_version is set), not a test."""
    from app.services.domain_email_service import SmtpNotConfigured, resolve_any_smtp, send_html
    from app.services.user_mail import portal_url
    n = load(version)
    if not n:
        return {"ok": False, "error": f"אין דוח לגרסה {version} (app/release_notes/{version}.json)"}
    row = await _row(db)
    cfg = normalize(row.release_mail if row else {})
    to = to or await recipients(db, cfg)
    if not to:
        return {"ok": False, "error": "אין נמענים (ואין משתמשי Creator עם מייל)"}
    subject, body = render(n, await portal_url(db, None))
    try:
        ok, err = await send_html(await resolve_any_smtp(db), to, subject, body)
    except SmtpNotConfigured as e:
        ok, err = False, str(e)
    now = datetime.utcnow().isoformat(timespec="seconds")
    if row is not None:
        cfg["history"] = (cfg["history"] + [{"version": version, "at": now, "to": to, "ok": ok, "error": err, "test": not record}])[-30:]
        if ok and record:
            cfg["last_version"], cfg["last_at"] = version, now
        row.release_mail = cfg
        await db.commit()
    return {"ok": ok, "error": err, "to": to, "subject": subject}


async def tick(db: AsyncSession) -> dict:
    """After a deploy: the current version's e-mail, once."""
    from app.version import VERSION
    row = await _row(db)
    cfg = normalize(row.release_mail if row else {})
    if not cfg["enabled"]:
        return {"skipped": "off"}
    if cfg["last_version"] == VERSION:
        return {"skipped": "already sent"}
    if not load(VERSION):
        return {"skipped": f"no notes for {VERSION}"}
    failures = [h for h in cfg["history"] if h.get("version") == VERSION and not h.get("ok") and not h.get("test")]
    if len(failures) >= 5:          # SMTP keeps failing: stop retrying every 15 minutes (the page shows the error)
        return {"skipped": "failed 5 times"}
    return await send(db, VERSION)
