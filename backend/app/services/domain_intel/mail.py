"""
E-mail checks: MX servers (addresses, PTR, provider, SMTP banner / STARTTLS / certificate),
SPF (syntax, DNS-lookup limit, 'all' policy), DMARC, DKIM (common selectors), MTA-STS, TLS-RPT,
BIMI, and blacklists (DNSBL) for the MX addresses and the domain itself.
"""
import asyncio
import re
import smtplib
import ssl

import httpx

from .common import gather_limited, registrable_domain, resolve, reverse_name, short_error
from .tls import _verify_reason, parse_cert

DKIM_SELECTORS = ["selector1", "selector2", "google", "default", "k1", "k2", "k3", "s1", "s2", "dkim", "mail",
                  "smtp", "mx", "mandrill", "everlytickey1", "zoho", "protonmail", "sig1", "fm1", "fm2", "mxvault",
                  "cm", "pm", "turbo-smtp", "mailjet", "sendgrid", "mailee"]
IP_BLACKLISTS = ["zen.spamhaus.org", "b.barracudacentral.org", "bl.spamcop.net", "psbl.surriel.com",
                 "dnsbl-1.uceprotect.net", "ix.dnsbl.manitu.net"]
DOMAIN_BLACKLISTS = ["dbl.spamhaus.org", "multi.surbl.org", "multi.uribl.com"]
PROVIDERS = [
    (r"\.mail\.protection\.outlook\.com$|\.outlook\.com$", "Microsoft 365"),
    (r"(aspmx\.l\.google\.com|googlemail\.com|\.google\.com)$", "Google Workspace"),
    (r"mailee\.co\.il$", "Mailee"),
    (r"inbound-smtp\..*\.amazonaws\.com$", "Amazon SES"),
    (r"zoho\.(com|eu|in)$", "Zoho Mail"),
    (r"mimecast\.com$", "Mimecast"),
    (r"pphosted\.com$", "Proofpoint"),
    (r"barracudanetworks\.com$", "Barracuda"),
    (r"secureserver\.net$", "GoDaddy"),
    (r"protonmail\.ch$", "Proton Mail"),
    (r"yandex\.(net|ru)$", "Yandex"),
    (r"icloud\.com$", "iCloud"),
    (r"mailgun\.org$", "Mailgun"),
    (r"messagelabs\.com$", "Broadcom MessageLabs"),
    (r"ovh\.net$", "OVH"),
]


def detect_provider(host: str) -> str | None:
    for pattern, name in PROVIDERS:
        if re.search(pattern, host):
            return name
    return None


# --- SPF -----------------------------------------------------------------------------------------

def spf_records(txts: list[str]) -> list[str]:
    return [t for t in txts if t.lower().startswith("v=spf1")]


async def spf_analyze(resolver, domain: str, txts: list[str]) -> dict:
    recs = spf_records(txts)
    out = {"records": recs, "record": recs[0] if recs else None, "lookups": 0, "all": None,
           "mechanisms": [], "includes": [], "errors": [], "void_lookups": 0}
    if not recs:
        return out
    record = recs[0]
    seen = set()

    async def walk(rec: str, depth: int):
        for term in rec.split()[1:]:
            t = term.lower()
            q = t[0] if t[0] in "+-~?" else "+"
            body = t[1:] if t[0] in "+-~?" else t
            if depth == 0:
                out["mechanisms"].append(term)
            if body == "all":
                if depth == 0:
                    out["all"] = q + "all"
                continue
            if body.startswith(("include:", "redirect=")):
                target = body.split(":", 1)[1] if body.startswith("include:") else body.split("=", 1)[1]
                out["lookups"] += 1
                if depth == 0:
                    out["includes"].append(target)
                if target in seen or depth > 8:
                    continue
                seen.add(target)
                ans = await resolve(resolver, target, "TXT")
                sub = spf_records(ans.values)
                if not sub:
                    out["void_lookups"] += 1
                    out["errors"].append(f"{target}: אין רשומת SPF")
                    continue
                await walk(sub[0], depth + 1)
            elif body.split(":")[0].split("/")[0] in ("a", "mx", "ptr", "exists"):
                out["lookups"] += 1
                if body.startswith("ptr") and depth == 0:
                    out["errors"].append("המנגנון ptr אינו מומלץ (RFC 7208)")
    await walk(record, 0)
    return out


def parse_tags(record: str) -> dict:
    tags = {}
    for part in record.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            tags[k.strip().lower()] = v.strip()
    return tags


# --- SMTP ----------------------------------------------------------------------------------------

