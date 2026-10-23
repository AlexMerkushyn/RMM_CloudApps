"""
What a Microsoft licence includes (owner 2026-10-23: «при наведении на продукт, лицензию должно показывать что входит
в неё»). C-Data's own product text (GetServiceInformation) is one English line, so the contents come from Microsoft's
public list «Product names and service plan identifiers for licensing» (a CSV on download.microsoft.com — no customer
data, no sign-in), read with the catalog part of the sync (Celery, weekly; «מחירון ← עכשיו» in the settings) into
cdata_cache «ms_plans». Never in the tests (client.NETWORK_ALLOWED is off there).

A product is found by its part number (Microsoft 365's skuPartNumber) when known, else by the name without «(NCE)»,
«EEA», a trailing «(Non-Profit Pricing)» / «- Legacy [RETIRED]» / «Introductory Pricing», else ALIASES (products the
list names otherwise — checked against our 25 products on 2026-10-23). KEY gives the main parts in Hebrew, first; the
rest is listed by Microsoft's names.
"""
import csv
import io
import re
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cdata import CdCache

URL = ("https://download.microsoft.com/download/e/3/e/e3e9faf2-f28b-490a-9ada-c6089a1fc5b0/"
       "Product%20names%20and%20service%20plan%20identifiers%20for%20licensing.csv")
MAX_BYTES = 10 * 1024 * 1024
CACHE_KEY = "ms_plans"

# products the list calls otherwise → its String_Id(s); several = the contents of all of them (a bundle)
ALIASES = {
    "microsoft365copilot": ["Microsoft_365_Copilot"],
    "microsoft365copilotbusiness": ["Microsoft_365_Copilot"],
    "microsoft365businessstandardwithcopilot": ["O365_BUSINESS_PREMIUM", "Microsoft_365_Copilot"],
    "microsoft365businesspremiumwithcopilot": ["SPB", "Microsoft_365_Copilot"],
    "microsoft365businessbasicwithcopilot": ["O365_BUSINESS_ESSENTIALS", "Microsoft_365_Copilot"],
    "microsoftintuneplan1": ["INTUNE_A"],
    "microsoftteamspremium": ["Microsoft_Teams_Premium"],
}

