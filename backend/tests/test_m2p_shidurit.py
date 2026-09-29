"""v6: שידורית call-center form, client lookup by phone, [Shidurit] prefix."""
from pathlib import Path

from imap_tools import MailMessage

from app.models.mail2priority import Mail2PriorityEmail as ProcessedEmail
from app.services.mail2priority.form_parser import SOURCE_SHIDURIT, form_ticket_body, parse_form
from app.services.mail2priority.mail_worker import OK, MessageProcessor
from app.services.mail2priority.priority_client import Contact, PriorityAPIClient, PriorityError, phone_keys
from tests.test_m2p_worker import FakeClient, FakeMailbox, db  # noqa: F401

EML = (Path(__file__).parent / "fixtures" / "mail2priority" / "shidurit_form.eml").read_bytes()
SUBJECT = "FW: הודעות משידורית"   # sample forwarded by a user; the original comes from message@shidurit.com

ISRAEL = Contact(501, "ישראל ישראלי", "israel@example.org", "10777", "חברה לדוגמה בע\"מ", "050-123 4567")
OFFICE = Contact(502, "מזכירות", "office@example.org", "10777", "חברה לדוגמה בע\"מ", "050-1234567")
OTHER = Contact(900, "Someone", "x@other.co.il", "10999", "Other", "0501234567")


def shid_msg(uid="60"):
    msg = MailMessage.from_bytes(EML)
    msg.__dict__["uid"] = uid
    return msg


def run(db, client):
    mb = FakeMailbox()
    outcome = MessageProcessor(mb, client, db, "INBOX", []).process(shid_msg())
    return outcome, mb, db.query(ProcessedEmail).one()


# ─── Phone normalization ──────────────────────────────────────────────────────
def test_phone_keys_normalization():
    same = ["050-1234567", "0501234567", "050 123 4567", "+972-50-123-4567", "972501234567", "(050) 123-4567"]
    assert all(phone_keys(p) == {"0501234567"} for p in same)
    assert phone_keys("02-1234567/1234568") == {"021234567", "021234568"}
    assert phone_keys("03-7654321- 123") >= {"037654321"}
    assert phone_keys("389") == set() and phone_keys(None) == set()


# ─── Form parsing ─────────────────────────────────────────────────────────────
def test_parse_real_shidurit_form():
    msg = shid_msg()
    sub = parse_form(msg.html, msg.text, msg.reply_to, msg.from_)
    assert sub.source == SOURCE_SHIDURIT
    assert sub.email == "logistics@example.org"
    assert (sub.name, sub.company) == ("ישראל", "חברה לדוגמה בע\"מ")
    assert sub.phones == ["050-1234567", "0501234567"]
    assert sub.description == "קריאה פתוחה להתקנה לסגור"
    body = form_ticket_body(sub)
    assert "הערות: שיחה מזוהה - 0501234567" in body
    assert "מספר פנייה: 1993" in body and "נציג: נועה כהן 389" in body
    assert "אנחנו מטפלים בפנייתך" not in body


# ─── Client lookup ────────────────────────────────────────────────────────────
def test_email_not_found_falls_back_to_phone(db):
    client = FakeClient([ISRAEL, OFFICE])
    outcome, mb, rec = run(db, client)
    assert outcome == OK
    p = client.created[0]
    # Two customer contacts share this phone; the one whose name matches "שם המתקשר" is chosen
    assert p.contact.name == "ישראל ישראלי" and p.contact.custname == "10777"
    assert p.subject == "קריאה פתוחה להתקנה לסגור"
    assert mb.appended[0][0] == "[SC26000100] " + SUBJECT and mb.appended[0][1] == "Priority"
    assert rec.form_source == "shidurit" and rec.action == "ticket_created"


def test_email_found_is_used_first(db):
    by_email = Contact(503, "לוגיסטיקה", "LOGISTICS@example.org", "10777", "", "02-0000000")
    client = FakeClient([by_email, OTHER])   # OTHER matches by phone only
    run(db, client)
    assert client.created[0].contact.name == "לוגיסטיקה"


def test_email_many_companies_narrowed_by_phone(db):
    a = Contact(1, "A", "logistics@example.org", "10777", "", "0501234567")
    b = Contact(2, "B", "logistics@example.org", "10888", "", "03-1111111")
    client = FakeClient([a, b])
    outcome, _, rec = run(db, client)
    assert outcome == OK and client.created[0].contact.custname == "10777"


