"""
Email routing tests (docs/mail2priority/PLAN.md) using a fake IMAP mailbox and a fake Priority client.
Run: python -m pytest tests -q
"""
import email
from email.message import EmailMessage

import pytest
from imap_tools import MailMessage
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.mail2priority import Mail2PrioritySettings
from app.models.mail2priority import Mail2PriorityEmail as ProcessedEmail
from app.services.mail2priority.mail_worker import FAILED, OK, RETRY, SKIPPED, MessageProcessor, extract_ticket_number
from app.services.mail2priority.priority_client import Contact, PriorityError, phone_keys


# ─── Fakes ────────────────────────────────────────────────────────────────────
class FakeMailbox:
    def __init__(self):
        self.appended = []   # (subject, folder, flags, message)
        self.flags = {}      # uid -> set
        self.stores = []     # (uid, flags) in the order the STOREs were sent

    def append(self, message, folder, dt=None, flag_set=None):
        msg = email.message_from_bytes(message)
        subject = str(email.header.make_header(email.header.decode_header(msg["Subject"])))
        self.appended.append((subject, folder, set(flag_set or []), msg))

    def flag(self, uids, flag_set, value):
        for uid in uids:
            self.flags.setdefault(uid, set()).update(flag_set)
            self.stores.append((uid, tuple(flag_set)))


class FakeClient:
    def __init__(self, contacts=None, existing_tickets=(), fail=None):
        self.contacts = contacts or []
        self.existing = set(existing_tickets)
        self.fail = fail
        self.created = []
        self.appended = []
        self.attachments = []

    def find_contacts(self, email_addr):
        if self.fail:
            raise self.fail
        return [c for c in self.contacts if c.email.lower() == email_addr.lower()]

    def find_contacts_by_phone(self, phones):
        if self.fail:
            raise self.fail
        keys = set().union(*(phone_keys(p) for p in phones)) if phones else set()
        return [c for c in self.contacts if phone_keys(c.phone) & keys]

    def ticket_exists(self, docno):
        return docno in self.existing

    def create_ticket(self, payload):
        self.created.append(payload)
        return "SC26000100"

    def find_recent_ticket(self, custname, subject, since):
        return None

    def append_text(self, docno, text):
        self.appended.append((docno, text))

    def add_attachments(self, docno, atts):
        self.attachments.append((docno, atts))
        return []


ALEX = Contact(83164, "אלכס בודק", "alex.tester@example.com", "11599", "Test Co", "054-123456")


def make_msg(subject, sender="alex.tester@example.com", uid="1", attachment=False, msgid="<m1@test>", body="Hello, printer is broken"):
    m = EmailMessage()
    m["From"] = f"Alex <{sender}>"
    m["To"] = "support@cloudapps.co.il"
    m["Subject"] = subject
    m["Message-ID"] = msgid
    m["In-Reply-To"] = "<parent@test>"
    m["References"] = "<root@test> <parent@test>"
    m["Date"] = "Thu, 24 Sep 2026 10:00:00 +0300"
    m.set_content(body)
    if attachment:
        m.add_attachment(b"PDFDATA", maintype="application", subtype="pdf", filename="scan.pdf")
    msg = MailMessage.from_bytes(m.as_bytes())
    msg.__dict__["uid"] = uid
    return msg


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[ProcessedEmail.__table__, Mail2PrioritySettings.__table__])
    with sessionmaker(engine, expire_on_commit=False)() as session:
        yield session


def run(db, client, msg, mailbox=None):
    mailbox = mailbox or FakeMailbox()
    outcome = MessageProcessor(mailbox, client, db, "INBOX", []).process(msg)
    rec = db.query(ProcessedEmail).one()
    return outcome, mailbox, rec


# ─── Tests ────────────────────────────────────────────────────────────────────
def test_ticket_regex():
    assert extract_ticket_number("Re: [SC26000999] printer") == "SC26000999"
    assert extract_ticket_number("sc26000999 fwd") == "SC26000999"
    assert extract_ticket_number("SC123 short") is None


