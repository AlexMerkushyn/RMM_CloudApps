"""
The only Priority calls of the sync (through the Mail2Priority client, its ported logic unchanged).

    read(custname)                 GET  CUSTOMERS('<c>')/CUSTPERSONNEL_SUBFORM?$select=<every column but the portal password>
    customer(custname)             GET  the customer (it must exist)
    create(custname, fields)       POST — no retries (a timeout may have created it; a retry would duplicate)
    update(custname, key, fields)  PATCH CUSTPERSONNEL_SUBFORM(NAME='…',FIRM='…')
    rename(custname, key, name)    PATCH PHONEBOOK(FIRMA=…,NAMEA=…) {NAME} — NAME is the subform's key: a PATCH of it there is «200» and changes nothing
    delete(custname, key)          DELETE — only for a deletion whose delay ended (services/priority_sync/deletions.py)
    customers(columns, custnames)  GET  CUSTOMERS?$select=…[&$filter=CUSTNAME eq …]
    update_customer(custname, f)   PATCH CUSTOMERS('<c>') — the company data sync (customers.py)

    read_many(custnames)           GET  CUSTOMERS?$filter=…&$expand=CUSTPERSONNEL_SUBFORM($select=…) — contacts of 20 customers per call

The Priority API is paid per call (owner, 2026-10-08): every call of this module is counted per day and operation
(Redis «prio:api:<YYYYMMDD>», `usage`), customers are kept in our copy (priority_customers) and contacts are read in batches.
A mock Mail2Priority connection (is_mock_mode) reads nothing and writes nothing (logs only).
Tests replace `port_for` with an in-memory Priority.
"""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.mail2priority.priority_client import PriorityAPIClient, PriorityError
from app.services.priority_sync.columns import select_list

log = logging.getLogger(__name__)
BATCH = 20                  # customers per $expand call


def address(pk: dict) -> dict:
    """The key to address a contact in Priority (PATCH / DELETE): the exact NAME / FIRM as Priority has them (`addr`,
    2026-10-18 — a name with spaces at the ends was not found by the trimmed key), else the stored trimmed ones."""
    a = (pk or {}).get("addr") or {}
    return {"NAME": a.get("NAME", (pk or {}).get("NAME") or ""), "FIRM": a.get("FIRM", (pk or {}).get("FIRM") or "")}


def key_of(custname: str, contact: dict) -> dict:
    """employee.priority_key for a contact read from / answered by Priority: trimmed NAME / FIRM (matching) + the exact
    ones when they differ (addressing)."""
    raw = {"NAME": str(contact.get("NAME") or ""), "FIRM": str(contact.get("FIRM") or "")}
    trim = {k: v.strip() for k, v in raw.items()}
    pid = contact_id(contact)
    return {"custname": custname, **trim, **({"addr": raw} if raw != trim else {}), **({"id": pid} if pid else {})}


def contact_id(contact: dict) -> str:
    """Priority's own number of a contact (PHONE — not a phone number): it stays when the contact is renamed."""
    v = (contact or {}).get("PHONE")
    try:
        return str(int(float(v))) if v not in (None, "") else ""
    except (TypeError, ValueError):
        return ""


def is_not_found(err) -> bool:
    s = str(err).lower()
    return getattr(err, "status", None) == 404 or "specified key was not found" in s or "not found" in s


def count(op: str, n: int = 1) -> None:
    """One more Priority call of this module (never fails the call itself)."""
    try:
        import redis
        from datetime import datetime, timezone
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2)
        key = "prio:api:" + datetime.now(timezone.utc).strftime("%Y%m%d")
        r.hincrby(key, op, n)
        r.expire(key, 3600 * 24 * 40)
    except Exception:
        pass


def counter(op: str):
    """A `PriorityAPIClient.on_call` for the modules that use the client directly (Mail2Priority «m2p», WhatsApp «wa»,
    «עוזר קולי» «voice», the connection test «check») — one count per HTTP request sent, retries included (each is paid)."""
    return lambda: count(op)


def usage(days: int = 14) -> list:
    import redis
    from datetime import datetime, timedelta, timezone
    from app.core.config import settings
    try:
        r = redis.from_url(settings.REDIS_URL, socket_timeout=2, decode_responses=True)
        out = []
        for i in range(days):
            d = datetime.now(timezone.utc) - timedelta(days=i)
            h = r.hgetall("prio:api:" + d.strftime("%Y%m%d"))
            out.append({"day": d.date().isoformat(), "calls": {k: int(v) for k, v in h.items()}, "total": sum(int(v) for v in h.values())})
        return out
    except Exception:
        return []


class SyncError(Exception):
    """Cannot run (Hebrew text for the user)."""


