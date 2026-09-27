"""
Excel export of the domain module: one workbook (RTL sheets, filters, frozen header) with the
domain list and everything from the latest full scan of each domain — findings, registration,
DNS names and records, mail, certificates, name servers, IPs — plus the change history.
Used for all domains (GET /domains/export.xlsx) and for one domain (GET /domains/{id}/export.xlsx).
"""
import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.services.domain_intel.findings import TLS_STATUS_HE

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(bold=True, color="FFFFFF")
SEVERITY_FILL = {"fail": PatternFill("solid", fgColor="F8D7DA"), "warn": PatternFill("solid", fgColor="FFF3CD")}
SEVERITY_HE = {"ok": "תקין", "info": "מידע", "warn": "אזהרה", "fail": "בעיה"}
HEALTH_HE = {"ok": "תקין", "warn": "אזהרות", "fail": "בעיות", None: "לא נבדק"}
CATEGORY_HE = {"ns": "שרתי שמות", "mx": "MX", "dns": "רשומת DNS", "hosts": "שם באזור", "registration": "רישום",
               "ssl": "תעודה", "ssl_status": "סטטוס תעודה", "blacklist": "רשימה שחורה"}
KIND_HE = {"added": "נוסף", "removed": "הוסר", "changed": "השתנה"}
SECTION_HE = {"overview": "כללי", "registration": "רישום", "dns": "DNS", "mail": "דואר", "web": "SSL ואתר",
              "nameservers": "שרתי שמות", "security": "אבטחה"}
MAX_WIDTH = 70


def _dt(v):
    if not v:
        return None
    if isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return str(v)


def _days(v):
    d = _dt(v)
    return (d - datetime.utcnow()).days if isinstance(d, datetime) else None


def _cell(v):
    if isinstance(v, (list, tuple, set)):
        return ", ".join(str(x) for x in v if x not in (None, ""))
    if isinstance(v, bool):
        return "כן" if v else "לא"
    return v


class Book:
    def __init__(self):
        self.wb = Workbook()
        self.wb.remove(self.wb.active)

    def sheet(self, title: str, headers: list[str], rows: list[list], severity_col: int | None = None):
        ws = self.wb.create_sheet(title[:31])
        ws.sheet_view.rightToLeft = True
        ws.append(headers)
        for c in ws[1]:
            c.fill, c.font = HEADER_FILL, HEADER_FONT
            c.alignment = Alignment(vertical="center", wrap_text=True)
        widths = [len(h) + 2 for h in headers]
        for row in rows:
            values = [_cell(v) for v in row]
            ws.append(values)
            r = ws.max_row
            for i, v in enumerate(values):
                cell = ws.cell(row=r, column=i + 1)
                if isinstance(v, str) and v.startswith("="):
                    cell.data_type = "s"           # never a formula (values come from DNS / WHOIS)
                if isinstance(v, datetime):
                    cell.number_format = "dd/mm/yyyy hh:mm" if (v.hour or v.minute) else "dd/mm/yyyy"
                widths[i] = min(MAX_WIDTH, max(widths[i], len(str(v)) + 2 if v is not None else 0))
            if severity_col is not None:
                fill = SEVERITY_FILL.get(row[severity_col])
                if fill:
                    for c in ws[r]:
                        c.fill = fill
        for i, w in enumerate(widths):
            ws.column_dimensions[get_column_letter(i + 1)].width = max(8, w)
        ws.freeze_panes = "B2"
        if rows:
            ws.auto_filter.ref = ws.dimensions
        return ws

    def bytes(self) -> bytes:
        buf = io.BytesIO()
        self.wb.save(buf)
        return buf.getvalue()


