"""v8: email vanished from the folder (not_found) and manual company choice for Many Companies."""
import json

import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.mail2priority import Mail2PriorityEmail as ProcessedEmail
from app.models.user import User
from app.models.user_group import UserGroup
from app.routers import mail2priority as m2p_router
from app.services.mail2priority.mail_worker import OK, MessageProcessor, mark_missing
from app.services.mail2priority.priority_client import Contact
from tests.test_m2p_worker import FakeClient, FakeMailbox, db, make_msg  # noqa: F401

A1 = Contact(1, "דנה כהן", "dana@example.co.il", "10777", "חברה א", "050-1111111")
A2 = Contact(2, "דנה כהן", "dana@example.co.il", "10888", "חברה ב", "050-1111111")


# ─── Email vanished from the folder ──────────────────────────────────────────
def test_pending_record_without_message_becomes_not_found(db):
    db.add_all([
        ProcessedEmail(message_id="<gone@x>", subject="moved", status="pending", attempts=0, folder="INBOX",
                       error="נשלח לעיבוד חוזר"),
        ProcessedEmail(message_id="<here@x>", subject="still here", status="pending", attempts=0, folder="INBOX"),
        ProcessedEmail(message_id="<half@x>", subject="ticket ok", status="priority_done", attempts=0,
                       folder="INBOX", action="ticket_created", ticket_no="SC26000100"),
        ProcessedEmail(message_id="<other@x>", subject="other folder", status="pending", attempts=0, folder="Other"),
    ])
    db.commit()
    log = []
    assert mark_missing(db, "INBOX", {"<here@x>"}, log) == 2
    db.commit()
    gone = db.query(ProcessedEmail).filter_by(message_id="<gone@x>").one()
    assert (gone.status, gone.action) == ("done", "not_found")
    assert "לא נמצא בתיקייה INBOX" in gone.error
    half = db.query(ProcessedEmail).filter_by(message_id="<half@x>").one()
    assert (half.status, half.action, half.ticket_no) == ("done", "ticket_created", "SC26000100")
    assert db.query(ProcessedEmail).filter_by(message_id="<here@x>").one().status == "pending"
    assert db.query(ProcessedEmail).filter_by(message_id="<other@x>").one().status == "pending"


# ─── Many Companies: candidates and choice ───────────────────────────────────
def test_many_companies_stores_candidates(db):
    mb = FakeMailbox()
    MessageProcessor(mb, FakeClient([A1, A2]), db, "INBOX", []).process(make_msg("Help", sender="dana@example.co.il"))
    rec = db.query(ProcessedEmail).one()
    assert rec.action == "many_companies"
    assert json.loads(rec.candidates) == [
        {"custname": "10777", "custdes": "חברה א", "contact": "דנה כהן"},
        {"custname": "10888", "custdes": "חברה ב", "contact": "דנה כהן"},
    ]


def test_chosen_company_opens_ticket_there(db):
    client = FakeClient([A1, A2])
    MessageProcessor(FakeMailbox(), client, db, "INBOX", []).process(make_msg("[Many Companies] Help", sender="dana@example.co.il"))
    rec = db.query(ProcessedEmail).one()
    rec.status, rec.action, rec.chosen_custname = "pending", None, "10888"   # as after /choose
    db.commit()

    mb = FakeMailbox()
    outcome = MessageProcessor(mb, client, db, "INBOX", []).process(make_msg("[Many Companies] Help", sender="dana@example.co.il"))
    assert outcome == OK
    assert client.created[0].contact.custname == "10888"
    assert mb.appended[-1][0] == "[SC26000100] Help" and mb.appended[-1][1] == "Priority"
    assert (rec.action, rec.custname) == ("ticket_created", "10888")


def test_choice_not_reused_for_next_email(db):
    client = FakeClient([A1, A2])
    first = db.merge(ProcessedEmail(message_id="<m1@test>", status="pending", attempts=0, chosen_custname="10777"))
    db.commit()
    MessageProcessor(FakeMailbox(), client, db, "INBOX", []).process(make_msg("Help", sender="dana@example.co.il"))
    assert client.created[0].contact.custname == "10777"

    # The next email from the same address asks again instead of reusing the choice
    mb = FakeMailbox()
    MessageProcessor(mb, client, db, "INBOX", []).process(
        make_msg("Help again", sender="dana@example.co.il", uid="2", msgid="<m2@test>"))
    second = db.query(ProcessedEmail).filter_by(message_id="<m2@test>").one()
    assert second.action == "many_companies" and len(client.created) == 1
    assert mb.appended[0][0] == "[Many Companies] Help again"
    assert first.chosen_custname == "10777"


