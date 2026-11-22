"""
WhatsApp → Priority bot (services/whatsapp/*, routers/whatsapp.py, docs/WHATSAPP_MODULE.md).
The flow runs against a fake Priority and the simulator provider; nothing leaves the server.
Test conversations use phones 97250000xxxx; they and their events are removed after the module.
"""
import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.models.user_group import UserGroup
from app.models.whatsapp import WhatsAppConversation, WhatsAppEvent, WhatsAppFile, WhatsAppInbound, WhatsAppSettings
from app.services.mail2priority.priority_client import Contact, PriorityError
from app.services.whatsapp.engine import Engine, norm_command, render
from app.services.whatsapp.flow_config import normalize_flow, validate_flow
from app.services.whatsapp.providers import GreenProvider, MetaProvider, SimulatorProvider

PHONE = "972500001"
PREFIX = "rbactest_wa"
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 100).decode()


class FakePriority:
    is_mock = False

    def __init__(self, contacts=None, open_tickets=0, fail_create=False, exists_after_fail=None):
        self.contacts = contacts if contacts is not None else [Contact(7, "דנה כהן", "dana@example.com", "C100", "חברה א", "0500001111")]
        self.open_tickets = open_tickets
        self.fail_create = fail_create
        self.exists_after_fail = exists_after_fail
        self.created, self.attached, self.last_excluded = [], [], []

    @staticmethod
    def _quote_literal(v):
        return "'" + v + "'"

    def find_contacts_by_phone(self, phones):
        return list(self.contacts)

    def _request(self, method, path, params=None, ok_404=False, **kw):
        if path == "DOCUMENTS_Q":
            return {"value": [{"DOCNO": f"SC0000000{i}", "NAME": "דנה כהן", "CALLSTATUSCODE": "שיבוץ לטכנאי"}
                              for i in range(self.open_tickets)]}
        if path.startswith("CUSTOMERS(") and path.endswith("CUSTPERSONNEL_SUBFORM"):
            assert "NAME eq" in params["$filter"] and "EPIL_SITEPASS" in params["$select"]
            return {"value": [{"NAME": "דנה כהן", "EMAIL": "other@example.com", "EPIL_SITEPASS": "Wrong-1"},
                              {"NAME": "דנה כהן", "EMAIL": "dana@example.com", "EPIL_SITEPASS": "Secret-77"}]}
        return {}

    def create_ticket(self, payload):
        if self.fail_create:
            raise PriorityError("HTTP 500: timeout", status=500, transient=True)
        self.created.append(payload)
        return "SC26000123"

    def find_recent_ticket(self, custname, subject, since):
        return self.exists_after_fail

    def add_attachments(self, docno, atts):
        self.attached += atts
        return []

    def close(self):
        pass


