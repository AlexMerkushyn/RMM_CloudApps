"""
Priority calls of the WhatsApp bot on top of the Mail2Priority client (services/mail2priority/priority_client.py,
whose logic stays as ported): contact by phone, the open-ticket count for the limit, the portal login details.
"""
import logging
from datetime import datetime, time as dtime, timezone

from app.services.mail2priority.body_extractor import TZ
from app.services.mail2priority.priority_client import Contact, PriorityAPIClient, PriorityError, phone_keys

log = logging.getLogger(__name__)


def client_from(snapshot: dict) -> PriorityAPIClient:
    if not snapshot.get("is_mock") and not snapshot.get("priority_base_url"):
        raise PriorityError("חיבור Priority לא הוגדר (Mail2Priority ← הגדרות, או חיבור נפרד בהגדרות הוואטסאפ)")
    return PriorityAPIClient(snapshot.get("priority_base_url") or "http://mock", snapshot.get("priority_api_user") or "",
                             snapshot.get("priority_api_pass") or "", is_mock=bool(snapshot.get("is_mock")))


def contact_dict(c: Contact) -> dict:
    return {"phone_id": c.phone_id, "name": c.name, "email": c.email, "custname": c.custname,
            "custdes": c.custdes, "phone": c.phone}


def to_contact(d: dict) -> Contact:
    return Contact(phone_id=int(d.get("phone_id") or 0), name=d.get("name") or "", email=d.get("email") or "",
                   custname=d.get("custname") or "", custdes=d.get("custdes") or "", phone=d.get("phone") or "")


def find_by_phone(client: PriorityAPIClient, wa_phone: str) -> list[Contact]:
    """Contacts of active customers with this number (972… → 0…; every phone field of PHONEBOOK)."""
    if client.is_mock:
        return [Contact(phone_id=1, name="איש קשר לדוגמה", email="demo@example.com", custname="CUST001",
                        custdes="לקוח לדוגמה (MOCK)", phone="0" + wa_phone[3:] if wa_phone.startswith("972") else wa_phone)]
    return client.find_contacts_by_phone([wa_phone])


def by_customer(contacts: list[Contact]) -> list[Contact]:
    """One contact per customer, in the order found."""
    seen, out = set(), []
    for c in contacts:
        if c.custname not in seen:
            seen.add(c.custname)
            out.append(c)
    return out


def _today_start_utc() -> str:
    start = datetime.combine(datetime.now(TZ).date(), dtime.min, tzinfo=TZ).astimezone(timezone.utc)
    return start.strftime("%Y-%m-%dT%H:%M:%SZ")


def open_tickets_today(client: PriorityAPIClient, contact: Contact, statuses: list[str], scope: str) -> tuple[int, list[dict]]:
    """
    Tickets opened today (Israel time) for the customer in one of `statuses` (CALLSTATUSCODE).
    scope=contact: only those of this contact (NAME or phone); scope=customer: the whole customer.
    """
    if client.is_mock:
        return 0, []
    data = client._request("GET", "DOCUMENTS_Q", params={
        "$select": "DOCNO,NAME,PHONENUM,CALLSTATUSCODE,STARTDATE,DETAILS",
        "$filter": f"CUSTNAME eq {client._quote_literal(contact.custname)} AND STARTDATE ge {_today_start_utc()}",
        "$orderby": "STARTDATE desc",
    }) or {}
    wanted = {s.strip() for s in statuses if s.strip()}
    mine_keys = phone_keys(contact.phone)
    rows = []
    for r in data.get("value") or []:
        if (r.get("CALLSTATUSCODE") or "").strip() not in wanted:
            continue
        if scope == "contact":
            same_name = (r.get("NAME") or "").strip() == (contact.name or "").strip() and contact.name
            same_phone = bool(mine_keys & phone_keys(r.get("PHONENUM")))
            if not (same_name or same_phone):
                continue
        rows.append({"docno": r.get("DOCNO"), "status": r.get("CALLSTATUSCODE"), "details": r.get("DETAILS")})
    return len(rows), rows


def portal_credentials(client: PriorityAPIClient, contact: Contact, user_field: str, password_field: str) -> tuple[str, str]:
    """(user, password) from PHONEBOOK of the contact; ("", "") when missing. Never logged or stored."""
    if client.is_mock:
        return contact.email or "demo", "Demo-1234"
    fields = ",".join(f for f in (user_field, password_field) if f)
    if not fields or not contact.phone_id:
        return "", ""
    rec = client._request("GET", f"PHONEBOOK(PHONE={int(contact.phone_id)})", params={"$select": fields}, ok_404=True) or {}
    return str(rec.get(user_field) or "").strip(), str(rec.get(password_field) or "").strip()
