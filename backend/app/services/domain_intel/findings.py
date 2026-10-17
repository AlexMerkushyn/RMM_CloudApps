"""
Turns a scan report into findings (ok / info / warn / fail) with Hebrew text and advice.
The UI shows them on the overview tab and next to each section; the worst severity is the
domain's health.
"""
from datetime import datetime

from .common import Findings, utcnow

TLS_STATUS_HE = {
    "valid": "תקינה",
    "expired": "פג תוקף",
    "hostname_mismatch": "לא מתאימה לשם האתר",
    "self_signed": "חתומה עצמית (לא מאושרת)",
    "incomplete_chain": "שרשרת תעודות חסרה",
    "untrusted": "לא מאושרת",
    "not_yet_valid": "עדיין לא בתוקף",
    "old_protocol": "השרת תומך רק בפרוטוקול TLS ישן",
    "no_tls": "אין HTTPS",
    "unreachable": "השרת לא זמין בפורט 443",
}
TAKEOVER_SUFFIXES = (".azurewebsites.net", ".cloudapp.net", ".cloudapp.azure.com", ".trafficmanager.net",
                     ".blob.core.windows.net", ".herokuapp.com", ".github.io", ".s3.amazonaws.com",
                     ".elasticbeanstalk.com", ".wordpress.com", ".pantheonsite.io", ".zendesk.com",
                     ".shopify.com", ".netlify.app", ".vercel.app", ".azureedge.net")


def _days(dt_iso) -> int | None:
    if not dt_iso:
        return None
    dt = dt_iso if isinstance(dt_iso, datetime) else datetime.fromisoformat(str(dt_iso))
    return (dt - utcnow()).days


def _date(dt_iso) -> str:
    if not dt_iso:
        return "—"
    dt = dt_iso if isinstance(dt_iso, datetime) else datetime.fromisoformat(str(dt_iso))
    return dt.strftime("%d/%m/%Y")


def _registration(r: dict, f: Findings):
    reg = r.get("registration")
    if not reg:
        return
    if reg.get("error"):
        f.add("reg.unavailable", "warn" if "לא נמצא" in (reg.get("error") or "") else "info", "registration",
              "אין נתוני רישום ציבוריים לסיומת זו" if reg.get("unsupported") else "לא ניתן לקרוא נתוני רישום",
              reg.get("error") or "")
        return
    days = _days(reg.get("expires"))
    if days is None:
        if (reg.get("expires_raw") or "").upper() == "N/A":
            f.add("reg.no_expiry", "info", "registration", "במרשם אין תאריך תפוגה לדומיין",
                  "דומיין ותיק במרשם ISOC-IL ללא תאריך תוקף (validity: N/A).")
        else:
            f.add("reg.expiry_unknown", "info", "registration", "תאריך התפוגה של הדומיין לא ידוע")
    elif days < 0:
        f.add("reg.expired", "fail", "registration", f"רישום הדומיין פג לפני {-days} ימים",
              f"תאריך תפוגה: {_date(reg['expires'])}", "יש לחדש את הדומיין אצל הרשם מיד, לפני שישוחרר לרישום חוזר.")
    elif days <= 14:
        f.add("reg.expiring", "fail", "registration", f"רישום הדומיין יפוג בעוד {days} ימים",
              f"תאריך תפוגה: {_date(reg['expires'])}", "יש לחדש את הדומיין אצל הרשם.")
    elif days <= 30:
        f.add("reg.expiring", "warn", "registration", f"רישום הדומיין יפוג בעוד {days} ימים",
              f"תאריך תפוגה: {_date(reg['expires'])}", "יש לחדש את הדומיין אצל הרשם, או לוודא שהחידוש האוטומטי פעיל.")
    elif days <= 45:
        f.add("reg.expiring_soon", "warn", "registration", f"רישום הדומיין יפוג בעוד {days} ימים",
              f"תאריך תפוגה: {_date(reg['expires'])}", "מומלץ לחדש מראש או להפעיל חידוש אוטומטי.")
    else:
        f.add("reg.valid", "ok", "registration", f"הדומיין רשום ובתוקף עד {_date(reg['expires'])}")

    statuses = " ".join(reg.get("statuses") or []).lower()
    if statuses:
        if "transferprohibited" in statuses.replace(" ", "") or "transfer locked" in statuses:
            f.add("reg.locked", "ok", "registration", "הדומיין נעול להעברה")
        else:
            f.add("reg.unlocked", "warn", "registration", "הדומיין אינו נעול להעברה",
                  f"סטטוס: {', '.join(reg.get('statuses') or [])}",
                  "מומלץ להפעיל נעילת העברה (Transfer Lock) אצל הרשם, כדי למנוע חטיפה של הדומיין.")
    if any(s in statuses.replace(" ", "") for s in ("redemptionperiod", "pendingdelete", "clienthold", "serverhold")):
        f.add("reg.hold", "fail", "registration", "לדומיין סטטוס חסימה או מחיקה במרשם", ", ".join(reg.get("statuses") or []),
              "יש לבדוק מול הרשם בהקדם.")
    if reg.get("registrant_redacted"):
        f.add("reg.privacy", "info", "registration", "פרטי הבעלים מוסתרים (פרטיות / GDPR)")

    ns_reg = set(reg.get("nameservers") or [])
    ns_dns = set((r.get("nameservers") or {}).get("ns") or [])
    if ns_reg and ns_dns and ns_reg != ns_dns and not r.get("is_subdomain"):
        f.add("reg.ns_mismatch", "warn", "nameservers", "שרתי השמות במרשם שונים מאלה שב-DNS",
              f"במרשם: {', '.join(sorted(ns_reg))}; ב-DNS: {', '.join(sorted(ns_dns))}",
              "יש לעדכן את שרתי השמות אצל הרשם או באזור כך שיהיו זהים.")


