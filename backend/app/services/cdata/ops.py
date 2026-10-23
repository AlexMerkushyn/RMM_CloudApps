"""
Every change in C-Data goes through here — never anywhere else (docs/cdata/README.md «פעולות»). The account is LIVE:
purchases cost money and NCE terms bind for a year or three.

preview(kind, payload)  → what will happen (Hebrew), the cost where it can be computed, warnings, the confirmation asked
execute(...)            → in this order, each step refusing before the next:
    1. the safety switch cdata_settings.writes_enabled (off by default; only Creator turns it on)
    2. the permission of the operation (OPERATIONS[kind].perm — checked again here, not only in the router)
    3. at most RATE_PER_HOUR changes an hour per user (Redis; no Redis = refused)
    4. a reason (≥ 3 characters) and the confirmation: a tick, or the exact name for what cannot be undone
    5. the state before (read) → a cdata_operations row (pending) → client.write with a WriteGrant of that row
    6. the result on the row (done / failed + C-Data's message), our copy refreshed, the audit log, an e-mail
A full card (customer / reseller / user) is read and the change laid over it, so C-Data never blanks what was not sent;
what we store of it stays cleaned (sanitize.clean).
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cdata import CdCustomer, CdOperation, CdSubscription
from app.services.cdata import store
from app.services.cdata.client import CdClient, CdError, WriteGrant
from app.services.cdata.sanitize import clean

log = logging.getLogger(__name__)
RATE_PER_HOUR = 30
ROLES = {"orders": "cdata.orders", "customers": "cdata.customers", "admin": "cdata.admin"}


class OpError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


@dataclass
class Plan:
    method: str
    body: dict
    summary: str
    target_id: Optional[int] = None
    customer_id: Optional[int] = None
    confirm: dict = None                 # {"type": "check"} | {"type": "text", "value": "<exact name>"}
    cost: Optional[str] = None
    warnings: list = None
    refresh: Optional[str] = None        # what to re-read into our copy: subscription | customer_subs | customer | marketplace | credit | credit_orders | roles | reseller | none


@dataclass
class OpDef:
    label: str
    role: str                            # orders | customers | admin
    build: Callable


def _now():
    return datetime.now(timezone.utc)


def _int(v, name="ערך", lo=None, hi=None) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise OpError(f"{name}: מספר שלם")
    if (lo is not None and n < lo) or (hi is not None and n > hi):
        raise OpError(f"{name}: בין {lo} ל-{hi}")
    return n


def _txt(v, name, max_len=255, required=True) -> str:
    s = str(v or "").strip()
    if required and not s:
        raise OpError(f"חסר: {name}")
    if len(s) > max_len:
        raise OpError(f"{name}: עד {max_len} תווים")
    return s


def _fields(v) -> dict:
    if v is None:
        return {}
    if not isinstance(v, dict) or len(v) > 80:
        raise OpError("שדות לא תקינים")
    return {str(k)[:120]: v2 for k, v2 in v.items()}


def _money(v: Optional[Decimal], cur: Optional[str]) -> str:
    return f"{v:,.2f} {cur or ''}".strip() if v is not None else "—"


async def _sub(db: AsyncSession, account_id) -> CdSubscription:
    s = await db.get(CdSubscription, _int(account_id, "מנוי"))
    if s is None:
        raise OpError("המנוי לא נמצא בעותק של הפורטל — הריצו סנכרון", 404)
    return s


async def _cust_name(db: AsyncSession, cid) -> str:
    c = await db.get(CdCustomer, cid) if cid else None
    return c.name if c else str(cid or "")


# ---------- subscriptions ----------

async def b_quantity(db, client, p):
    s = await _sub(db, p.get("account_id"))
    if s.kind != "licence" or s.state != "Active":
        raise OpError("אפשר לשנות כמות רק במנוי רישיונות פעיל")
    q = _int(p.get("quantity"), "כמות", 1, 100000)
    if q == (s.quantity or 0):
        raise OpError("הכמות לא השתנתה")
    delta = q - (s.quantity or 0)
    warn = []
    if delta < 0 and s.full_refund_end and _now() > s.full_refund_end:
        warn.append("חלון הביטול עם החזר (7 ימים מהרכישה / ההגדלה) עבר — Microsoft לא מאפשרת להקטין כמות עכשיו; "
                    "C-Data תסרב או שההקטנה תחול רק בחידוש. להקטנה בסוף התקופה — «הגדרות חידוש».")
    if delta > 0:
        warn.append("הגדלה מחייבת מיד ולכל תקופת ההתחייבות הנותרת" + (f" ({s.commitment_months} חודשים)" if s.commitment_months else ""))
    cost = None
    if s.unit_price is not None:
        cost = f"{'+' if delta > 0 else ''}{delta} × {_money(s.unit_price, s.currency)} = {_money(s.unit_price * delta, s.currency)} לחודש"
    body = {"subscription": {"AccountId": s.account_id, "ServiceName": s.service_name,
                             "Fields": [{"displayname": "Quantity", "name": "Quantity", "value": str(q)}]}}
    return Plan("UpdateSubscription", body, f"שינוי כמות של «{s.display_name}» אצל {await _cust_name(db, s.customer_id)}: {s.quantity} ← {q}",
                s.account_id, s.customer_id, {"type": "check"}, cost, warn, "subscription")


async def b_end_action(db, client, p):
    s = await _sub(db, p.get("account_id"))
    action = p.get("action")
    if action not in ("Renew", "Terminate"):
        raise OpError("פעולה בסוף התקופה: Renew או Terminate")
    # only the action: re-sending even an unchanged quantity could open a change order at Microsoft
    body = {"subscription": {"AccountId": s.account_id, "ServiceName": s.service_name, "Fields": [], "AdvancePeriodEndAction": action}}
    txt = "יחודש אוטומטית" if action == "Renew" else "לא יחודש — יסתיים בסוף התקופה"
    end = s.contract_end.date().isoformat() if s.contract_end else "סוף התקופה"
    return Plan("UpdateSubscription", body, f"«{s.display_name}» אצל {await _cust_name(db, s.customer_id)} {txt} ({end})",
                s.account_id, s.customer_id, {"type": "text", "value": s.display_name} if action == "Terminate" else {"type": "check"},
                None, [], "subscription")


async def b_update_fields(db, client, p):
    s = await _sub(db, p.get("account_id"))
    f = _fields(p.get("fields"))
    if not f and not p.get("purchase_order") and not p.get("contract_id"):
        raise OpError("לא נבחר שינוי")
    sub = {"AccountId": s.account_id, "ServiceName": s.service_name,
           "Fields": [{"displayname": k, "name": k, "value": "" if v is None else str(v)} for k, v in f.items()]}
    if p.get("purchase_order") is not None:
        sub["PurchaseOrderNumber"] = _txt(p["purchase_order"], "מספר הזמנה", 100, False)
    if p.get("contract_id") is not None:
        sub["ContractId"] = _txt(p["contract_id"], "מספר חוזה", 100, False)
    return Plan("UpdateSubscription", {"subscription": sub}, f"עדכון שדות של «{s.display_name}»: {', '.join(f) or 'הזמנה / חוזה'}",
                s.account_id, s.customer_id, {"type": "check"}, None, [], "subscription")


async def b_renew_config(db, client, p):
    s = await _sub(db, p.get("account_id"))
    values = _fields(p.get("values"))
    if not values:
        raise OpError("לא נבחרו ערכי חידוש")
    return Plan("ConfigureSubscriptionRenew", {"accountId": s.account_id, "fieldValues": values},
                f"הגדרות החידוש של «{s.display_name}»: " + ", ".join(f"{k}={v}" for k, v in values.items()),
                s.account_id, s.customer_id, {"type": "check"}, None, ["הערכים יחולו בחידוש בסוף התקופה"], "subscription")


async def b_renew_reset(db, client, p):
    s = await _sub(db, p.get("account_id"))
    return Plan("ResetDefaultRenewValues", {"accountId": s.account_id}, f"ביטול הגדרות החידוש של «{s.display_name}» (חזרה לברירת המחדל)",
                s.account_id, s.customer_id, {"type": "check"}, None, [], "subscription")


async def b_custom_action(db, client, p):
    s = await _sub(db, p.get("account_id"))
    action = _txt(p.get("action"), "פעולה", 80)
    allowed = await client.read("GetAccountCustomActionsWithFields", {"accountId": s.account_id}) or []
    act = next((a for a in allowed if a.get("ActionName") == action), None)
    if act is None:
        raise OpError("הפעולה לא זמינה למנוי הזה")
    fields = _fields(p.get("fields"))
    risky = action.upper() in ("CHANGESTATUS", "OUTGOINGTRANSFER")
    body = {"action": action, "subscriptionAccount": {"AccountId": s.account_id, "Fields": fields, "ServiceName": s.service_name}}
    return Plan("ExecuteAccountCustomAction", body, f"«{act.get('ActionDisplayName') or action}» על «{s.display_name}» אצל {await _cust_name(db, s.customer_id)}",
                s.account_id, s.customer_id, {"type": "text", "value": s.display_name} if risky else {"type": "check"}, None,
                ["השעיה עוצרת את השירות למשתמשי הלקוח"] if action.upper() == "CHANGESTATUS" else [], "subscription")


async def b_upgrade(db, client, p):
    s = await _sub(db, p.get("account_id"))
    target = _txt(p.get("target_product"), "מוצר יעד", 255)
    options = (await client.read("GetPossibleServicesForUpgrade", {"accountId": s.account_id}) or {}).get("UpgradeProducts") or []
    t = next((o for o in options if o.get("ProductName") == target), None)
    if t is None:
        raise OpError("המוצר הזה אינו אפשרות שדרוג למנוי")
    body = {"sourceAccountId": s.account_id, "targetProductName": target, "purchaseOrderCommitment": bool(p.get("po_commitment")),
            "fieldValues": _fields(p.get("fields"))}
    if p.get("target_account_id"):
        body["targetAccountId"] = _int(p["target_account_id"], "מנוי יעד")
    return Plan("ExecuteSubscriptionUpgrade", body, f"שדרוג «{s.display_name}» ← «{t.get('DisplayName')}» אצל {await _cust_name(db, s.customer_id)}",
                s.account_id, s.customer_id, {"type": "check"}, None, ["שדרוג משנה מחיר ותקופת התחייבות — בדקו במחירון"], "customer_subs")


async def b_terminate(db, client, p):
    s = await _sub(db, p.get("account_id"))
    warn = ["אי אפשר לבטל את הביטול"]
    if s.full_refund_end and _now() > s.full_refund_end:
        warn.append("חלון ההחזר עבר — ייתכן חיוב עד סוף תקופת ההתחייבות")
    if s.kind == "tenant":
        warn.append("זה ה-tenant של Microsoft — כל הרישיונות התלויים בו יושפעו")
    return Plan("TerminateAccount", {"accountId": s.account_id, "terminationReason": _txt(p.get("termination_reason") or "", "סיבת ביטול", 500, False)},
                f"ביטול המנוי «{s.display_name}» אצל {await _cust_name(db, s.customer_id)}", s.account_id, s.customer_id,
                {"type": "text", "value": s.display_name}, None, warn, "subscription")


async def b_retry(db, client, p):
    s = await _sub(db, p.get("account_id"))
    return Plan("RetryLastFailedProvisioning", {"accountId": s.account_id}, f"ניסיון חוזר לאספקה של «{s.display_name}»",
                s.account_id, s.customer_id, {"type": "check"}, None, [], "subscription")


async def b_purchase(db, client, p):
    cid = _int(p.get("customer_id"), "לקוח")
    cust = await db.get(CdCustomer, cid)
    if cust is None:
        raise OpError("הלקוח לא נמצא", 404)
    service = _txt(p.get("service_name"), "מוצר", 255)
    acc = {"ParentAccountId": cid, "ServiceName": service, "Fields": _fields(p.get("fields"))}
    if p.get("dependency_id"):
        acc["DependencyAccountId"] = _int(p["dependency_id"], "tenant")
    for k, name in (("purchase_order", "PurchaseOrderNumber"), ("contract_id", "ContractId"), ("scheduled_date", "ScheduledDate"), ("quote_id", "QuoteId")):
        if p.get(k):
            acc[name] = _txt(p[k], name, 100)
    if p.get("po_commitment") is not None:
        acc["PurchaseOrderCommitment"] = bool(p["po_commitment"])
    qty = acc["Fields"].get("Quantity")
    return Plan("CreateSubscription", {"subscriptionAccount": acc},
                f"רכישה ללקוח {cust.name}: «{p.get('service_display') or service}»" + (f" × {qty}" if qty else ""),
                None, cid, {"type": "check"}, _txt(p.get("cost_hint"), "עלות", 200, False) or None,     # the screen's estimate from the price list
                ["רכישה מחייבת לכל תקופת ההתחייבות שנבחרה (ביטול מלא רק ב-7 הימים הראשונים)"],
                "customer_subs")


# ---------- customers, departments, users ----------

COMPANY_KEYS = ("CompanyName", "Address", "City", "Zip", "Country", "State", "Email", "Domain", "VATID", "ContractId", "PurchaseOrderNumber",
                "CustomerId", "TechnicalEmail", "ContactPhone", "TechnicalContact", "ContactPerson", "ReferenceNumber", "Industry",
                "CompanyContractEndDate", "Language", "Marketplace", "Marketplaces", "Salesman")


def _company(p: dict) -> dict:
    c = {k: p[k] for k in COMPANY_KEYS if k in p}
    if "Domain" in c and not isinstance(c["Domain"], list):
        c["Domain"] = [d.strip() for d in str(c["Domain"]).split(",") if d.strip()]
    for k, v in c.items():
        if isinstance(v, str) and len(v) > 255:
            raise OpError(f"{k}: עד 255 תווים")
    return c


async def b_customer_create(db, client, p):
    row = await store.get_or_create(db)
    c = _company(p.get("company") or {})
    _txt(c.get("CompanyName"), "שם החברה")
    c["ParentAccountId"] = row.reseller_id
    c["CreateDefaultAdminUser"] = bool(p.get("create_admin_user"))
    return Plan("CreateCompany", {"companyAccount": c}, f"לקוח חדש ב-C-Data: {c['CompanyName']}", None, None, {"type": "check"}, None, [], "none")


async def b_customer_update(db, client, p):
    cid = _int(p.get("account_id"), "לקוח")
    cur = await client.read("GetCompany", {"accountId": cid})
    cur = (cur[0] if isinstance(cur, list) and cur else cur) or {}
    changes = _company(p.get("company") or {})
    if not changes:
        raise OpError("לא נבחר שינוי")
    body = {**cur, **changes, "AccountId": cid}
    return Plan("UpdateCompany", {"company": body}, f"עדכון פרטי הלקוח {cur.get('CompanyName') or cid}: {', '.join(changes)}",
                cid, cid, {"type": "check"}, None, [], "customer")


async def b_department_create(db, client, p):
    d = {k: p[k] for k in ("DepartmentName", "VATID", "ContractId", "Address", "City", "State", "Country", "Zip", "Email", "Language",
                           "PurchaseOrderNumber", "Phone") if k in p}
    _txt(d.get("DepartmentName"), "שם המחלקה")
    d["ParentAccountId"] = _int(p.get("customer_id"), "לקוח")
    return Plan("CreateDepartment", {"departmentAccount": d}, f"מחלקה חדשה «{d['DepartmentName']}» אצל {await _cust_name(db, d['ParentAccountId'])}",
                None, d["ParentAccountId"], {"type": "check"}, None, [], "none")


async def b_department_update(db, client, p):
    aid = _int(p.get("account_id"), "מחלקה")
    cur = await client.read("GetDepartment", {"accountId": aid}) or {}
    d = {k: p[k] for k in ("DepartmentName", "VATID", "ContractId", "Address", "City", "State", "Country", "Zip", "Email", "Language",
                           "PurchaseOrderNumber", "Phone") if k in p}
    if not d:
        raise OpError("לא נבחר שינוי")
    body = {k: cur.get(k) for k in ("DepartmentName", "VATID", "ContractId", "Address", "City", "State", "Country", "Zip", "Email", "Language",
                                    "PurchaseOrderNumber", "Phone") if cur.get(k) is not None}
    body.update(d)
    body["AccountId"] = aid
    return Plan("UpdateDepartment", {"department": body}, f"עדכון המחלקה «{cur.get('DepartmentName') or aid}»", aid, None, {"type": "check"}, None, [], "none")


async def b_user_create(db, client, p):
    u = {"Email": _txt(p.get("Email"), "אימייל"), "FirstName": _txt(p.get("FirstName"), "שם פרטי"), "LastName": _txt(p.get("LastName"), "שם משפחה"),
         "Username": _txt(p.get("Username") or p.get("Email"), "שם משתמש"), "ParentAccountId": _int(p.get("parent_id"), "לקוח / משווק")}
    return Plan("CreateUser", {"userAccount": u}, f"משתמש חדש באתר C-Data: {u['Username']}", None, u["ParentAccountId"], {"type": "check"}, None,
                ["המשתמש יקבל גישה לחנות C-Data של הלקוח"], "none")


async def b_user_update(db, client, p):
    aid = _int(p.get("account_id"), "משתמש")
    cur = await client.read("GetUser", {"accountId": aid}) or {}
    body = {"AccountId": aid, "FirstName": _txt(p.get("FirstName", cur.get("FirstName")), "שם פרטי"),
            "LastName": _txt(p.get("LastName", cur.get("LastName")), "שם משפחה"), "Email": p.get("Email", cur.get("Email"))}
    return Plan("UpdateUser", {"user": body}, f"עדכון המשתמש {cur.get('Username') or aid}", aid, None, {"type": "check"}, None, [], "none")


async def b_account_terminate(db, client, p):
    """the account must really be of that kind (a customer of our copy / a user / a department read from C-Data) and the name
    to type comes from there — never from the request, so a subscription or another account cannot be closed this way"""
    aid = _int(p.get("account_id"), "חשבון")
    kind = p.get("account_kind")
    if kind == "customer":
        c = await db.get(CdCustomer, aid)
        if c is None:
            raise OpError("הלקוח לא נמצא בעותק של הפורטל", 404)
        name = c.name
        warn = ["כל המנויים של הלקוח יבוטלו", "אי אפשר לבטל את הפעולה"]
    elif kind in ("user", "department"):
        try:
            cur = await client.read("GetUser" if kind == "user" else "GetDepartment", {"accountId": aid}) or {}
        except CdError:
            cur = {}
        cur = (cur[0] if isinstance(cur, list) and cur else cur) or {}
        if not isinstance(cur, dict) or cur.get("AccountId") != aid:
            raise OpError("המשתמש לא נמצא ב-C-Data" if kind == "user" else "המחלקה לא נמצאה ב-C-Data", 404)
        name = str(cur.get("Username") or cur.get("Email") if kind == "user" else cur.get("DepartmentName") or aid)
        warn = ["אי אפשר לבטל את הפעולה"]
    else:
        raise OpError("סוג חשבון לא מוכר")
    return Plan("TerminateAccount", {"accountId": aid, "terminationReason": _txt(p.get("termination_reason") or "", "סיבה", 500, False)},
                f"סגירת {'הלקוח' if kind == 'customer' else 'המשתמש' if kind == 'user' else 'המחלקה'} «{name}» ב-C-Data",
                aid, aid if kind == "customer" else None, {"type": "text", "value": name}, None, warn, "customer" if kind == "customer" else "none")


# ---------- reseller administration ----------

async def b_credit_limit(db, client, p):
    cid = _int(p.get("account_id"), "לקוח")
    if await db.get(CdCustomer, cid) is None:
        raise OpError("הלקוח לא נמצא בעותק של הפורטל", 404)
    limit = p.get("limit")
    body = {"accountId": cid, "comment": _txt(p.get("comment"), "הערה", 500)}
    if limit not in (None, ""):
        try:
            body["limit"] = float(limit)
        except (TypeError, ValueError):
            raise OpError("מסגרת אשראי: מספר")
        if body["limit"] < 0:
            raise OpError("מסגרת אשראי: לא שלילית")
    txt = f"מסגרת אשראי {body['limit']:,.2f}" if "limit" in body else "ביטול מסגרת האשראי (בלי בדיקת אשראי)"
    return Plan("SetCreditLimit", body, f"{txt} ללקוח {await _cust_name(db, cid)}", cid, cid, {"type": "check"}, None, [], "credit")


async def _credit_order(client, request_id):
    rid = _int(request_id, "בקשה")
    orders = await client.read("ListCreditCheckOrdersForApproval", {}) or []
    o = next((x for x in orders if x.get("RequestId") == rid), None)
    if o is None:
        raise OpError("הבקשה כבר לא ממתינה לאישור", 404)
    return o


async def b_credit_approve(db, client, p):
    o = await _credit_order(client, p.get("request_id"))
    o = {**o, "Comment": _txt(p.get("comment") or "", "הערה", 500, False)}
    return Plan("ApproveCreditCheckOrder", o, f"אישור הזמנה בבדיקת אשראי: {o.get('ProductDisplayName')} ל-{o.get('EndCustomerName')}",
                o.get("RequestId"), o.get("EndCustomerAccountId"), {"type": "check"}, None, ["ההזמנה תבוצע ותחויב"], "credit_orders")


async def b_credit_decline(db, client, p):
    o = await _credit_order(client, p.get("request_id"))
    o = {**o, "Comment": _txt(p.get("comment"), "סיבת הדחייה", 500)}
    return Plan("DeclineCreditCheckOrder", o, f"דחיית הזמנה בבדיקת אשראי: {o.get('ProductDisplayName')} ל-{o.get('EndCustomerName')}",
                o.get("RequestId"), o.get("EndCustomerAccountId"), {"type": "check"}, None, [], "credit_orders")


async def b_special_deal_set(db, client, p):
    s = await _sub(db, p.get("account_id"))
    d = p.get("deal") or {}
    items = d.get("DiscountItems") or []
    if not isinstance(items, list) or not items:
        raise OpError("חסרים פריטי הנחה")
    deal = {"ChargeStreamId": _int(d.get("ChargeStreamId"), "ChargeStream"), "ValidUntil": _txt(d.get("ValidUntil"), "בתוקף עד (MM-YYYY)", 7),
            "IsCustomCharge": bool(d.get("IsCustomCharge")), "LinkToPriceProtection": bool(d.get("LinkToPriceProtection")),
            "Comments": _txt(d.get("Comments") or "", "הערה", 500, False),
            "DiscountItems": [{k: i[k] for k in ("PriceableItemId", "Discount", "CustomCharge") if k in i} for i in items]}
    return Plan("SetSpecialDeal", {"accountId": s.account_id, "specialDeal": deal}, f"הנחה מיוחדת על «{s.display_name}» עד {deal['ValidUntil']}",
                s.account_id, s.customer_id, {"type": "check"}, None, ["משנה את המחיר ללקוח"], "none")


async def b_special_deal_delete(db, client, p):
    s = await _sub(db, p.get("account_id"))
    return Plan("DeleteSpecialDeal", {"accountId": s.account_id, "chargeStreamId": _int(p.get("charge_stream_id"), "ChargeStream")},
                f"ביטול ההנחה המיוחדת על «{s.display_name}»", s.account_id, s.customer_id, {"type": "check"}, None, [], "none")


async def b_marketplace_create(db, client, p):
    name = _txt(p.get("name"), "שם המחירון", 120)
    return Plan("CreateMarketplace", {"marketplaceName": name}, f"מחירון (marketplace) חדש: {name}", None, None, {"type": "check"}, None, [], "marketplace")


async def b_marketplace_delete(db, client, p):
    mid = _int(p.get("marketplace_id"), "מחירון")
    mp = next((m for m in await client.read("GetMarketplaces", {}) or [] if m.get("Id") == mid), None)
    if mp is None:
        raise OpError("המחירון לא נמצא ב-C-Data", 404)
    name = str(mp.get("Name") or mid)                        # the name to type comes from C-Data, not from the request
    return Plan("DeleteMarketplace", {"marketplaceOfferId": mid}, f"מחיקת המחירון «{name}»", mid, None, {"type": "text", "value": name}, None,
                ["לקוחות שמשויכים אליו יישארו בלי מחירון"], "marketplace")


def _services(p) -> list:
    s = p.get("services") or []
    if not isinstance(s, list) or not s or len(s) > 200:
        raise OpError("בחרו 1–200 שירותים")
    return [_txt(x, "שירות", 255) for x in s]


async def b_marketplace_add(db, client, p):
    mid, names = _int(p.get("marketplace_id"), "מחירון"), _services(p)
    return Plan("AddMarketplaceServices", {"marketplaceId": mid, "serviceNames": names}, f"הוספת {len(names)} שירותים למחירון {mid}",
                mid, None, {"type": "check"}, None, [], "marketplace")


async def b_marketplace_remove(db, client, p):
    mid, names = _int(p.get("marketplace_id"), "מחירון"), _services(p)
    return Plan("DeleteMarketplaceServices", {"marketplaceId": mid, "serviceNames": names}, f"הסרת {len(names)} שירותים מהמחירון {mid}",
                mid, None, {"type": "check"}, None, ["שירות עם מנויים פעילים יוסתר (לא יימחק)"], "marketplace")


async def b_marketplace_prices(db, client, p):
    mid = _int(p.get("marketplace_id"), "מחירון")
    services = p.get("services") or []
    if not isinstance(services, list) or not services or len(services) > 200:
        raise OpError("אין מחירים לעדכן")
    n = sum(len(s.get("Charges") or []) for s in services)
    return Plan("UpdateMarketplaceServiceCharges", {"marketplaceId": mid, "marketplaceServiceInfo": services},
                f"עדכון {n} מחירים במחירון {mid}", mid, None, {"type": "check"}, None, ["המחיר החדש יחול על הלקוחות של המחירון"], "marketplace")


async def b_marketplace_terms(db, client, p):
    mid, product = _int(p.get("marketplace_id"), "מחירון"), _txt(p.get("product_name"), "מוצר")
    return Plan("AcceptTermsForMarketplaceService", {"marketplaceId": mid, "productName": product}, f"אישור תנאי השימוש של {product} במחירון {mid}",
                mid, None, {"type": "check"}, None, [], "marketplace")


async def b_roles_users(db, client, p):
    users = p.get("users") or []
    if not isinstance(users, list) or len(users) > 200:
        raise OpError("רשימת משתמשים לא תקינה")
    body = {"roleUsers": {"Id": _int(p.get("role_id"), "תפקיד"), "CompanyAccountId": _int(p.get("company_account_id"), "חברה"),
                          "Users": [{"AccountId": _int(u.get("AccountId"), "משתמש"), "Username": str(u.get("Username") or "")} for u in users]}}
    return Plan("UpdateSecurityRolesUsers", body, f"עדכון המשתמשים של התפקיד {p.get('role_name') or body['roleUsers']['Id']} ({len(users)})",
                body["roleUsers"]["Id"], None, {"type": "check"}, None, ["משתמש שיוסר מהתפקיד יאבד את ההרשאות שלו"], "roles")


async def b_reseller_update(db, client, p):
    cur = await client.read("GetReseller", {})
    cur = (cur[0] if isinstance(cur, list) and cur else cur) or {}
    changes = _company(p.get("reseller") or {})
    if "MPNId" in (p.get("reseller") or {}):
        changes["MPNId"] = _txt(p["reseller"]["MPNId"], "MPN ID", 40, False)
    if not changes:
        raise OpError("לא נבחר שינוי")
    return Plan("UpdateReseller", {"reseller": {**cur, **changes, "AccountId": cur.get("AccountId")}},
                f"עדכון פרטי המשווק: {', '.join(changes)}", cur.get("AccountId"), None, {"type": "check"}, None, [], "reseller")


async def b_reseller_create(db, client, p):
    row = await store.get_or_create(db)
    c = _company(p.get("reseller") or {})
    _txt(c.get("CompanyName"), "שם")
    c.update({"ParentAccountId": row.reseller_id, "CreateDefaultMarketplace": bool(p.get("create_marketplace")),
              "CreateDefaultAdminUser": bool(p.get("create_admin_user"))})
    return Plan("CreateReseller", {"resellerAccount": c}, f"משווק משנה חדש: {c['CompanyName']}", None, None, {"type": "check"}, None, [], "none")


OPERATIONS: dict[str, OpDef] = {
    "quantity": OpDef("שינוי כמות רישיונות", "orders", b_quantity),
    "end_action": OpDef("חידוש / סיום בסוף התקופה", "orders", b_end_action),
    "update_fields": OpDef("עדכון שדות מנוי", "orders", b_update_fields),
    "renew_config": OpDef("הגדרות חידוש", "orders", b_renew_config),
    "renew_reset": OpDef("ביטול הגדרות חידוש", "orders", b_renew_reset),
    "custom_action": OpDef("פעולה על מנוי", "orders", b_custom_action),
    "upgrade": OpDef("שדרוג מנוי", "orders", b_upgrade),
    "terminate": OpDef("ביטול מנוי", "orders", b_terminate),
    "retry": OpDef("ניסיון אספקה חוזר", "orders", b_retry),
    "purchase": OpDef("רכישה", "orders", b_purchase),
    "customer_create": OpDef("לקוח חדש", "customers", b_customer_create),
    "customer_update": OpDef("עדכון לקוח", "customers", b_customer_update),
    "department_create": OpDef("מחלקה חדשה", "customers", b_department_create),
    "department_update": OpDef("עדכון מחלקה", "customers", b_department_update),
    "user_create": OpDef("משתמש חדש בחנות", "customers", b_user_create),
    "user_update": OpDef("עדכון משתמש בחנות", "customers", b_user_update),
    "account_terminate": OpDef("סגירת חשבון", "customers", b_account_terminate),
    "credit_limit": OpDef("מסגרת אשראי", "admin", b_credit_limit),
    "credit_approve": OpDef("אישור הזמנה באשראי", "admin", b_credit_approve),
    "credit_decline": OpDef("דחיית הזמנה באשראי", "admin", b_credit_decline),
    "special_deal_set": OpDef("הנחה מיוחדת", "admin", b_special_deal_set),
    "special_deal_delete": OpDef("ביטול הנחה מיוחדת", "admin", b_special_deal_delete),
    "marketplace_create": OpDef("מחירון חדש", "admin", b_marketplace_create),
    "marketplace_delete": OpDef("מחיקת מחירון", "admin", b_marketplace_delete),
    "marketplace_add": OpDef("הוספת שירותים למחירון", "admin", b_marketplace_add),
    "marketplace_remove": OpDef("הסרת שירותים מהמחירון", "admin", b_marketplace_remove),
    "marketplace_prices": OpDef("עדכון מחירים", "admin", b_marketplace_prices),
    "marketplace_terms": OpDef("אישור תנאי שימוש", "admin", b_marketplace_terms),
    "roles_users": OpDef("משתמשים בתפקיד", "admin", b_roles_users),
    "reseller_update": OpDef("עדכון פרטי המשווק", "admin", b_reseller_update),
    "reseller_create": OpDef("משווק משנה חדש", "admin", b_reseller_create),
}


def permission_of(kind: str) -> str:
    if kind not in OPERATIONS:
        raise OpError("פעולה לא מוכרת", 404)
    return ROLES[OPERATIONS[kind].role]


async def plan(db: AsyncSession, client: CdClient, kind: str, payload: dict) -> Plan:
    if kind not in OPERATIONS:
        raise OpError("פעולה לא מוכרת", 404)
    p = await OPERATIONS[kind].build(db, client, payload or {})
    p.confirm = p.confirm or {"type": "check"}
    p.warnings = p.warnings or []
    return p


def preview_out(kind: str, p: Plan, writes_enabled: bool) -> dict:
    return {"kind": kind, "label": OPERATIONS[kind].label, "summary": p.summary, "cost": p.cost, "warnings": p.warnings, "confirm": p.confirm,
            "method": p.method, "writes_enabled": writes_enabled}


def _confirmed(p: Plan, confirm: Any) -> bool:
    if p.confirm.get("type") == "text":
        return isinstance(confirm, str) and confirm.strip().casefold() == str(p.confirm.get("value") or "").strip().casefold()
    return confirm is True


def _rate_ok(user_id) -> bool:
    try:
        import redis
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2)
        key = f"cdata:ops:{user_id}:{_now().strftime('%Y%m%d%H')}"
        n = r.incr(key)
        r.expire(key, 3700)
        return n <= RATE_PER_HOUR
    except Exception:
        return False                         # fail closed: no counter, no change


async def execute(db: AsyncSession, user, kind: str, payload: dict, reason: str, confirm: Any, ip: Optional[str] = None) -> dict:
    from app.dependencies import user_can
    from app.utils.audit_logger import log_audit_event
    row = await store.get_or_create(db)
    if not row.writes_enabled:
        raise OpError("שינויים ב-C-Data חסומים: המתג «לאפשר שינויים ב-C-Data» כבוי (ניהול ← מודולים ← C-Data). "
                      "רק Creator יכול להפעיל אותו.", 403)
    perm = permission_of(kind)
    if not user_can(user, perm, "write"):
        raise OpError("אין לך הרשאה לפעולה הזו", 403)
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise OpError("כתבו סיבה לפעולה (לפחות 3 תווים) — היא נשמרת ביומן")
    if not _rate_ok(user.id):
        raise OpError(f"הגעתם למגבלה של {RATE_PER_HOUR} שינויים בשעה (או ש-Redis לא זמין) — נסו מאוחר יותר", 429)
    client = store.build_client(row, "operation", user.username)
    try:
        p = await plan(db, client, kind, payload)
        if not _confirmed(p, confirm):
            raise OpError("האישור לא תואם — " + ("הקלידו בדיוק: " + str(p.confirm.get("value")) if p.confirm.get("type") == "text" else "סמנו את האישור"))
        before = None
        if p.target_id and p.refresh in ("subscription",):
            try:
                before = clean(await client.read("GetSubscription", {"accountId": p.target_id}))
            except CdError:
                before = None
        op = CdOperation(kind=kind, method=p.method, target_id=p.target_id, customer_id=p.customer_id, summary=p.summary, reason=reason[:1000],
                         request=clean(p.body), before=before, status="pending", user_id=user.id, user_name=user.username, ip=ip)
        db.add(op)
        await db.commit()
        await db.refresh(op)
        try:
            resp = await client.write(p.method, p.body, WriteGrant(op.id, user.username))
            op.status, op.response = "done", clean(resp) if isinstance(resp, (dict, list)) else ({"value": str(resp)[:500]} if resp else None)
        except CdError as e:
            op.status, op.error = "failed", str(e)[:2000]
        op.finished_at = _now()
        await db.commit()
        if op.status == "done":
            await _refresh(db, client, p)
        await log_audit_event(user_id=user.id, user_name=user.username, action=f"CDATA_{kind.upper()}", module="cdata",
                              target_id=str(p.target_id or p.customer_id or ""), status=200 if op.status == "done" else 502, ip_address=ip,
                              details={"operation": op.id, "summary": p.summary, "reason": reason[:300], "result": op.status, "error": op.error})
        await _notify(db, op)
        return {"id": op.id, "status": op.status, "error": op.error, "summary": p.summary}
    finally:
        await client.close()


async def _refresh(db: AsyncSession, client: CdClient, p: Plan) -> None:
    """re-reads what the operation changed; the difference goes to the change history (changes.py) as the portal's"""
    from app.services.cdata import changes, sync
    tracker = await changes.Tracker.load(db, detected_by="operation")
    try:
        if p.refresh == "subscription" and p.target_id:
            s = await client.read("GetSubscription", {"accountId": p.target_id})
            row = await db.get(CdSubscription, p.target_id)
            if row and isinstance(s, dict):
                before, since = changes.sub_snapshot(row), row.synced_at
                sync.apply_subscription(row, s)
                tracker.subscription(row, before, since, await _cust_name(db, row.customer_id))
        elif p.refresh in ("customer_subs", "customer") and p.customer_id:
            cust = await db.get(CdCustomer, p.customer_id)
            if p.refresh == "customer":
                card = await client.read("GetCompany", {"accountId": p.customer_id})
                card = (card[0] if isinstance(card, list) and card else card) or {}
                if cust and card.get("AccountId") == p.customer_id:
                    before, since = changes.cust_snapshot(cust), cust.synced_at
                    sync.apply_customer(cust, card)
                    tracker.customer(cust, before, since)
            await sync.store_subscriptions(db, p.customer_id, await client.read("GetSubscriptions", {"parentAccountId": p.customer_id}) or [],
                                           tracker, cust.name if cust else None)
        elif p.refresh == "marketplace":
            await sync.refresh_marketplaces(db, client, p.target_id)
        elif p.refresh == "credit" and p.customer_id:
            cust = await db.get(CdCustomer, p.customer_id)
            if cust:
                before = changes.cust_snapshot(cust) if cust.credit else None
                cust.credit = clean(await client.read("GetCreditLimit", {"accountId": p.customer_id}) or {})
                if before:
                    tracker.customer(cust, before)
        elif p.refresh == "credit_orders":
            await sync.cache_put(db, "credit_orders", await client.read("ListCreditCheckOrdersForApproval", {}) or [])
        elif p.refresh == "roles":
            await sync.cache_put(db, "roles", await client.read("GetSecurityRoles", {}) or [])
        elif p.refresh == "reseller":
            me = await client.read("GetReseller", {})
            await sync.cache_put(db, "reseller", (me[0] if isinstance(me, list) and me else me) or {})
        await db.commit()
    except CdError as e:
        log.info("cdata refresh after operation: %s", e)