# the main parts, in Hebrew (Service_Plan_Name → text), in this order
KEY = {
    "OFFICE_BUSINESS": "אפליקציות Office למחשב (Word, Excel, PowerPoint, Outlook) — עד 5 מחשבים, 5 טאבלטים ו-5 טלפונים למשתמש",
    "OFFICESUBSCRIPTION": "אפליקציות Microsoft 365 לארגונים (Word, Excel, PowerPoint, Outlook) למחשב",
    "SHAREPOINTWAC": "Office באינטרנט ובנייד (Word, Excel, PowerPoint בדפדפן)",
    "EXCHANGE_S_STANDARD": "Exchange Online — דואר, יומן ואנשי קשר, תיבה של 50GB",
    "EXCHANGE_S_ENTERPRISE": "Exchange Online (Plan 2) — דואר, תיבה של 100GB וארכיון בלי הגבלה",
    "EXCHANGE_S_DESKLESS": "Exchange Online Kiosk — דואר, תיבה של 2GB",
    "EXCHANGE_S_ESSENTIALS": "Exchange Online Essentials — דואר ויומן",
    "EXCHANGE_S_ARCHIVE_ADDON": "ארכיון דואר (Exchange Online Archiving)",
    "EXCHANGE_S_ARCHIVE": "ארכיון דואר (Exchange Online Archiving)",
    "TEAMS1": "Microsoft Teams — צ'אט, פגישות ושיחות וידאו",
    "TEAMS_ESSENTIALS": "Teams Essentials — פגישות וצ'אט",
    "SHAREPOINTSTANDARD": "SharePoint ו-OneDrive — 1TB אחסון לכל משתמש",
    "SHAREPOINTENTERPRISE": "SharePoint (Plan 2) ו-OneDrive",
    "SHAREPOINTDESKLESS": "SharePoint Kiosk — גישה לאתרים, OneDrive של 2GB",
    "ONEDRIVE_BASIC": "OneDrive",
    "INTUNE_A": "Intune — ניהול מחשבים, טלפונים ואפליקציות",
    "INTUNE_SMBIZ": "Intune לעסקים קטנים",
    "AAD_PREMIUM": "Entra ID P1 — גישה מותנית (Conditional Access), MFA וניהול זהויות",
    "AAD_PREMIUM_P2": "Entra ID P2 — זיהוי סיכונים וניהול הרשאות מיוחסות (PIM)",
    "MDE_SMB": "Defender for Business — הגנה על מחשבים ושרתים (EDR, אנטי-וירוס)",
    "MDE_LITE": "Defender for Endpoint (Plan 1) — הגנה על מחשבים",
    "WINDEFATP": "Defender for Endpoint (Plan 2) — הגנה וחקירה על מחשבים",
    "ATP_ENTERPRISE": "Defender for Office 365 (Plan 1) — הגנה מפני פישינג וקבצים מסוכנים בדואר וב-Teams",
    "THREAT_INTELLIGENCE": "Defender for Office 365 (Plan 2) — הגנה, חקירה וסימולציות פישינג",
    "RMS_S_PREMIUM": "Azure Information Protection P1 — סיווג והצפנה של מסמכים ומיילים",
    "RMS_S_PREMIUM2": "Azure Information Protection P2",
    "BPOS_S_DlpAddOn": "מניעת דליפת מידע (DLP)",
    "WINBIZ": "Windows 10/11 Business — שדרוג מ-Windows Pro",
    "WIN10_PRO_ENT_SUB": "Windows 10/11 Enterprise",
    "MCOEV": "Teams Phone — מרכזייה בענן",
    "MCOMEETADV": "שיחות ועידה בטלפון (Audio Conferencing)",
    "MICROSOFTBOOKINGS": "Bookings — זימון פגישות של לקוחות",
    "PROJECTWORKMANAGEMENT": "Planner — ניהול משימות",
    "FORMS_PLAN_E1": "Forms — טפסים וסקרים",
    "FORMS_PLAN_E3": "Forms — טפסים וסקרים",
    "CLIPCHAMP": "Clipchamp — עריכת וידאו",
    "UNIVERSAL_PRINT_01": "Universal Print — הדפסה בענן",
    "BI_AZURE_P2": "Power BI Pro — דוחות ולוחות מחוונים",
    "VISIO_CLIENT_SUBSCRIPTION": "Visio למחשב",
    "VISIOONLINE": "Visio באינטרנט",
    "PROJECT_CLIENT_SUBSCRIPTION": "Project למחשב",
    "SHAREPOINT_PROJECT": "Project Online",
}
COPILOT = "Copilot ב-Word, Excel, PowerPoint, Outlook ו-Teams"
# products that are not licences — a sentence instead of a list
NOTES = {
    "azureplan": "Azure — שירותי ענן בתשלום לפי שימוש (מכונות, אחסון, רשת, גיבוי). אין רשימת שירותים קבועה — החיוב לפי מה שנצרך בחודש",
    "microsoftorganizationtenant": "הארגון של הלקוח ב-Microsoft (שם ה-onmicrosoft.com). לא כולל רישיונות — כל מנויי הרישיונות של הלקוח תלויים בו",
}

_index: dict = {"at": None, "by_id": {}, "by_norm": {}, "by_loose": {}}


def norm(name: str) -> str:
    n = re.sub(r"\(\s*nce\s*\)|\bnce\b", " ", (name or "").lower())
    return re.sub(r"[^0-9a-z]+", "", n)


def _loose(name: str) -> str:
    """without the pricing / status tails: «(Non-Profit Pricing)», «- Legacy [RETIRED]», «Introductory Pricing»"""
    n = re.sub(r"\[[^\]]*\]|\((?:non-?profit|education|faculty|student|government|gcc)[^)]*\)|-\s*legacy\b|introductory pricing", " ", (name or ""), flags=re.I)
    return norm(n).replace("eea", "")


def parse(text: str) -> dict:
    """the CSV → {String_Id: {"name", "plans": [[Service_Plan_Name, friendly], …]}}"""
    out: dict = {}
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        sid, name = (r.get("String_Id") or "").strip(), (r.get("Product_Display_Name") or "").strip()
        if not sid or not name:
            continue
        p = out.setdefault(sid, {"name": name, "plans": []})
        plan = [(r.get("Service_Plan_Name") or "").strip(), (r.get("Service_Plans_Included_Friendly_Names") or "").strip()]
        if plan[0] and plan not in p["plans"]:
            p["plans"].append(plan)
    return out