def _nameservers(r: dict, f: Findings):
    ns = r.get("nameservers")
    if not ns:
        return
    names = ns.get("ns") or []
    if not names:
        f.add("ns.none", "fail", "nameservers", "לא נמצאו שרתי שמות לאזור", ns.get("error") or "")
        return
    if len(names) < 2:
        f.add("ns.single", "fail", "nameservers", "לאזור יש שרת שמות אחד בלבד", names[0],
              "נדרשים לפחות שני שרתי שמות ברשתות שונות.")
    servers = ns.get("servers") or []
    dead = [s for s in servers if not s["responds"]]
    lame = [s for s in servers if s["responds"] and not s["authoritative"]]
    if dead:
        alive = {s["name"] for s in servers if s["responds"]}
        dead_names = {s["name"] for s in dead} - alive
        partial = [s for s in dead if s["name"] in alive]
        if dead_names:
            f.add("ns.dead", "fail", "nameservers", f"{len(dead_names)} משרתי השמות לא עונים",
                  ", ".join(sorted(dead_names)), "יש להסיר את השרת מהאזור ומהמרשם או לתקן אותו.")
        if partial:
            f.add("ns.dead_address", "warn", "nameservers", "חלק מכתובות ה-IP של שרת שמות לא עונות",
                  ", ".join(f"{s['name']} ({s['ip']})" for s in partial),
                  "השרת זמין בכתובות אחרות, אך שאילתות לכתובת הזו נכשלות — יש לבדוק מול ספק ה-DNS.")
    if lame:
        f.add("ns.lame", "fail", "nameservers", "שרת שמות לא מוסמך לאזור (lame delegation)",
              ", ".join(f"{s['name']} ({s['ip']})" for s in lame), "השרת רשום כשרת שמות אך אינו מחזיק את האזור.")
    if not ns.get("consistent_serial"):
        f.add("ns.serial", "warn", "nameservers", "מספר הגרסה (SOA serial) שונה בין שרתי השמות",
              ", ".join(str(s) for s in ns.get("serials", [])), "ייתכן שהסנכרון בין השרתים לא עובד.")
    if any(s["recursion"] for s in servers):
        f.add("ns.recursion", "fail", "nameservers", "שרת שמות פתוח לשאילתות רקורסיביות",
              ", ".join(s["ip"] for s in servers if s["recursion"]),
              "שרת רקורסיבי פתוח מנוצל להתקפות הגברה (DDoS). יש לחסום רקורסיה לכתובות חיצוניות.")
    if servers and ns.get("subnets", 0) < 2:
        f.add("ns.diversity", "warn", "nameservers", "כל שרתי השמות באותה רשת", "",
              "מומלץ לפזר את שרתי השמות בין רשתות שונות לשרידות.")
    parent = ns.get("parent") or {}
    if parent.get("ns") and set(parent["ns"]) != set(names) and not r.get("is_subdomain"):
        f.add("ns.delegation", "warn", "nameservers", "ההאצלה באזור האב שונה משרתי השמות באזור",
              f"{parent['zone']}: {', '.join(parent['ns'])}")
    if not (dead or lame) and len(names) >= 2:
        f.add("ns.ok", "ok", "nameservers", f"{len(names)} שרתי שמות עונים ומוסמכים")
    d = ns.get("dnssec") or {}
    if d.get("signed") and d.get("ds") and d.get("valid") is False:
        f.add("dnssec.invalid", "fail", "nameservers", "DNSSEC מוגדר אך אינו תקין", d.get("error") or "רשומת DS לא תואמת למפתח",
              "חתימה שגויה גורמת לכשל רזולוציה אצל שרתים מאמתים. יש לתקן או להסיר את רשומת ה-DS.")
    elif d.get("signed") and not d.get("ds"):
        f.add("dnssec.no_ds", "warn", "nameservers", "האזור חתום אך אין רשומת DS אצל הרשם", "",
              "יש להוסיף את רשומת ה-DS אצל הרשם כדי ש-DNSSEC יופעל בפועל.")
    elif d.get("signed") and d.get("valid"):
        f.add("dnssec.ok", "ok", "nameservers", "DNSSEC פעיל ותקין (רשומת DS תואמת למפתח)")
    else:
        f.add("dnssec.off", "info", "nameservers", "DNSSEC לא מופעל", "", "מומלץ להפעיל DNSSEC (ב-Cloudflare — בלחיצה אחת).")