def test_new_ticket_created_and_moved(db):
    client = FakeClient([ALEX])
    outcome, mb, rec = run(db, client, make_msg("Printer on floor 3 does not print at all", attachment=True))

    assert outcome == OK
    p = client.created[0]
    assert p.contact.name == "אלכס בודק" and p.contact.phone == "054-123456"
    assert p.contact.custname == "11599" and p.technician == "מעבדה"
    assert client.attachments[0][1][0].filename == "scan.pdf"

    subject, folder, flags, copy = mb.appended[0]
    assert subject.startswith("[SC26000100] Printer")
    assert folder == "Priority" and "\\Seen" in flags
    # Thread headers preserved
    assert copy["Message-ID"] == "<m1@test>"
    assert copy["In-Reply-To"] == "<parent@test>"
    assert copy["References"] == "<root@test> <parent@test>"
    assert "\\Deleted" in mb.flags["1"]
    # owner 2026-11-26: read first, in its own STORE, then deleted — Exchange sends no «Not read» receipt to the sender
    assert mb.stores == [("1", ("\\Seen",)), ("1", ("\\Deleted",))]
    assert (rec.status, rec.action, rec.ticket_no) == ("done", "ticket_created", "SC26000100")


def test_sender_case_insensitive(db):
    client = FakeClient([ALEX])
    outcome, _, rec = run(db, client, make_msg("Hi", sender="Alex.Tester@Example.com"))
    assert outcome == OK and rec.action == "ticket_created"


def test_no_client(db):
    client = FakeClient([])
    outcome, mb, rec = run(db, client, make_msg("Help"))
    assert outcome == OK and not client.created
    assert mb.appended[0][0] == "[No client] Help" and mb.appended[0][1] == "INBOX"
    assert rec.action == "no_client"


def test_many_companies(db):
    other = Contact(1, "Alex", "alex.tester@example.com", "10002")
    client = FakeClient([ALEX, other])
    outcome, mb, rec = run(db, client, make_msg("Help"))
    assert outcome == OK and not client.created
    assert mb.appended[0][0] == "[Many Companies] Help" and mb.appended[0][1] == "INBOX"
    assert rec.action == "many_companies"


def test_same_company_two_contacts_is_one_client(db):
    twin = Contact(2, "Alex 2", "alex.tester@example.com", "11599")
    client = FakeClient([ALEX, twin])
    outcome, _, rec = run(db, client, make_msg("Help"))
    assert outcome == OK and rec.action == "ticket_created"


def test_reply_to_existing_ticket(db):
    client = FakeClient([ALEX], existing_tickets={"SC26000999"})
    outcome, mb, rec = run(db, client, make_msg("RE: [SC26000999] Printer", attachment=True))
    assert outcome == OK
    assert client.appended[0][0] == "SC26000999" and client.attachments[0][0] == "SC26000999"
    # Contact name comes from PHONEBOOK, not the From header
    assert "אלכס בודק" in client.appended[0][1]
    # The reply is also moved to Priority; the prefix is not duplicated
    subject, folder, flags, _ = mb.appended[0]
    assert subject == "RE: [SC26000999] Printer" and folder == "Priority"
    assert "\\Deleted" in mb.flags["1"]
    assert (rec.status, rec.action) == ("done", "reply_added")


def test_reply_ticket_not_found(db):
    client = FakeClient([ALEX])
    outcome, mb, rec = run(db, client, make_msg("RE: [SC26000999] Printer"))
    assert outcome == OK and not client.appended
    assert mb.appended[0][0] == "[Error] RE: [SC26000999] Printer" and mb.appended[0][1] == "INBOX"
    assert rec.action == "error"


def test_duplicate_message_id_skipped(db):
    client = FakeClient([ALEX])
    run(db, client, make_msg("Help"))
    mb = FakeMailbox()
    outcome = MessageProcessor(mb, client, db, "INBOX", []).process(make_msg("Help", uid="2"))
    assert outcome == SKIPPED and len(client.created) == 1
    assert not mb.appended and not mb.flags


