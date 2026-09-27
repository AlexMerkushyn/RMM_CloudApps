"""
Domain registration data: RDAP (gTLDs and ccTLDs that have it) and raw WHOIS (port 43) with
parsers. python-whois is not used: it parses almost nothing of the .il registry answer and crashed
on 'validity: N/A' (docs/DOMAIN_EVALUATION.md M3). The raw WHOIS text is kept for the UI.
"""
import asyncio
import re
import time
from datetime import datetime

import httpx

from .common import USER_AGENT, naive_utc, short_error

RDAP_BOOTSTRAP_URL = "https://data.iana.org/rdap/dns.json"
_bootstrap: dict = {"at": 0.0, "map": {}}
_whois_servers: dict[str, str | None] = {
    "il": "whois.isoc.org.il",
    "gr": None,          # no public WHOIS
}
REDACTED_RE = re.compile(r"redacted|privacy|not disclosed|withheld|data protected|gdpr|statutory masking", re.I)

WHOIS_KEYS = {
    "registrar": ("registrar", "registrar name", "sponsoring registrar", "registrar organization"),
    "registrar_url": ("registrar url", "registrar info", "referral url", "registrar website"),
    "registrar_iana_id": ("registrar iana id",),
    "registrar_abuse_email": ("registrar abuse contact email",),
    "registrar_abuse_phone": ("registrar abuse contact phone",),
    "expires": ("registry expiry date", "registrar registration expiration date", "expiration date",
                "expiry date", "paid-till", "expires", "expires on", "validity", "expire", "renewal date"),
    "created": ("creation date", "created", "created on", "registered", "registered on", "assigned",
                "registration date", "domain registration date"),
    "updated": ("updated date", "last updated", "last-update", "last modified", "modified", "updated"),
    "registrant_name": ("registrant name", "registrant", "owner", "holder", "registrant contact name"),
    "registrant_org": ("registrant organization", "registrant organisation", "org", "organization"),
    "registrant_email": ("registrant email", "e-mail", "registrant contact email"),
    "registrant_phone": ("registrant phone", "phone"),
    "registrant_street": ("registrant street", "address"),
    "registrant_city": ("registrant city",),
    "registrant_state": ("registrant state/province",),
    "registrant_postal": ("registrant postal code",),
    "registrant_country": ("registrant country", "country"),
    "admin_email": ("admin email", "admin e-mail"),
    "tech_email": ("tech email", "tech e-mail"),
    "nameservers": ("name server", "nserver", "nameserver", "nameservers"),
    "statuses": ("domain status", "status"),
    "dnssec": ("dnssec",),
    "registrar_whois": ("registrar whois server",),
}


def parse_date(value) -> datetime | None:
    if not value:
        return None
    v = str(value).strip()
    if not v or v.upper() in ("N/A", "NA", "NONE", "-"):
        return None
    candidates = [v, v.split(" (")[0], v.split(" ")[0], " ".join(v.split(" ")[:2])]
    for c in candidates:
        c = c.strip()
        try:
            return naive_utc(datetime.fromisoformat(c.replace("Z", "+00:00")))
        except ValueError:
            pass
        for fmt in ("%d-%m-%Y", "%Y%m%d", "%Y-%m-%d", "%Y.%m.%d", "%d.%m.%Y", "%d/%m/%Y", "%Y/%m/%d",
                    "%d-%b-%Y", "%d %b %Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d-%b-%Y %H:%M:%S"):
            try:
                return datetime.strptime(c, fmt)
            except ValueError:
                continue
    return None


def _email(v: str) -> str:
    return re.sub(r"\s+AT\s+", "@", v.strip(), flags=re.I)


# --- WHOIS ---------------------------------------------------------------------------------------

async def whois_query(server: str, query: str, timeout: float = 12.0) -> str:
    async def run():
        reader, writer = await asyncio.open_connection(server, 43)
        try:
            writer.write((query + "\r\n").encode())
            await writer.drain()
            chunks, total = [], 0
            while total < 256_000:
                data = await reader.read(8192)
                if not data:
                    break
                chunks.append(data)
                total += len(data)
            return b"".join(chunks).decode("utf-8", "replace")
        finally:
            writer.close()
    return await asyncio.wait_for(run(), timeout)


async def whois_server_for(tld: str) -> str | None:
    if tld in _whois_servers:
        return _whois_servers[tld]
    server = None
    try:
        text = await whois_query("whois.iana.org", tld)
        m = re.search(r"^whois:\s*(\S+)", text, re.M | re.I)
        server = m.group(1).strip() if m else None
    except Exception:
        return None  # not cached: IANA may be temporarily unreachable
    _whois_servers[tld] = server
    return server