def _dns(r: dict, f: Findings):
    dns = r.get("dns") or {}
    apex = dns.get("apex") or {}
    domain = r["domain"]
    if not (apex.get("A", {}).get("values") or apex.get("AAAA", {}).get("values")):
        www = next((h for h in dns.get("hosts", []) if h["name"] == f"www.{domain}"), None)
        f.add("dns.apex_no_address", "info", "dns", "לשם הראשי אין כתובת IP (A/AAAA)",
              "הדומיין משמש כנראה לדואר בלבד." if not www else "האתר זמין דרך www.")
    if apex.get("A", {}).get("values") and not apex.get("AAAA", {}).get("values"):
        f.add("dns.no_ipv6", "info", "dns", "אין כתובת IPv6 (AAAA) לשם הראשי")
    if not apex.get("CAA", {}).get("values") and not r.get("is_subdomain"):
        f.add("dns.no_caa", "info", "dns", "אין רשומת CAA", "",
              "רשומת CAA מגבילה אילו רשויות יכולות להנפיק תעודות לדומיין.")
    if dns.get("wildcard"):
        f.add("dns.wildcard", "info", "dns", "מוגדרת רשומת Wildcard (*)", ", ".join(dns["wildcard"]))
    axfr = dns.get("axfr") or {}
    if axfr.get("open"):
        f.add("dns.axfr_open", "fail", "nameservers", "שרת שמות מאפשר העברת אזור (AXFR) לכל אחד",
              ", ".join(axfr["open"]), "כל רשומות האזור חשופות. יש להגביל AXFR לשרתים המשניים בלבד.")
    # a CNAME without an address: dangerous only when its target does not exist (NXDOMAIN — a takeover risk). A target
    # that exists without an address is normal for service names (_domainkey / _dmarc / _acme-challenge hold TXT) and only
    # information for others (reports before 2026-10-17 lack «target»: those were always the «exists» case)
    dangling, noaddr = [], []
    for h in dns.get("hosts", []):
        if h.get("cname") and not (h.get("a") or h.get("aaaa")):
            if h.get("target") == "nxdomain":
                dangling.append(h)
            elif not any(lbl.startswith("_") for lbl in h["name"].split(".")):
                noaddr.append(h)
    for h in noaddr:
        f.add("dns.cname_noaddr", "info", "dns", f"CNAME ליעד בלי כתובת IP: {h['name']}", f"{h['name']} → {h['cname'][-1]}",
              "היעד קיים אבל לא מחזיר כתובת. אם זה שם של אתר או שירות — הוא לא נגיש; אם זו רשומת אימות — זה תקין.")
    for h in dangling:
        target = h["cname"][-1]
        risky = target.endswith(TAKEOVER_SUFFIXES)
        f.add("dns.dangling_cname", "fail" if risky else "warn", "dns", f"CNAME מצביע ליעד שלא קיים: {h['name']}",
              f"{h['name']} → {target}",
              "סכנת השתלטות על תת-דומיין: יש למחוק את הרשומה או ליצור מחדש את המשאב." if risky
              else "יש למחוק את הרשומה אם השירות כבר לא בשימוש.")
    if dns.get("stale"):
        f.add("dns.stale", "info", "dns", f"{len(dns['stale'])} שמות שנראו בעבר אינם קיימים עוד",
              ", ".join(s["name"] for s in dns["stale"][:10]))
    n = len(dns.get("hosts", []))
    if n:
        f.add("dns.hosts", "ok", "dns", f"נמצאו {n} שמות פעילים באזור")