def test_chosen_company_no_longer_matching_asks_again(db):
    client = FakeClient([A1, A2])
    db.add(ProcessedEmail(message_id="<m1@test>", status="pending", attempts=0, chosen_custname="99999"))
    db.commit()
    MessageProcessor(FakeMailbox(), client, db, "INBOX", []).process(make_msg("Help", sender="dana@example.co.il"))
    assert not client.created
    assert db.query(ProcessedEmail).one().action == "many_companies"


# ─── API (against the configured database, temporary users rbactest_m2pc*) ──
PREFIX = "rbactest_m2pc"
MID = "<rbactest-m2pc-"


async def _cleanup():
    async with AsyncSessionLocal() as db:
        await db.execute(delete(ProcessedEmail).where(ProcessedEmail.message_id.like(MID + "%")))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


async def _setup():
    async with AsyncSessionLocal() as db:
        g = UserGroup(name=PREFIX + "_w", permissions=normalize_permissions({"mail2priority.journal": "write"}))
        db.add(g)
        await db.flush()
        u = User(username=PREFIX + "_w", email=PREFIX + "_w@example.com",
                 hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
        rows = [
            ProcessedEmail(message_id=MID + "a>", status="done", action="many_companies", attempts=0,
                           candidates=json.dumps([{"custname": "10777", "custdes": "חברה א", "contact": "דנה"},
                                                  {"custname": "10888", "custdes": "חברה ב", "contact": "דנה"}])),
            ProcessedEmail(message_id=MID + "b>", status="done", action="not_found", attempts=0),
            ProcessedEmail(message_id=MID + "c>", status="done", action="ticket_created", attempts=0),
            ProcessedEmail(message_id=MID + "d>", status="done", action="many_companies", attempts=0),
        ]
        db.add_all([u, *rows])
        await db.commit()
        return security.create_user_token(u), [r.id for r in rows]


@pytest.fixture
def api(app_client, monkeypatch):
    started = []

    async def fake_start(db):
        started.append(True)
        return True

    try:
        app_client.portal.call(_cleanup)
        token, ids = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    monkeypatch.setattr(m2p_router, "_start_worker_if_idle", fake_start)
    yield app_client, {"Authorization": f"Bearer {token}"}, ids, started
    app_client.portal.call(_cleanup)


def test_api_choose_customer(api):
    client, h, ids, started = api
    rows = client.get("/api/mail2priority/emails", headers=h).json()
    assert next(r for r in rows if r["id"] == ids[0])["candidates"][1]["custname"] == "10888"

    url = f"/api/mail2priority/emails/{ids[0]}/choose"
    assert client.post(url, headers=h, json={"custname": "55555"}).status_code == 400
    r = client.post(url, headers=h, json={"custname": "10888"})
    assert r.status_code == 200
    body = r.json()
    assert (body["status"], body["chosen_custname"]) == ("pending", "10888")
    assert "10888" in body["error"] and started == [True]
    # Choosing again while the email is being processed is rejected
    assert client.post(url, headers=h, json={"custname": "10777"}).status_code == 400


def test_api_retry_rules(api):
    client, h, ids, started = api
    base = "/api/mail2priority/emails"
    assert client.post(f"{base}/{ids[1]}/retry", headers=h).json()["status"] == "pending"   # not_found can be retried
    assert client.post(f"{base}/{ids[2]}/retry", headers=h).status_code == 400              # ticket already opened
    assert client.post(f"{base}/{ids[0]}/retry", headers=h).status_code == 400              # Many Companies: choose only
    assert client.post(f"{base}/{ids[2]}/choose", headers=h, json={"custname": "10777"}).status_code == 400
    assert client.post(f"{base}/{ids[3]}/retry", headers=h).json()["status"] == "pending"   # legacy record without a list