def parse_whois_kv(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith(("%", "#", ">>>")):
            continue
        m = re.match(r"^\s*([A-Za-z][A-Za-z0-9 /._-]{0,50}?)\s*:\s*(.*?)\s*$", line)
        if not m or not m.group(2):
            continue
        out.setdefault(m.group(1).strip().lower(), []).append(m.group(2))
    return out


def _first(kv: dict, keys) -> str | None:
    for k in keys:
        if kv.get(k):
            return kv[k][0]
    return None


def _all(kv: dict, keys) -> list[str]:
    vals = []
    for k in keys:
        vals.extend(kv.get(k, []))
    return vals


def parse_il_whois(text: str) -> dict:
    """ISOC-IL (.il) answer: registrant name, contact e-mails, dates, NS, status, change history."""
    kv = parse_whois_kv(text)
    history = []
    for line in kv.get("changed", []):
        m = re.search(r"(\d{8})\s*\(([^)]+)\)", line)
        if m:
            history.append({"date": parse_date(m.group(1)).date().isoformat() if parse_date(m.group(1)) else m.group(1),
                            "action": m.group(2)})
    registrar_url = _first(kv, ("registrar info",))
    validity = _first(kv, ("validity",))
    return {
        "registrar": _first(kv, ("registrar name",)),
        "registrar_url": registrar_url,
        "registrant": {
            "name": _first(kv, ("registrant",)),
            "organization": None,
            "email": _email(kv["e-mail"][0]) if kv.get("e-mail") else None,
            "phone": _first(kv, ("phone",)),
            "address": ", ".join(kv.get("address", [])) or None,
            "country": _first(kv, ("country",)),
        },
        "contacts": [c for c in (
            {"role": "admin", "email": _email(kv["admin e-mail"][0])} if kv.get("admin e-mail") else None,
            {"role": "tech", "email": _email(kv["tech e-mail"][0])} if kv.get("tech e-mail") else None,
        ) if c],
        "created": parse_date(_first(kv, ("assigned",))),
        "updated": parse_date(history[-1]["date"]) if history else None,
        "expires": parse_date(validity),
        "expires_raw": validity,
        "statuses": kv.get("status", []),
        "nameservers": sorted({v.split()[0].lower().rstrip(".") for v in kv.get("nserver", []) if v.split()}),
        "dnssec": (_first(kv, ("dnssec",)) or "").lower() or None,
        "history": history,
    }


def parse_generic_whois(text: str) -> dict:
    kv = parse_whois_kv(text)
    street = _all(kv, WHOIS_KEYS["registrant_street"])
    addr_parts = street + [x for x in (_first(kv, WHOIS_KEYS["registrant_city"]), _first(kv, WHOIS_KEYS["registrant_state"]),
                                       _first(kv, WHOIS_KEYS["registrant_postal"])) if x]
    contacts = []
    for role, key in (("admin", "admin_email"), ("tech", "tech_email")):
        e = _first(kv, WHOIS_KEYS[key])
        if e:
            contacts.append({"role": role, "email": _email(e)})
    expires_raw = _first(kv, WHOIS_KEYS["expires"])
    return {
        "registrar": _first(kv, WHOIS_KEYS["registrar"]),
        "registrar_url": _first(kv, WHOIS_KEYS["registrar_url"]),
        "registrar_iana_id": _first(kv, WHOIS_KEYS["registrar_iana_id"]),
        "registrar_abuse_email": _first(kv, WHOIS_KEYS["registrar_abuse_email"]),
        "registrar_abuse_phone": _first(kv, WHOIS_KEYS["registrar_abuse_phone"]),
        "registrant": {
            "name": _first(kv, WHOIS_KEYS["registrant_name"]),
            "organization": _first(kv, WHOIS_KEYS["registrant_org"]),
            "email": _email(e) if (e := _first(kv, WHOIS_KEYS["registrant_email"])) else None,
            "phone": _first(kv, WHOIS_KEYS["registrant_phone"]),
            "address": ", ".join(addr_parts) or None,
            "country": _first(kv, WHOIS_KEYS["registrant_country"]),
        },
        "contacts": contacts,
        "created": parse_date(_first(kv, WHOIS_KEYS["created"])),
        "updated": parse_date(_first(kv, WHOIS_KEYS["updated"])),
        "expires": parse_date(expires_raw),
        "expires_raw": expires_raw,
        "statuses": sorted({s.split()[0] for s in _all(kv, WHOIS_KEYS["statuses"]) if s.split()}),
        "nameservers": sorted({v.split()[0].lower().rstrip(".") for v in _all(kv, WHOIS_KEYS["nameservers"]) if v.split()}),
        "dnssec": (_first(kv, WHOIS_KEYS["dnssec"]) or "").lower() or None,
        "registrar_whois": _first(kv, WHOIS_KEYS["registrar_whois"]),
        "history": [],
    }


# --- RDAP ----------------------------------------------------------------------------------------

async def _rdap_base(client: httpx.AsyncClient, tld: str) -> str | None:
    if time.time() - _bootstrap["at"] > 86400 or not _bootstrap["map"]:
        try:
            r = await client.get(RDAP_BOOTSTRAP_URL, timeout=10)
            mapping = {}
            for tlds, urls in r.json().get("services", []):
                https = [u for u in urls if u.startswith("https")] or urls
                for t in tlds:
                    mapping[t.lower()] = https[0]
            _bootstrap.update(at=time.time(), map=mapping)
        except Exception:
            pass
    return _bootstrap["map"].get(tld)


def _vcard(entity: dict) -> dict:
    out = {}
    arr = entity.get("vcardArray")
    if not (isinstance(arr, list) and len(arr) > 1):
        return out
    for prop in arr[1]:
        if not isinstance(prop, list) or len(prop) < 4:
            continue
        name, params, value = prop[0], prop[1] or {}, prop[3]
        if name == "fn" and value:
            out["name"] = value
        elif name == "org" and value:
            out["organization"] = value if isinstance(value, str) else " ".join(v for v in value if v)
        elif name == "email" and value:
            out["email"] = value
        elif name == "tel" and value:
            out["phone"] = str(value).replace("tel:", "")
        elif name == "adr":
            label = params.get("label") if isinstance(params, dict) else None
            if label:
                out["address"] = label.replace("\n", ", ")
            elif isinstance(value, list):
                flat = []
                for v in value:
                    flat.extend(v if isinstance(v, list) else [v])
                parts = [str(p) for p in flat if p]
                if parts:
                    out["address"] = ", ".join(parts)
                if value and isinstance(value[-1], str) and value[-1]:
                    out["country"] = value[-1]
            cc = params.get("cc") if isinstance(params, dict) else None
            if cc:
                out["country"] = cc
    return out


def _walk_entities(entities, acc: list):
    for e in entities or []:
        acc.append(e)
        _walk_entities(e.get("entities"), acc)
    return acc


def parse_rdap(data: dict) -> dict:
    events = {e.get("eventAction"): e.get("eventDate") for e in data.get("events", []) if isinstance(e, dict)}
    out = {
        "registrar": None, "registrar_url": None, "registrar_iana_id": None,
        "registrar_abuse_email": None, "registrar_abuse_phone": None,
        "registrant": {}, "contacts": [],
        "created": parse_date(events.get("registration")),
        "updated": parse_date(events.get("last changed")),
        "expires": parse_date(events.get("expiration")),
        "expires_raw": events.get("expiration"),
        "transferred": parse_date(events.get("transfer")),
        "statuses": data.get("status", []),
        "nameservers": sorted({(n.get("ldhName") or "").lower().rstrip(".") for n in data.get("nameservers", []) if n.get("ldhName")}),
        "dnssec": None,
        "history": [{"date": (d or "")[:10], "action": a} for a, d in events.items() if d and a != "last update of RDAP database"],
        "related": [l.get("href") for l in data.get("links", []) if l.get("rel") == "related" and l.get("href")],
    }
    sd = data.get("secureDNS")
    if isinstance(sd, dict) and "delegationSigned" in sd:
        out["dnssec"] = "signed" if sd.get("delegationSigned") else "unsigned"
    for e in _walk_entities(data.get("entities"), []):
        roles = e.get("roles") or []
        card = _vcard(e)
        if "registrar" in roles:
            out["registrar"] = card.get("name") or out["registrar"]
            for pid in e.get("publicIds", []) or []:
                if "IANA" in (pid.get("type") or ""):
                    out["registrar_iana_id"] = pid.get("identifier")
            for l in e.get("links", []) or []:
                if l.get("rel") == "about" and l.get("href"):
                    out["registrar_url"] = l["href"]
        if "abuse" in roles:
            out["registrar_abuse_email"] = card.get("email") or out["registrar_abuse_email"]
            out["registrar_abuse_phone"] = card.get("phone") or out["registrar_abuse_phone"]
        if "registrant" in roles:
            out["registrant"] = {k: v for k, v in card.items() if v}
        for role in ("administrative", "technical", "billing"):
            if role in roles and card:
                out["contacts"].append({"role": role, **{k: v for k, v in card.items() if v}})
    return out


def _merge(base: dict, extra: dict) -> dict:
    """Fill empty fields of `base` from `extra` (registrar RDAP usually has the registrant)."""
    for k, v in extra.items():
        if k == "registrant":
            reg = dict(base.get("registrant") or {})
            for rk, rv in (v or {}).items():
                if rv and not reg.get(rk):
                    reg[rk] = rv
            base["registrant"] = reg
        elif k == "contacts":
            if v and not base.get("contacts"):
                base["contacts"] = v
        elif v and not base.get(k):
            base[k] = v
    return base


async def rdap_lookup(client: httpx.AsyncClient, domain: str) -> dict | None:
    tld = domain.rsplit(".", 1)[-1]
    base = await _rdap_base(client, tld)
    if not base:
        return None
    url = base.rstrip("/") + "/domain/" + domain
    r = await client.get(url, timeout=12, headers={"Accept": "application/rdap+json"})
    if r.status_code == 404:
        return {"_not_found": True, "rdap_url": url}
    r.raise_for_status()
    out = parse_rdap(r.json())
    out["rdap_url"] = url
    for rel in out.pop("related", [])[:1]:
        try:
            r2 = await client.get(rel, timeout=10, headers={"Accept": "application/rdap+json"})
            if r2.status_code == 200:
                extra = parse_rdap(r2.json())
                extra.pop("related", None)
                _merge(out, extra)
        except Exception:
            pass
    return out


PROXY_RE = re.compile(r"domains by proxy|registration private|whoisguard|contact privacy|privacy service|"
                      r"perfect privacy|withheldforprivacy|identity protect|redacted for privacy|data protected", re.I)


def _clean_registrant(reg: dict) -> tuple[dict, bool]:
    """Drops empty and 'REDACTED' values; the flag is set for redaction or a privacy-proxy service."""
    reg = {k: str(v).strip() for k, v in (reg or {}).items() if v and str(v).strip()}
    redacted = any(REDACTED_RE.search(v) or PROXY_RE.search(v) for v in reg.values())
    reg = {k: v for k, v in reg.items() if not re.fullmatch(r"(?i)\W*redacted.*", v)}
    return reg, redacted


async def lookup_registration(domain: str, client: httpx.AsyncClient | None = None) -> dict:
    """
    Registration record of a registrable domain. Tries RDAP, then WHOIS; for .il WHOIS directly
    (no RDAP there). Returns a dict; `error` is set when nothing could be read.
    """
    own = client is None
    client = client or httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, follow_redirects=True)
    tld = domain.rsplit(".", 1)[-1]
    result: dict = {"domain": domain, "source": None, "error": None, "raw": None, "server": None}
    errors = []
    try:
        if tld != "il":
            try:
                rd = await rdap_lookup(client, domain)
                if rd and rd.get("_not_found"):
                    result.update(source="rdap", error="הדומיין לא נמצא במרשם (ייתכן שאינו רשום)", rdap_url=rd["rdap_url"])
                    return result
                if rd:
                    result.update(rd, source="rdap")
            except Exception as e:
                errors.append(f"RDAP: {short_error(e)}")
        server = await whois_server_for(tld)
        if server and (result["source"] is None or not result.get("registrant")):
            try:
                raw = await whois_query(server, domain)
                parsed = parse_il_whois(raw) if tld == "il" else parse_generic_whois(raw)
                if tld != "il" and parsed.get("registrar_whois") and parsed["registrar_whois"] != server:
                    try:
                        raw2 = await whois_query(parsed["registrar_whois"], domain)
                        _merge(parsed, parse_generic_whois(raw2))
                        raw = raw + "\n\n# " + parsed["registrar_whois"] + "\n" + raw2
                    except Exception:
                        pass
                parsed.pop("registrar_whois", None)
                result["raw"] = raw[:60_000]
                result["server"] = server
                if re.search(r"no match|not found|no entries found|no data found|is free|available for registration", raw[:2000], re.I) \
                        and not parsed.get("registrar") and not parsed.get("nameservers"):
                    if result["source"] is None:
                        result.update(source="whois", error="הדומיין לא נמצא במרשם (ייתכן שאינו רשום)")
                elif result["source"] is None:
                    result.update(parsed, source="whois")
                else:
                    _merge(result, parsed)
            except Exception as e:
                errors.append(f"WHOIS {server}: {short_error(e)}")
        elif not server and result["source"] is None:
            errors.append(f"לסיומת .{tld} אין שרת WHOIS או RDAP ציבורי")
            result["unsupported"] = True   # a property of the TLD, not a failed check
    finally:
        if own:
            await client.aclose()
    registrant, redacted = _clean_registrant(result.get("registrant") or {})
    result["registrant"] = registrant
    result["registrant_redacted"] = redacted
    if result["source"] is None and not result["error"]:
        result["error"] = "; ".join(errors) or "אין נתוני רישום"
    elif errors:
        result["warnings"] = errors
    return result