def _tls(r: dict, f: Findings):
    primary = r.get("primary_host")
    zone = r.get("zone") or r["domain"]
    external = {h["name"] for h in (r.get("dns") or {}).get("hosts", [])
                if h.get("cname") and not h["cname"][-1].endswith(zone)}
    for t in r.get("tls", []):
        host = t["host"]
        is_primary = host == primary
        status = t["status"]
        cert = t.get("cert") or {}
        if not is_primary and host in external and status in ("hostname_mismatch", "untrusted", "self_signed"):
            # a CNAME to a SaaS endpoint (autodiscover, enrollment, tracking...) serves the provider's certificate
            f.add("tls.external", "info", "web", f"{host}: שירות חיצוני עם תעודה של הספק",
                  f"מנפיק: {cert.get('issuer') or '—'}")
            continue
        if status == "unreachable":
            if is_primary:
                f.add("tls.unreachable", "warn", "web", f"{host}: האתר לא זמין בפורט 443", t.get("error") or "")
            continue
        if status == "no_tls":
            f.add("tls.none", "warn" if is_primary else "info", "web", f"{host}: אין HTTPS", t.get("error") or "")
            continue
        days = cert.get("days_left")
        if status != "valid":
            sev = "fail" if is_primary or status == "expired" else "warn"
            detail = f"מנפיק: {cert.get('issuer') or '—'}; בתוקף עד {_date(cert.get('not_after'))}"
            advice = "יש להתקין תעודה תקפה ומלאה (כולל תעודות ביניים) שמתאימה לשם."
            if status == "hostname_mismatch":
                names = cert.get("sans") or ([cert["subject"]] if cert.get("subject") else [])
                detail = (f"השם {host} לא מופיע בתעודה. התעודה (של {cert.get('subject') or '—'}) מכסה: "
                          f"{', '.join(names[:12])}{' ...' if len(names) > 12 else ''}. {detail}")
                advice = (f"השרת בכתובת {host} מחזיר תעודה של שם אחר, והדפדפן יציג אזהרה. יש להוסיף את {host} "
                          "לתעודה (בחידוש הבא) או להתקין עליו תעודה נפרדת (למשל Let's Encrypt), "
                          "או להפנות את השם לשרת אחר אם הוא לא אמור לשמש כאתר.")
            f.add(f"tls.{status}", sev, "web", f"{host}: תעודת SSL {TLS_STATUS_HE.get(status, status)}", detail, advice)
        elif days is not None and days <= 7:
            f.add("tls.expiring", "fail", "web", f"{host}: תעודת SSL תפוג בעוד {days} ימים",
                  f"מנפיק: {cert.get('issuer')}", "יש לחדש את התעודה. בתעודות Let's Encrypt — לבדוק את החידוש האוטומטי.")
        elif days is not None and days <= 21:
            f.add("tls.expiring", "warn", "web", f"{host}: תעודת SSL תפוג בעוד {days} ימים", f"מנפיק: {cert.get('issuer')}")
        elif is_primary:
            f.add("tls.ok", "ok", "web", f"{host}: תעודת SSL תקינה עד {_date(cert.get('not_after'))}", f"מנפיק: {cert.get('issuer')}")
        if cert.get("key", "").startswith("RSA") and (cert.get("key_bits") or 4096) < 2048:
            f.add("tls.weak_key", "warn", "web", f"{host}: מפתח RSA חלש ({cert['key_bits']} ביט)")
        if cert.get("signature_hash") in ("sha1", "md5"):
            f.add("tls.weak_sig", "warn", "web", f"{host}: חתימת התעודה ב-{cert['signature_hash'].upper()}")
        versions = t.get("versions") or {}
        old = [v for v in ("TLSv1.0", "TLSv1.1") if versions.get(v)]
        if old:
            f.add("tls.old_versions", "warn", "web", f"{host}: השרת מאפשר {', '.join(old)}", "",
                  "גרסאות TLS 1.0/1.1 מיושנות ולא בטוחות. יש לבטל אותן בשרת.")
        if versions and versions.get("TLSv1.3") is False:
            f.add("tls.no13", "info", "web", f"{host}: אין תמיכה ב-TLS 1.3")


