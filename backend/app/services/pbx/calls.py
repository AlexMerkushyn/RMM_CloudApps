"""Calls of the PBX (stage 6, docs/asterisc/INTEGRATION_ANALYSIS.md §5–6): which company a number belongs to, and the one place a call is recorded
(`ingest` — the AMI listener and the demo simulator both end here). Emergency numbers are never written; a number is matched, never guessed: one
person → card with the company; several → a choice (and the company when they all share it); none → «bind»."""
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.employee import Employee
from app.models.pbx import PbxCall, PbxNumber
from app.services.mail2priority.priority_client import phone_keys

EMERGENCY = {"100", "101", "102", "103", "112", "911"}          # never recorded, never opened, never logged
HIDDEN = {"", "anonymous", "unknown", "private", "restricted", "unavailable", "withheld"}
RETENTION_MONTHS = 12
MAX_CANDIDATES = 10
STATES = ("ringing", "answered", "ended")
NOT_MISSED = ("shidurit", "ai")       # handled without a person: Shidurit, «עוזר קולי»


def missed_cond() -> list:
    """The one definition of «a missed call» (journal filter, bell): an incoming call that ended unanswered and did not go to Shidurit or to
    «עוזר קולי» (disposition «ai», services/voice_ai) — the night announcement and the assistant are the PBX's decision, not a call nobody picked up.
    The bell adds «not called back yet»."""
    return [PbxCall.direction == "in", PbxCall.answered_at.is_(None), PbxCall.state == "ended", func.coalesce(PbxCall.disposition, "").notin_(NOT_MISSED)]


def digits(raw: Optional[str]) -> str:
    return re.sub(r"\D", "", raw or "")


def is_emergency(raw: Optional[str]) -> bool:
    d = digits(raw)
    return d in EMERGENCY or (raw or "").strip().lstrip("*+") in EMERGENCY


def number_key(raw: Optional[str]) -> Optional[str]:
    """The last 9 digits of a national number (0501234567 = 972501234567 = +972-50-123-4567), or None for a hidden / short / unparsable number."""
    keys = sorted(phone_keys(raw or ""))
    return keys[0][-9:] if keys else None


async def find_people(db: AsyncSession, raw: str) -> list[dict]:
    """The active people of «עובדים» whose work or mobile number is this one (a number may be written «02-5551234 / 5551299», so only the
    last 7 digits are pre-filtered in SQL and `phone_keys` decides). M365 / AD users waiting for approval are not counted (owner 2026-11-19)."""
    from app.services import employee_identity as ident
    wanted = phone_keys(raw or "")
    if not wanted:
        return []
    tails = {k[-7:] for k in wanted}
    dg = func.regexp_replace(func.coalesce(Employee.work_phone, "") + " " + func.coalesce(Employee.mobile_phone, ""), r"\D", "", "g")
    rows = (await db.execute(select(Employee, Company).join(Company, Company.id == Employee.company_id).where(
        or_(*[dg.like(f"%{t}%") for t in tails]), Employee.terminated_date.is_(None), Employee.hidden_at.is_(None), Employee.delete_due_at.is_(None)).limit(100))).all()
    out = []
    for e, company in await ident.on_employees_page(db, [tuple(r) for r in rows]):
        cname = company.name
        for field, v in (("mobile_phone", e.mobile_phone), ("work_phone", e.work_phone)):
            if phone_keys(v) & wanted:
                out.append({"employee_id": str(e.id), "full_name": e.full_name, "position": e.position, "company_id": str(e.company_id), "company_name": cname, "field": field})
                break
    return out


async def match(db: AsyncSession, raw: Optional[str]) -> dict:
    """{"match": one|many|none|anonymous, "company_id", "employee_id", "candidates"}. A person's own binding wins over the employees' numbers."""
    base = {"match": "none", "company_id": None, "employee_id": None, "candidates": []}
    d = digits(raw)
    if not d or (raw or "").strip().lower() in HIDDEN:
        return {**base, "match": "anonymous"}
    key = number_key(raw)
    if key is None:
        return base
    bound = await db.get(PbxNumber, key)
    if bound is not None:
        return {**base, "match": "one", "company_id": bound.company_id, "employee_id": bound.employee_id}
    people = await find_people(db, raw)
    if not people:
        return base
    companies = {p["company_id"] for p in people}
    company = uuid.UUID(next(iter(companies))) if len(companies) == 1 else None          # a shared company is still a page to open
    if len(people) == 1:
        return {**base, "match": "one", "company_id": company, "employee_id": uuid.UUID(people[0]["employee_id"])}
    return {**base, "match": "many", "company_id": company, "candidates": people[:MAX_CANDIDATES]}


def _aware(v):
    if v is not None and v.tzinfo is None:
        return v.replace(tzinfo=timezone.utc)
    return v


