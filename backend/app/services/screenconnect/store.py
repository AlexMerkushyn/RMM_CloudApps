"""ScreenConnect settings (sc_settings, one row), the client built from them (with the request audit) and the links."""
from typing import Optional
from urllib.parse import quote as urlquote

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.screenconnect import ScRequest, ScSettings
from app.services.mail2priority.settings_store import decrypt
from app.services.screenconnect.client import ScClient, ScError

DEFAULT_GROUP = "All Machines"
# «פתיחה ב-ScreenConnect»: the Host page address after the server name. The part after «#» is the Host page's own route:
# Access/<session group>/<subgroup path>/<SessionID>. Which group / subgroups select the computer depends on how the session
# groups of the server are built (one group for everything, a group per customer by CustomProperty1, subgroups by Site…),
# so it is a template; every value is URL-encoded.
DEFAULT_LINK = "/Host#Access/{host_group}//{session_id}"
LINK_FIELDS = ("session_id", "host_group", "company", "site", "tag", "machine", "name")


async def get_or_create(db: AsyncSession) -> ScSettings:
    row = await db.get(ScSettings, 1)
    if row is None:
        row = ScSettings(id=1, enabled=False, verify_tls=True, host_group=DEFAULT_GROUP, full_minutes=60, delta_minutes=5, last_sync={})
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


def configured(row: Optional[ScSettings]) -> bool:
    return bool(row and row.base_url and row.secret_enc)


def _audit(source: str, user_name: Optional[str]):
    async def write(entry: dict):
        from app.db.session import AsyncSessionLocal
        async with AsyncSessionLocal() as db:
            db.add(ScRequest(source=source, user_name=user_name, **entry))
            await db.commit()
    return write


def build_client(row: ScSettings, source: str, user_name: Optional[str] = None, *, base_url: Optional[str] = None,
                 secret: Optional[str] = None, connect_ip: Optional[str] = None, verify: Optional[bool] = None) -> ScClient:
    secret = secret or (decrypt(row.secret_enc) if row.secret_enc else "")
    url = base_url or row.base_url
    if not url or not secret:
        raise ScError("החיבור ל-ScreenConnect לא הוגדר (כתובת השרת והסוד של RESTful API Manager)")
    return ScClient(url, secret, connect_ip=row.connect_ip if connect_ip is None else connect_ip,
                    verify=row.verify_tls if verify is None else verify, on_request=_audit(source, user_name))


def check_template(tpl: str) -> str:
    """The template is only a path on the ScreenConnect server: /Host…, with {session_id}, known fields only."""
    tpl = (tpl or "").strip()
    if not tpl:
        return ""
    if not tpl.startswith("/Host") or "{session_id}" not in tpl or any(c in tpl for c in ' "<>\\') or "//" in tpl.split("#")[0]:
        raise ValueError("התבנית צריכה להתחיל ב-/Host ולכלול את {session_id}")
    try:
        tpl.format(**{k: "x" for k in LINK_FIELDS})
    except (KeyError, IndexError, ValueError):
        raise ValueError("שדה לא מוכר בתבנית. מותר: " + ", ".join("{%s}" % k for k in LINK_FIELDS))
    return tpl


def links(row: Optional[ScSettings], session_id: str, props: Optional[list] = None, machine: Optional[str] = None,
          name: Optional[str] = None) -> dict:
    """«Open in ScreenConnect»: the Host page of the session and joining it. The technician signs in to ScreenConnect
    with his own account — the portal never gives access."""
    if not row or not row.base_url:
        return {}
    props = list(props or []) + [""] * 8
    values = {"session_id": session_id, "host_group": row.host_group or DEFAULT_GROUP, "company": props[0], "site": props[1],
              "tag": props[7], "machine": machine or "", "name": name or ""}
    tpl = row.link_template or DEFAULT_LINK
    try:
        path = tpl.format(**{k: urlquote(str(v or ""), safe="") for k, v in values.items()})
    except (KeyError, IndexError, ValueError):
        path = DEFAULT_LINK.format(**{k: urlquote(str(v or ""), safe="") for k, v in values.items()})
    base = f"{row.base_url}{path}"
    return {"open": base, "join": f"{base.rstrip('/')}/Join"}
