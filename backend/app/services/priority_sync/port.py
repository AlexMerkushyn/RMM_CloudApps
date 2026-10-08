"""
The only Priority calls of the sync (through the Mail2Priority client, its ported logic unchanged).

    read(custname)                 GET  CUSTOMERS('<c>')/CUSTPERSONNEL_SUBFORM?$select=<every column but the portal password>
    customer(custname)             GET  the customer (it must exist)
    create(custname, fields)       POST — no retries (a timeout may have created it; a retry would duplicate)
    update(custname, key, fields)  PATCH CUSTPERSONNEL_SUBFORM(NAME='…',FIRM='…')
    delete(custname, key)          DELETE — only for a deletion whose delay ended (services/priority_sync/deletions.py)
    customers(columns, custnames)  GET  CUSTOMERS?$select=…[&$filter=CUSTNAME eq …]
    update_customer(custname, f)   PATCH CUSTOMERS('<c>') — the company data sync (customers.py)

A mock Mail2Priority connection (is_mock_mode) reads nothing and writes nothing (logs only).
Tests replace `port_for` with an in-memory Priority.
"""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.mail2priority.priority_client import PriorityAPIClient, PriorityError
from app.services.priority_sync.columns import select_list

log = logging.getLogger(__name__)


class SyncError(Exception):
    """Cannot run (Hebrew text for the user)."""


class Port:
    def __init__(self, client: PriorityAPIClient):
        self.client = client
        self.mock = client.is_mock

    def customer(self, custname: str):
        return {"CUSTNAME": custname} if self.mock else self.client.get_customer(custname)

    def read(self, custname: str) -> list[dict]:
        if self.mock:
            return []
        data = self.client._request("GET", f"CUSTOMERS({self.client._quote_literal(custname)})/CUSTPERSONNEL_SUBFORM",
                                    params={"$select": select_list()})
        return data.get("value", [])

    def create(self, custname: str, fields: dict) -> None:
        self.client.create_company_contact(custname, fields)

    def update(self, custname: str, key: dict, fields: dict) -> None:
        self.client.update_company_contact(custname, key, fields)

    def delete(self, custname: str, key: dict) -> None:
        if self.mock:
            log.info("[MOCK] DELETE contact %s %s", custname, key)
            return
        self.client._request("DELETE", self.client._contact_key(custname, key), retries=1)

    # ---------- customers (company data, services/priority_sync/customers.py) ----------

    def customers(self, columns: list[str], custnames: list[str] | None = None) -> list[dict]:
        """GET CUSTOMERS?$select=… — every customer (or the given numbers, in chunks of 40)."""
        if self.mock:
            return []
        sel = ",".join(dict.fromkeys(["CUSTNAME", "CUSTDES", "STATDES", "INACTIVEFLAG", *columns]))
        if not custnames:
            data = self.client._request("GET", "CUSTOMERS", params={"$select": sel})
            return data.get("value", [])
        out = []
        for i in range(0, len(custnames), 40):
            chunk = custnames[i:i + 40]
            flt = " or ".join(f"CUSTNAME eq {self.client._quote_literal(c)}" for c in chunk)
            out += (self.client._request("GET", "CUSTOMERS", params={"$select": sel, "$filter": flt}) or {}).get("value", [])
        return out

    def update_customer(self, custname: str, fields: dict) -> None:
        if self.mock:
            log.info("[MOCK] PATCH CUSTOMERS('%s') fields: %s", custname, sorted(fields))
            return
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
        raise SyncError("חיבור Priority לא הוגדר (Mail2Priority ← הגדרות)")
    s = snapshot_of(row)
    if not s.get("is_mock_mode") and not s.get("priority_base_url"):
        raise SyncError("חיבור Priority לא הוגדר (Mail2Priority ← הגדרות)")
    return Port(PriorityAPIClient(s.get("priority_base_url") or "http://mock", s.get("priority_api_user") or "",
                                  s.get("priority_api_pass") or "", is_mock=bool(s.get("is_mock_mode"))))


__all__ = ["Port", "PriorityError", "SyncError", "port_for"]