def test_nothing_found_marks_shidurit(db):
    outcome, mb, rec = run(db, FakeClient([]))
    assert outcome == OK and mb.appended[0][0] == "[Shidurit] " + SUBJECT
    assert mb.appended[0][1] == "INBOX" and rec.action == "no_client"


def test_phone_many_companies_marks_shidurit(db):
    outcome, mb, rec = run(db, FakeClient([ISRAEL, OTHER]))
    assert mb.appended[0][0] == "[Shidurit] " + SUBJECT and rec.action == "many_companies"


def test_priority_error_marks_shidurit(db):
    client = FakeClient([ISRAEL])
    client.create_ticket = lambda payload: (_ for _ in ()).throw(PriorityError("HTTP 400: bad", status=400))
    _, mb, rec = run(db, client)
    assert mb.appended[0][0] == "[Shidurit] " + SUBJECT and rec.action == "error"


def test_retry_strips_shidurit_prefix(db):
    msg = MailMessage.from_bytes(EML.replace(b"Subject: [No client] FW:", b"Subject: [Shidurit] FW:"))
    msg.__dict__["uid"] = "61"
    mb = FakeMailbox()
    MessageProcessor(mb, FakeClient([ISRAEL]), db, "INBOX", []).process(msg)
    assert mb.appended[0][0] == "[SC26000100] " + SUBJECT


# ─── PHONEBOOK cache: paged loading ──────────────────────────────────────────
def test_phonebook_loaded_page_by_page(monkeypatch):
    client = PriorityAPIClient("http://x", "u", "p", is_mock=False)
    rows = [{"PHONE": i, "NAME": f"n{i}", "EMAIL": f"u{i}@x.com", "PHONENUM": f"050-000{i:04d}",
             "CUSTNAME": "C1"} for i in range(2500)]
    calls = []

    customers = [{"CUSTNAME": "C1", "STATDES": "פעיל"}, {"CUSTNAME": "T9", "STATDES": "זמני"},
                 {"CUSTNAME": "X1", "STATDES": "לא פעיל", "INACTIVEFLAG": "Y"}]

    def fake_request(method, path, params=None, **kw):
        if path == "CUSTOMERS":
            return {"value": customers[params["$skip"]:params["$skip"] + params["$top"]]}
        calls.append(params["$skip"])
        return {"value": rows[params["$skip"]:params["$skip"] + params["$top"]]}

    monkeypatch.setattr(client, "_request", fake_request)
    entry = client._load_phonebook()
    assert calls == [0, 1000, 2000]
    assert len(entry["by_email"]) == 2500 and "0500002499" in entry["by_phone"]
    assert entry["blocked"] == {"T9": "זמני", "X1": "לא פעיל"}
    client.close()


def test_blocked_customers_excluded_from_matches(monkeypatch):
    """A temporary customer (like T01816 on test) is excluded from matches; the ticket opens at the other one."""
    from app.services.mail2priority import priority_client as pc
    client = PriorityAPIClient("http://blocked-test", "u", "p", is_mock=False)
    rows = [
        {"PHONE": 1, "NAME": "אבי", "EMAIL": "avi@example.net", "CUSTNAME": "11590", "CUSTDES": "דוגמה נט"},
        {"PHONE": 2, "NAME": "אבי", "EMAIL": "avi@example.net", "CUSTNAME": "T01816", "CUSTDES": "Example Net"},
    ]
    monkeypatch.setitem(pc._phonebook_cache, "http://blocked-test", {
        "loaded_at": pc.time.monotonic(), "by_email": {"avi@example.net": rows}, "by_phone": {},
        "blocked": {"T01816": "זמני"},
    })
    monkeypatch.setattr(client, "_request", lambda *a, **kw: {"value": []})
    found = client.find_contacts("avi@example.net")
    assert [c.custname for c in found] == ["11590"]
    assert client.last_excluded == [("T01816", "זמני")]

    # If the only match is a temporary customer: empty list and a clear reason
    monkeypatch.setitem(pc._phonebook_cache["http://blocked-test"], "by_email", {"avi@example.net": rows[1:]})
    assert client.find_contacts("avi@example.net") == []
    assert client.last_excluded == [("T01816", "זמני")]
    client.close()