def test_transient_error_retries_then_error(db):
    client = FakeClient(fail=PriorityError("timeout", transient=True))
    mb = FakeMailbox()
    for _ in range(4):
        outcome = MessageProcessor(mb, client, db, "INBOX", []).process(make_msg("Help"))
        assert outcome == RETRY
    assert not mb.appended and not mb.flags
    outcome = MessageProcessor(mb, client, db, "INBOX", []).process(make_msg("Help"))
    assert outcome == FAILED
    assert mb.appended[0][0] == "[Error] Help"


def test_business_error_marks_error(db):
    client = FakeClient(fail=PriorityError("HTTP 400: bad", status=400))
    outcome, mb, rec = run(db, client, make_msg("Help"))
    assert outcome == OK and mb.appended[0][0] == "[Error] Help"
    assert "HTTP 400" in rec.error


def test_ticket_not_recreated_after_imap_failure(db):
    class BrokenMailbox(FakeMailbox):
        def append(self, *a, **kw):
            raise OSError("IMAP down")

    client = FakeClient([ALEX])
    outcome = MessageProcessor(BrokenMailbox(), client, db, "INBOX", []).process(make_msg("Help"))
    assert outcome == RETRY
    rec = db.query(ProcessedEmail).one()
    assert rec.status == "priority_done"

    mb = FakeMailbox()
    outcome = MessageProcessor(mb, client, db, "INBOX", []).process(make_msg("Help"))
    assert outcome == OK and len(client.created) == 1
    assert mb.appended[0][0] == "[SC26000100] Help" and mb.appended[0][1] == "Priority"


def test_reply_imap_failure_does_not_duplicate_text(db):
    class BrokenMailbox(FakeMailbox):
        def append(self, *a, **kw):
            raise OSError("IMAP down")

    client = FakeClient([ALEX], existing_tickets={"SC26000999"})
    msg = lambda: make_msg("RE: [SC26000999] Printer")
    assert MessageProcessor(BrokenMailbox(), client, db, "INBOX", []).process(msg()) == RETRY
    mb = FakeMailbox()
    assert MessageProcessor(mb, client, db, "INBOX", []).process(msg()) == OK
    assert len(client.appended) == 1 and mb.appended[0][1] == "Priority"


def test_ticket_text_format(db):
    client = FakeClient([ALEX])
    run(db, client, make_msg("Help"))
    text = client.created[0].html_text
    # Date: 10:00 +0300 → Israel time (also +03:00 in September)
    assert "------------------------- אלכס בודק 24/09/2026 10:00:00 -------------------------" in text
    assert "Hello, printer is broken" in text
    assert "___________________________" in text


def test_reply_hebrew_subject_not_mangled(db):
    client = FakeClient([ALEX], existing_tickets={"SC26000044"})
    _, mb, _ = run(db, client, make_msg("Re: [SC26000044] מחשב לא נדלק"))
    assert mb.appended[0][0] == "Re: [SC26000044] מחשב לא נדלק"


# ─── Pause: the pass stops before the next email (not in the original) ───────
def test_pass_stops_when_heartbeat_says_so(db, monkeypatch):
    from app.services.mail2priority import mail_worker as mw

    class Folder:
        def exists(self, name):
            return True

        def status(self, name, items):
            return {"UIDVALIDITY": 7}

        def set(self, name):
            pass

    class Box:
        folder = Folder()
        expunged = False

        def login(self, *a):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def expunge(self):
            Box.expunged = True

    msgs = [make_msg(f"m{i}", uid=str(i), msgid=f"<p{i}@t>") for i in (1, 2, 3)]
    monkeypatch.setattr(mw, "open_mailbox", lambda *a, **kw: Box())
    monkeypatch.setattr(mw, "select_candidates", lambda *a: ["1", "2", "3"])
    Box.fetch = lambda self, *a, **kw: iter(msgs)
    done = []
    monkeypatch.setattr(mw.MessageProcessor, "process", lambda self, msg: done.append(msg.uid) or OK)
    beats = iter([True, False, False])
    snap = {"imap_server": "m", "imap_port": 993, "imap_email": "a@x", "imap_password": "p", "imap_folder": "INBOX",
            "priority_base_url": "", "priority_api_user": "", "priority_api_pass": "", "is_mock_mode": True,
            "scan_since": None}
    result = mw.run_worker_sync(snap, db, lambda: next(beats))
    assert done == ["1"] and result["processed"] == 1
    assert "⏹️" in result["log"] and "2 מיילים" in result["log"]
    assert Box.expunged                      # the processed email's original is still expunged


