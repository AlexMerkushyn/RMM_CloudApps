"""
app/services/mail2priority/priority_client.py — Priority OData API client.

Synchronous (httpx.Client): the worker runs in a separate thread, no event loop needed.

Modes:
  - Mock (is_mock=True): no HTTP requests, the payload is logged, fake data is returned.
  - Production: real requests with Basic Auth.

Priority quirks handled here (details in docs/mail2priority/PRIORITY_API.md):
  - EMAIL in PHONEBOOK is case-sensitive, tolower()/contains() are not supported →
    exact query + a cache of the whole PHONEBOOK compared in lower case.
  - Reply text is appended by PATCHing the subform with APPEND:true (without it the text is overwritten).
  - DETAILS is limited to 24 characters.
  - Errors come in two formats: OData {"error":{...}} and {"FORM":{"InterfaceErrors":{"text"}}}.
  - The request body must be UTF-8.
  - Priority silently returns at most 2000 rows per request (no nextLink) →
    PHONEBOOK is fetched page by page ($top/$skip).
  - A ticket can only be opened for a client in a permitted status: for «זמני» (temporary),
    «לא פעיל», «מוגבל» Priority returns 400. Such clients are excluded from matches.
  - Phones in PHONEBOOK are stored in different forms (050-1234567, 0501234567, 02-1234567/1234568),
    so phone lookup uses normalized digits in the cache.
"""
import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

import httpx

logger = logging.getLogger(__name__)

MOCK_TICKET_NO = "SC99999999"
DETAILS_MAX_LEN = 24
DEFAULT_TECHNICIAN = "מעבדה"
PHONEBOOK_CACHE_TTL = 300  # seconds
PHONEBOOK_FORCE_REFRESH_AFTER = 60  # not found → reload the cache if it is older than N seconds
PAGE_SIZE = 1000                    # Priority returns at most 2000 rows per request
MAX_RETRIES = 3

# Client statuses for which Priority does not allow opening a service call (verified on test).
# An unknown status is not blocked: if Priority refuses, the email gets a visible [Error].
BLOCKED_CUSTOMER_STATUSES = {"זמני", "לא פעיל", "מוגבל"}

_PHONE_FIELDS = ("PHONENUM", "CELLPHONE", "OFFICEPHONE", "HOMEPHONE")
_CONTACT_FIELDS = "PHONE,NAME,EMAIL,PHONENUM,CELLPHONE,OFFICEPHONE,HOMEPHONE,CUSTNAME,CUSTDES,INACTIVEFLAG"


def phone_keys(value: str | None) -> set[str]:
    """
    Normalized phone variants for comparison: digits only, +972/00972 → 0.
    One field may hold several numbers ("02-1234567/1234568") and an extension.
    Numbers shorter than 9 digits (extensions, fragments) are ignored.
    """
    keys: set[str] = set()
    prefix = ""
    for part in re.split(r"[/,;]| {2,}", value or ""):
        digits = re.sub(r"\D", "", part)
        if len(digits) == 7 and prefix:
            digits = prefix + digits          # "02-1234567/1234568" → 021234568
        if digits.startswith("00972"):
            digits = "0" + digits[5:]
        elif digits.startswith("972"):
            digits = "0" + digits[3:]
        elif len(digits) in (8, 9) and not digits.startswith("0"):
            digits = "0" + digits            # number without the leading 0
        if len(digits) < 9:
            continue
        keys.add(digits)
        prefix = digits[:-7]
        if len(digits) > 10:                  # number + extension without a separator
            keys.add(digits[:10] if digits.startswith("05") else digits[:9])
    return keys


# ─── Exceptions ───────────────────────────────────────────────────────────────
class PriorityError(Exception):
    """Priority API error. transient=True means it is worth retrying later."""

    def __init__(self, message: str, status: int | None = None, transient: bool = False):
        super().__init__(message)
        self.status = status
        self.transient = transient


