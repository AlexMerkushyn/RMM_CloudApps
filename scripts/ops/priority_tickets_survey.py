#!/usr/bin/env python3
"""
priority_tickets_survey.py — stage 0.3 of «קריאות שירות» (docs/service_calls/CONCEPT.md §17): how the tickets of the
portal's Priority company really look, before the module is built. READ-ONLY.

* Only GET requests (the client refuses anything else) through the portal's own shared Priority connection
  (m2p_settings — «ניהול» → «מודולים ואינטגרציות» → «חיבור ל-Priority»); every call is counted as op `svc_survey`
  in the portal's «קריאות ל-Priority» card. About 15–25 calls (the paging of the active list adds one per 1000 tickets).
* Prints ONLY aggregates: counts, distributions, field names, technician logins and masked text shapes. Never a
  customer name / number, a contact, a phone, an e-mail or ticket text. Ticket text is reduced to its «shape»:
  every Hebrew letter → א, Latin letter → a, digit → 9, so header formats can be compared and nothing can be read.
* Does not write files except the JSON report given by --out (the same aggregates as on screen).

Run on the portal server as the application user, from the backend directory:
    cd <app>/backend && set -a && . ./.env && set +a && PYTHONPATH=. venv/bin/python ../scripts/ops/priority_tickets_survey.py --out /tmp/survey.json
Options: --days N (history window for created / closed, default 60), --sample N (tickets whose text shape is read, default 25).
"""
import argparse
import collections
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, ".")

from app.services.mail2priority.priority_client import PriorityAPIClient, PriorityError  # noqa: E402
from app.services.priority_sync.port import count  # noqa: E402

OP = "svc_survey"
CALLS = 0
TICKET_FIELDS = ("DOCNO,TYPE,CALLSTATUSCODE,STATUSDATE,STARTDATE,TECHNICIANLOGIN,TECHNICIANLOGIN2,TECHNICIANLOGIN3,PRIORITY,"
                 "CONTNUM,SLAFLAG,RESPONSETIME,CALLTYPECODE,SERVTCODE,ZONECODE,REQEDATE,CUSTNAME,SUSERLOGIN,BRANCHNAME")


def client() -> PriorityAPIClient:
    import asyncio
    from app.db.session import AsyncSessionLocal
    from app.services.mail2priority.settings_store import get_settings, snapshot_of

    async def load():
        async with AsyncSessionLocal() as db:
            return snapshot_of(await get_settings(db))
    s = asyncio.run(load())
    if s.get("is_mock_mode") or not s.get("priority_base_url"):
        sys.exit("The Priority connection is in MOCK mode or not set — nothing to survey.")
    c = PriorityAPIClient(s["priority_base_url"], s.get("priority_api_user") or "", s.get("priority_api_pass") or "", is_mock=False)
    orig = c._request

    def get_only(method, path, **kw):
        global CALLS
        if method != "GET":
            raise RuntimeError("read-only survey: only GET is allowed")
        CALLS += 1
        count(OP)
        return orig(method, path, **{**kw, "retries": 2})
    c._request = get_only
    return c


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def paged(c, entity, params, limit_pages=20):
    rows, skip = [], 0
    for _ in range(limit_pages):
        r = c._request("GET", entity, params={**params, "$top": "1000", "$skip": str(skip)})
        rows += r.get("value", [])
        if len(r.get("value", [])) < 1000:
            break
        skip += 1000
    return rows


def shape(text: str) -> str:
    text = re.sub(r"[֐-׿]", "א", text)
    text = re.sub(r"[A-Za-z]", "a", text)
    text = re.sub(r"\d", "9", text)
    text = re.sub(r"א{2,}", "אא", text)
    text = re.sub(r"a{2,}", "aa", text)
    return re.sub(r"\s+", " ", text).strip()


def header_shapes(html: str) -> list[str]:
    """Short text lines that carry a date / time — the entry headers of the body, masked."""
    plain = re.sub(r"<(br|/p|/div|/tr|/h\d)[^>]*>", "\n", html or "", flags=re.I)
    plain = re.sub(r"<[^>]+>", "", plain)
    plain = re.sub(r"&nbsp;|&#160;", " ", plain)
    out = []
    for line in plain.splitlines():
        line = line.strip()
        if 4 <= len(line) <= 120 and re.search(r"\d{1,2}[/.:-]\d{1,2}", line):
            out.append(shape(line))
    return out


