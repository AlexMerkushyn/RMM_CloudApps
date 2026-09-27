"""
External data sources of the domain scan.

- KEYLESS_SOURCES: public services without an account; each can be switched off in the module
  settings (domain_settings.sources). They are on by default, so a scan gets the maximum without
  any integration configured.
- PROVIDERS: optional integrations with an API key/token (table domain_integrations, secret
  encrypted with Fernet). Cloudflare may have several accounts. Nothing here is required: a
  missing or failing integration only adds a note to the scan's `sources` block.

Every call is async with a timeout and returns plain dicts; errors are raised to the caller,
which records them per source.
"""
import httpx

KEYLESS_SOURCES = {
    "crtsh": {"label": "crt.sh (Certificate Transparency)", "description": "שמות מתוך יומני תעודות SSL ציבוריים"},
    "certspotter": {"label": "Cert Spotter (SSLMate)", "description": "יומני תעודות, גיבוי ל-crt.sh (100 שאילתות לשעה)"},
    "hackertarget": {"label": "HackerTarget", "description": "חיפוש שמות ו-IP (מוגבל ל-50 שאילתות ביום)"},
    "wordlist": {"label": "מילון שמות נפוצים", "description": "בדיקת כ-150 שמות מקובלים (www, mail, remote, vpn...)"},
    "axfr": {"label": "ניסיון העברת אזור (AXFR)", "description": "בודק אם שרתי השמות חושפים את כל האזור"},
    "internetdb": {"label": "Shodan InternetDB", "description": "פורטים פתוחים ופגיעויות ידועות לכל IP (פסיבי)"},
    "cymru": {"label": "Team Cymru", "description": "ASN, רשת ובעלים של כל IP"},
    "dnsbl": {"label": "רשימות שחורות (DNSBL)", "description": "Spamhaus, Barracuda, SpamCop ועוד — לשרתי הדואר ולדומיין"},
    "smtp": {"label": "בדיקת שרתי דואר (פורט 25)", "description": "באנר, STARTTLS ותעודה של כל שרת MX"},
}

PROVIDERS = {
    "cloudflare": {
        "label": "Cloudflare",
        "secret_label": "API Token",
        "multiple": True,
        "help": "טוקן עם הרשאות Zone:Read ו-DNS:Read (אפשר לכל האזורים בחשבון). נותן את רשימת הרשומות המלאה "
                "והמדויקת של האזור, סטטוס Proxy ו-DNSSEC, ומאפשר לייבא את כל הדומיינים מהחשבון.",
        "url": "https://dash.cloudflare.com/profile/api-tokens",
    },
    "securitytrails": {
        "label": "SecurityTrails",
        "secret_label": "API Key",
        "multiple": False,
        "help": "תת-דומיינים והיסטוריית רשומות A. בחבילה החינמית 50 שאילתות בחודש — כברירת מחדל רק בבדיקה ידנית.",
        "url": "https://securitytrails.com/app/account/credentials",
        "default_config": {"scheduled": False},
    },
    "virustotal": {
        "label": "VirusTotal",
        "secret_label": "API Key",
        "multiple": False,
        "help": "מוניטין הדומיין (כמה מנועים מסמנים אותו כזדוני), קטגוריות ותת-דומיינים. חינמי: 500 שאילתות ביום, 4 בדקה.",
        "url": "https://www.virustotal.com/gui/my-apikey",
    },
    "otx": {
        "label": "AlienVault OTX",
        "secret_label": "API Key",
        "multiple": False,
        "help": "Passive DNS: שמות וכתובות IP שנצפו בעבר לדומיין. חינמי עם הרשמה.",
        "url": "https://otx.alienvault.com/settings",
    },
    "safebrowsing": {
        "label": "Google Safe Browsing",
        "secret_label": "API Key",
        "multiple": False,
        "help": "האם Google מסמנת את האתר כזדוני או כפישינג. מפתח חינמי מ-Google Cloud (Safe Browsing API).",
        "url": "https://console.cloud.google.com/apis/library/safebrowsing.googleapis.com",
    },
    "abuseipdb": {
        "label": "AbuseIPDB",
        "secret_label": "API Key",
        "multiple": False,
        "help": "דירוג שימוש לרעה לכתובות ה-IP של האתר ושרתי הדואר. חינמי: 1000 שאילתות ביום.",
        "url": "https://www.abuseipdb.com/account/api",
    },
}

CF_API = "https://api.cloudflare.com/client/v4"


class IntegrationError(Exception):
    pass


def _check(r: httpx.Response, name: str):
    if r.status_code in (401, 403):
        raise IntegrationError(f"{name}: המפתח נדחה ({r.status_code})")
    if r.status_code == 429:
        raise IntegrationError(f"{name}: חריגה ממכסת השאילתות (429)")
    if r.status_code >= 400:
        raise IntegrationError(f"{name}: שגיאה {r.status_code}")


# --- Cloudflare ----------------------------------------------------------------------------------

