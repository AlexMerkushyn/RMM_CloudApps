"""v5: scanning all emails since the cutoff date (by UID) and web form emails."""
from datetime import date
from pathlib import Path

from imap_tools import MailMessage

from app.models.mail2priority import Mail2PriorityEmail as ProcessedEmail
from app.services.mail2priority.form_parser import form_ticket_body, parse_form
from app.services.mail2priority.body_extractor import extract_body_text
from app.services.mail2priority.mail_worker import OK, MessageProcessor, form_subject, select_candidates
from tests.test_m2p_worker import ALEX, FakeClient, FakeMailbox, db, make_msg  # noqa: F401

FORM_EML = (Path(__file__).parent / "fixtures" / "mail2priority" / "wix_form.eml").read_bytes()


def form_msg(uid="50"):
    msg = MailMessage.from_bytes(FORM_EML)
    msg.__dict__["uid"] = uid
    return msg


# ─── Web form ─────────────────────────────────────────────────────────────────
def test_parse_real_wix_form():
    msg = form_msg()
    sub = parse_form(msg.html, msg.text, msg.reply_to)
    assert sub.email == "alex.tester@example.com"
    assert (sub.name, sub.company, sub.phone) == ("אלכס", "בודק", "0501112233")
    assert sub.description == "בדיקה,\nפתיחת קריאת שירות לבדיקה"
    assert form_subject(sub) == "בדיקה"
    assert "פרטים מהטופס: שם: אלכס | חברה: בודק | טלפון: 0501112233" in form_ticket_body(sub)


def test_ordinary_email_is_not_form():
    msg = make_msg("Help")
    assert parse_form(msg.html, msg.text, msg.reply_to) is None


def test_form_email_opens_ticket_for_client_from_form(db):
    client = FakeClient([ALEX])
    mb = FakeMailbox()
    outcome = MessageProcessor(mb, client, db, "INBOX", []).process(form_msg())
    assert outcome == OK
    p = client.created[0]
    assert p.contact.name == "אלכס בודק" and p.contact.custname == "11599"
    assert p.subject == "בדיקה"
    assert "פתיחת קריאת שירות לבדיקה" in p.html_text and "Submissions" not in p.html_text
    # The old [No client] prefix (email processed before v5) is removed, the ticket number added
    assert mb.appended[0][0] == "[SC26000100] טופס פתיחת קריאת שירות 2 got a new submission"
    assert mb.appended[0][1] == "Priority"
    rec = db.query(ProcessedEmail).one()
    assert rec.is_form and rec.sender == "alex.tester@example.com"


def test_form_email_client_not_found(db):
    client = FakeClient([])
    mb = FakeMailbox()
    MessageProcessor(mb, client, db, "INBOX", []).process(form_msg())
    assert not client.created
    assert mb.appended[0][0] == "[No client] טופס פתיחת קריאת שירות 2 got a new submission"
    assert db.query(ProcessedEmail).one().action == "no_client"


def test_html_comments_not_in_text():
    html = "<div><!--[if mso]><table><tr><td><![endif]-->Hello<!--[if mso]></td></tr></table><![endif]--></div>"
    assert extract_body_text(html, None) == "Hello"


# ─── UID scan ─────────────────────────────────────────────────────────────────
class ScanMailbox(FakeMailbox):
    """Fake mailbox: uid → message dict, supports uids() and fetch(headers_only)."""

    def __init__(self, messages):
        super().__init__()
        self.messages = messages
        self.header_fetches = []

    def uids(self, criteria=None):
        return list(self.messages)

    def fetch(self, criteria, headers_only=False, mark_seen=False, bulk=False):
        wanted = str(criteria).split("UID ")[1].split(")")[0].split(",")
        if headers_only:
            self.header_fetches.append(wanted)
        for uid in wanted:
            yield self.messages[uid]


def test_select_candidates_skips_done_and_service_prefixed(db):
    done = make_msg("Old handled", uid="1", msgid="<done@x>")
    prefixed = make_msg("[No client] something", uid="2", msgid="<pref@x>")
    read_new = make_msg("Read by mistake", uid="3", msgid="<new@x>")
    db.add(ProcessedEmail(message_id="<done@x>", status="done", action="ticket_created", attempts=0))
    db.commit()

    mb = ScanMailbox({"1": done, "2": prefixed, "3": read_new})
    assert select_candidates(mb, db, "INBOX", 14, date(2026, 9, 25), []) == ["3"]
    skipped = db.query(ProcessedEmail).filter_by(message_id="<pref@x>").one()
    assert skipped.action == "skipped" and skipped.uid == 2

    # Second cycle: known UIDs are no longer fetched from the server
    mb.header_fetches.clear()
    select_candidates(mb, db, "INBOX", 14, date(2026, 9, 25), [])
    assert mb.header_fetches == [["3"]]


def test_uidvalidity_change_rescans_headers(db):
    db.add(ProcessedEmail(message_id="<done@x>", status="done", attempts=0, folder="INBOX", uidvalidity=13, uid=1))
    db.commit()
    mb = ScanMailbox({"1": make_msg("Old", uid="1", msgid="<done@x>")})
    assert select_candidates(mb, db, "INBOX", 14, date(2026, 9, 25), []) == []
    assert mb.header_fetches == [["1"]]
    assert db.query(ProcessedEmail).one().uidvalidity == 14


def test_retry_strips_old_service_prefix(db):
    client = FakeClient([ALEX])
    mb = FakeMailbox()
    MessageProcessor(mb, client, db, "INBOX", []).process(make_msg("[No client] Printer", uid="7"))
    assert mb.appended[0][0] == "[SC26000100] Printer"


def test_attachments_skip_body_part_and_small_inline_images():
    from email.message import EmailMessage
    from app.services.mail2priority.mail_worker import collect_attachments

    # Real form: an HTML body with a Content-ID is not an attachment
    assert collect_attachments(form_msg(), []) == []

    m = EmailMessage()
    m["From"] = "a@b.c"
    m["Subject"] = "x"
    m.set_content("text")
    m.add_attachment(b"L" * 2000, maintype="image", subtype="png", filename="logo.png", disposition="inline")
    m.add_attachment(b"S" * 40000, maintype="image", subtype="png", filename="screenshot.png", disposition="inline")
    m.add_attachment(b"P" * 100, maintype="application", subtype="pdf", filename="invoice.pdf")
    names = [a.filename for a in collect_attachments(MailMessage.from_bytes(m.as_bytes()), [])]
    assert names == ["screenshot.png", "invoice.pdf"]
