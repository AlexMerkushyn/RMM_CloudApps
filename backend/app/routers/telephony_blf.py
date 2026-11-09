"""Telephony: the BLF buttons of the M7 phones generated from a list of numbers (stage 7). Included into `routers/telephony.py`. The list ({ext, label} in the
order of the keys) lives here; «generate» lays it over the template the PBX has now and returns the XML — nothing is saved until the person has seen the
difference (the template page's preview + «שמירה», versions and rollback as always). The same buttons go to every phone (the template is shared)."""
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import check_permission, client_ip
from app.models.user import User
from app.services.pbx import store, template as tpl
from app.services.pbx.contract import EXT_RE, PbxError
from app.utils.audit_logger import log_audit_event

router = APIRouter()
blf_read = check_permission("telephony.template", "read")
blf_write = check_permission("telephony.template", "write")
_BAD_LABEL = re.compile(r"[\x00-\x1f<>&\"]")


def _http(e: PbxError) -> HTTPException:
    status = 504 if e.code == "timeout" else 502 if e.code in ("unreachable", "auth", "host_key", "bad_reply", "helper_outdated") else 409 if e.code in ("not_configured", "locked") else 422
    return HTTPException(status_code=status, detail=e.message)


async def _current_xml(db: AsyncSession) -> str:
    row = await store.get_or_create(db)
    if not store.configured(row):
        raise HTTPException(status_code=409, detail="החיבור לשרת הטלפוניה לא הוגדר")
    try:
        cur = await store.build_client(row).call("template.get")
    except PbxError as e:
        raise _http(e)
    return str(cur.get("xml") or "") if isinstance(cur, dict) else ""


class BlfRow(BaseModel):
    ext: str = Field(..., max_length=10)
    label: str = Field("", max_length=tpl.LABEL_MAX)


class BlfIn(BaseModel):
    rows: list[BlfRow] = Field(default_factory=list, max_length=60)


def _clean(rows: list[BlfRow]) -> list[dict]:
    out, seen = [], set()
    for r in rows:
        label = r.label.strip()
        if not EXT_RE.match(r.ext):
            raise HTTPException(status_code=422, detail=f"מספר פנימי לא תקין: {r.ext[:10]}")
        if r.ext in seen:
            raise HTTPException(status_code=422, detail=f"המספר {r.ext} מופיע פעמיים")
        if _BAD_LABEL.search(label):
            raise HTTPException(status_code=422, detail="התווים < > & \" ותווי בקרה אסורים בתווית")
        seen.add(r.ext)
        out.append({"ext": r.ext, "label": label})
    return out


@router.get("/blf")
async def get_blf(db: AsyncSession = Depends(get_db), _u: User = Depends(blf_read)):
    """The saved list; when none is saved yet, the BLF keys the template has now (a starting point to edit). `slots` = how many buttons a phone has."""
    row = await store.get_or_create(db)
    saved = list(row.blf_rows or [])
    slots, source, rows = 0, "saved", saved
    try:
        cur_rows, slots = tpl.program_keys(await _current_xml(db))
        if not saved:
            rows, source = cur_rows, "template"
    except (HTTPException, ValueError):
        if not saved:
            source = "none"
    return {"rows": rows, "source": source, "slots": slots, "label_max": tpl.LABEL_MAX, "demo": row.simulate}


@router.put("/blf")
async def put_blf(body: BlfIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(blf_write)):
    rows = _clean(body.rows)
    row = await store.get_or_create(db)
    row.blf_rows, row.updated_by = rows, user.username
    await db.commit()
    await log_audit_event(user_id=user.id, user_name=user.username, action="PBX_BLF_SAVE", module="telephony", status=200, ip_address=client_ip(request), details={"keys": len(rows)})
    return {"rows": rows}


@router.post("/blf/generate")
async def generate_blf(db: AsyncSession = Depends(get_db), _u: User = Depends(blf_write)):
    """The current template with the saved list laid over the BLF keys. Nothing is saved: the page puts the XML in the editor and shows the difference."""
    row = await store.get_or_create(db)
    rows = list(row.blf_rows or [])
    if not rows:
        raise HTTPException(status_code=422, detail="רשימת הכפתורים ריקה — שמרו רשימה קודם")
    try:
        xml, changed, slots = tpl.apply_blf(await _current_xml(db), rows)
    except ValueError as e:
        raise HTTPException(status_code=422, detail={"no_slots": "בתבנית אין כפתורי ProgramKey — טענו תבנית מטלפון לדוגמה", "too_many_keys": "יש יותר מספרים ממספר הכפתורים בטלפון"}.get(str(e), "התבנית לא תקינה"))
    return {"xml": xml, "changed": changed, "slots": slots}
