"""
The only HTTP client to C-Data's «Marketplace Simple API» (docs/cdata/API_REPORT.md). Every method is a POST with a JSON
body; a session token (GetSessionToken) goes in the `Authenticate: CCPSessionId <token>` header; errors are XML faults.

Two lists, nothing else can be called:
  READ_METHODS   reading — the sync, the screens' live details, reports
  WRITE_METHODS  changes in C-Data / at Microsoft (money, licences, customers, prices) — callable only with a WriteGrant,
                 which only services/cdata/ops.py hands out after its checks (the safety switch, the permission, the
                 confirmation); a write without it raises WriteRefused before a byte leaves the server.
The password and the token never reach a log; the audit hook gets the method, read / write, status, time and size only.
NETWORK_ALLOWED is switched off by the tests (conftest): a client without a fake transport then refuses every call —
the tests can never reach the live account.
"""
import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

import httpx

log = logging.getLogger(__name__)
NETWORK_ALLOWED = True
DEFAULT_URL = "https://mp.c-data-cloud.co.il/SimpleAPI/SimpleAPIService.svc/rest"
TIMEOUT = 120.0

READ_METHODS = frozenset({
    "GetSessionToken", "TerminateSessionToken", "PingPong",
    "GetUser", "GetUsers", "GetCompany", "GetCompanies", "GetCompanyByVatId", "GetReseller", "GetResellers", "GetResellerByVatId",
    "GetDepartment", "GetDepartments", "GetSecurityRoles",
    "GetSubscription", "GetSubscriptions", "GetSubscriptionWithAddons", "GetSubscriptionDependencies",
    "GetPossibleServicesForParent", "GetFieldsForService", "GetRemoteEnums", "ValidateFields", "GetServiceInformation",
    "GetSpecialProductTermsForService", "GetAccountCustomActionsWithFields", "GetRemoteEnumValuesForCustomAction",
    "GetPossibleServicesForUpgrade", "GetSubscriptionFieldsForUpgrade", "GetSubscriptionFieldsForRenew",
    "GetCreditLimit", "ListCreditCheckOrdersForApproval", "GetSpecialDeal",
    "GetReports", "ExecuteReport", "GetLatestInvoices", "GetLatestInvoicesForPeriod", "GetPreviewInvoices",
    "GetInvoiceAggregationReport", "GetAllProductAccountsWithFieldsReport",
    "GetMarketplaces", "ListMarketplaceServices", "GetAvailableServicesForMarketplace", "GetMarketplaceServiceCharges",
})
WRITE_METHODS = frozenset({
    "CreateSubscription", "UpdateSubscription", "TerminateAccount", "RetryLastFailedProvisioning",
    "ExecuteAccountCustomAction", "ExecuteSubscriptionUpgrade", "ConfigureSubscriptionRenew", "ResetDefaultRenewValues",
    "CreateCompany", "UpdateCompany", "CreateReseller", "UpdateReseller", "CreateDepartment", "UpdateDepartment",
    "CreateUser", "UpdateUser", "UpdateSecurityRolesUsers",
    "SetCreditLimit", "ApproveCreditCheckOrder", "DeclineCreditCheckOrder", "SetSpecialDeal", "DeleteSpecialDeal",
    "CreateMarketplace", "DeleteMarketplace", "AddMarketplaceServices", "DeleteMarketplaceServices", "DeleteMarketplaceService",
    "UpdateMarketplaceServiceCharges", "UpdateMarketplaceServices", "AcceptTermsForMarketplaceService",
})


class CdError(Exception):
    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


class WriteRefused(CdError):
    """A change was asked for without ops.py's grant — refused locally."""


@dataclass(frozen=True)
class WriteGrant:
    """Handed out only by services/cdata/ops.py after its checks; carries who and why (for the log)."""
    operation_id: int
    user_name: str


def clean_base(url: str) -> str:
    u = urlsplit((url or "").strip().rstrip("/"))
    if u.scheme != "https" or not u.hostname or u.query or u.fragment or u.username:
        raise CdError("כתובת ה-API חייבת להתחיל ב-https:// (למשל " + DEFAULT_URL + ")")
    return f"https://{u.hostname}{f':{u.port}' if u.port else ''}{u.path}"