# ─── DTO ──────────────────────────────────────────────────────────────────────
@dataclass
class Contact:
    """Contact from PHONEBOOK."""
    phone_id: int
    name: str
    email: str
    custname: str
    custdes: str = ""
    phone: str = ""

    @classmethod
    def from_api(cls, rec: dict) -> "Contact":
        phone = next(
            (rec.get(k) for k in ("PHONENUM", "CELLPHONE", "OFFICEPHONE") if rec.get(k)),
            "",
        )
        return cls(
            phone_id=rec.get("PHONE") or 0,
            name=(rec.get("NAME") or "").strip(),
            email=(rec.get("EMAIL") or "").strip(),
            custname=(rec.get("CUSTNAME") or "").strip(),
            custdes=(rec.get("CUSTDES") or "").strip(),
            phone=phone.strip(),
        )


@dataclass
class Attachment:
    filename: str
    content_type: str
    data_uri: str
    size: int


@dataclass
class TicketPayload:
    """Data for creating a ticket."""
    contact: Contact
    subject: str
    html_text: str
    attachments: list[Attachment] = field(default_factory=list)
    technician: str = DEFAULT_TECHNICIAN


# ─── PHONEBOOK cache (shared by all client instances) ────────────────────────
_phonebook_cache: dict[str, dict] = {}   # base_url -> {"loaded_at": float, "by_email": {email_lower: [rec]}}
_phonebook_lock = threading.Lock()
_customers_cache: dict[str, dict] = {}   # base_url -> {"loaded_at": float, "rows": [...]}
_customers_lock = threading.Lock()


def extract_error_message(body: str) -> str:
    """Extracts human-readable error text from both Priority formats."""
    try:
        data = json.loads(body)
    except (ValueError, TypeError):
        return (body or "").strip()[:500]
    if isinstance(data, dict):
        if isinstance(data.get("error"), dict):
            return str(data["error"].get("message", "")).strip()
        form = data.get("FORM")
        if isinstance(form, dict):
            errors = form.get("InterfaceErrors")
            if isinstance(errors, dict):
                return str(errors.get("text", "")).strip()
            if isinstance(errors, list):
                return "; ".join(str(e.get("text", e)) for e in errors)
    return str(data)[:500]