def _smtp_probe(host: str, timeout: float = 12.0) -> dict:
    out = {"host": host, "banner": None, "starttls": False, "tls": None, "error": None, "extensions": []}
    try:
        from .netguard import ensure_public_sync
        ensure_public_sync(host)
        s = smtplib.SMTP(timeout=timeout)
        s._host = host  # connect() does not set it; starttls() needs it for SNI
        code, banner = s.connect(host, 25)
        out["banner"] = banner.decode("utf-8", "replace")[:200]
        s.ehlo("monitor.cloudapps.co.il")
        out["extensions"] = sorted(s.esmtp_features.keys())
        if s.has_extn("starttls"):
            out["starttls"] = True
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            s.starttls(context=ctx)
            der = s.sock.getpeercert(binary_form=True)
            cert = parse_cert(der) if der else None
            out["tls"] = {"protocol": s.sock.version(), "cert": cert}
        try:
            s.quit()
        except Exception:
            pass
        if out["starttls"]:
            # trust check in a second session (hostname = MX name)
            try:
                s2 = smtplib.SMTP(host, 25, timeout=timeout)
                s2.ehlo("monitor.cloudapps.co.il")
                s2.starttls(context=ssl.create_default_context())
                out["tls"]["status"] = "valid"
                try:
                    s2.quit()
                except Exception:
                    pass
            except ssl.SSLError as e:
                out["tls"]["status"] = _verify_reason(e)
            except Exception as e:
                out["tls"]["status"] = "error"
                out["tls"]["error"] = short_error(e)
    except Exception as e:
        out["error"] = short_error(e)
    return out


# Is port 25 open from THIS server at all? Many providers block outgoing 25 — then every MX "doesn't answer" and that
# is our network, not the customer's mail. Big always-on MX servers of different providers are tried once an hour;
# only when NONE answers is the SMTP check skipped (with the reason in the report).
PORT25_REFERENCE = ["inbound-smtp.eu-west-1.amazonaws.com", "gmail-smtp-in.l.google.com", "mx1.mail.ovh.net",
                    "microsoft-com.mail.protection.outlook.com"]
_port25: dict = {"at": 0.0, "open": None}


def _port25_open() -> bool:
    import socket
    import time
    if _port25["open"] is not None and time.monotonic() - _port25["at"] < 3600:
        return _port25["open"]
    ok = False
    for host in PORT25_REFERENCE:
        try:
            with socket.create_connection((host, 25), timeout=6):
                ok = True
                break
        except OSError:
            continue
    _port25.update(at=time.monotonic(), open=ok)
    return ok


# --- blacklists ----------------------------------------------------------------------------------

async def dnsbl_ip(resolver, ip: str) -> list[dict]:
    rev = ".".join(reversed(ip.split(".")))

    async def one(bl):
        ans = await resolve(resolver, f"{rev}.{bl}", "A")
        if not ans.values:
            return {"list": bl, "listed": False}
        codes = ans.values
        if any(c.startswith("127.255.255.") for c in codes) or codes == ["127.0.0.1"]:
            return {"list": bl, "listed": None, "codes": codes}  # query refused (public resolver / limits)
        return {"list": bl, "listed": True, "codes": codes}
    return list(await asyncio.gather(*(one(bl) for bl in IP_BLACKLISTS)))


async def dnsbl_domain(resolver, domain: str) -> list[dict]:
    async def one(bl):
        ans = await resolve(resolver, f"{domain}.{bl}", "A")
        if not ans.values:
            return {"list": bl, "listed": False}
        if any(c.startswith("127.255.255.") for c in ans.values) or (bl == "multi.uribl.com" and ans.values == ["127.0.0.1"]):
            return {"list": bl, "listed": None, "codes": ans.values}
        return {"list": bl, "listed": True, "codes": ans.values}
    return list(await asyncio.gather(*(one(bl) for bl in DOMAIN_BLACKLISTS)))


# --- main ----------------------------------------------------------------------------------------