async def _cf_get(client, token, path, params=None):
    r = await client.get(CF_API + path, headers={"Authorization": f"Bearer {token}"}, params=params, timeout=20)
    _check(r, "Cloudflare")
    data = r.json()
    if not data.get("success", False):
        errs = "; ".join(e.get("message", "") for e in data.get("errors", []))
        raise IntegrationError(f"Cloudflare: {errs or 'שגיאה'}")
    return data


async def cloudflare_list_zones(client, token) -> list[dict]:
    zones, page = [], 1
    while page <= 20:
        data = await _cf_get(client, token, "/zones", {"per_page": 50, "page": page})
        zones.extend(data["result"])
        info = data.get("result_info") or {}
        if page >= (info.get("total_pages") or 1):
            break
        page += 1
    return zones


async def cloudflare_find_zone(client, token, name: str) -> dict | None:
    data = await _cf_get(client, token, "/zones", {"name": name})
    return data["result"][0] if data["result"] else None


async def cloudflare_zone_records(client, token, zone: dict) -> dict:
    records, page = [], 1
    while page <= 20:
        data = await _cf_get(client, token, f"/zones/{zone['id']}/dns_records", {"per_page": 500, "page": page})
        records.extend(data["result"])
        info = data.get("result_info") or {}
        if page >= (info.get("total_pages") or 1):
            break
        page += 1
    dnssec = None
    try:
        dnssec = (await _cf_get(client, token, f"/zones/{zone['id']}/dnssec"))["result"].get("status")
    except Exception:
        pass
    out = []
    for r in records:
        value = r.get("content", "")
        if r.get("type") == "MX" and r.get("priority") is not None:
            value = f"{r['priority']} {value}"
        out.append({"name": r.get("name", "").lower(), "type": r.get("type"), "value": value,
                    "ttl": r.get("ttl"), "proxied": r.get("proxied"), "comment": r.get("comment")})
    return {
        "zone": {
            "name": zone.get("name"), "status": zone.get("status"), "paused": zone.get("paused"),
            "plan": (zone.get("plan") or {}).get("name"), "account": (zone.get("account") or {}).get("name"),
            "name_servers": zone.get("name_servers"), "original_registrar": zone.get("original_registrar"),
            "original_dnshost": zone.get("original_dnshost"), "created_on": zone.get("created_on"),
            "modified_on": zone.get("modified_on"), "dnssec": dnssec,
        },
        "records": out,
    }


async def test_cloudflare(client, secret) -> str:
    zones = await cloudflare_list_zones(client, secret)
    return f"החיבור תקין, נמצאו {len(zones)} אזורים"


# --- SecurityTrails ------------------------------------------------------------------------------

async def securitytrails_data(client, key, domain) -> dict:
    h = {"APIKEY": key, "Accept": "application/json"}
    r = await client.get(f"https://api.securitytrails.com/v1/domain/{domain}/subdomains",
                         params={"children_only": "false"}, headers=h, timeout=20)
    _check(r, "SecurityTrails")
    subs = [f"{s}.{domain}" for s in r.json().get("subdomains", [])]
    history = []
    try:
        r2 = await client.get(f"https://api.securitytrails.com/v1/history/{domain}/dns/a", headers=h, timeout=20)
        if r2.status_code == 200:
            for rec in r2.json().get("records", [])[:30]:
                history.append({"ips": [v.get("ip") for v in rec.get("values", [])],
                                "organizations": rec.get("organizations"),
                                "first_seen": rec.get("first_seen"), "last_seen": rec.get("last_seen")})
    except Exception:
        pass
    return {"subdomains": subs, "a_history": history}


async def test_securitytrails(client, secret) -> str:
    r = await client.get("https://api.securitytrails.com/v1/ping", headers={"APIKEY": secret}, timeout=15)
    _check(r, "SecurityTrails")
    return "החיבור תקין"


# --- VirusTotal ----------------------------------------------------------------------------------

async def virustotal_data(client, key, domain) -> dict:
    h = {"x-apikey": key}
    r = await client.get(f"https://www.virustotal.com/api/v3/domains/{domain}", headers=h, timeout=20)
    if r.status_code == 404:
        return {"found": False, "subdomains": []}
    _check(r, "VirusTotal")
    a = r.json().get("data", {}).get("attributes", {})
    subs = []
    try:
        r2 = await client.get(f"https://www.virustotal.com/api/v3/domains/{domain}/subdomains",
                              params={"limit": 40}, headers=h, timeout=20)
        if r2.status_code == 200:
            subs = [d.get("id", "").lower() for d in r2.json().get("data", []) if d.get("id")]
    except Exception:
        pass
    return {
        "found": True,
        "stats": a.get("last_analysis_stats"),
        "reputation": a.get("reputation"),
        "categories": sorted(set((a.get("categories") or {}).values())),
        "flagged_by": sorted(k for k, v in (a.get("last_analysis_results") or {}).items()
                             if v.get("category") in ("malicious", "suspicious")),
        "last_analysis_date": a.get("last_analysis_date"),
        "subdomains": subs,
        "link": f"https://www.virustotal.com/gui/domain/{domain}",
    }


async def test_virustotal(client, secret) -> str:
    r = await client.get("https://www.virustotal.com/api/v3/domains/google.com", headers={"x-apikey": secret}, timeout=15)
    _check(r, "VirusTotal")
    return "החיבור תקין"