@pytest.fixture(scope="module")
def client(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            ids = select(WhatsAppConversation.id).where(WhatsAppConversation.phone.like("%" + PHONE + "%"))
            await db.execute(delete(WhatsAppEvent).where(WhatsAppEvent.phone.like("%" + PHONE + "%")))
            await db.execute(delete(WhatsAppInbound).where(WhatsAppInbound.phone.like("%" + PHONE + "%")))
            await db.execute(delete(WhatsAppFile).where(WhatsAppFile.conversation_id.in_(ids)))
            await db.execute(delete(WhatsAppConversation).where(WhatsAppConversation.phone.like("%" + PHONE + "%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.commit()
    try:
        app_client.portal.call(cleanup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client
    app_client.portal.call(cleanup)


def snap(**flow_overrides):
    flow = normalize_flow({})
    for path, value in flow_overrides.items():
        a, b = path.split("__")
        flow[a][b] = value
    return {"flow": flow, "signature_enabled": True, "signature": "— צוות התמיכה", "bot_name": "בוט", "logo": None}


def run(client, phone, messages, priority, s=None, before=None):
    """Stores the messages as inbound rows and runs the engine for the phone; returns (conversation, events, engine)."""
    s = s or snap()
    provider = SimulatorProvider()

    async def go():
        async with AsyncSessionLocal() as db:
            for i, m in enumerate(messages):
                kind, text, media = (m if isinstance(m, tuple) else ("text", m, None))
                db.add(WhatsAppInbound(provider="simulator", message_id=f"t-{phone}-{datetime.now().timestamp()}-{i}",
                                       phone=phone, kind=kind, text=text, media=media))
            await db.commit()

            def work(sess):
                if before:
                    before(sess)
                e = Engine(sess, s, provider, priority_factory=lambda _s: priority)
                e.process_phone(phone)
                return e
            engine = await db.run_sync(work)
            conv = (await db.execute(select(WhatsAppConversation).where(WhatsAppConversation.phone == phone)
                                     .order_by(WhatsAppConversation.started_at.desc()))).scalars().first()
            evs = (await db.execute(select(WhatsAppEvent).where(WhatsAppEvent.phone == phone).order_by(WhatsAppEvent.id))).scalars().all()
            return conv, evs, engine, provider
    return client.portal.call(go)


def outs(evs):
    return [e.kind.split(":", 1)[1] for e in evs if e.direction == "out" and e.kind.startswith("message:")]


def img(name="a.png"):
    return ("image", None, {"data": PNG, "mime": "image/png", "filename": name})


def test_flow_config_and_helpers():
    old = normalize_flow({"ticket": {"header": "פנייה מוואטסאפ ({ref})\nשם: {name}\nטלפון: {phone}\nדוא\"ל: {email}\nחברה: {company}",
                                     "credentials_entity": "PHONEBOOK"}})
    assert old["ticket"]["header"] == "" and old["ticket"]["credentials_entity"] == "CUSTPERSONNEL"
    assert normalize_flow({"ticket": {"header": "שלי {ref}"}})["ticket"]["header"] == "שלי {ref}"
    # the open-tickets limit counts production's initial status too; the old test-company-only default is upgraded (2026-11-22)
    assert "שיבוץ טכנאי" in normalize_flow({})["limit"]["statuses"]
    assert normalize_flow({"limit": {"statuses": ["שיבוץ לטכנאי", "קריאה חדשה"]}})["limit"]["statuses"] == ["שיבוץ טכנאי", "שיבוץ לטכנאי", "קריאה חדשה"]
    assert normalize_flow({"limit": {"statuses": ["שלי"]}})["limit"]["statuses"] == ["שלי"]
    f = normalize_flow({"files": {"max_files": 99}, "commands": {"finish": []}, "unknown_key": 1})
    assert f["files"]["max_files"] == 20 and f["commands"]["finish"] == ["סיימתי"] and "welcome" in f["messages"]
    bad = normalize_flow({"commands": {"cancel": ["סיימתי"]}, "ticket": {"subject": "בלי מזהה"}})
    problems = " ".join(validate_flow(bad))
    assert "סיימתי" in problems and "{ref}" in problems
    assert norm_command("  סיימתי!! ") == "סיימתי" and norm_command("ביטול.") == "ביטול"
    assert render("שלום {name} {nope}\n\n\n{x}", {"name": "דנה"}) == "שלום דנה {nope}\n\n{x}"


def test_unknown_number_and_idle_help(client):
    phone = PHONE + "001"
    conv, evs, _, _ = run(client, phone, ["שלום"], FakePriority(contacts=[]))
    assert conv is None and outs(evs) == ["idle_help"]
    conv, evs, _, _ = run(client, phone, ["עוד הודעה"], FakePriority(contacts=[]))
    assert outs(evs) == ["idle_help"] and any(e.kind == "skip:idle_help" for e in evs)    # cooldown
    conv, evs, _, prov = run(client, phone, ["קריאה חדשה"], FakePriority(contacts=[]))
    assert conv.status == "rejected_unknown" and outs(evs)[-1] == "unknown"
    assert "לא מזוהה" in prov.outbox[-1]["text"] and prov.outbox[-1]["text"].endswith("— צוות התמיכה")


def test_full_flow_with_files_limit_and_credentials(client):
    phone = PHONE + "002"
    pr = FakePriority(open_tickets=1)
    msgs = ["קריאה חדשה", "המדפסת לא מדפיסה", "קריאה חדשה"] + [img(f"{i}.png") for i in range(6)] + ["סיימתי"]
    conv, evs, _, prov = run(client, phone, msgs, pr)
    assert conv.status == "done" and conv.ticket_no == "SC26000123"
    sent = outs(evs)
    assert sent[0] == "welcome" and sent.count("file_received") == 5 and sent[-2:] == ["submitting", "created"]
    welcome = prov.outbox[0]["text"]
    assert "דנה כהן" in welcome and "dana@example.com" in welcome and "סיימתי" in welcome and "ביטול" in welcome
    # "קריאה חדשה" while collecting is part of the description
    assert [t["text"] for t in conv.texts] == ["המדפסת לא מדפיסה", "קריאה חדשה"]
    assert conv.files_accepted == 5 and conv.files_over_limit == 1 and len(pr.attached) == 5
    payload = pr.created[0]
    assert payload.subject == f"וואטסאפ {conv.ref}" and "המדפסת לא מדפיסה" in payload.html_text and payload.contact.custname == "C100"
    # no client data block in the ticket text (the entry line has the name and time)
    assert "dana@example.com" not in payload.html_text and "חברה א" not in payload.html_text
    assert "Wrong-1" not in prov.outbox[-1]["text"]           # the contact with the same e-mail wins
    final = prov.outbox[-1]["text"]
    assert "SC26000123" in final and "https://scall.cloudapps.co.il" in final and "Secret-77" in final
    assert "צורפו רק 5" in final and "לפתיחת קריאה חדשה" in final
    created_ev = [e for e in evs if e.kind == "message:created"][0]
    assert "Secret-77" in created_ev.text                    # ticket.log_password (default on): visible in the log
    conv2, evs2, _, prov2 = run(client, PHONE + "011", ["קריאה חדשה", "תקלה", "סיימתי"], FakePriority(), s=snap(ticket__log_password=False))
    hidden = [e for e in evs2 if e.kind == "message:created"][0]
    assert "Secret-77" not in hidden.text and "••••••" in hidden.text and "Secret-77" in prov2.outbox[-1]["text"]

    async def files():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(WhatsAppFile.status, WhatsAppFile.data.is_(None)).where(WhatsAppFile.conversation_id == conv.id))).all()
    rows = client.portal.call(files)
    # every file is kept with its content (owner 2026-10-17) — the one over the limit too, it is only not attached
    assert sorted(r[0] for r in rows) == ["rejected_limit"] + ["uploaded"] * 5 and not any(r[1] for r in rows)


def test_finish_without_text_and_cancel(client):
    phone = PHONE + "003"
    conv, evs, _, _ = run(client, phone, ["קריאה חדשה", img(), "סיימתי"], FakePriority())
    assert conv.status == "collecting" and outs(evs)[-1] == "no_description"
    conv, evs, _, _ = run(client, phone, ["ביטול"], FakePriority())
    assert conv.status == "cancelled" and outs(evs)[-1] == "cancelled"


def test_limit_reached(client):
    conv, evs, _, prov = run(client, PHONE + "004", ["קריאה חדשה"], FakePriority(open_tickets=3))
    assert conv.status == "rejected_limit" and conv.open_count == 3 and outs(evs) == ["limit_reached"]
    assert "3" in prov.outbox[-1]["text"]


def test_success_at_limit_has_no_new_ticket_hint(client):
    class Grows(FakePriority):
        calls = 0

        def _request(self, method, path, **kw):
            if path == "DOCUMENTS_Q":
                Grows.calls += 1
                self.open_tickets = 2 if Grows.calls == 1 else 3
            return super()._request(method, path, **kw)
    conv, evs, _, prov = run(client, PHONE + "005", ["קריאה חדשה", "תקלה", "סיימתי"], Grows())
    assert conv.status == "done" and "לא ניתן לפתוח היום קריאות נוספות" in prov.outbox[-1]["text"]


def test_create_error_paths_and_retry(client):
    phone = PHONE + "006"
    conv, evs, _, _ = run(client, phone, ["קריאה חדשה", "תקלה", "סיימתי"], FakePriority(fail_create=True, exists_after_fail="SC26000999"))
    assert conv.status == "review" and conv.ticket_no == "SC26000999" and "קיימת" in conv.error
    assert "exists_after_error" not in outs(evs)                                  # off by default
    phone = PHONE + "007"
    conv, evs, _, prov = run(client, phone, ["קריאה חדשה", "תקלה", "סיימתי"], FakePriority(fail_create=True))
    assert conv.status == "review" and conv.ticket_no is None and outs(evs)[-1] == "unconfirmed"
    assert "נא לא לשלוח" in prov.outbox[-1]["text"]
    # «נסה שוב» from the portal: the existence check runs first, then the ticket is created
    pr = FakePriority()

    async def retry():
        async with AsyncSessionLocal() as db:
            def work(sess):
                c = sess.get(WhatsAppConversation, conv.id)
                e = Engine(sess, snap(), SimulatorProvider(), priority_factory=lambda _s: pr)
                e.submit(c)
                sess.commit()
                return c.status, c.ticket_no
            return await db.run_sync(work)
    assert client.portal.call(retry) == ("done", "SC26000123")


def test_choose_company(client):
    phone = PHONE + "008"
    contacts = [Contact(1, "דנה", "d@x.com", "C1", "חברה א", "050"), Contact(2, "דנה", "d@x.com", "C2", "חברה ב", "050")]
    conv, evs, _, prov = run(client, phone, ["קריאה חדשה"], FakePriority(contacts=contacts))
    assert conv.status == "choosing" and "1. חברה א" in prov.outbox[-1]["text"] and "2. חברה ב" in prov.outbox[-1]["text"]
    conv, evs, _, _ = run(client, phone, ["7"], FakePriority(contacts=contacts))
    assert conv.status == "choosing" and outs(evs)[-1] == "choose_invalid"
    conv, evs, _, prov = run(client, phone, ["2"], FakePriority(contacts=contacts))
    assert conv.status == "collecting" and conv.contact["custname"] == "C2" and outs(evs)[-1] == "welcome"


def test_any_mode_include_first_message_and_file_size(client):
    s = snap(start__mode="any", start__include_first_message=True, files__max_mb=1)
    big = ("document", None, {"data": base64.b64encode(b"x" * (1024 * 1024 + 10)).decode(), "mime": "application/pdf", "filename": "big.pdf"})
    conv, evs, _, _ = run(client, PHONE + "009", ["המחשב לא נדלק", big, ("sticker", None, None)], FakePriority(), s=s)
    assert conv.status == "collecting" and conv.texts[0]["text"] == "המחשב לא נדלק"
    assert outs(evs) == ["welcome", "file_too_big", "unsupported"] and conv.files_rejected == 1


def test_expire_idle(client):
    phone = PHONE + "010"
    conv, _, _, _ = run(client, phone, ["קריאה חדשה"], FakePriority())

    async def expire():
        async with AsyncSessionLocal() as db:
            def work(sess):
                c = sess.get(WhatsAppConversation, conv.id)
                c.last_activity_at = datetime.now(timezone.utc) - timedelta(hours=3)
                sess.commit()
                e = Engine(sess, snap(), SimulatorProvider(), priority_factory=lambda _s: FakePriority())
                return e.expire_idle(), sess.get(WhatsAppConversation, conv.id).status
            return await db.run_sync(work)
    n, status = client.portal.call(expire)
    assert n >= 1 and status == "expired"


def test_provider_parsers_and_signature():
    meta = {"entry": [{"changes": [{"value": {
        "contacts": [{"wa_id": "972501112233", "profile": {"name": "Dana"}}],
        "messages": [{"from": "972501112233", "id": "wamid.1", "type": "text", "text": {"body": "שלום"}},
                     {"from": "972501112233", "id": "wamid.2", "type": "image", "image": {"id": "M1", "mime_type": "image/jpeg", "caption": "צילום"}}],
        "statuses": [{"id": "wamid.out", "status": "failed", "errors": [{"code": 131047, "title": "Re-engagement message"}]}]}}]}]}
    msgs, st = MetaProvider.parse(meta)
    assert [(m.kind, m.text, m.profile_name) for m in msgs] == [("text", "שלום", "Dana"), ("image", "צילום", "Dana")]
    assert msgs[1].media["id"] == "M1" and st[0].status == "failed" and "131047" in st[0].error
    raw = json.dumps(meta).encode()
    sig = "sha256=" + hmac.new(b"secret", raw, hashlib.sha256).hexdigest()
    assert MetaProvider.signature_ok("secret", raw, sig) and not MetaProvider.signature_ok("secret", raw, "sha256=00")
    assert not MetaProvider.signature_ok("", raw, sig) and not MetaProvider.signature_ok("", raw, None)      # no App secret → refused
    green = {"typeWebhook": "incomingMessageReceived", "idMessage": "G1", "senderData": {"chatId": "972501112233@c.us", "senderName": "Dana"},
             "messageData": {"typeMessage": "documentMessage", "fileMessageData": {"downloadUrl": "https://x/f", "fileName": "a.pdf", "mimeType": "application/pdf"}}}
    msgs, _ = GreenProvider.parse(green)
    assert msgs[0].kind == "document" and msgs[0].media["filename"] == "a.pdf" and msgs[0].phone == "972501112233"
    assert GreenProvider.parse({**green, "senderData": {"chatId": "123@g.us"}}) == ([], [])     # groups ignored


def test_api_settings_webhook_and_simulator(client, monkeypatch):
    async def setup():
        async with AsyncSessionLocal() as db:
            g = UserGroup(name=PREFIX + "_g", permissions=normalize_permissions({"whatsapp.journal": "write", "whatsapp.settings": "write"}))
            r = UserGroup(name=PREFIX + "_r", permissions=normalize_permissions({"whatsapp.journal": "read"}))
            db.add_all([g, r])
            await db.flush()
            tokens = []
            for n, grp in (("a", g), ("r", r)):
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=grp.id)
                db.add(u)
                await db.flush()
                tokens.append(security.create_user_token(u))
            row = await db.get(WhatsAppSettings, 1)
            saved = {c.name: getattr(row, c.name) for c in WhatsAppSettings.__table__.columns} if row else None
            await db.commit()
            return tokens, saved

    async def restore(saved):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(WhatsAppSettings))
            if saved:
                await db.execute(WhatsAppSettings.__table__.insert().values(**saved))
            await db.commit()

    (ta, tr), saved = client.portal.call(setup)
    ha, hr = {"Authorization": f"Bearer {ta}"}, {"Authorization": f"Bearer {tr}"}
    queued = []
    monkeypatch.setattr("app.tasks.whatsapp_tasks.queue_phones", lambda phones: queued.extend(phones))
    try:
        s = client.get("/api/whatsapp/settings", headers=ha).json()
        assert "welcome" in {m["key"] for m in s["catalog"]["messages"]} and s["webhook_path"].startswith("/api/whatsapp/webhook/")
        assert client.get("/api/whatsapp/settings", headers=hr).status_code == 403
        body = {**{k: s[k] for k in ("enabled", "provider", "receive_mode", "flow")}, "provider": "meta",
                "meta_phone_number_id": "123", "meta_access_token": "EAAG-secret", "meta_app_secret": "appsecret", "meta_verify_token": "vt"}
        r = client.put("/api/whatsapp/settings", headers=ha, json=body)
        assert r.status_code == 200 and r.json()["meta_access_token_is_set"] and "EAAG-secret" not in r.text
        bad = {**body, "flow": {**s["flow"], "ticket": {**s["flow"]["ticket"], "subject": "x"}}}
        assert client.put("/api/whatsapp/settings", headers=ha, json=bad).status_code == 422
        path = r.json()["webhook_path"]
        # webhook: wrong token 404, Meta verify, signature check
        assert client.get("/api/whatsapp/webhook/nope?hub.mode=subscribe").status_code == 404
        v = client.get(f"{path}?hub.mode=subscribe&hub.verify_token=vt&hub.challenge=42")
        assert v.status_code == 200 and v.text == "42"
        client.put("/api/whatsapp/settings", headers=ha, json={**body, "enabled": True})
        payload = json.dumps({"entry": [{"changes": [{"value": {"messages": [
            {"from": PHONE + "099", "id": f"wamid.test.{datetime.now().timestamp()}", "type": "text", "text": {"body": "שלום"}}]}}]}]}).encode()
        assert client.post(path, content=payload, headers={"x-hub-signature-256": "sha256=00"}).status_code == 403
        sig = "sha256=" + hmac.new(b"appsecret", payload, hashlib.sha256).hexdigest()
        assert client.post(path, content=payload, headers={"x-hub-signature-256": sig}).status_code == 200
        assert client.post(path, content=payload, headers={"x-hub-signature-256": sig}).status_code == 200   # duplicate delivery
        assert queued == [PHONE + "099"]
        # simulator
        r = client.post("/api/whatsapp/simulator/send", headers=ha, data={"phone": "0" + PHONE[3:] + "098", "text": "קריאה חדשה"})
        assert r.status_code == 200 and r.json()["phone"] == "sim" + PHONE + "098" and queued[-1] == "sim" + PHONE + "098"
        assert client.post("/api/whatsapp/simulator/send", headers=hr, data={"phone": "0500000000", "text": "x"}).status_code == 403
        st = client.get("/api/whatsapp/status", headers=hr).json()
        assert st["provider"] == "meta" and st["pending_inbound"] >= 1
    finally:
        client.portal.call(restore, saved)
        from app.services.whatsapp import state
        state.r().delete(state.STATE)       # the test webhook calls wrote the dashboard heartbeat


def _set(client, conv_id, **fields):
    async def go():
        async with AsyncSessionLocal() as db:
            c = await db.get(WhatsAppConversation, conv_id)
            for k, v in fields.items():
                setattr(c, k, v)
            await db.commit()
    client.portal.call(go)


def test_buttons_nudge_and_presence(client):
    """Every choice is a button (ids = the answers); after the customer's pause the «finish / cancel» buttons come again;
    after a silence «are you still there?» — yes continues, no cancels, anything else is a normal message."""
    phone = PHONE + "020"
    past = datetime.now(timezone.utc) - timedelta(seconds=1)
    conv, evs, _, prov = run(client, phone, ["קריאה חדשה"], FakePriority())
    assert prov.outbox[-1]["buttons"] == [("סיימתי", "סיימתי"), ("ביטול", "ביטול")]
    assert [b["id"] for b in evs[-1].details["buttons"]] == ["סיימתי", "ביטול"]
    assert conv.presence_due_at is not None and conv.nudge_due_at is None
    conv, _, _, _ = run(client, phone, ["המדפסת לא מדפיסה"], FakePriority())
    assert conv.nudge_due_at is not None and conv.presence_due_at > conv.nudge_due_at
    # the nudge: due → «collect_prompt» with the buttons, nothing else
    _set(client, conv.id, nudge_due_at=past)
    conv, evs, _, prov = run(client, phone, [], FakePriority())
    assert outs(evs)[-1] == "collect_prompt" and prov.outbox[-1]["buttons"][0][0] == "סיימתי" and conv.nudge_due_at is None
    # «are you there?» → yes: the bot says what it waits for, the «yes» is not part of the description
    _set(client, conv.id, presence_due_at=past)
    conv, evs, _, prov = run(client, phone, [], FakePriority())
    assert outs(evs)[-1] == "still_there" and prov.outbox[-1]["buttons"] == [("כן", "כן"), ("לא", "לא")] and conv.presence_asked_at
    conv, evs, _, _ = run(client, phone, ["כן"], FakePriority())
    assert outs(evs)[-1] == "resume_collect" and [t["text"] for t in conv.texts] == ["המדפסת לא מדפיסה"] and conv.presence_asked_at is None
    # asked again, the customer just writes on — a normal message
    _set(client, conv.id, presence_due_at=past)
    run(client, phone, [], FakePriority())
    conv, _, _, _ = run(client, phone, ["גם הסורק"], FakePriority())
    assert [t["text"] for t in conv.texts][-1] == "גם הסורק" and conv.status == "collecting"
    # asked again → no = cancel
    _set(client, conv.id, presence_due_at=past)
    run(client, phone, [], FakePriority())
    conv, evs, _, prov = run(client, phone, ["לא"], FakePriority())
    assert conv.status == "cancelled" and outs(evs)[-1] == "cancelled" and prov.outbox[-1]["buttons"] == [("קריאה חדשה", "קריאה חדשה")]


def test_company_menu_buttons_and_fallback(client):
    phone = PHONE + "021"
    contacts = [Contact(1, "דנה", "d@x.com", "C1", "חברה א", "050"), Contact(2, "דנה", "d@x.com", "C2", "חברה ב", "050")]
    conv, _, _, prov = run(client, phone, ["קריאה חדשה"], FakePriority(contacts=contacts))
    assert prov.outbox[-1]["buttons"] == [("1", "חברה א"), ("2", "חברה ב"), ("ביטול", "ביטול")]
    # buttons off: plain text only
    s = snap(interaction__buttons=False)
    conv, _, _, prov = run(client, PHONE + "022", ["קריאה חדשה"], FakePriority(), s=s)
    assert "buttons" not in prov.outbox[-1] and conv.nudge_due_at is None

    class NoButtons(SimulatorProvider):
        def send_buttons(self, to, text, buttons):
            from app.services.whatsapp.providers import ProviderError
            raise ProviderError("not supported")

    async def go():
        async with AsyncSessionLocal() as db:
            def work(sess):
                e = Engine(sess, snap(), NoButtons(), priority_factory=lambda _s: FakePriority())
                e.say(None, "972500000123", "idle_help")
                return e.provider.outbox[-1], sess.execute(select(WhatsAppEvent).where(WhatsAppEvent.phone == "972500000123")
                                                            .order_by(WhatsAppEvent.id.desc())).scalars().first().details
            return await db.run_sync(work)
    sent, details = client.portal.call(go)
    assert "buttons" not in sent and "קריאה חדשה" in sent["text"] and details["buttons_fallback"] == "not supported"


def test_button_replies_are_parsed_as_their_id():
    meta = {"entry": [{"changes": [{"value": {"messages": [
        {"from": "972501112233", "id": "w1", "type": "interactive", "interactive": {"type": "button_reply", "button_reply": {"id": "סיימתי", "title": "סיימתי"}}},
        {"from": "972501112233", "id": "w2", "type": "interactive", "interactive": {"type": "list_reply", "list_reply": {"id": "2", "title": "חברה ב"}}}]}}]}]}
    msgs, _ = MetaProvider.parse(meta)
    assert [(m.kind, m.text) for m in msgs] == [("text", "סיימתי"), ("text", "2")]
    green = {"typeWebhook": "incomingMessageReceived", "idMessage": "G2", "senderData": {"chatId": "972501112233@c.us"},
             "messageData": {"typeMessage": "interactiveButtonsResponse", "interactiveButtonsResponse": {"selectedId": "כן", "selectedDisplayText": "כן"}}}
    msgs, _ = GreenProvider.parse(green)
    assert msgs[0].kind == "text" and msgs[0].text == "כן"
    flow = normalize_flow({"interaction": {"presence_seconds": 2, "collect_prompt_seconds": 9999, "presence_yes": []}})
    assert flow["interaction"]["presence_seconds"] == 15 and flow["interaction"]["collect_prompt_seconds"] == 600 and flow["interaction"]["presence_yes"] == ["כן"]
    from app.services.whatsapp.flow_config import validate_flow
    assert any("«כן»" in p for p in validate_flow(normalize_flow({"interaction": {"presence_yes": ["סיימתי"]}})))


def test_file_outside_collecting_is_kept_and_stats(client):
    """Owner 2026-10-17: the whole conversation is kept, its files too — a file sent while the customer still chooses
    the company is kept with the conversation (not attached to the ticket); the bot's counters need the journal permission."""
    phone = PHONE + "091"
    contacts = [Contact(1, "דנה", "d@x.com", "C1", "חברה א", "050"), Contact(2, "דנה", "d@x.com", "C2", "חברה ב", "050")]
    conv, _evs, _, _ = run(client, phone, ["קריאה חדשה"], FakePriority(contacts=contacts))
    assert conv.status == "choosing"
    conv, _evs, _, _ = run(client, phone, [img("early.png")], FakePriority(contacts=contacts))

    async def files():
        async with AsyncSessionLocal() as db:
            return [(f.status, f.data is not None) for f in (await db.execute(select(WhatsAppFile).where(WhatsAppFile.conversation_id == conv.id))).scalars()]
    assert client.portal.call(files) == [("archived", True)]

    async def user(perms):
        async with AsyncSessionLocal() as db:
            g = UserGroup(name=f"{PREFIX}_st{len(perms)}", permissions=normalize_permissions(perms))
            db.add(g)
            await db.flush()
            u = User(username=f"{PREFIX}_st{len(perms)}", email=f"{PREFIX}_st{len(perms)}@example.com",
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            await db.commit()
            return {"Authorization": f"Bearer {security.create_user_token(u)}"}
    reader, nobody = client.portal.call(user, {"whatsapp.journal": "read"}), client.portal.call(user, {})
    st = client.get("/api/whatsapp/stats", headers=reader).json()
    assert st["counts"]["total"] >= 0 and st["files"]["with_content"] >= 1 and "rows" in st["limits"]
    assert client.get("/api/whatsapp/stats", headers=nobody).status_code == 403
    assert client.post("/api/whatsapp/files/purge", headers=reader, json={"before": "2001-01-01"}).status_code == 403   # settings write