async def ingest(db: AsyncSession, data: dict) -> Optional[PbxCall]:
    """Records or updates the call of `data["linkedid"]` (fields not given are kept). Returns None for an emergency number. The caller commits."""
    ext_no = data.get("external_number")
    if is_emergency(ext_no):
        return None
    linkedid = str(data["linkedid"])[:64]
    row = (await db.execute(select(PbxCall).where(PbxCall.linkedid == linkedid))).scalars().first()
    new = row is None
    if new:
        row = PbxCall(linkedid=linkedid, direction=data.get("direction") or "in", state="ringing", started_at=_aware(data.get("started_at")) or datetime.now(timezone.utc),
                      rang_exts=[], candidates=[], match="none", source=data.get("source") or "ami")
        db.add(row)
    for k in ("direction", "state", "answered_at", "ended_at", "ext", "trunk", "path", "disposition"):
        if data.get(k) is not None:
            setattr(row, k, _aware(data[k]) if k.endswith("_at") else data[k])
    if row.state not in STATES:
        row.state = "ringing"
    if data.get("rang_exts") is not None:
        row.rang_exts = sorted({str(x) for x in data["rang_exts"]})
    if ext_no is not None and (new or ext_no != row.external_number):
        row.external_number = str(ext_no)[:40]
        row.number_key = number_key(ext_no)
        if row.direction != "internal":
            m = await match(db, ext_no)
            row.match, row.company_id, row.employee_id, row.candidates = m["match"], m["company_id"], m["employee_id"], m["candidates"]
    if row.answered_at and row.ended_at:
        row.duration_s = max(int((_aware(row.ended_at) - _aware(row.answered_at)).total_seconds()), 0)
    if row.state == "ended" and not row.disposition:
        row.disposition = "answered" if row.answered_at else ("missed" if row.direction == "in" else "failed")
    if row.state == "ended" and row.disposition in ("missed", "busy") and row.direction == "in":
        from app.services.voice_ai.store import ai_handled              # the assistant took it (its Answer() is not an extension's answer)
        if await ai_handled(db, linkedid):
            row.disposition = "ai"
    return row


STALE_HOURS = 4                     # a call "in progress" longer than this lost its end (the listener restarted, the link to the PBX broke)


def _close(row: PbxCall) -> None:
    row.state = "ended"
    if row.answered_at and row.ended_at:
        row.duration_s = max(int((_aware(row.ended_at) - _aware(row.answered_at)).total_seconds()), 0)
    if not row.disposition:
        row.disposition = "answered" if row.answered_at else ("missed" if row.direction == "in" else "failed")


async def late_end(db: AsyncSession, linkedid: str, ended_at: datetime) -> Optional[PbxCall]:
    """The end of a call the listener did not see begin (the process was replaced in the middle of the talk): closes the row recorded earlier. A call that is not in the
    journal is not invented; a row that already has its end is left alone. The caller commits."""
    row = (await db.execute(select(PbxCall).where(PbxCall.linkedid == str(linkedid)[:64]))).scalars().first()
    if row is None or row.ended_at is not None:
        return None
    ended = _aware(ended_at)
    row.ended_at = max(ended, _aware(row.answered_at or row.started_at))
    _close(row)
    return row


async def close_stale(db: AsyncSession, now: Optional[datetime] = None, hours: int = STALE_HOURS) -> int:
    """Calls still open after `hours` hours: their end was lost. They are closed WITHOUT an end time (it is unknown, so no invented duration); a late `Hangup`
    that does arrive afterwards still fills it in (`late_end`). The caller commits."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(hours=hours)
    rows = (await db.execute(select(PbxCall).where(PbxCall.state != "ended", PbxCall.started_at < cutoff))).scalars().all()
    for r in rows:
        _close(r)
    return len(rows)


async def drop(db: AsyncSession, linkedid: str) -> int:
    """Removes the call of a Linkedid (a consultation leg of an attended transfer: the main call already says it). The caller commits."""
    return (await db.execute(delete(PbxCall).where(PbxCall.linkedid == str(linkedid)[:64]))).rowcount or 0


async def rematch(db: AsyncSession, key: str) -> int:
    """After a person bound (or unbound) a number: every call of this number is matched again — a binding wins over the employees' numbers, and
    taking it away must give the calls back what the employees' numbers say."""
    rows = (await db.execute(select(PbxCall).where(PbxCall.number_key == key, PbxCall.direction != "internal"))).scalars().all()
    for c in rows:
        m = await match(db, c.external_number)
        c.match, c.company_id, c.employee_id, c.candidates = m["match"], m["company_id"], m["employee_id"], m["candidates"]
    return len(rows)


async def purge(db: AsyncSession, months: int = RETENTION_MONTHS) -> int:
    """Calls older than `months` months (personal data: a fixed retention, owner's default 12 months)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=30 * months)
    res = await db.execute(delete(PbxCall).where(PbxCall.started_at < cutoff))
    return res.rowcount or 0