def _web(r: dict, f: Findings):
    for w in r.get("web", []):
        host = w["host"]
        http = w.get("http") or {}
        https = w.get("https") or {}
        if http.get("status") and not http.get("redirects_to_https") and not https.get("error"):
            f.add("web.no_redirect", "warn", "web", f"{host}: HTTP לא מפנה ל-HTTPS", f"קוד {http['status']}",
                  "יש להגדיר הפניה קבועה (301) מ-HTTP ל-HTTPS.")
        if https.get("status"):
            if https["status"] >= 500:
                f.add("web.error", "warn", "web", f"{host}: האתר מחזיר שגיאה {https['status']}")
            if not (https.get("headers") or {}).get("strict-transport-security"):
                f.add("web.no_hsts", "info", "web", f"{host}: אין כותרת HSTS")


def _mail(r: dict, f: Findings):
    m = r.get("mail")
    if not m:
        return
    domain = r["domain"]
    mx = m.get("mx") or []
    spf = m.get("spf") or {}
    if m.get("null_mx"):
        f.add("mail.null_mx", "info", "mail", "הדומיין מוגדר כלא מקבל דואר (Null MX)")
    elif not mx:
        f.add("mail.no_mx", "info", "mail", "אין רשומות MX — הדומיין לא מקבל דואר")
        if not spf.get("record"):
            f.add("mail.no_spf_nomail", "info", "mail", "אין SPF לדומיין שלא שולח דואר", "",
                  "מומלץ להגדיר 'v=spf1 -all' ו-DMARC p=reject כדי שלא יזייפו את הדומיין.")
    else:
        bad = [x for x in mx if not x.get("addresses")]
        if bad:
            f.add("mail.mx_unresolved", "fail", "mail", "שרת MX שלא קיים ב-DNS", ", ".join(x["host"] for x in bad),
                  "דואר שיישלח לשרת הזה ייכשל. יש לתקן או להסיר את הרשומה.")
        cn = [x for x in mx if x.get("is_cname")]
        if cn:
            f.add("mail.mx_cname", "warn", "mail", "רשומת MX מצביעה על CNAME", ", ".join(x["host"] for x in cn),
                  "לפי RFC 2181 MX חייב להצביע על שם עם רשומת A.")
        if not bad:
            prov = ", ".join(m.get("providers") or []) or "שרת עצמאי"
            f.add("mail.mx_ok", "ok", "mail", f"{len(mx)} שרתי MX תקינים ({prov})")
        for x in mx:
            if x.get("provider"):
                continue
            for ip, p in (x.get("ptr") or {}).items():
                if not p.get("name"):
                    f.add("mail.no_ptr", "warn", "mail", f"לשרת הדואר {x['host']} אין רשומת PTR", ip,
                          "יש לבקש מספק האינטרנט רשומת PTR שמתאימה לשם השרת.")
                elif not p.get("fcrdns"):
                    f.add("mail.ptr_mismatch", "info", "mail", f"PTR של {x['host']} לא מצביע בחזרה לכתובת", f"{ip} → {p['name']}")
        if (r.get("sources") or {}).get("smtp", {}).get("status") == "blocked":
            f.add("mail.smtp_not_checked", "info", "mail", "שרתי הדואר לא נבדקו בפורט 25",
                  "יציאה בפורט 25 חסומה בשרת הפורטל (אצל ספק האינטרנט של השרת) — זו לא בעיה של הדומיין.",
                  "כדי לבדוק גם את שרתי הדואר: לפתוח יציאה בפורט 25 בשרת הפורטל.")
        probes = m.get("smtp") or []
        answering = [p for p in probes if not p.get("error")]
        for s in probes:
            if s.get("error") and answering:     # another MX takes the mail: a backup that is closed to us
                f.add("mail.smtp_backup_unreachable", "warn", "mail", f"שרת דואר משני {s['host']} לא עונה בפורט 25", s["error"],
                      f"הדואר מתקבל דרך {answering[0]['host']}. אם השרת הזה מקבל דואר רק משירות הסינון — זה תקין; אחרת כדאי להסיר אותו מה-MX.")
            elif s.get("error"):
                f.add("mail.smtp_unreachable", "warn", "mail", f"שרת הדואר {s['host']} לא עונה בפורט 25", s["error"],
                      "אף שרת דואר של הדומיין לא ענה — ייתכן שדואר נכנס לא מגיע. לבדוק את השרת ואת הפיירוול שלפניו.")
            elif not s.get("starttls"):
                f.add("mail.no_starttls", "warn", "mail", f"שרת הדואר {s['host']} לא תומך ב-STARTTLS", "",
                      "דואר אל השרת עובר ללא הצפנה.")
            elif (s.get("tls") or {}).get("status") not in (None, "valid"):
                st = s["tls"]["status"]
                f.add("mail.smtp_cert", "info", "mail", f"{s['host']}: תעודת STARTTLS {TLS_STATUS_HE.get(st, st)}")

    recs = spf.get("records") or []
    if len(recs) > 1:
        f.add("mail.spf_multiple", "fail", "mail", "יותר מרשומת SPF אחת", " | ".join(recs),
              "מותרת רשומת SPF אחת בלבד — יש לאחד אותן. כרגע SPF לא תקף (permerror).")
    elif not recs and mx:
        f.add("mail.spf_missing", "warn", "mail", "אין רשומת SPF", "",
              "יש להגדיר SPF עם כל השרתים ששולחים דואר בשם הדומיין.")
    elif recs:
        allq = spf.get("all")
        if spf.get("lookups", 0) > 10:
            f.add("mail.spf_lookups", "fail", "mail", f"SPF חורג ממגבלת 10 שאילתות DNS ({spf['lookups']})", spf["record"],
                  "SPF לא תקף (permerror). יש לצמצם include או לשטח את הרשומה.")
        if allq == "+all":
            f.add("mail.spf_all_pass", "fail", "mail", "SPF מסתיים ב-+all — כל שרת רשאי לשלוח בשם הדומיין", spf["record"])
        elif allq == "?all" or allq is None:
            f.add("mail.spf_neutral", "warn", "mail", "SPF לא חוסם שולחים אחרים (?all או בלי all)", spf["record"],
                  "מומלץ לסיים ב-~all או -all.")
        else:
            f.add("mail.spf_ok", "ok", "mail", f"SPF מוגדר ({allq}, {spf.get('lookups', 0)} שאילתות)", spf["record"])
        for e in spf.get("errors", []):
            f.add("mail.spf_error", "warn", "mail", "בעיה ב-SPF", e)

    dmarc = m.get("dmarc") or {}
    if dmarc.get("count", 0) > 1:
        f.add("mail.dmarc_multiple", "fail", "mail", "יותר מרשומת DMARC אחת")
    elif not dmarc.get("record"):
        f.add("mail.dmarc_missing", "warn", "mail", "אין רשומת DMARC", "",
              "מומלץ להתחיל ב-'v=DMARC1; p=none; rua=mailto:...' ולהחמיר בהדרגה ל-quarantine/reject.")
    else:
        p = (dmarc.get("tags") or {}).get("p", "").lower()
        if p == "none":
            f.add("mail.dmarc_none", "warn", "mail", "DMARC במצב ניטור בלבד (p=none)", dmarc["record"],
                  "הודעות מזויפות לא נחסמות. אחרי בדיקת הדוחות — לעבור ל-quarantine או reject.")
        elif p in ("quarantine", "reject"):
            f.add("mail.dmarc_ok", "ok", "mail", f"DMARC מוגדר (p={p})", dmarc["record"])
        else:
            f.add("mail.dmarc_invalid", "fail", "mail", "רשומת DMARC לא תקינה", dmarc["record"])
        if not (dmarc.get("tags") or {}).get("rua"):
            f.add("mail.dmarc_no_rua", "info", "mail", "ב-DMARC אין כתובת לדוחות (rua)")
    if mx and not m.get("null_mx"):
        if m.get("dkim"):
            revoked = [d["selector"] for d in m["dkim"] if d.get("revoked")]
            f.add("mail.dkim_ok", "ok", "mail", f"נמצאו מפתחות DKIM: {', '.join(d['selector'] for d in m['dkim'])}")
            weak = [d["selector"] for d in m["dkim"] if d.get("key_bits") and d["key_bits"] < 1024]
            if weak:
                f.add("mail.dkim_weak", "warn", "mail", f"מפתח DKIM חלש: {', '.join(weak)}")
            if revoked:
                f.add("mail.dkim_revoked", "info", "mail", f"מפתח DKIM מבוטל: {', '.join(revoked)}")
        else:
            f.add("mail.dkim_unknown", "info", "mail", "לא נמצא DKIM בסלקטורים הנפוצים",
                  "ייתכן שמוגדר סלקטור בשם אחר.", "ב-Microsoft 365 יש להפעיל DKIM בפורטל (selector1/selector2).")
        if not (m.get("mta_sts") or {}).get("record"):
            f.add("mail.no_mta_sts", "info", "mail", "אין MTA-STS")
        elif (m.get("mta_sts") or {}).get("error"):
            f.add("mail.mta_sts_error", "warn", "mail", "MTA-STS מוגדר אך קובץ המדיניות לא נגיש", m["mta_sts"]["error"])
        if not m.get("tls_rpt"):
            f.add("mail.no_tlsrpt", "info", "mail", "אין TLS-RPT (דוחות על כשלי הצפנה בדואר)")

    bl = m.get("blacklists") or {}
    for ip, rows in (bl.get("ips") or {}).items():
        listed = [x["list"] for x in rows if x.get("listed")]
        if listed:
            f.add("mail.blacklisted", "fail", "security", f"כתובת שרת הדואר {ip} ברשימה שחורה", ", ".join(listed),
                  "דואר מהשרת עלול להיחסם. יש לברר את הסיבה ולבקש הסרה מהרשימה.")
    listed_domain = [x["list"] for x in bl.get("domain") or [] if x.get("listed")]
    if listed_domain:
        f.add("domain.blacklisted", "fail", "security", f"הדומיין {domain} ברשימה שחורה", ", ".join(listed_domain))
    elif bl.get("ips") or bl.get("domain"):
        if not any(x.get("listed") for rows in (bl.get("ips") or {}).values() for x in rows):
            f.add("mail.blacklist_ok", "ok", "security", "הדומיין ושרתי הדואר לא נמצאו ברשימות שחורות")