def age_bucket(days: float) -> str:
    for lim, name in ((1, "<1d"), (3, "1-3d"), (7, "3-7d"), (30, "7-30d"), (90, "30-90d"), (365, "90d-1y")):
        if days < lim:
            return name
    return ">1y"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--sample", type=int, default=25)
    ap.add_argument("--out")
    a = ap.parse_args()
    c = client()
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=a.days)
    rep: dict = {"generated_at": iso(now), "window_days": a.days}
    t0 = time.time()

    # 1. statuses
    st = c._request("GET", "CALLSTATUSES", params={"$select": "CODE,INITSTATFLAG,ACTIVEFLAG,FINAL,CANCEL,CALLSTATUS"})
    rep["statuses"] = st.get("value", [])

    # 2. the active tickets
    act = paged(c, "DOCUMENTS_Q", {"$select": TICKET_FIELDS, "$filter": "ACTIVEFLAG eq 'Y'", "$orderby": "DOC"})

    def dist(rows, key):
        return dict(collections.Counter((r.get(key) or "—") for r in rows).most_common())

    def age(r, key):
        try:
            return (now - datetime.fromisoformat(r[key])).total_seconds() / 86400
        except Exception:
            return 1e9
    rep["active"] = {
        "total": len(act),
        "by_status": dist(act, "CALLSTATUSCODE"),
        "by_start_year": dict(sorted(collections.Counter((r.get("STARTDATE") or "?")[:4] for r in act).items())),
        "by_age_since_last_status": dict(collections.Counter(age_bucket(age(r, "STATUSDATE")) for r in act)),
        "technician_logins": dist(act, "TECHNICIANLOGIN"),
        "with_second_technician": sum(1 for r in act if r.get("TECHNICIANLOGIN2")),
        "opened_by_logins": dist(act, "SUSERLOGIN"),
        "priority_values": dist(act, "PRIORITY"),
        "distinct_customers": len({r.get("CUSTNAME") for r in act}),
        "filled": {k: sum(1 for r in act if r.get(k) not in (None, "", 0, "000:00"))
                   for k in ("CONTNUM", "SLAFLAG", "RESPONSETIME", "CALLTYPECODE", "SERVTCODE", "ZONECODE", "REQEDATE", "BRANCHNAME")},
        "call_types": dist(act, "CALLTYPECODE"),
        "service_types": dist(act, "SERVTCODE"),
    }

    # 3. created in the window: per day, weekday, hour (Israel time as Priority gives it)
    created = paged(c, "DOCUMENTS_Q", {"$select": "DOCNO,TYPE,STARTDATE,CALLSTATUSCODE,ACTIVEFLAG,SUSERLOGIN", "$filter": f"STARTDATE ge {iso(since)}", "$orderby": "DOC"})
    per_day = collections.Counter((r.get("STARTDATE") or "")[:10] for r in created)
    wd = collections.Counter()
    hr = collections.Counter()
    for r in created:
        try:
            d = datetime.fromisoformat(r["STARTDATE"])
            wd[d.strftime("%a")] += 1
            hr[d.hour] += 1
        except Exception:
            pass
    rep["created"] = {"total": len(created), "per_day_avg": round(len(created) / max(a.days, 1), 1),
                      "per_day_max": max(per_day.values()) if per_day else 0, "by_weekday": dict(wd), "by_hour": dict(sorted(hr.items())),
                      "still_active": sum(1 for r in created if r.get("ACTIVEFLAG") == "Y"), "status_now": dist(created, "CALLSTATUSCODE"),
                      "opened_by_logins": dist(created, "SUSERLOGIN")}

    # 4. closed / finished in the window: the statuses that are not active (their ACTIVEFLAG is null, not 'N' — the production
    #    survey of 2026-11-20 got 0 with «ACTIVEFLAG eq 'N'»)
    done = [s["CODE"] for s in rep["statuses"] if s.get("ACTIVEFLAG") != "Y" and s.get("CODE")]
    by_status = " or ".join("CALLSTATUSCODE eq '" + code.replace("'", "''") + "'" for code in done) or "CALLSTATUSCODE eq ''"
    closed = paged(c, "DOCUMENTS_Q", {"$select": "DOCNO,TYPE,CALLSTATUSCODE,STATUSDATE,STARTDATE", "$filter": f"({by_status}) and STATUSDATE ge {iso(since)}", "$orderby": "DOC"})
    durations = sorted((datetime.fromisoformat(r["STATUSDATE"]) - datetime.fromisoformat(r["STARTDATE"])).total_seconds() / 3600
                       for r in closed if r.get("STATUSDATE") and r.get("STARTDATE"))
    rep["closed"] = {"total": len(closed), "by_status": dist(closed, "CALLSTATUSCODE"),
                     "hours_start_to_last_status_median": round(durations[len(durations) // 2], 1) if durations else None}

    # 5. text shape of the newest tickets (one call, the text subform only)
    sample = c._request("GET", "DOCUMENTS_Q", params={"$select": "DOCNO,TYPE,STARTDATE", "$orderby": "DOC desc", "$top": str(a.sample),
                                                       "$expand": "DOCTEXT_Q_2_SUBFORM"}).get("value", [])
    shapes = collections.Counter()
    sizes, entries = [], []
    for r in sample:
        html = (r.get("DOCTEXT_Q_2_SUBFORM") or {}).get("TEXT") or ""
        sizes.append(len(html))
        hs = header_shapes(html)
        entries.append(len(hs))
        shapes.update(hs)
    rep["text"] = {"sampled": len(sample), "chars_avg": int(sum(sizes) / max(len(sizes), 1)), "chars_max": max(sizes or [0]),
                   "header_lines_per_ticket": entries, "header_shapes_top": shapes.most_common(25)}

    # 6. internal dialog in use? (newest tickets)
    idl = c._request("GET", "DOCUMENTS_Q", params={"$select": "DOCNO,TYPE", "$orderby": "DOC desc", "$top": str(a.sample),
                                                    "$expand": "INTERNALDIALOGTEXT_SUBFORM"}).get("value", [])
    rep["internal_dialog"] = {"sampled": len(idl), "with_text": sum(1 for r in idl if ((r.get("INTERNALDIALOGTEXT_SUBFORM") or {}).get("TEXT") or "").strip())}

    # 7. the change log and «last changed» of the newest tickets: which fields are logged, does anything mark a text append
    cl = c._request("GET", "DOCUMENTS_Q", params={"$select": "DOCNO,TYPE,STARTDATE,STATUSDATE", "$orderby": "DOC desc", "$top": str(a.sample),
                                                   "$expand": "DOCQ_CHANGES_LOG_SUBFORM"}).get("value", [])
    fields = collections.Counter()
    for r in cl:
        for e in r.get("DOCQ_CHANGES_LOG_SUBFORM") or []:
            fields[e.get("FIELD") or e.get("TITLE") or "?"] += 1
    rep["changes_log"] = {"sampled": len(cl), "tickets_with_entries": sum(1 for r in cl if r.get("DOCQ_CHANGES_LOG_SUBFORM")), "fields": dict(fields.most_common(30))}
    la = c._request("GET", "DOCUMENTS_Q", params={"$select": "DOCNO,TYPE,STARTDATE", "$orderby": "DOC desc", "$top": str(a.sample),
                                                   "$expand": "DOCUMENTS_Q_A_SUBFORM"}).get("value", [])
    rep["last_changed_subform"] = {"sampled": len(la), "udate_differs_from_start": sum(
        1 for r in la if (r.get("DOCUMENTS_Q_A_SUBFORM") or {}).get("UDATE") not in (None, r.get("STARTDATE")))}

    # 8. are contracts / hours reported in Priority at all?
    try:
        sc = paged(c, "SERVCONT", {"$select": "DOC,SERVTCODE"}, limit_pages=5)
        rep["service_contracts"] = {"count": len(sc), "by_service_type": dist(sc, "SERVTCODE")}
    except PriorityError as e:
        rep["service_contracts"] = {"error": str(e)[:200]}
    try:
        wk = paged(c, "SERVCALLSWORK_Q", {"$select": "DOC,KLINE,TYPE,CURDATE,TECHNICIANNAME", "$filter": f"CURDATE ge {iso(since)}"}, limit_pages=5)
        rep["work_reports"] = {"rows_in_window": len(wk), "technicians": dist(wk, "TECHNICIANNAME")}
    except PriorityError as e:
        rep["work_reports"] = {"error": str(e)[:200]}

    rep["calls"] = CALLS
    rep["seconds"] = round(time.time() - t0, 1)
    out = json.dumps(rep, ensure_ascii=False, indent=1, default=str)
    print(out)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(out)


if __name__ == "__main__":
    main()