class Port:
    def __init__(self, client: PriorityAPIClient):
        self.client = client
        self.mock = client.is_mock

    def customer(self, custname: str):
        if self.mock:
            return {"CUSTNAME": custname}
        count("customer")
        return self.client.get_customer(custname)

    def read(self, custname: str) -> list[dict]:
        if self.mock:
            return []
        count("contacts")
        data = self.client._request("GET", f"CUSTOMERS({self.client._quote_literal(custname)})/CUSTPERSONNEL_SUBFORM",
                                    params={"$select": select_list()})
        return data.get("value", [])

    def read_many(self, custnames: list[str]) -> dict:
        """custname → its contacts, BATCH customers per call ($expand). A customer missing from the answer is unknown."""
        if self.mock:
            return {c: [] for c in custnames}
        out = {}
        for i in range(0, len(custnames), BATCH):
            chunk = custnames[i:i + BATCH]
            count("contacts_batch")
            flt = " or ".join(f"CUSTNAME eq {self.client._quote_literal(c)}" for c in chunk)
            data = self.client._request("GET", "CUSTOMERS", params={"$select": "CUSTNAME", "$filter": flt,
                                                                    "$expand": f"CUSTPERSONNEL_SUBFORM($select={select_list()})"})
            for row in (data or {}).get("value", []):
                out[(row.get("CUSTNAME") or "").strip()] = row.get("CUSTPERSONNEL_SUBFORM") or []
        return out

    def create(self, custname: str, fields: dict) -> dict:
        """POST the contact; returns what Priority answered (its NAME and FIRM — no read-back call needed)."""
        if self.mock:
            self.client.create_company_contact(custname, fields)
            return {}
        count("contact_create")
        # no retries: on a timeout the contact may have been created, a retry would duplicate it
        return self.client._request("POST", f"CUSTOMERS({self.client._quote_literal(custname)})/CUSTPERSONNEL_SUBFORM",
                                    body=fields, retries=1) or {}

    def update(self, custname: str, key: dict, fields: dict) -> dict:
        """PATCH the contact's columns (never NAME — `rename`); returns Priority's answer (the record as it kept it)."""
        if not self.mock:
            count("contact_update")
        return self.client.update_company_contact(custname, key, fields) or {}

    def rename(self, custname: str, key: dict, name: str) -> dict:
        """A new NAME. In CUSTPERSONNEL_SUBFORM NAME is part of the key (NAME, FIRM) and Priority answers a PATCH of it
        «200 OK» while keeping the old name (seen on the test company 11599, 2026-11-23); PHONEBOOK is the same contacts
        table keyed by its own copies (FIRMA, NAMEA — $metadata), where NAME is an ordinary column. Returns the answer."""
        if not self.mock:
            count("contact_rename")
        return self.client.rename_contact(key, name) or {}

    def delete(self, custname: str, key: dict) -> None:
        if self.mock:
            log.info("[MOCK] DELETE contact %s %s", custname, key)
            return
        count("contact_delete")
        self.client._request("DELETE", self.client._contact_key(custname, key), retries=1)

    # ---------- customers (company data, services/priority_sync/customers.py) ----------

    def customers(self, columns: list[str], custnames: list[str] | None = None) -> list[dict]:
        """GET CUSTOMERS?$select=… — every customer (or the given numbers, in chunks of 40)."""
        if self.mock:
            return []
        sel = ",".join(dict.fromkeys(["CUSTNAME", "CUSTDES", "STATDES", "INACTIVEFLAG", *columns]))
        if not custnames:
            count("customers_all")
            data = self.client._request("GET", "CUSTOMERS", params={"$select": sel})
            return data.get("value", [])
        out = []
        for i in range(0, len(custnames), 40):
            chunk = custnames[i:i + 40]
            flt = " or ".join(f"CUSTNAME eq {self.client._quote_literal(c)}" for c in chunk)
            count("customers_some")
            out += (self.client._request("GET", "CUSTOMERS", params={"$select": sel, "$filter": flt}) or {}).get("value", [])
        return out

    def update_customer(self, custname: str, fields: dict) -> None:
        if self.mock:
            log.info("[MOCK] PATCH CUSTOMERS('%s') fields: %s", custname, sorted(fields))
            return
        count("customer_update")
        self.client._request("PATCH", f"CUSTOMERS({self.client._quote_literal(custname)})", body=fields)

    def done(self) -> None:
        """New / changed contacts take part in the sender lookup (Mail2Priority, WhatsApp) at once."""
        try:
            self.client.invalidate_contacts_cache()
            from app.services.mail2priority import state
            state.bump_phonebook()
        except Exception:
            log.warning("priority sync: cache reset failed", exc_info=True)


async def port_for(db: AsyncSession) -> Port:
    from app.services.mail2priority.settings_store import get_settings, snapshot_of
    row = await get_settings(db)
    if row is None:
        raise SyncError("חיבור Priority לא הוגדר (ניהול ← מודולים ← חיבורים משותפים ← חיבור ל-Priority)")
    s = snapshot_of(row)
    if not s.get("is_mock_mode") and not s.get("priority_base_url"):
        raise SyncError("חיבור Priority לא הוגדר (ניהול ← מודולים ← חיבורים משותפים ← חיבור ל-Priority)")
    return Port(PriorityAPIClient(s.get("priority_base_url") or "http://mock", s.get("priority_api_user") or "",
                                  s.get("priority_api_pass") or "", is_mock=bool(s.get("is_mock_mode"))))


__all__ = ["Port", "PriorityError", "SyncError", "port_for"]
