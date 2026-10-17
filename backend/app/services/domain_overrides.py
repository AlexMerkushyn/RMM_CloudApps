"""
A person's word on «מעקב דומיינים» (owner 2026-10-17).

Findings (`domains.finding_overrides`, applied by scanner.finish → scoring.summarize):
  accepted  «מקובל — כך צריך להיות»: not counted in the score / level, not in e-mails, shown apart («מקובלים»)
  level     «שינוי רמה»: another tier (e.g. «דורש טיפול» → «מידע»)
  mute      «לא לשלוח במייל»: stays in the portal and the score, only the e-mails leave it out
Each override is bound to the finding's fingerprint (id + title + detail): when the finding changes (another target, another
record) it is a new finding and alerts again. An override may have an end date («until»).

E-mails (`domains.mail_mutes`):
  ssl_expiry / domain_expiry  {date}: no expiry mails while the expiry date is this one — a renewal (a new date) brings them back
  chg:<category>:<hash>       {category, subject}: changes of this record are not e-mailed any more
"""
import hashlib
from datetime import date, datetime
from typing import Optional

MODES = ("accepted", "level", "mute")
LEVELS = ("action", "improve", "info")
EXPIRY_KINDS = ("ssl_expiry", "domain_expiry")


def fingerprint(f: dict) -> str:
    return hashlib.sha1(f"{f.get('id')}|{f.get('title') or ''}|{f.get('detail') or ''}".encode()).hexdigest()[:16]


def active(o: Optional[dict], today: Optional[date] = None) -> bool:
    if not o or o.get("mode") not in MODES:
        return False
    until = o.get("until")
    return not until or str(until)[:10] >= (today or date.today()).isoformat()


def change_key(category: str, subject: str) -> str:
    return f"chg:{category}:{hashlib.sha1((subject or '').encode()).hexdigest()[:12]}"


def expiry_muted(domain, kind: str) -> bool:
    m = (domain.mail_mutes or {}).get(kind)
    d = domain.ssl_expiry_date if kind == "ssl_expiry" else domain.domain_expiry_date
    return bool(m and d and m.get("date") == d.date().isoformat())


def change_muted(domain, category: str, subject: str) -> bool:
    return change_key(category, subject) in (domain.mail_mutes or {})


def stamp(user) -> dict:
    return {"by": getattr(user, "username", None), "at": datetime.utcnow().isoformat(timespec="seconds")}