# --- AlienVault OTX ------------------------------------------------------------------------------

async def otx_passive_dns(client, key, domain) -> dict:
    r = await client.get(f"https://otx.alienvault.com/api/v1/indicators/domain/{domain}/passive_dns",
                         headers={"X-OTX-API-KEY": key}, timeout=25)
    _check(r, "OTX")
    rows = r.json().get("passive_dns", [])
    return {"records": [{"hostname": (x.get("hostname") or "").lower(), "address": x.get("address"),
                         "type": x.get("record_type"), "first": x.get("first"), "last": x.get("last")}
                        for x in rows[:500]]}


async def test_otx(client, secret) -> str:
    r = await client.get("https://otx.alienvault.com/api/v1/user/me", headers={"X-OTX-API-KEY": secret}, timeout=15)
    _check(r, "OTX")
    return f"החיבור תקין ({r.json().get('username', '')})"


# --- Google Safe Browsing ------------------------------------------------------------------------

async def safebrowsing_check(client, key, hosts: list[str]) -> dict:
    urls = []
    for h in hosts:
        urls += [f"http://{h}/", f"https://{h}/"]
    body = {
        "client": {"clientId": "cloudapps-domain-monitor", "clientVersion": "2.2"},
        "threatInfo": {
            "threatTypes": ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE", "POTENTIALLY_HARMFUL_APPLICATION"],
            "platformTypes": ["ANY_PLATFORM"], "threatEntryTypes": ["URL"],
            "threatEntries": [{"url": u} for u in urls],
        },
    }
    r = await client.post("https://safebrowsing.googleapis.com/v4/threatMatches:find", params={"key": key}, json=body, timeout=15)
    _check(r, "Safe Browsing")
    matches = r.json().get("matches", [])
    return {"matches": [{"url": m.get("threat", {}).get("url"), "type": m.get("threatType")} for m in matches]}


async def test_safebrowsing(client, secret) -> str:
    await safebrowsing_check(client, secret, ["google.com"])
    return "החיבור תקין"


# --- AbuseIPDB -----------------------------------------------------------------------------------

async def abuseipdb_check(client, key, ip: str) -> dict:
    r = await client.get("https://api.abuseipdb.com/api/v2/check", params={"ipAddress": ip, "maxAgeInDays": 90},
                         headers={"Key": key, "Accept": "application/json"}, timeout=15)
    _check(r, "AbuseIPDB")
    d = r.json().get("data", {})
    return {"score": d.get("abuseConfidenceScore"), "reports": d.get("totalReports"), "isp": d.get("isp"),
            "usage": d.get("usageType"), "last_reported": d.get("lastReportedAt")}


async def test_abuseipdb(client, secret) -> str:
    await abuseipdb_check(client, secret, "8.8.8.8")
    return "החיבור תקין"


TESTERS = {
    "cloudflare": test_cloudflare, "securitytrails": test_securitytrails, "virustotal": test_virustotal,
    "otx": test_otx, "safebrowsing": test_safebrowsing, "abuseipdb": test_abuseipdb,
}


# --- keyless -------------------------------------------------------------------------------------

async def crtsh_names(client, domain) -> list[str]:
    last = None
    for _ in range(2):
        try:
            r = await client.get("https://crt.sh/", params={"q": f"%.{domain}", "output": "json"}, timeout=30)
            if r.status_code == 200:
                names = set()
                for e in r.json():
                    for n in (e.get("name_value") or "").split("\n"):
                        names.add(n.strip().lower())
                return sorted(names)
            last = IntegrationError(f"crt.sh: {r.status_code}")
        except Exception as e:
            last = e
    raise last


async def certspotter_names(client, domain) -> list[str]:
    r = await client.get("https://api.certspotter.com/v1/issuances",
                         params={"domain": domain, "include_subdomains": "true", "expand": "dns_names"}, timeout=25)
    _check(r, "Cert Spotter")
    names = set()
    for e in r.json():
        for n in e.get("dns_names", []):
            names.add(n.lower())
    return sorted(names)


async def hackertarget_hosts(client, domain) -> list[tuple[str, str]]:
    r = await client.get("https://api.hackertarget.com/hostsearch/", params={"q": domain}, timeout=20)
    _check(r, "HackerTarget")
    text = r.text.strip()
    if "API count exceeded" in text or text.startswith("error"):
        raise IntegrationError("HackerTarget: חריגה ממכסת השאילתות היומית")
    out = []
    for line in text.splitlines():
        parts = line.split(",")
        if len(parts) >= 2 and parts[0]:
            out.append((parts[0].strip().lower(), parts[1].strip()))
    return out


async def internetdb(client, ip) -> dict | None:
    r = await client.get(f"https://internetdb.shodan.io/{ip}", timeout=12)
    if r.status_code == 404:
        return None
    _check(r, "InternetDB")
    d = r.json()
    return {"ports": d.get("ports", []), "vulns": d.get("vulns", []), "tags": d.get("tags", []),
            "cpes": d.get("cpes", []), "hostnames": d.get("hostnames", [])[:10]}
