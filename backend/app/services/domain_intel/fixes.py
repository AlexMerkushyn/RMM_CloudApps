"""
A ready fix for the findings that are fixed by one DNS record or one web-server header (owner 2026-10-11: «what to
fix, with the record to copy»). Built from the scan itself: the zone, the mail providers it found, the current SPF /
DMARC, the certificate's issuer. {type: dns|header, name, rtype, value, note} — shown under the finding, copyable.
Nothing is ever written anywhere by the portal.
"""
import re

SPF_INCLUDE = {"Microsoft 365": "include:spf.protection.outlook.com", "Google Workspace": "include:_spf.google.com",
               "Amazon SES": "include:amazonses.com", "Zoho Mail": "include:zoho.com", "Mailgun": "include:mailgun.org",
               "SendGrid": "include:sendgrid.net"}
CAA = [("let's encrypt", "letsencrypt.org"), ("godaddy", "godaddy.com"), ("sectigo", "sectigo.com"), ("comodo", "sectigo.com"),
       ("digicert", "digicert.com"), ("google trust", "pki.goog"), ("globalsign", "globalsign.com"), ("zerossl", "sectigo.com"),
       ("amazon", "amazon.com"), ("microsoft", "digicert.com")]


def _dmarc_value(old: str | None, zone: str, p: str) -> str:
    if old:
        v = re.sub(r"\bp\s*=\s*\w+", f"p={p}", old, flags=re.I)
        return v if "p=" in v.lower() else f"{v.rstrip('; ')}; p={p}"
    return f"v=DMARC1; p={p}; rua=mailto:dmarc@{zone}; fo=1"


def build(r: dict) -> dict:
    """finding id → fix"""
    zone = r.get("zone") or r.get("domain") or ""
    m = r.get("mail") or {}
    out: dict = {}
    dm = (m.get("dmarc") or {}).get("record")
    out["mail.dmarc_missing"] = {"type": "dns", "name": f"_dmarc.{zone}", "rtype": "TXT", "value": _dmarc_value(None, zone, "none"),
                                 "note": "מתחילים ב-p=none (רק דוחות). אחרי 2–4 שבועות בלי בעיות — p=quarantine. את dmarc@ אפשר להחליף בכל תיבה קיימת."}
    out["mail.dmarc_none"] = {"type": "dns", "name": f"_dmarc.{(m.get('dmarc') or {}).get('from') or zone}", "rtype": "TXT",
                              "value": _dmarc_value(dm, zone, "quarantine"),
                              "note": "מחליפים את הרשומה הקיימת. לפני כן כדאי לוודא בדוחות שכל השולחים הלגיטימיים עוברים SPF / DKIM."}
    providers = set(m.get("providers") or []) | {x.get("provider") for x in m.get("mx") or [] if x.get("provider")}
    incl = [SPF_INCLUDE[p] for p in providers if p in SPF_INCLUDE]
    own = [x for x in m.get("mx") or [] if not x.get("provider")]
    spf = " ".join(["v=spf1"] + (["mx"] if own else []) + sorted(set(incl)) + ["~all"])
    out["mail.spf_missing"] = {"type": "dns", "name": zone, "rtype": "TXT", "value": spf,
                               "note": "נבנה לפי שרתי הדואר שנמצאו. אם שולחים גם משירות אחר (ניוזלטר, מערכת CRM) — להוסיף את ה-include שלו."}
    old_spf = (m.get("spf") or {}).get("record") or ""
    if old_spf:
        fixed = re.sub(r"[?+]all\b", "~all", old_spf) if re.search(r"[?+]all\b", old_spf) else old_spf.rstrip() + " ~all"
        out["mail.spf_neutral"] = out["mail.spf_all_pass"] = {"type": "dns", "name": zone, "rtype": "TXT", "value": fixed,
                                                              "note": "מחליפים את רשומת ה-SPF הקיימת (רק הסוף משתנה)."}
    out["mail.no_spf_nomail"] = {"type": "dns", "name": zone, "rtype": "TXT", "value": "v=spf1 -all",
                                 "note": "דומיין שלא שולח דואר: אף שרת לא רשאי לשלוח בשמו. מומלץ גם DMARC: v=DMARC1; p=reject;"}
    issuer = ""
    for t in r.get("tls") or []:
        if t.get("host") in (r.get("primary_host"), r.get("domain")):
            issuer = ((t.get("cert") or {}).get("issuer") or "").lower()
    ca = next((v for k, v in CAA if k in issuer), None)
    if ca:
        out["dns.no_caa"] = {"type": "dns", "name": zone, "rtype": "CAA", "value": f'0 issue "{ca}"',
                             "note": f"רק {ca} (שמנפיק את התעודה הנוכחית) יוכל להנפיק תעודות לדומיין. אם עוברים לספק אחר — לעדכן קודם."}
    out["web.no_hsts"] = {"type": "header", "name": "Strict-Transport-Security", "rtype": "header", "value": "max-age=31536000",
                          "note": "כותרת בתשובות HTTPS של האתר (בשרת / ב-Cloudflare: SSL/TLS ← Edge Certificates ← HSTS). מתחילים בלי includeSubDomains."}
    return out


def attach(r: dict, findings: list[dict]) -> None:
    fixes = build(r)
    for f in findings:
        if f["id"] in fixes:
            f["fix"] = fixes[f["id"]]
