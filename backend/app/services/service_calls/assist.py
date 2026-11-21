"""
Claude for a ticket (stage 5c-2, CONCEPT.md §17 stage 5; owner 2026-11-21: «делаем как опция») — OFF until «אפשרויות» → Claude is on.
* summary  — the four parts of CONCEPT §9 «סיכום»: הבעיה / מה נבדק / מה מעכב / מה עכשיו;
* draft    — a draft reply to the customer, in Hebrew. It only fills the reply box: the technician edits it and sends it himself
             (the usual «שליחה ללקוח»); nothing is sent or saved here;
* similar  — closed tickets with a similar subject (found by the portal, full-text over our copy), and Claude says how each was solved.
Privacy: every text that leaves for Anthropic goes through `knowledge.scrub` first (the customer's / contacts' / employees' names,
the ticket number, phones, e-mails, IPs, links, passwords, tokens). Nothing is stored; every request is audited by the router
(`SERVICE_CALLS_AI`) and counted in the Anthropic spend of «עוזר קולי» (credit.spent, source «svc») — the same account and key.
The SDK calls mirror `services/voice_ai/brain.py` (messages.create, output_config effort / json_schema format).
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

import anthropic
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service_calls import SvcMessage, SvcSettings, SvcTicket
from app.services.service_calls import settings as cfg
from app.services.service_calls.actions import ActionError
from app.services.service_calls.knowledge import _context, _names, scrub

KINDS = ("summary", "draft", "similar")
TEXT_MAX = 12000            # of the ticket's text sent per request
SIMILAR_MAX = 6

SYSTEM = ("You help an IT-support technician of an Israeli managed-services company with one service ticket. "
          "Answer in Hebrew. Be concrete and short. Never invent facts that are not in the ticket. Personal details were removed "
          "from the text and replaced by placeholders in square brackets — keep the placeholders as they are, never guess what they hide.")

SUMMARY_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["problem", "checked", "blocking", "now"],
                  "properties": {"problem": {"type": "string", "description": "הבעיה — what the customer needs, one or two sentences"},
                                 "checked": {"type": "string", "description": "מה נבדק / נעשה עד עכשיו"},
                                 "blocking": {"type": "string", "description": "מה מעכב (empty if nothing)"},
                                 "now": {"type": "string", "description": "מה הצעד הבא"}}}
DRAFT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["reply"],
                "properties": {"reply": {"type": "string", "description": "The reply to the customer, polite Hebrew, without a signature"}}}
SIMILAR_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["items"],
                  "properties": {"items": {"type": "array", "items": {
                      "type": "object", "additionalProperties": False, "required": ["ref", "relevant", "solution"],
                      "properties": {"ref": {"type": "string", "description": "The candidate's ref exactly as given (T1, T2…)"},
                                     "relevant": {"type": "boolean"},
                                     "solution": {"type": "string", "description": "How it was solved, one or two sentences in Hebrew"}}}}}}


async def options(db: AsyncSession) -> dict:
    row = await db.get(SvcSettings, 1)
    return cfg.normalize_options(row.options if row else None)["ai"]


async def api_key() -> str:
    """The Anthropic key of «עוזר קולי» (one account for the portal); never logged or returned."""
    from app.services.voice_ai.service import load
    _row, _cfg, secrets = await load()
    return (secrets or {}).get("anthropic", "")


async def _ticket_text(db: AsyncSession, t: SvcTicket, names: list[str]) -> str:
    msgs = (await db.execute(select(SvcMessage).where(SvcMessage.ticket_id == t.id).order_by(SvcMessage.at))).scalars().all()
    who = {"customer": "לקוח", "reply": "טכנאי", "internal": "הערה פנימית", "unknown": "לא מזוהה"}
    lines = [f"נושא: {t.details or '—'}", f"מצב: {cfg.STATES.get(t.state, t.state)}"]
    if t.wait_reason:
        lines.append(f"ממתינה ל: {cfg.WAIT_REASONS.get(t.wait_reason, t.wait_reason)}")
    lines += [f"[{who.get(m.kind, m.kind)} · {m.at:%d/%m %H:%M}] {m.text.strip()}" for m in msgs if (m.text or "").strip()]
    text = "\n".join(lines)
    if len(text) > TEXT_MAX:                     # keep the start (the problem) and the end (the latest)
        text = text[:TEXT_MAX // 3] + "\n…\n" + text[-(TEXT_MAX * 2 // 3):]
    return scrub(text, names, t.docno)[0]


async def _candidates(db: AsyncSession, t: SvcTicket) -> list[SvcTicket]:
    words = [w for w in re.findall(r"[\w֐-׿]{3,}", t.details or "") if not w.isdigit()][:12]
    if not words:
        return []
    tsq = func.to_tsquery("simple", " | ".join(dict.fromkeys(words)))
    vec = func.to_tsvector("simple", func.coalesce(SvcTicket.details, ""))
    q = (select(SvcTicket).where(SvcTicket.id != t.id, SvcTicket.state.in_(("closed", "final")), vec.op("@@")(tsq))
         .order_by(func.ts_rank(vec, tsq).desc(), SvcTicket.closed_at.desc().nullslast()).limit(SIMILAR_MAX))
    return list((await db.execute(q)).scalars().all())


def _call_kw(model: str, schema: dict, prompt: str) -> dict:
    return dict(model=model, max_tokens=4096, system=SYSTEM, messages=[{"role": "user", "content": prompt}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}})


async def _ask(client: Any, model: str, schema: dict, prompt: str) -> dict:
    from app.services.voice_ai import brain
    try:
        msg = await client.messages.create(**_call_kw(model, schema, prompt))
    except anthropic.APIError as e:
        err = await brain._failed(e)
        raise ActionError(502, str(err)) from e
    await brain._answered(model, msg, "svc")
    if msg.stop_reason == "refusal":
        raise ActionError(502, "Claude סירב לעבד את הקריאה")
    if msg.stop_reason == "max_tokens":
        raise ActionError(502, "התשובה של Claude נקטעה — נסו שוב")
    text = next((b.text for b in msg.content if getattr(b, "type", "") == "text"), "")
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ActionError(502, "Claude החזיר תשובה לא תקינה") from e
    if not isinstance(data, dict):
        raise ActionError(502, "Claude החזיר תשובה לא תקינה")
    usage = getattr(msg, "usage", None)
    data["_usage"] = {"in": int(getattr(usage, "input_tokens", 0) or 0), "out": int(getattr(usage, "output_tokens", 0) or 0)} if usage else {}
    return data


async def run(db: AsyncSession, t: SvcTicket, kind: str, instruction: str = "", client: Optional[Any] = None) -> dict:
    """One request. 409 while the option is off, 503 without a key. Returns the suggestion and what was removed — never stores it."""
    if kind not in KINDS:
        raise ActionError(404, "פעולה לא מוכרת")
    opt = await options(db)
    if not opt["enabled"]:
        raise ActionError(409, "Claude לקריאות כבוי בהגדרות המודול («אפשרויות»)")
    if client is None:
        from app.services.voice_ai import brain
        key = await api_key()
        if not key:
            raise ActionError(503, "חסר מפתח Anthropic — הוא נקבע בהגדרות «עוזר קולי»")
        client = brain.client_for(key, timeout=60.0)
    model = opt["model"]
    company, employees = await _context(db, t)
    names = _names(t, company, employees)
    text = await _ticket_text(db, t, names)
    if kind == "summary":
        d = await _ask(client, model, SUMMARY_SCHEMA, "סכמו את הקריאה בארבעה חלקים.\n\n" + text)
        return {"kind": kind, "model": model, "usage": d.pop("_usage"), "summary": {k: str(d.get(k) or "") for k in SUMMARY_SCHEMA["required"]}}
    if kind == "draft":
        ask = scrub((instruction or "").strip()[:500], names, t.docno)[0]
        prompt = ("כתבו טיוטת תשובה ללקוח על הקריאה. הטכנאי יקרא, יתקן וישלח בעצמו." + (f"\nהנחיה של הטכנאי: {ask}" if ask else "") + "\n\n" + text)
        d = await _ask(client, model, DRAFT_SCHEMA, prompt)
        return {"kind": kind, "model": model, "usage": d.pop("_usage"), "reply": str(d.get("reply") or "")}
    cands = await _candidates(db, t)
    if not cands:
        return {"kind": kind, "model": model, "usage": {}, "items": []}
    blocks = []
    for i, c in enumerate(cands, 1):
        co, emps = await _context(db, c)
        blocks.append(f"=== T{i} ===\n" + (await _ticket_text(db, c, _names(c, co, emps)))[:2500])
    prompt = ("לפני הקריאה הנוכחית ומועמדות סגורות. לכל מועמדת: האם היא רלוונטית לבעיה הנוכחית, ואיך היא נפתרה.\n\n"
              "=== הקריאה הנוכחית ===\n" + text[:4000] + "\n\n" + "\n\n".join(blocks))
    d = await _ask(client, model, SIMILAR_SCHEMA, prompt)
    by_ref = {f"T{i}": c for i, c in enumerate(cands, 1)}
    items = []
    for it in d.get("items") or []:
        c = by_ref.get(str((it or {}).get("ref") or ""))
        if c is not None and it.get("relevant"):
            items.append({"docno": c.docno, "details": c.details, "closed_at": c.closed_at.isoformat() if c.closed_at else None,
                          "solution": str(it.get("solution") or "")})
    return {"kind": kind, "model": model, "usage": d.pop("_usage"), "items": items}
