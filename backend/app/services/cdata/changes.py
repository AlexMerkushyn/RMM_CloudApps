"""
What changed in the C-Data account between two reads (owner 2026-10-23, «улучши модуль»): the history of every
subscription and customer, and a warning when a change is not explained by a portal operation — someone worked in
C-Data's own site, another API user, or the account is misused. Only our copy is compared; nothing here calls C-Data.

Tracked: a subscription's quantity, state, end action, billing type, product (an upgrade), scheduled termination,
renewal settings, provisioning, term end (a renewal), our price, C-Data's price (from half a cent — the purchase price
moves in the 4th decimal between reads); a customer's name, VAT id, domains, e-mail, city, state, credit limit; new /
removed / returned subscriptions and customers.

The source of a record is the worst of its fields:
  portal   a done portal operation (cdata_operations) on that account since the last read explains it (EXPLAINS)
  outside  someone's decision (PERSON fields, new, removed) that no portal operation explains → the bell and an e-mail
  auto     what changes by itself: a renewal (the term end moves — the renewal settings then apply quantity / billing
           type), C-Data's / Microsoft's prices, provisioning, the end of a term set not to renew, a row back in the list
The first read of the account (an empty copy) records nothing — it is the starting point.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cdata import CdChange, CdOperation

SUB_TRACK = ("quantity", "state", "end_action", "billing_type", "display_name", "scheduled_termination", "renew_configured",
             "provisioning", "contract_end", "unit_price", "unit_cost")
CUST_TRACK = ("name", "vat_id", "domains", "email", "city", "state", "credit_limit")
PERSON = {"subscription": {"quantity", "state", "end_action", "billing_type", "display_name", "scheduled_termination", "renew_configured"},
          "customer": set(CUST_TRACK)}
ALL = "*"
# the fields a done operation of that kind may change on its own target
EXPLAINS = {"quantity": {"quantity"}, "end_action": {"end_action"}, "update_fields": ALL, "renew_config": {"renew_configured"},
            "renew_reset": {"renew_configured"}, "custom_action": ALL, "upgrade": ALL, "terminate": ALL, "retry": {"provisioning"},
            "special_deal_set": {"unit_price"}, "special_deal_delete": {"unit_price"},
            "customer_update": ALL, "account_terminate": ALL, "credit_limit": {"credit_limit"}}
NEW_SUB_BY = {"purchase", "upgrade", "custom_action"}          # operations that add subscriptions to their customer
WHOLE_CUSTOMER = {"upgrade", "account_terminate"}              # … and that change other subscriptions of it
MARGIN = timedelta(minutes=5)
PRICES = {"unit_price", "unit_cost"}
CENT = 0.005                     # C-Data's purchase price wobbles in the 4th decimal between reads (2.6303 ↔ 2.6302, dev 2026-10-23)

LABEL = {"quantity": "כמות", "state": "מצב", "end_action": "בסוף התקופה", "billing_type": "סוג חיוב", "display_name": "מוצר",
         "scheduled_termination": "ביטול מתוזמן", "renew_configured": "הגדרות חידוש", "provisioning": "אספקה", "contract_end": "סוף התקופה",
         "unit_price": "המחיר שלנו", "unit_cost": "מחיר הקנייה", "name": "שם", "vat_id": "ח.פ", "domains": "דומיינים", "email": "אימייל",
         "city": "עיר", "credit_limit": "מסגרת אשראי"}
EVENT = {"new": "חדש", "changed": "שונה", "removed": "הוסר מהרשימה", "returned": "חזר לרשימה"}


def _v(v):
    if isinstance(v, Decimal):
        return float(round(v, 4))
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, (list, tuple)):
        return sorted(str(x).lower() for x in v)
    return v


def differs(field: str, a, b) -> bool:
    if field in PRICES and isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) >= CENT
    return a != b


def sub_snapshot(row) -> dict:
    out = {f: _v(getattr(row, f)) for f in SUB_TRACK if f != "renew_configured"}
    out["renew_configured"] = bool((row.data or {}).get("renew_configured"))
    return out


def cust_snapshot(c) -> dict:
    cr = c.credit or {}
    return {"name": c.name, "vat_id": c.vat_id, "domains": _v(c.domains or []), "email": (c.email or "").lower() or None, "city": c.city,
            "state": c.state, "credit_limit": _v(cr.get("Limit")) if cr.get("HasCreditLimit") else None}


def _show(field, v) -> str:
    if v is None or v == "" or v == []:
        return "—"
    if field == "end_action":
        return {"Renew": "יתחדש", "Terminate": "יסתיים"}.get(v, v)
    if field == "state":
        return {"Active": "פעיל", "Suspended": "מושהה", "Terminated": "בוטל", "Closed": "סגור"}.get(v, v)
    if field == "renew_configured":
        return "נקבעו" if v else "ברירת מחדל"
    if isinstance(v, list):
        return ", ".join(v)
    return str(v)


def describe(ch) -> str:
    """«כמות: 10 → 12 · בסוף התקופה: יתחדש → יסתיים» — the e-mail and the bell"""
    parts = [f"{LABEL.get(c['field'], c['field'])}: {_show(c['field'], c.get('old'))} → {_show(c['field'], c.get('new'))}"
             for c in (ch.changes or []) if ch.event == "changed" or c.get("old") is not None]
    if ch.event != "changed":
        head = ("מנוי " if ch.entity == "subscription" else "לקוח ") + EVENT[ch.event]
        new = [f"{LABEL.get(c['field'], c['field'])} {_show(c['field'], c.get('new'))}" for c in (ch.changes or []) if c.get("old") is None]
        parts = [head + (f" ({', '.join(new)})" if new else "")] + parts
    return " · ".join(parts)


class Tracker:
    """one read of the account: compares a row before / after and adds cdata_changes rows (the caller commits)"""

    def __init__(self, db: AsyncSession, detected_by: str = "sync"):
        self.db, self.detected_by = db, detected_by
        self.ops: list = []
        self.added = self.outside = 0

    @classmethod
    async def load(cls, db: AsyncSession, since: Optional[datetime] = None, detected_by: str = "sync") -> "Tracker":
        t = cls(db, detected_by)
        since = (since or datetime.now(timezone.utc) - timedelta(days=2)) - MARGIN
        t.ops = (await db.execute(select(CdOperation).where(CdOperation.status == "done", CdOperation.finished_at >= since))).scalars().all()
        return t

    def _op(self, entity: str, account_id, customer_id, field: Optional[str], since, event: str):
        for op in self.ops:
            if since and op.finished_at and op.finished_at < since - MARGIN:
                continue
            ex = EXPLAINS.get(op.kind)
            if entity == "subscription":
                if event == "new":
                    if (op.customer_id == customer_id and op.kind in NEW_SUB_BY) or op.kind == "credit_approve":
                        return op
                elif (op.target_id == account_id and ex and (ex == ALL or field in ex)) or (op.customer_id == customer_id and op.kind in WHOLE_CUSTOMER):
                    return op
            elif event == "new":
                if op.kind == "customer_create":
                    return op
            elif account_id in (op.target_id, op.customer_id) and ex and (ex == ALL or field in ex):
                return op
        return None

    def _add(self, entity, account_id, customer_id, name, customer_name, event, items: list) -> None:
        hows = {i["how"] for i in items}
        source = "outside" if "outside" in hows else "portal" if "portal" in hows else "auto"
        op_id = next((i.get("operation") for i in items if i.get("operation")), None)
        self.db.add(CdChange(entity=entity, account_id=account_id, customer_id=customer_id, name=(name or "")[:255] or None,
                             customer_name=(customer_name or "")[:255] or None, event=event, changes=items, source=source,
                             operation_id=op_id, detected_by=self.detected_by, at=datetime.now(timezone.utc)))
        self.added += 1
        self.outside += source == "outside"

    def _judge(self, entity, account_id, customer_id, field, since, event, auto=False) -> dict:
        if auto or (field is not None and field not in PERSON[entity]):
            return {"how": "auto"}
        op = self._op(entity, account_id, customer_id, field, since, event)
        return {"how": "portal", "operation": op.id} if op else {"how": "outside"}

    def subscription(self, row, before: Optional[dict], since=None, customer_name=None, was_removed=False) -> None:
        """after apply_subscription — before = sub_snapshot(row) taken before it; None = a new row"""
        after = sub_snapshot(row)
        if before is None:
            j = self._judge("subscription", row.account_id, row.customer_id, None, since, "new")
            items = [{"field": f, "old": None, "new": after[f], **j} for f in ("quantity", "billing_type", "state") if after[f] is not None]
            self._add("subscription", row.account_id, row.customer_id, row.display_name, customer_name, "new", items or [{"field": "state", "old": None, "new": None, **j}])
            return
        diff = [f for f in SUB_TRACK if differs(f, before[f], after[f])]
        if not diff and not was_removed:
            return
        now = datetime.now(timezone.utc).date().isoformat()
        renewed = "contract_end" in diff and before["contract_end"] and after["contract_end"] and after["contract_end"] > before["contract_end"]
        ended = before["state"] == "Active" and after["state"] != "Active" and (
            (before["end_action"] == "Terminate" and before["contract_end"] and before["contract_end"] <= now)
            or (before["scheduled_termination"] and before["scheduled_termination"] <= now))
        items = []
        for f in diff:
            auto = (renewed and f in ("quantity", "billing_type", "renew_configured")) or (ended and f in ("state", "end_action", "scheduled_termination"))
            items.append({"field": f, "old": before[f], "new": after[f], **self._judge("subscription", row.account_id, row.customer_id, f, since, "changed", auto)})
        self._add("subscription", row.account_id, row.customer_id, row.display_name, customer_name, "returned" if was_removed else "changed",
                  items or [{"field": "state", "old": None, "new": after["state"], "how": "auto"}])

    def subscription_removed(self, row, since=None, customer_name=None) -> None:
        j = self._judge("subscription", row.account_id, row.customer_id, "state", since, "removed", auto=row.state != "Active")
        self._add("subscription", row.account_id, row.customer_id, row.display_name, customer_name, "removed",
                  [{"field": "state", "old": row.state, "new": None, **j}])

    def customer(self, c, before: Optional[dict], since=None, was_removed=False) -> None:
        after = cust_snapshot(c)
        if before is None:
            j = self._judge("customer", c.account_id, c.account_id, None, since, "new")
            self._add("customer", c.account_id, c.account_id, c.name, c.name, "new", [{"field": "name", "old": None, "new": c.name, **j}])
            return
        diff = [f for f in CUST_TRACK if before[f] != after[f]]
        if not diff and not was_removed:
            return
        items = [{"field": f, "old": before[f], "new": after[f], **self._judge("customer", c.account_id, c.account_id, f, since, "changed")} for f in diff]
        self._add("customer", c.account_id, c.account_id, c.name, c.name, "returned" if was_removed else "changed",
                  items or [{"field": "state", "old": None, "new": c.state, "how": "auto"}])

    def customer_removed(self, c, since=None) -> None:
        j = self._judge("customer", c.account_id, c.account_id, "state", since, "removed")
        self._add("customer", c.account_id, c.account_id, c.name, c.name, "removed", [{"field": "state", "old": c.state, "new": None, **j}])


def out(ch: CdChange) -> dict:
    return {"id": ch.id, "at": ch.at.isoformat() if ch.at else None, "entity": ch.entity, "account_id": ch.account_id, "customer_id": ch.customer_id,
            "name": ch.name, "customer_name": ch.customer_name, "event": ch.event, "changes": ch.changes or [], "source": ch.source,
            "operation_id": ch.operation_id, "detected_by": ch.detected_by, "text": describe(ch),
            "reviewed_at": ch.reviewed_at.isoformat() if ch.reviewed_at else None, "reviewed_by": ch.reviewed_by, "review_note": ch.review_note}