def test_pass_fetches_full_messages_a_few_at_a_time(db, monkeypatch):
    """Security audit 2-L5: a big batch is fetched BODY_CHUNK at a time and processed in order, never held whole."""
    from app.services.mail2priority import mail_worker as mw

    class Folder:
        def exists(self, name): return True
        def status(self, name, items): return {"UIDVALIDITY": 7}
        def set(self, name): pass

    class Box:
        folder = Folder()
        calls = []
        def login(self, *a): return self
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def expunge(self): pass
        def fetch(self, criteria, **kw):
            uids = list(criteria.uid) if hasattr(criteria, "uid") else None
            Box.calls.append(len(uids) if uids is not None else None)
            return iter([make_msg(f"m{u}", uid=u, msgid=f"<c{u}@t>") for u in (uids or [])])

    uids = [str(i) for i in range(1, 26)]
    monkeypatch.setattr(mw, "open_mailbox", lambda *a, **kw: Box())
    monkeypatch.setattr(mw, "select_candidates", lambda *a: uids)
    monkeypatch.setattr(mw, "AND", lambda **kw: type("C", (), kw)())
    done = []
    monkeypatch.setattr(mw.MessageProcessor, "process", lambda self, msg: done.append(msg.uid) or OK)
    snap = {"imap_server": "m", "imap_port": 993, "imap_email": "a@x", "imap_password": "p", "imap_folder": "INBOX",
            "priority_base_url": "", "priority_api_user": "", "priority_api_pass": "", "is_mock_mode": True, "scan_since": None}
    result = mw.run_worker_sync(snap, db)
    assert done == uids and result["processed"] == 25
    assert Box.calls == [10, 10, 5]


THREAD_BODY = ("Still not printing\n\nOn Tue, 1 Dec 2026 at 09:00, Dudi <dudi@cloudapps.co.il> wrote:\n"
               "> Hi Alex, did you restart the printer?\n> ________________________________\n"
               "> From: Alex <alex.tester@example.com>\n> The printer on floor 3 is broken\n")


def test_new_ticket_carries_the_earlier_correspondence(db):
    """owner 2026-12-04: an e-mail that opens a ticket (a reply to a technician's e-mail from Outlook, or a second e-mail after the
    first was not recognised) brings the whole quoted conversation into the ticket, not only the last message."""
    client = FakeClient([ALEX])
    outcome, _, rec = run(db, client, make_msg("RE: Printer", body=THREAD_BODY))
    assert outcome == OK and rec.action == "ticket_created"
    text = client.created[0].html_text
    assert "Still not printing" in text
    assert "ההתכתבות הקודמת (מתוך המייל)" in text
    assert "did you restart the printer?" in text and "The printer on floor 3 is broken" in text
    assert "_" * 30 not in text.replace("_" * 27, "")       # Outlook's separator never looks like an entry's border
    assert text.index("Still not printing") < text.index("ההתכתבות הקודמת")


def test_reply_to_ticket_keeps_only_the_new_text(db):
    client = FakeClient([ALEX], existing_tickets={"SC26000999"})
    outcome, _, _ = run(db, client, make_msg("RE: [SC26000999] Printer", body=THREAD_BODY))
    assert outcome == OK
    text = client.appended[0][1]
    assert "Still not printing" in text and "did you restart" not in text and "ההתכתבות הקודמת" not in text