def fault_text(raw: str) -> str:
    """The message of a WCF XML fault (C-Data returns every error as XML)."""
    m = re.search(r"<Text[^>]*>(.*?)</Text>", raw or "", re.S)
    text = m.group(1) if m else (raw or "")[:300]
    return re.sub(r"\s+", " ", text.replace("&#xD;", " ").replace("&#xA;", " ").replace("&amp;", "&").replace("&quot;", '"')).strip()[:500]


@dataclass
class CdClient:
    base_url: str
    username: str
    password: str
    on_request: Optional[Callable[[dict], Any]] = None
    transport: Optional[httpx.AsyncBaseTransport] = None      # tests: the fake C-Data
    timeout: float = TIMEOUT
    _token: Optional[str] = field(default=None, repr=False)

    def __post_init__(self):
        self.base_url = clean_base(self.base_url or DEFAULT_URL)
        if not self.username or not self.password:
            raise CdError("חסרים שם המשתמש והסיסמה של ה-API של C-Data")

    async def _audit(self, **entry):
        if self.on_request:
            try:
                res = self.on_request(entry)
                if asyncio.iscoroutine(res):
                    await res
            except Exception:                   # the audit never breaks a call
                log.exception("cdata audit hook failed")

    async def _post(self, method: str, body: Any, write: bool) -> Any:
        if not NETWORK_ALLOWED and self.transport is None:
            raise CdError("C-Data: network calls are disabled here (tests use the fake C-Data only)")
        headers = {"Content-Type": "application/json;charset=UTF8", "Accept": "application/json"}
        if method != "GetSessionToken":
            headers["Authenticate"] = f"CCPSessionId {self._token}"
        started = time.monotonic()
        ms = lambda: int((time.monotonic() - started) * 1000)  # noqa: E731
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport, trust_env=False, follow_redirects=False) as c:
                r = await c.post(f"{self.base_url}/{method}", content=json.dumps(body if body is not None else {}, ensure_ascii=False).encode("utf-8"),
                                 headers=headers)
        except httpx.HTTPError as e:
            await self._audit(method=method, write=write, status=None, duration_ms=ms(), size=0, error=type(e).__name__)
            raise CdError(f"אין חיבור ל-C-Data: {type(e).__name__}")
        text = r.text
        if r.status_code >= 400:
            msg = fault_text(text)
            await self._audit(method=method, write=write, status=r.status_code, duration_ms=ms(), size=len(text), error=msg[:300])
            raise CdError(msg or f"C-Data ענה {r.status_code}", r.status_code)
        await self._audit(method=method, write=write, status=r.status_code, duration_ms=ms(), size=len(text), error=None)
        if not text.strip():
            return None
        try:
            return r.json()
        except ValueError:
            return text

    async def login(self) -> None:
        tok = await self._post("GetSessionToken", {"username": self.username, "password": self.password}, False)
        if not tok or not isinstance(tok, str):
            raise CdError("C-Data לא החזיר אסימון כניסה")
        self._token = tok

    async def _call(self, method: str, body: Any, write: bool) -> Any:
        if self._token is None:
            await self.login()
        try:
            return await self._post(method, body, write)
        except CdError as e:
            if e.status == 401 and not write:            # the session ended: sign in once more (never re-send a write)
                await self.login()
                return await self._post(method, body, write)
            raise

    async def read(self, method: str, body: Optional[dict] = None) -> Any:
        if method not in READ_METHODS:
            raise WriteRefused(f"{method} אינה שיטת קריאה")
        return await self._call(method, body or {}, False)

    async def write(self, method: str, body: dict, grant: WriteGrant) -> Any:
        if method not in WRITE_METHODS:
            raise WriteRefused(f"{method} אינה שיטה מוכרת")
        if not isinstance(grant, WriteGrant) or not grant.operation_id:
            raise WriteRefused(f"{method}: שינוי ב-C-Data רק דרך פעולה מאושרת בפורטל")
        return await self._call(method, body, True)

    async def close(self) -> None:
        if self._token:
            try:
                await self._post("TerminateSessionToken", {}, False)
            except CdError:
                pass
            self._token = None