async def check_mail(domain: str, resolver, ctx, client: httpx.AsyncClient, apex: dict, sources: dict) -> dict:
    org = registrable_domain(domain)
    mx_values = apex.get("MX", {}).get("values", [])
    mx = []
    for v in mx_values:
        pref, _, host = v.partition(" ")
        mx.append({"preference": int(pref) if pref.isdigit() else None, "host": host.rstrip(".")})
    mx.sort(key=lambda m: (m["preference"] if m["preference"] is not None else 99999, m["host"]))
    null_mx = len(mx) == 1 and mx[0]["host"] in ("", ".")

    async def mx_detail(m):
        host = m["host"]
        a = await resolve(resolver, host, "A")
        aaaa = await resolve(resolver, host, "AAAA")
        m["addresses"] = a.values + aaaa.values
        m["is_cname"] = bool(a.cname_chain)
        m["provider"] = detect_provider(host)
        m["ptr"] = {}
        for ip in a.values[:4]:
            p = await resolve(resolver, reverse_name(ip), "PTR")
            name = p.values[0] if p.values else None
            fcrdns = False
            if name:
                back = await resolve(resolver, name, "A")
                fcrdns = ip in back.values
            m["ptr"][ip] = {"name": name, "fcrdns": fcrdns}
        return m

    if not null_mx:
        await gather_limited([mx_detail(m) for m in mx], 10)

    txt = apex.get("TXT", {}).get("values", [])
    spf = await spf_analyze(resolver, domain, txt)

    dmarc_ans = await resolve(resolver, f"_dmarc.{domain}", "TXT")
    dmarc_recs = [t for t in dmarc_ans.values if t.lower().startswith("v=dmarc1")]
    dmarc_from = domain
    if not dmarc_recs and org != domain:
        dmarc_ans = await resolve(resolver, f"_dmarc.{org}", "TXT")
        dmarc_recs = [t for t in dmarc_ans.values if t.lower().startswith("v=dmarc1")]
        dmarc_from = org
    dmarc = {"record": dmarc_recs[0] if dmarc_recs else None, "count": len(dmarc_recs), "from": dmarc_from,
             "tags": parse_tags(dmarc_recs[0]) if dmarc_recs else {}}

    dkim_res = await gather_limited([resolve(resolver, f"{s}._domainkey.{domain}", "TXT") for s in DKIM_SELECTORS], 15)
    dkim = []
    for sel, ans in zip(DKIM_SELECTORS, dkim_res):
        if isinstance(ans, Exception):
            continue
        if ans.values or (ans.cname_chain and ans.error != "NXDOMAIN"):
            val = " ".join(ans.values)
            m = re.search(r"p=([A-Za-z0-9+/=]+)", val.replace(" ", ""))
            dkim.append({"selector": sel, "cname": ans.cname_chain[:1], "record": val[:300],
                         "revoked": "p=;" in val.replace(" ", "") or val.replace(" ", "").endswith("p="),
                         "key_bits": _rsa_bits(m.group(1)) if m else None})

    mta_sts_txt = await resolve(resolver, f"_mta-sts.{domain}", "TXT")
    mta_sts = {"record": next((t for t in mta_sts_txt.values if t.lower().startswith("v=stsv1")), None), "policy": None}
    if mta_sts["record"]:
        try:
            r = await client.get(f"https://mta-sts.{domain}/.well-known/mta-sts.txt", timeout=10)
            if r.status_code == 200:
                mta_sts["policy"] = parse_policy(r.text)
            else:
                mta_sts["error"] = f"HTTP {r.status_code}"
        except Exception as e:
            mta_sts["error"] = short_error(e)
    tlsrpt = await resolve(resolver, f"_smtp._tls.{domain}", "TXT")
    bimi = await resolve(resolver, f"default._bimi.{domain}", "TXT")

    smtp = []
    if ctx.source_enabled("smtp") and mx and not null_mx and not await asyncio.to_thread(_port25_open):
        sources["smtp"] = {"status": "blocked", "error": "יציאה בפורט 25 חסומה בשרת הפורטל — שרתי הדואר לא נבדקו"}
    elif ctx.source_enabled("smtp") and mx and not null_mx:
        res = await asyncio.gather(*(asyncio.to_thread(_smtp_probe, m["host"]) for m in mx[:4]), return_exceptions=True)
        smtp = [r for r in res if isinstance(r, dict)]
        sources["smtp"] = {"status": "ok", "count": len(smtp)}
    else:
        sources["smtp"] = {"status": "disabled" if not ctx.source_enabled("smtp") else "skipped"}

    blacklists = {"ips": {}, "domain": []}
    if ctx.source_enabled("dnsbl"):
        ips = sorted({ip for m in mx for ip in m.get("addresses", []) if ":" not in ip})[:8]
        res = await gather_limited([dnsbl_ip(resolver, ip) for ip in ips], 4)
        for ip, r in zip(ips, res):
            if isinstance(r, list):
                blacklists["ips"][ip] = r
        blacklists["domain"] = await dnsbl_domain(resolver, org)
        sources["dnsbl"] = {"status": "ok", "count": len(ips)}
    else:
        sources["dnsbl"] = {"status": "disabled"}

    providers = sorted({m["provider"] for m in mx if m.get("provider")})
    return {
        "mx": mx, "null_mx": null_mx, "providers": providers, "spf": spf, "dmarc": dmarc, "dkim": dkim,
        "mta_sts": mta_sts, "tls_rpt": next((t for t in tlsrpt.values if t.lower().startswith("v=tlsrptv1")), None),
        "bimi": next((t for t in bimi.values if t.lower().startswith("v=bimi1")), None),
        "smtp": smtp, "blacklists": blacklists,
    }


def parse_policy(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            k = k.strip().lower()
            if k == "mx":
                out.setdefault("mx", []).append(v.strip())
            else:
                out[k] = v.strip()
    return out


def _rsa_bits(b64: str) -> int | None:
    import base64
    try:
        from cryptography.hazmat.primitives.serialization import load_der_public_key
        key = load_der_public_key(base64.b64decode(b64 + "=" * (-len(b64) % 4)))
        return getattr(key, "key_size", None)
    except Exception:
        return None