async def download() -> str:
    """the CSV from download.microsoft.com only (https, redirects only to Microsoft's hosts), at most MAX_BYTES"""
    import httpx

    from app.services.cdata import client as cdc
    if not cdc.NETWORK_ALLOWED:
        raise RuntimeError("network disabled (tests)")
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as http:
        async with http.stream("GET", URL) as r:
            host = urlsplit(str(r.url)).hostname or ""
            if r.url.scheme != "https" or not (host == "microsoft.com" or host.endswith(".microsoft.com")):
                raise RuntimeError(f"unexpected address {host}")
            r.raise_for_status()
            data = b""
            async for chunk in r.aiter_bytes():
                data += chunk
                if len(data) > MAX_BYTES:
                    raise RuntimeError("the list is too big")
    return data.decode("utf-8-sig", errors="replace")


async def refresh(db: AsyncSession, text: Optional[str] = None) -> int:
    """reads the list (or takes `text`) into cdata_cache; returns the number of products (the caller commits)"""
    products = parse(text if text is not None else await download())
    if len(products) < 50:
        raise RuntimeError(f"the list looks broken ({len(products)} products) — the previous one is kept")
    row = await db.get(CdCache, CACHE_KEY)
    value = {"products": products, "count": len(products), "url": URL}
    if row is None:
        db.add(CdCache(key=CACHE_KEY, value=value, fetched_at=datetime.now(timezone.utc)))
    else:
        row.value, row.fetched_at = value, datetime.now(timezone.utc)
    return len(products)


async def _load(db: AsyncSession) -> dict:
    row = await db.get(CdCache, CACHE_KEY)
    if row is None:
        return {"at": None, "by_id": {}, "by_norm": {}, "by_loose": {}}
    if _index["at"] != row.fetched_at:                         # parsed once per refresh, not on every hover
        by_id = (row.value or {}).get("products") or {}
        by_norm: dict = {}
        by_loose: dict = {}
        for sid, p in by_id.items():
            for d, key in ((by_norm, norm(p["name"])), (by_loose, _loose(p["name"]))):
                cur = d.get(key)
                if cur is None or len(p["plans"]) > len(by_id[cur]["plans"]):
                    d[key] = sid
        _index.update(at=row.fetched_at, by_id=by_id, by_norm=by_norm, by_loose=by_loose)
    return _index


def _describe(index: dict, sids: list, asked: str) -> dict:
    plans: list = []
    for sid in sids:
        for p in index["by_id"][sid]["plans"]:
            if p not in plans:
                plans.append(p)
    names = {p[0] for p in plans}
    key = [{"he": he, "en": next(f for n, f in plans if n == code)} for code, he in KEY.items() if code in names]
    if any("copilot" in f.lower() and "data protection" not in f.lower() for _, f in plans):
        key.append({"he": COPILOT, "en": "Microsoft 365 Copilot"})
    shown = {k["en"] for k in key}
    other = sorted({f for n, f in plans if f and f not in shown and not f.upper().startswith("RETIRED") and n not in KEY})
    return {"found": True, "asked": asked, "product": " + ".join(index["by_id"][s]["name"] for s in sids), "string_ids": sids,
            "key": key, "other": other, "count": len(plans)}


async def lookup(db: AsyncSession, name: str = "", part: str = "") -> dict:
    index = await _load(db)
    if not index["by_id"]:
        return {"found": False, "loaded": False, "asked": name or part, "note": NOTES.get(norm(name))}
    if part and part in index["by_id"]:
        return {**_describe(index, [part], part), "loaded": True, "fetched_at": index["at"].isoformat()}
    hit = lambda sids: {**_describe(index, sids, name), "loaded": True, "fetched_at": index["at"].isoformat()}  # noqa: E731
    exact = norm(name)
    for key in (exact, exact.replace("eea", "")):
        if key and key in index["by_norm"]:
            return hit([index["by_norm"][key]])
    alias = [s for s in ALIASES.get(_loose(name), []) if s in index["by_id"]]
    if alias:
        return hit(alias)
    loose = _loose(name)                       # «(Non-Profit Pricing)», «- Legacy [RETIRED]»: the plain product first
    sid = index["by_norm"].get(loose) or index["by_loose"].get(loose)
    if loose and sid:
        return hit([sid])
    return {"found": False, "loaded": True, "asked": name or part, "note": NOTES.get(norm(name))}