def build_workbook(items: list[tuple], changes: list[tuple]) -> bytes:
    """
    items: [(Domain, report dict | None, scan_started_at | None)]
    changes: [(DomainChange, url)]
    """
    book = Book()
    summary, findings, reg_rows, contacts, hosts, records, stale = [], [], [], [], [], [], []
    mx_rows, mail_rows, tls_rows, web_rows, ns_rows, ip_rows, bl_rows, sources = [], [], [], [], [], [], [], []

    for d, r, scanned in items:
        counts = d.health_counts or {}
        summary.append([
            d.url, HEALTH_HE.get(d.health, d.health), counts.get("fail"), counts.get("warn"),
            d.ssl_host, TLS_STATUS_HE.get(d.ssl_status or "", d.ssl_status) if d.ssl_status != "none" else "אין אתר",
            d.ssl_expiry_date, _days(d.ssl_expiry_date), d.ssl_issuer,
            d.domain_expiry_date, _days(d.domain_expiry_date), d.registrant_name, d.registrar_name,
            d.dns_provider, d.mail_provider, d.last_check_at, d.last_scan_at, d.error_message,
        ])
        if not r:
            continue
        url = d.url
        for f in r.get("findings", []):
            findings.append([url, f["severity"], SEVERITY_HE.get(f["severity"]), SECTION_HE.get(f["section"], f["section"]),
                             f["title"], f.get("detail"), f.get("advice")])

        reg = r.get("registration") or {}
        owner = reg.get("registrant") or {}
        reg_rows.append([
            url, r.get("zone"), owner.get("name"), owner.get("organization"), owner.get("email"), owner.get("phone"),
            owner.get("address"), owner.get("country"), reg.get("registrant_redacted"), reg.get("registrar"),
            reg.get("registrar_url"), reg.get("registrar_iana_id"), reg.get("registrar_abuse_email"),
            _dt(reg.get("created")), _dt(reg.get("updated")), _dt(reg.get("expires")) or reg.get("expires_raw"),
            reg.get("statuses"), reg.get("nameservers"), reg.get("dnssec"),
            "RDAP" if reg.get("source") == "rdap" else ("WHOIS" if reg.get("source") == "whois" else None), reg.get("error"),
        ])
        for c in reg.get("contacts") or []:
            contacts.append([url, c.get("role"), c.get("name") or c.get("organization"), c.get("email"), c.get("phone"), c.get("address")])

        dns = r.get("dns") or {}
        ips = r.get("ips") or {}
        for h in dns.get("hosts", []):
            addrs = h.get("a", []) + h.get("aaaa", [])
            hosts.append([url, h["name"], addrs, h.get("cname"), [ips.get(ip, {}).get("as_name") for ip in addrs],
                          h.get("proxied"), h.get("sources")])
        for rec in dns.get("records", []):
            owner_net = ips.get(rec["value"], {}).get("as_name") if rec["type"] in ("A", "AAAA") else None
            records.append([url, rec["name"], rec["type"], rec["value"], rec.get("ttl"), owner_net, rec.get("proxied"), rec.get("sources")])
        for s in dns.get("stale", []):
            stale.append([url, s["name"], s.get("status"), s.get("sources")])

        m = r.get("mail") or {}
        smtp = {s["host"]: s for s in m.get("smtp") or []}
        for x in m.get("mx") or []:
            s = smtp.get(x["host"], {})
            tls = s.get("tls") or {}
            ptrs = [p.get("name") for p in (x.get("ptr") or {}).values()]
            mx_rows.append([url, x.get("preference"), x["host"], x.get("addresses"), ptrs, x.get("provider"), x.get("is_cname"),
                            s.get("error") or s.get("banner"), s.get("starttls") if s and not s.get("error") else None,
                            TLS_STATUS_HE.get(tls.get("status") or "", tls.get("status")), (tls.get("cert") or {}).get("not_after")])
        if m:
            spf, dmarc = m.get("spf") or {}, m.get("dmarc") or {}
            mail_rows.append([
                url, m.get("providers"), spf.get("record"), spf.get("all"), spf.get("lookups") if spf.get("record") else None,
                len(spf.get("records") or []), dmarc.get("record"), (dmarc.get("tags") or {}).get("p"),
                (dmarc.get("tags") or {}).get("rua"), [k["selector"] for k in m.get("dkim") or []],
                (m.get("mta_sts") or {}).get("record"), m.get("tls_rpt"), m.get("bimi"),
            ])
            bl = m.get("blacklists") or {}
            for ip, rows in (bl.get("ips") or {}).items():
                for x in rows:
                    bl_rows.append([url, ip, x["list"], "רשום" if x.get("listed") else ("לא ידוע" if x.get("listed") is None else "נקי"), x.get("codes")])
            for x in bl.get("domain") or []:
                bl_rows.append([url, r.get("zone"), x["list"], "רשום" if x.get("listed") else ("לא ידוע" if x.get("listed") is None else "נקי"), x.get("codes")])

        for t in r.get("tls", []):
            c = t.get("cert") or {}
            versions = t.get("versions") or {}
            tls_rows.append([url, t["host"], t["host"] == r.get("primary_host"), TLS_STATUS_HE.get(t["status"], t["status"]),
                             _dt(c.get("not_after")), c.get("days_left"), c.get("issuer"), c.get("subject"), c.get("sans"),
                             f"{c.get('key') or ''} {c.get('key_bits') or ''}".strip() or None, c.get("signature_hash"),
                             t.get("protocol"), [v for v, on in versions.items() if on], t.get("error")])
        for w in r.get("web", []):
            http, https = w.get("http") or {}, w.get("https") or {}
            hdr = https.get("headers") or {}
            web_rows.append([url, w["host"], http.get("redirects_to_https"), https.get("status"), https.get("final_url"),
                             https.get("title"), https.get("server"), bool(hdr.get("strict-transport-security")),
                             bool(hdr.get("content-security-policy")), bool(hdr.get("x-frame-options")),
                             https.get("error") or http.get("error")])

        ns = r.get("nameservers") or {}
        dsec = ns.get("dnssec") or {}
        dnssec_text = ("חתום ותקין" if dsec.get("valid") else "חתום, ללא DS" if dsec.get("signed") and not dsec.get("ds")
                       else "חתום, לא תקין" if dsec.get("signed") else "לא חתום")
        axfr_open = ((dns.get("axfr") or {}).get("open") or [])
        for s in ns.get("servers", []):
            ns_rows.append([url, s["name"], s["ip"], s["responds"], s["authoritative"], s.get("serial"), s["recursion"],
                            dnssec_text, bool(axfr_open) and s["ip"] in axfr_open])

        for ip, info in ips.items():
            idb = info.get("internetdb") or {}
            ab = info.get("abuseipdb") or {}
            ip_rows.append([url, ip, info.get("ptr"), f"AS{info['asn']}" if info.get("asn") else None, info.get("as_name"),
                            info.get("prefix"), info.get("country"), idb.get("ports"), info.get("risky_ports"),
                            idb.get("vulns"), ab.get("score")])

        for key, st in (r.get("sources") or {}).items():
            sources.append([url, key, st.get("status"), st.get("count"), st.get("error")])

    book.sheet("דומיינים", ["דומיין", "מצב", "בעיות", "אזהרות", "שם האתר", "סטטוס SSL", "תפוגת SSL", "ימים ל-SSL",
                            "מנפיק", "תפוגת רישום", "ימים לרישום", "בעלים", "רשם", "ספק DNS", "ספק דואר",
                            "בדיקה מהירה", "בדיקה מלאה", "הערת בדיקה"], summary)
    book.sheet("ממצאים", ["דומיין", "רמה", "רמה (עברית)", "קטגוריה", "ממצא", "פרטים", "המלצה"], findings, severity_col=1)
    book.sheet("רישום ובעלים", ["דומיין", "אזור", "בעלים", "ארגון", "דוא\"ל", "טלפון", "כתובת", "מדינה", "מוסתר",
                                "רשם", "אתר הרשם", "IANA", "Abuse", "נרשם", "עודכן", "תפוגה", "סטטוס", "שרתי שמות במרשם",
                                "DNSSEC", "מקור", "שגיאה"], reg_rows)
    book.sheet("אנשי קשר", ["דומיין", "תפקיד", "שם", "דוא\"ל", "טלפון", "כתובת"], contacts)
    book.sheet("שמות DNS", ["דומיין", "שם", "כתובות IP", "CNAME", "בעלי הרשת", "Proxy", "מקור"], hosts)
    book.sheet("רשומות DNS", ["דומיין", "שם", "סוג", "ערך", "TTL", "בעלי הרשת", "Proxy", "מקור"], records)
    book.sheet("שמות שאינם קיימים", ["דומיין", "שם", "סטטוס", "מקור"], stale)
    book.sheet("MX", ["דומיין", "עדיפות", "שרת", "כתובות", "PTR", "ספק", "CNAME", "באנר / שגיאה", "STARTTLS",
                      "תעודת SMTP", "תוקף תעודה"], mx_rows)
    book.sheet("SPF DMARC DKIM", ["דומיין", "ספקי דואר", "SPF", "all", "שאילתות SPF", "מספר רשומות SPF", "DMARC",
                                  "מדיניות", "rua", "DKIM", "MTA-STS", "TLS-RPT", "BIMI"], mail_rows)
    book.sheet("רשימות שחורות", ["דומיין", "כתובת / דומיין", "רשימה", "תוצאה", "קודים"], bl_rows)
    book.sheet("תעודות SSL", ["דומיין", "שם", "ראשי", "סטטוס", "בתוקף עד", "ימים", "מנפיק", "נושא", "SAN", "מפתח",
                              "חתימה", "פרוטוקול", "גרסאות TLS", "שגיאה"], tls_rows)
    book.sheet("אתר", ["דומיין", "שם", "HTTP→HTTPS", "קוד", "כתובת סופית", "כותרת", "שרת", "HSTS", "CSP", "X-Frame-Options", "שגיאה"], web_rows)
    book.sheet("שרתי שמות", ["דומיין", "שרת", "IP", "עונה", "מוסמך", "SOA serial", "רקורסיה פתוחה", "DNSSEC", "AXFR פתוח"], ns_rows)
    book.sheet("כתובות IP", ["דומיין", "IP", "PTR", "ASN", "בעלי הרשת", "טווח", "מדינה", "פורטים פתוחים", "פורטים רגישים",
                             "CVE", "AbuseIPDB %"], ip_rows)
    book.sheet("שינויים", ["דומיין", "מתי", "קטגוריה", "סוג", "נושא", "לפני", "אחרי", "חשיבות", "נשלחה התראה"],
               [[url, c.detected_at, CATEGORY_HE.get(c.category, c.category), KIND_HE.get(c.kind, c.kind), c.subject,
                 c.old_value, c.new_value, c.severity, c.notified] for c, url in changes])
    book.sheet("מקורות מידע", ["דומיין", "מקור", "סטטוס", "תוצאות", "שגיאה"], sources)
    return book.bytes()