def _external_ips(r: dict) -> set[str]:
    """Addresses of third-party services (CNAME outside the zone, MX of a known provider): not the customer's servers."""
    zone = r.get("zone") or r["domain"]
    ips = set()
    for h in (r.get("dns") or {}).get("hosts", []):
        if h.get("cname") and not h["cname"][-1].endswith(zone):
            ips |= set(h.get("a", []) + h.get("aaaa", []))
    for m in (r.get("mail") or {}).get("mx") or []:
        if m.get("provider") or not (m.get("host") or "").endswith(zone):
            ips |= set(m.get("addresses") or [])
    own = {ip for h in (r.get("dns") or {}).get("hosts", []) if not h.get("cname") for ip in h.get("a", []) + h.get("aaaa", [])}
    return ips - own


def _security(r: dict, f: Findings):
    external = _external_ips(r)
    for ip, info in (r.get("ips") or {}).items():
        ext = ip in external
        note = " — כתובת של שירות חיצוני" if ext else ""
        if info.get("risky_ports"):
            f.add("sec.risky_ports", "info" if ext else "warn", "security", f"{ip}: פורטים רגישים חשופים לאינטרנט{note}",
                  ", ".join(info["risky_ports"]) + " (לפי Shodan)",
                  "" if ext else "מומלץ לסגור או להגביל גישה ב-Firewall / VPN.")
        vulns = (info.get("internetdb") or {}).get("vulns") or []
        if vulns:
            f.add("sec.vulns", "info" if ext else "warn", "security", f"{ip}: {len(vulns)} פגיעויות ידועות (CVE) לפי Shodan{note}",
                  ", ".join(vulns[:10]), "" if ext else "יש לעדכן את השירותים החשופים בכתובת זו.")
        ab = info.get("abuseipdb") or {}
        if (ab.get("score") or 0) >= 50:
            f.add("sec.abuseipdb", "warn", "security", f"{ip}: דירוג שימוש לרעה {ab['score']}% ב-AbuseIPDB",
                  f"{ab.get('reports')} דיווחים")
    rep = r.get("reputation") or {}
    vt = rep.get("virustotal") or {}
    stats = vt.get("stats") or {}
    if stats.get("malicious"):
        f.add("sec.vt_malicious", "fail", "security", f"VirusTotal: {stats['malicious']} מנועים מסמנים את הדומיין כזדוני",
              ", ".join(vt.get("flagged_by", [])[:10]))
    elif stats.get("suspicious"):
        f.add("sec.vt_suspicious", "warn", "security", f"VirusTotal: {stats['suspicious']} מנועים מסמנים את הדומיין כחשוד")
    elif vt.get("found"):
        f.add("sec.vt_ok", "ok", "security", "VirusTotal: הדומיין לא מסומן כזדוני")
    sb = rep.get("safebrowsing")
    if sb is not None:
        if sb.get("matches"):
            f.add("sec.safebrowsing", "fail", "security", "Google Safe Browsing מסמן את האתר כמסוכן",
                  ", ".join(f"{m['type']}: {m['url']}" for m in sb["matches"]))
        else:
            f.add("sec.safebrowsing_ok", "ok", "security", "Google Safe Browsing: האתר נקי")


def build_findings(report: dict) -> Findings:
    f = Findings()
    for part in (_registration, _nameservers, _dns, _tls, _web, _mail, _security):
        try:
            part(report, f)
        except Exception as e:  # a bug in one rule must not lose the whole report
            f.add(f"internal.{part.__name__}", "info", "overview", "שגיאה פנימית בניתוח", str(e)[:200])
    for stage, err in (report.get("errors") or {}).items():
        f.add(f"scan.{stage}", "info", "overview", f"שלב הבדיקה '{stage}' לא הושלם", err)
    return f