async def _notify(db: AsyncSession, op: CdOperation) -> None:
    """Every change is e-mailed (the alert recipients, else the Creators) — a change in the live account is never silent."""
    import html
    from app.services.cdata.alerts import recipients
    from app.services.domain_email_service import SmtpNotConfigured, resolve_any_smtp, send_html
    to = await recipients(db)
    if not to:
        return
    ok = op.status == "done"
    e = lambda v: html.escape(str(v or ""))  # noqa: E731
    body = (f'<div dir="rtl" style="font-family:Arial,sans-serif;font-size:14px"><h3>{"בוצע" if ok else "נכשל"}: {e(op.summary)}</h3>'
            f'<p>ע״י {e(op.user_name)} · סיבה: {e(op.reason)}</p>' + (f'<p style="color:#c62828">{e(op.error)}</p>' if op.error else "") +
            '<p style="color:#888;font-size:12px">פעולה בחשבון C-Data מהפורטל (יומן הפעולות במודול C-Data).</p></div>')
    from app.services.cdata import activity
    sent, err = False, None
    try:
        sent, err = await send_html(await resolve_any_smtp(db), to, f"C-Data: {'בוצע' if ok else 'נכשל'} — {op.summary[:120]}", body)
    except SmtpNotConfigured as ex:
        err = str(ex)
    except Exception as ex:                 # the change happened; the e-mail is best effort
        err = str(ex)
        log.warning("cdata operation mail: %s", ex)
    await activity.record_system("system", "מייל על פעולה", f"פעולה #{op.id} · {len(to)} נמענים" + ("" if sent else f" — לא נשלח: {err}"),
                                 status=200 if sent else 502)