class PriorityAPIClient:
    """Priority OData API client."""

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        is_mock: bool = True,
        timeout: float = 30.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.is_mock = is_mock
        # Matches excluded in the last lookup because of the client status: [(custname, status)]
        self.last_excluded: list[tuple[str, str]] = []
        self._http: httpx.Client | None = None
        # portal addition (not in the original): called once per HTTP request sent — the API is paid per call, the portal
        # counts them (`priority_sync.port.count`, «חיבור ל-Priority» → «קריאות API»). Never changes the request itself.
        self.on_call: Callable[[], None] | None = None

        if not is_mock:
            self._http = httpx.Client(
                auth=(username, password),
                timeout=timeout,
                headers={
                    "Content-Type": "application/json; charset=utf-8",
                    "Accept": "application/json",
                },
            )
        else:
            logger.info("PriorityAPIClient started in MOCK mode")

    # ─── Low-level requests ──────────────────────────────────────────────────
    def _url(self, path: str) -> str:
        return f"{self.base_url}/{path.lstrip('/')}"

    @staticmethod
    def _quote_literal(value: str) -> str:
        """OData string literal: doubles the quotes."""
        return "'" + value.replace("'", "''") + "'"

    @classmethod
    def _ticket_key(cls, docno: str) -> str:
        return f"DOCUMENTS_Q(DOCNO={cls._quote_literal(docno)},TYPE='Q')"

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        body: dict | None = None,
        ok_404: bool = False,
        retries: int = MAX_RETRIES,
    ) -> dict | None:
        """
        Performs a request with retry on network errors and 5xx.
        Returns a JSON object; None if ok_404 and the record is not found.
        """
        content = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        last_exc: PriorityError | None = None

        for attempt in range(1, retries + 1):
            if self.on_call is not None:
                try:
                    self.on_call()
                except Exception:
                    pass
            try:
                resp = self._http.request(method, self._url(path), params=params, content=content)
            except httpx.TransportError as exc:
                last_exc = PriorityError(f"{type(exc).__name__}: {exc}", transient=True)
            else:
                if resp.status_code == 404 and ok_404:
                    return None
                if resp.status_code >= 500:
                    last_exc = PriorityError(
                        f"HTTP {resp.status_code}: {extract_error_message(resp.text)}",
                        status=resp.status_code, transient=True,
                    )
                elif resp.status_code >= 400:
                    raise PriorityError(
                        f"HTTP {resp.status_code}: {extract_error_message(resp.text)}",
                        status=resp.status_code,
                    )
                else:
                    try:
                        return resp.json() if resp.content else {}
                    except ValueError:
                        # Priority sometimes returns truncated JSON with status 200
                        last_exc = PriorityError(
                            f"תשובה לא תקינה מ-Priority (JSON חתוך, {len(resp.content)} בתים)",
                            status=resp.status_code, transient=True,
                        )

            logger.warning(
                "Priority %s %s: attempt %d/%d failed: %s",
                method, path.split("?")[0], attempt, retries, last_exc,
            )
            if attempt < retries:
                time.sleep(2 ** attempt)

        assert last_exc is not None
        raise last_exc

    # ─── Contacts ────────────────────────────────────────────────────────────
    def _load_phonebook(self) -> dict:
        """The whole PHONEBOOK page by page + indexes by email (lower) and by normalized phone."""
        records: list[dict] = []
        skip = 0
        while True:
            page = self._request(
                "GET", "PHONEBOOK",
                params={"$select": _CONTACT_FIELDS, "$orderby": "PHONE", "$top": PAGE_SIZE, "$skip": skip},
            ).get("value", [])
            records += page
            if len(page) < PAGE_SIZE:
                break
            skip += PAGE_SIZE

        blocked = self._load_blocked_customers()

        by_email: dict[str, list[dict]] = {}
        by_phone: dict[str, list[dict]] = {}
        for rec in records:
            email = (rec.get("EMAIL") or "").strip().lower()
            if email:
                by_email.setdefault(email, []).append(rec)
            for key in set().union(*(phone_keys(rec.get(f)) for f in _PHONE_FIELDS)):
                by_phone.setdefault(key, []).append(rec)
        logger.info(
            "PHONEBOOK cache refreshed: contacts %d, addresses %d, phones %d, clients not allowed calls %d",
            len(records), len(by_email), len(by_phone), len(blocked),
        )
        return {"loaded_at": time.monotonic(), "by_email": by_email, "by_phone": by_phone, "blocked": blocked}

    def _load_blocked_customers(self) -> dict[str, str]:
        """CUSTNAME → status for clients that cannot have a call opened (temporary, inactive, restricted)."""
        blocked: dict[str, str] = {}
        skip = 0
        while True:
            page = self._request(
                "GET", "CUSTOMERS",
                params={"$select": "CUSTNAME,STATDES,INACTIVEFLAG", "$orderby": "CUSTNAME",
                        "$top": PAGE_SIZE, "$skip": skip},
            ).get("value", [])
            for rec in page:
                status = (rec.get("STATDES") or "").strip()
                if status in BLOCKED_CUSTOMER_STATUSES or rec.get("INACTIVEFLAG") == "Y":
                    blocked[(rec.get("CUSTNAME") or "").strip()] = status or "לא פעיל"
            if len(page) < PAGE_SIZE:
                break
            skip += PAGE_SIZE
        return blocked

    def _cached_phonebook(self, force_if_older: float | None = None) -> dict:
        with _phonebook_lock:
            entry = _phonebook_cache.get(self.base_url)
            age = time.monotonic() - entry["loaded_at"] if entry else None
            if (entry is None or age > PHONEBOOK_CACHE_TTL
                    or (force_if_older is not None and age > force_if_older)):
                entry = self._load_phonebook()
                _phonebook_cache[self.base_url] = entry
            return entry

    def _active_contacts(self, records: list[dict]) -> list[Contact]:
        """Active contacts of clients that can have a call opened; excluded ones go to last_excluded."""
        blocked = self._cached_phonebook().get("blocked", {})
        by_id: dict = {}
        for rec in records:
            by_id.setdefault(rec.get("PHONE"), rec)
        contacts: list[Contact] = []
        excluded: dict[str, str] = {}
        for rec in by_id.values():
            cust = (rec.get("CUSTNAME") or "").strip()
            if rec.get("INACTIVEFLAG") == "Y" or not cust:
                continue
            if cust in blocked:
                excluded[cust] = blocked[cust]
                continue
            contacts.append(Contact.from_api(rec))
        self.last_excluded = sorted(excluded.items())
        if excluded:
            logger.info("Excluded clients not allowed calls: %s", self.last_excluded)
        return contacts

    def find_contacts_by_phone(self, phones: list[str]) -> list[Contact]:
        """
        Active contacts where one of the phones (PHONENUM/CELLPHONE/OFFICEPHONE/HOMEPHONE)
        matches any of the given numbers after normalization.
        """
        self.last_excluded = []
        keys = set().union(*(phone_keys(p) for p in phones)) if phones else set()
        if not keys:
            return []
        if self.is_mock:
            logger.info("[MOCK] find_contacts_by_phone(%s) -> 0", sorted(keys))
            return []

        def lookup(entry: dict) -> list[dict]:
            return [rec for k in keys for rec in entry["by_phone"].get(k, [])]

        records = lookup(self._cached_phonebook())
        if not records:
            records = lookup(self._cached_phonebook(force_if_older=PHONEBOOK_FORCE_REFRESH_AFTER))
        contacts = self._active_contacts(records)
        logger.info(
            "PHONEBOOK phone %s: contacts=%d, clients=%d",
            sorted(keys), len(contacts), len({c.custname for c in contacts}),
        )
        return contacts

    def find_contacts(self, email: str) -> list[Contact]:
        """
        All active contacts with the given email (case-insensitive).
        The exact query gives fresh data; the cache gives matches in a different case.
        """
        self.last_excluded = []
        email = (email or "").strip()
        if not email:
            return []

        if self.is_mock:
            logger.info("[MOCK] find_contacts(%s) -> 1 contact", email)
            return [Contact(0, "Mock Contact", email, "CUST001", "Mock Customer", "000-0000000")]

        exact = self._request(
            "GET", "PHONEBOOK",
            params={"$select": _CONTACT_FIELDS, "$filter": f"EMAIL eq {self._quote_literal(email)}"},
        ).get("value", [])
        cached = self._cached_phonebook()["by_email"].get(email.lower(), [])
        contacts = self._active_contacts(exact + cached)
        logger.info(
            "PHONEBOOK %s: contacts=%d, clients=%d",
            email, len(contacts), len({c.custname for c in contacts}),
        )
        return contacts

    # ─── Clients and their contacts (Excel import) ───────────────────────────
    def list_customers(self) -> list[dict]:
        """All clients: [{custname, custdes, status}] (cached for CUSTOMERS_CACHE_TTL)."""
        if self.is_mock:
            return [{"custname": "CUST001", "custdes": "Mock Customer", "status": "פעיל"}]
        with _customers_lock:
            entry = _customers_cache.get(self.base_url)
            if entry and time.monotonic() - entry["loaded_at"] < PHONEBOOK_CACHE_TTL:
                return entry["rows"]
        rows: list[dict] = []
        skip = 0
        while True:
            page = self._request(
                "GET", "CUSTOMERS",
                params={"$select": "CUSTNAME,CUSTDES,STATDES", "$orderby": "CUSTNAME",
                        "$top": PAGE_SIZE, "$skip": skip},
            ).get("value", [])
            rows += [
                {"custname": (r.get("CUSTNAME") or "").strip(),
                 "custdes": (r.get("CUSTDES") or "").strip(),
                 "status": (r.get("STATDES") or "").strip()}
                for r in page
            ]
            if len(page) < PAGE_SIZE:
                break
            skip += PAGE_SIZE
        with _customers_lock:
            _customers_cache[self.base_url] = {"loaded_at": time.monotonic(), "rows": rows}
        return rows

    def get_customer(self, custname: str) -> dict | None:
        """Client by number, or None."""
        if self.is_mock:
            return {"custname": custname, "custdes": "Mock Customer", "status": "פעיל"}
        data = self._request(
            "GET", f"CUSTOMERS({self._quote_literal(custname)})",
            params={"$select": "CUSTNAME,CUSTDES,STATDES"}, ok_404=True,
        )
        if not data:
            return None
        return {"custname": (data.get("CUSTNAME") or "").strip(),
                "custdes": (data.get("CUSTDES") or "").strip(),
                "status": (data.get("STATDES") or "").strip()}

    def company_contacts(self, custname: str) -> list[dict]:
        """
        Client contacts from CUSTPERSONNEL_SUBFORM: NAME, FIRM (subform key), EMAIL.
        $select is mandatory, otherwise portal passwords are returned.
        """
        if self.is_mock:
            return []
        data = self._request(
            "GET", f"CUSTOMERS({self._quote_literal(custname)})/CUSTPERSONNEL_SUBFORM",
            params={"$select": "NAME,FIRM,EMAIL,PHONE"},
        )
        return data.get("value", [])

    def contacts_by_email(self) -> dict[str, list[dict]]:
        """Index of the whole PHONEBOOK by email (lower), to show which other clients have the address."""
        if self.is_mock:
            return {}
        return self._cached_phonebook()["by_email"]

    @classmethod
    def _contact_key(cls, custname: str, key: dict) -> str:
        parts = ",".join(
            f"{k}={cls._quote_literal(v) if isinstance(v, str) else v}" for k, v in key.items()
        )
        return f"CUSTOMERS({cls._quote_literal(custname)})/CUSTPERSONNEL_SUBFORM({parts})"

    def create_company_contact(self, custname: str, fields: dict) -> None:
        """New client contact (POST to the client contacts subform)."""
        if self.is_mock:
            logger.info("[MOCK] POST CUSTOMERS('%s')/CUSTPERSONNEL_SUBFORM fields: %s",
                        custname, sorted(fields))
            return
        # No retries: on timeout the contact may have been created, a retry would create a duplicate
        self._request(
            "POST", f"CUSTOMERS({self._quote_literal(custname)})/CUSTPERSONNEL_SUBFORM",
            body=fields, retries=1,
        )
        logger.info("Contact created for client %s", custname)

    def update_company_contact(self, custname: str, key: dict, fields: dict) -> dict | None:
        """Updates fields of an existing client contact (key: NAME and FIRM from company_contacts). Returns Priority's
        answer — the record as Priority kept it (a key column such as NAME is answered 200 but not changed here)."""
        if self.is_mock:
            logger.info("[MOCK] PATCH client contact %s fields: %s", custname, sorted(fields))
            return None
        answer = self._request("PATCH", self._contact_key(custname, key), body=fields)
        logger.info("Client contact %s updated", custname)
        return answer

    def rename_contact(self, key: dict, name: str) -> dict | None:
        """A contact's new NAME. In CUSTPERSONNEL_SUBFORM NAME is part of the key (NAME, FIRM): a PATCH of it is answered
        «200 OK» and the old name stays (test company 11599, 2026-11-23). PHONEBOOK is the same contacts keyed by its own
        copies FIRMA / NAMEA ($metadata), where NAME is an ordinary column. Returns Priority's answer (the kept record)."""
        if self.is_mock:
            logger.info("[MOCK] PATCH PHONEBOOK NAME of a contact")
            return None
        q = self._quote_literal
        answer = self._request("PATCH", f"PHONEBOOK(FIRMA={q(key['FIRM'])},NAMEA={q(key['NAME'])})", body={"NAME": name})
        logger.info("Contact renamed in PHONEBOOK")
        return answer

    def invalidate_contacts_cache(self) -> None:
        """Reset the PHONEBOOK cache so new contacts take part in sender lookup immediately."""
        with _phonebook_lock:
            _phonebook_cache.pop(self.base_url, None)

    # ─── Tickets ─────────────────────────────────────────────────────────────
    def ticket_exists(self, docno: str) -> bool:
        if self.is_mock:
            logger.info("[MOCK] ticket_exists(%s) -> True", docno)
            return True
        data = self._request(
            "GET", self._ticket_key(docno),
            params={"$select": "DOCNO,TYPE"}, ok_404=True,
        )
        return data is not None

    def create_ticket(self, payload: TicketPayload) -> str:
        """Creates a ticket and returns DOCNO. Attachments are added separately via add_attachments()."""
        c = payload.contact
        body = {
            "CUSTNAME": c.custname,
            "NAME": c.name,
            "PHONENUM": c.phone or None,
            "DETAILS": (payload.subject or "").strip()[:DETAILS_MAX_LEN],
            "TECHNICIANLOGIN": payload.technician,
            "DOCTEXT_Q_2_SUBFORM": {"TEXT": payload.html_text},
        }
        body = {k: v for k, v in body.items() if v not in (None, "")}

        if self.is_mock:
            logger.info(
                "[MOCK] POST DOCUMENTS_Q\n%s",
                json.dumps({**body, "DOCTEXT_Q_2_SUBFORM": "..."}, ensure_ascii=False, indent=2),
            )
            return MOCK_TICKET_NO

        # No retries: on timeout the ticket may have been created (see find_recent_ticket)
        data = self._request("POST", "DOCUMENTS_Q", body=body, retries=1)
        docno = (data.get("DOCNO") or "").strip()
        if not docno:
            raise PriorityError(f"Priority לא החזיר מספר קריאה: {str(data)[:300]}")
        logger.info("Ticket created: %s (client %s, contact %s)", docno, c.custname, c.name)
        return docno

    def find_recent_ticket(self, custname: str, subject: str, since_iso: str) -> str | None:
        """
        Finds a ticket created after since_iso (UTC, 'YYYY-MM-DDTHH:MM:SSZ') for the client
        with the same subject. Needed after a failed POST: the ticket may exist while the response was lost.
        """
        if self.is_mock:
            return None
        details = (subject or "").strip()[:DETAILS_MAX_LEN]
        data = self._request(
            "GET", "DOCUMENTS_Q",
            params={
                "$select": "DOCNO,TYPE,DETAILS,SUSERLOGIN",
                "$filter": (
                    f"CUSTNAME eq {self._quote_literal(custname)} "
                    f"AND STARTDATE ge {since_iso}"
                ),
                "$orderby": "STARTDATE desc",
            },
        )
        for rec in data.get("value", []):
            if (rec.get("DETAILS") or "").strip() == details:
                return rec.get("DOCNO")
        return None

    def append_text(self, docno: str, html_text: str) -> None:
        """Prepends text to the ticket log (APPEND:true)."""
        if self.is_mock:
            logger.info("[MOCK] PATCH %s/DOCTEXT_Q_2_SUBFORM APPEND (%d chars)", docno, len(html_text))
            return
        self._request(
            "PATCH", f"{self._ticket_key(docno)}/DOCTEXT_Q_2_SUBFORM",
            body={"TEXT": html_text, "APPEND": True},
        )
        logger.info("Text added to ticket %s", docno)

    def add_attachments(self, docno: str, attachments: list[Attachment]) -> list[str]:
        """Attaches files. Returns a list of errors (empty means all succeeded)."""
        errors: list[str] = []
        for att in attachments:
            if self.is_mock:
                logger.info("[MOCK] POST %s/EXTFILES_SUBFORM %s (%d bytes)", docno, att.filename, att.size)
                continue
            try:
                self._request(
                    "POST", f"{self._ticket_key(docno)}/EXTFILES_SUBFORM",
                    body={"EXTFILEDES": att.filename[:80], "EXTFILENAME": att.data_uri},
                )
                logger.info("Attachment %s attached to %s", att.filename, docno)
            except PriorityError as exc:
                logger.error("Attachment %s was not attached to %s: %s", att.filename, docno, exc)
                errors.append(f"הקובץ {att.filename} לא צורף: {exc}")
        return errors

    def close(self) -> None:
        if self._http:
            self._http.close()
