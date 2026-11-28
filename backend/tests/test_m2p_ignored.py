"""«שולחים שהמערכת מתעלמת מהם» (owner 2026-11-28): an ignored sender never opens a ticket; a reply to an existing ticket (the
number in the subject, or the thread of a logged e-mail) still goes into it; the portal's ticket is marked to be read at once."""
import pytest

from app.models.mail2priority import Mail2PriorityEmail as ProcessedEmail
from app.schemas.mail2priority import SettingsIn
from app.services.mail2priority import ignore
from app.services.mail2priority.mail_worker import OK, SKIPPED, MessageProcessor
from tests.test_m2p_worker import ALEX, FakeClient, FakeMailbox, db, make_msg  # noqa: F401


def proc(db, client, mb, rules):
    return MessageProcessor(mb, client, db, "INBOX", [], ignored=rules)


def test_parse_and_match():
    rules, bad = ignore.parse("Alex.Tester@Example.com\n@vendor.co.il; *@spam.com,  \nnot-an-address\n@vendor.co.il")
    assert rules == ["alex.tester@example.com", "@vendor.co.il", "@spam.com"] and bad == ["not-an-address"]
    assert ignore.is_ignored("ALEX.TESTER@example.com", rules)
    assert ignore.is_ignored("x@vendor.co.il", rules) and ignore.is_ignored("x@mail.vendor.co.il", rules)
    assert not ignore.is_ignored("x@notvendor.co.il", rules) and not ignore.is_ignored("dana@example.com", rules)
    assert ignore.thread_ids("<b@x>", "<a@x> <b@x>") == ["<b@x>", "<a@x>"]
    with pytest.raises(ValueError):
        SettingsIn(ignored_senders="ok@x.com\nbad")
    assert SettingsIn(ignored_senders=" OK@X.com \n\n@Y.org").ignored_senders == "ok@x.com\n@y.org"
    assert SettingsIn().ignored_senders is None                     # an older form keeps the list


def test_ignored_sender_opens_no_ticket_and_stays_in_the_folder(db):
    client, mb = FakeClient([ALEX]), FakeMailbox()
    out = proc(db, client, mb, ["@example.com"]).process(make_msg("Printer broken"))
    rec = db.query(ProcessedEmail).one()
    assert out == SKIPPED and not client.created and not client.appended
    assert not mb.appended and not mb.flags                         # not moved, not marked read (read-receipt rule)
    assert (rec.status, rec.action) == ("done", "ignored")
    # the next pass skips it (logged as done) — no second look
    assert proc(db, client, FakeMailbox(), ["@example.com"]).process(make_msg("Printer broken", uid="2")) == SKIPPED


def test_not_ignored_sender_works_as_before(db):
    client = FakeClient([ALEX])
    assert proc(db, client, FakeMailbox(), ["other@example.com"]).process(make_msg("Printer broken")) == OK
    assert client.created and db.query(ProcessedEmail).one().action == "ticket_created"


def test_ignored_sender_reply_by_subject_goes_into_the_ticket(db, monkeypatch):
    due = []
    monkeypatch.setattr("app.services.service_calls.sync.mark_due", lambda d, minutes=2: due.append(d))
    client = FakeClient([ALEX], existing_tickets={"SC26000999"})
    out = proc(db, client, FakeMailbox(), ["alex.tester@example.com"]).process(make_msg("RE: [SC26000999] Printer"))
    assert out == OK and client.appended[0][0] == "SC26000999" and not client.created
    assert db.query(ProcessedEmail).one().action == "reply_added"
    assert due == ["SC26000999"]                                     # the portal reads the ticket's text on its next run


def test_ignored_sender_reply_by_thread_goes_into_the_ticket(db):
    db.add(ProcessedEmail(message_id="<parent@test>", subject="Printer", status="done", action="ticket_created", ticket_no="SC26000777", attempts=0))
    db.commit()
    client = FakeClient([ALEX], existing_tickets={"SC26000777"})
    out = proc(db, client, FakeMailbox(), ["@example.com"]).process(make_msg("RE: Printer", msgid="<child@test>"))   # In-Reply-To <parent@test>
    assert out == OK and client.appended[0][0] == "SC26000777" and not client.created
    assert db.query(ProcessedEmail).filter_by(message_id="<child@test>").one().action == "reply_added"


def test_reply_from_anyone_marks_the_portal_ticket(db, monkeypatch):
    due = []
    monkeypatch.setattr("app.services.service_calls.sync.mark_due", lambda d, minutes=2: due.append(d))
    client = FakeClient([ALEX], existing_tickets={"SC26000999"})
    assert proc(db, client, FakeMailbox(), []).process(make_msg("RE: [SC26000999] Printer")) == OK
    assert due == ["SC26000999"]
