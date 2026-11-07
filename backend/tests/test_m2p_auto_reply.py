"""Auto-reply to the client after a ticket is opened: template, loop protection, sending, journal."""
import socketserver
import threading
from email import message_from_bytes, policy
from email.message import EmailMessage

import pytest

from app.models.mail2priority import Mail2PriorityEmail as ProcessedEmail
from app.services.mail2priority import mail_worker
from app.services.mail2priority.auto_reply import (
    DEFAULT_BODY, DEFAULT_SUBJECT, AutoReplyConfig, SmtpConfig, build_message, render, send, skip_reason,
)
from app.services.mail2priority.mail_worker import MessageProcessor, build_auto_reply_config
from tests.test_m2p_worker import ALEX, FakeClient, FakeMailbox, db, make_msg  # noqa: F401 — db fixture

@pytest.fixture(autouse=True)
def _no_redis_limiter(monkeypatch):
    monkeypatch.setattr(mail_worker, "take_reply_slot", lambda to, limit: True)


SMTP = SmtpConfig("127.0.0.1", 25, "none", "", "", "support@cloudapps.co.il", "תמיכה")


def config(**kw) -> AutoReplyConfig:
    return AutoReplyConfig(subject=DEFAULT_SUBJECT, body=DEFAULT_BODY, smtp=SMTP, **kw)


def headers_msg(**headers) -> EmailMessage:
    m = EmailMessage()
    for k, v in headers.items():
        m[k.replace("_", "-")] = v
    return m


def test_render_placeholders_and_unknown_braces():
    assert render("[{ticket}] {subject} {foo} {", {"ticket": "SC1", "subject": "x"}) == "[SC1] x {foo} {"


def test_skip_reasons():
    plain = headers_msg()
    own = "support@cloudapps.co.il"
    assert skip_reason(plain, "client@example.co.il", own, False) is None
    assert skip_reason(plain, "", own, False)
    assert skip_reason(plain, "Support@Cloudapps.co.il", own, False)            # the system's own mailbox
    assert skip_reason(plain, "no-reply@wix.com", own, False)
    assert skip_reason(plain, "MAILER-DAEMON@x.com", own, False)
    assert skip_reason(headers_msg(Auto_Submitted="auto-replied"), "a@b.co.il", own, False)
    assert skip_reason(headers_msg(Auto_Submitted="no"), "a@b.co.il", own, False) is None
    assert skip_reason(headers_msg(Precedence="bulk"), "a@b.co.il", own, False)
    assert skip_reason(headers_msg(List_Id="<news.x>"), "a@b.co.il", own, False)
    # Form: the notification is automatic, but we reply to the client from the form
    assert skip_reason(headers_msg(Auto_Submitted="auto-generated"), "a@b.co.il", own, True) is None


def test_build_message_threading_headers_and_attachment():
    cfg = config(attachment_name="הוראות.pdf", attachment_data=b"%PDF-1.4")
    msg = build_message(cfg, "client@example.co.il",
                        {"ticket": "SC26000100", "name": "דנה", "subject": "מדפסת"}, "<orig@x>", "<root@x>")
    assert msg["Subject"] == "Re: [SC26000100] מדפסת"
    assert msg["In-Reply-To"] == "<orig@x>"
    assert msg["References"] == "<root@x> <orig@x>"
    assert msg["Auto-Submitted"] == "auto-replied"
    assert "תמיכה" in str(msg["From"]) and "support@cloudapps.co.il" in str(msg["From"])
    text = msg.get_body(("plain",)).get_content()
    assert "שלום דנה" in text and "SC26000100" in text
    html = msg.get_body(("html",)).get_content()
    assert 'dir="rtl"' in html
    att = next(msg.iter_attachments())
    assert att.get_filename() == "הוראות.pdf" and att.get_content_type() == "application/pdf"


def test_body_html_escapes_text():
    msg = build_message(config(), "a@b.co.il", {"ticket": "SC1", "name": "<b>x</b>", "subject": "s"}, None, None)
    assert "<b>x</b>" not in msg.get_body(("html",)).get_content()


class _SmtpHandler(socketserver.StreamRequestHandler):
    def handle(self):
        w = lambda line: self.wfile.write(line.encode() + b"\r\n")  # noqa: E731
        w("220 test")
        while True:
            line = self.rfile.readline().decode(errors="replace").strip()
            cmd = line.upper()
            if cmd.startswith(("EHLO", "HELO")):
                w("250 test")
            elif cmd.startswith(("MAIL", "RCPT", "RSET", "NOOP")):
                self.server.rcpts += [line] if cmd.startswith("RCPT") else []
                w("250 ok")
            elif cmd == "DATA":
                w("354 go")
                data = b""
                while (chunk := self.rfile.readline()) not in (b".\r\n", b""):
                    data += chunk
                self.server.messages.append(data)
                w("250 queued")
            elif cmd == "QUIT" or not line:
                w("221 bye")
                return
            else:
                w("502 no")


@pytest.fixture
def smtp_server():
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _SmtpHandler)
    server.messages, server.rcpts = [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_send_over_real_smtp_socket(smtp_server):
    smtp = SmtpConfig("127.0.0.1", smtp_server.server_address[1], "none", "", "", "support@cloudapps.co.il")
    cfg = AutoReplyConfig(DEFAULT_SUBJECT, DEFAULT_BODY, smtp)
    send(smtp, build_message(cfg, "client@example.co.il", {"ticket": "SC26000100", "subject": "x"}, None, None))
    assert [r.lower() for r in smtp_server.rcpts] == ["rcpt to:<client@example.co.il>"]
    received = message_from_bytes(smtp_server.messages[0], policy=policy.default)
    assert received["Subject"] == "Re: [SC26000100] x"


def test_processor_sends_auto_reply_once_for_new_ticket(db, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(mail_worker, "smtp_send", lambda smtp, msg: sent.append(msg))
    client = FakeClient([ALEX])
    proc = MessageProcessor(FakeMailbox(), client, db, "INBOX", [], auto_reply=config(),
                            own_email="support@cloudapps.co.il")
    proc.process(make_msg("Printer broken"))
    rec = db.query(ProcessedEmail).one()
    assert rec.action == "ticket_created"
    assert rec.autoreply_status == "sent" and rec.autoreply_to == "alex.tester@example.com"
    assert len(sent) == 1
    assert sent[0]["Subject"] == f"Re: [{rec.ticket_no}] Printer broken"
    assert sent[0]["In-Reply-To"] == "<m1@test>"
    # Reprocessing the same email does not send a second auto-reply
    rec.status = "pending"
    db.commit()
    proc._send_auto_reply(rec, make_msg("Printer broken"), None, ALEX, rec.ticket_no, "x")
    assert len(sent) == 1


def test_no_auto_reply_for_reply_to_existing_ticket(db, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(mail_worker, "smtp_send", lambda smtp, msg: sent.append(msg))
    client = FakeClient([ALEX], existing_tickets={"SC26000050"})
    MessageProcessor(FakeMailbox(), client, db, "INBOX", [], auto_reply=config()).process(
        make_msg("Re: [SC26000050] Printer"))
    rec = db.query(ProcessedEmail).one()
    assert rec.action == "reply_added" and rec.autoreply_status is None and sent == []


def test_no_auto_reply_when_rejected(db, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(mail_worker, "smtp_send", lambda smtp, msg: sent.append(msg))
    MessageProcessor(FakeMailbox(), FakeClient([]), db, "INBOX", [], auto_reply=config()).process(
        make_msg("Hello"))
    assert db.query(ProcessedEmail).one().action == "no_client" and sent == []


def test_smtp_error_does_not_break_ticket(db, monkeypatch):  # noqa: F811
    def boom(smtp, msg):
        raise ConnectionRefusedError("refused")
    monkeypatch.setattr(mail_worker, "smtp_send", boom)
    mailbox = FakeMailbox()
    outcome = MessageProcessor(mailbox, FakeClient([ALEX]), db, "INBOX", [], auto_reply=config()).process(
        make_msg("Printer"))
    rec = db.query(ProcessedEmail).one()
    assert outcome == mail_worker.OK and rec.status == "done" and rec.action == "ticket_created"
    assert rec.autoreply_status == "error" and "SMTP" in rec.autoreply_note


def test_mock_mode_does_not_send(db, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(mail_worker, "smtp_send", lambda smtp, msg: sent.append(msg))
    log = []
    MessageProcessor(FakeMailbox(), FakeClient([ALEX]), db, "INBOX", log, auto_reply=config(is_mock=True)).process(
        make_msg("Printer"))
    assert sent == [] and db.query(ProcessedEmail).one().autoreply_status == "mock"
    assert any("[MOCK]" in line for line in log)


def test_config_from_snapshot_defaults_to_imap_credentials():
    snap = {"autoreply_enabled": True, "autoreply_subject": "s", "autoreply_body": "b",
            "imap_server": "mail.x.co.il", "imap_email": "support@x.co.il", "imap_password": "p",
            "smtp_server": "", "smtp_port": 587, "smtp_security": "starttls", "smtp_user": "", "smtp_password": ""}
    cfg = build_auto_reply_config(snap)
    assert (cfg.smtp.server, cfg.smtp.user, cfg.smtp.password, cfg.smtp.from_email) == \
        ("mail.x.co.il", "support@x.co.il", "p", "support@x.co.il")
    assert build_auto_reply_config({**snap, "autoreply_enabled": False}) is None


class _FakeSmtp:
    def __init__(self, features):
        self.esmtp_features = features
        self.calls = []

    def has_extn(self, name):
        return name.lower() in self.esmtp_features

    def login(self, user, password):
        self.calls.append(("login", user))


def test_login_method_selection(monkeypatch):
    from app.services.mail2priority import auto_reply
    smtp = SmtpConfig("h", 587, "none", "u@x.co.il", "p", "u@x.co.il")
    ntlm = []
    monkeypatch.setattr(auto_reply, "_auth_ntlm", lambda server, user, password: ntlm.append(user))

    auto_reply._login(_FakeSmtp({"auth": "GSSAPI NTLM"}), smtp, encrypted=False)       # Exchange server
    assert ntlm == ["u@x.co.il"]

    server = _FakeSmtp({"auth": "LOGIN PLAIN"})
    auto_reply._login(server, smtp, encrypted=True)
    assert server.calls == [("login", "u@x.co.il")]
    with pytest.raises(auto_reply.SmtpSetupError):                                    # plaintext password
        auto_reply._login(_FakeSmtp({"auth": "LOGIN"}), smtp, encrypted=False)

    relay = _FakeSmtp({})                                                             # no AUTH: relay
    auto_reply._login(relay, smtp, encrypted=False)
    assert relay.calls == []


def test_starttls_missing_gives_clear_error(smtp_server):
    from app.services.mail2priority.auto_reply import SmtpSetupError, smtp_error_text
    smtp = SmtpConfig("127.0.0.1", smtp_server.server_address[1], "starttls", "", "", "support@cloudapps.co.il")
    with pytest.raises(SmtpSetupError) as exc:
        send(smtp, build_message(AutoReplyConfig(DEFAULT_SUBJECT, DEFAULT_BODY, smtp), "a@b.co.il", {}, None, None))
    assert "ללא" in smtp_error_text(exc.value)
    assert smtp_server.messages == []


def test_own_auto_reply_in_inbox_is_skipped(db):  # noqa: F811
    m = EmailMessage()
    m["From"] = "Support <support@cloudapps.co.il>"
    m["Subject"] = "[בדיקה] Re: [SC00000000] בדיקה"
    m["Message-ID"] = "<own@test>"
    m["Auto-Submitted"] = "auto-replied"
    m.set_content("x")
    from imap_tools import MailMessage
    msg = MailMessage.from_bytes(m.as_bytes())
    msg.__dict__["uid"] = "3"
    client, mailbox = FakeClient([ALEX]), FakeMailbox()
    outcome = MessageProcessor(mailbox, client, db, "INBOX", [], own_email="support@cloudapps.co.il").process(msg)
    rec = db.query(ProcessedEmail).one()
    assert outcome == mail_worker.SKIPPED and rec.action == "skipped" and rec.status == "done"
    assert mailbox.appended == []            # email untouched: no prefix, no move


def test_auto_reply_goes_to_matched_contact_not_reply_to(db, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(mail_worker, "smtp_send", lambda smtp, msg: sent.append(msg))
    monkeypatch.setattr(mail_worker, "take_reply_slot", lambda to, limit: True)
    msg = make_msg("Printer broken")
    msg.reply_to = ("victim@stranger.example",)
    MessageProcessor(FakeMailbox(), FakeClient([ALEX]), db, "INBOX", [], auto_reply=config(),
                     own_email="support@cloudapps.co.il").process(msg)
    assert [m["To"] for m in sent] == ["alex.tester@example.com"]


def test_auto_reply_daily_limit_skips_with_reason(db, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(mail_worker, "smtp_send", lambda smtp, msg: sent.append(msg))
    monkeypatch.setattr(mail_worker, "take_reply_slot", lambda to, limit: False)
    MessageProcessor(FakeMailbox(), FakeClient([ALEX]), db, "INBOX", [], auto_reply=config(daily_limit=3),
                     own_email="support@cloudapps.co.il").process(make_msg("Printer broken"))
    rec = db.query(ProcessedEmail).one()
    assert not sent and rec.action == "ticket_created"          # the ticket is not affected
    assert rec.autoreply_status == "skipped" and "מגבלת" in rec.autoreply_note


def test_take_reply_slot_counts_per_recipient(monkeypatch):
    from app.services.mail2priority import auto_reply as ar

    class R:
        def __init__(self): self.n, self.ex = {}, {}
        def incr(self, k): self.n[k] = self.n.get(k, 0) + 1; return self.n[k]
        def expire(self, k, s): self.ex[k] = s
    r = R()
    monkeypatch.setattr("redis.from_url", lambda *a, **k: r)
    assert [ar.take_reply_slot("A@x.com", 2) for _ in range(3)] == [True, True, False]
    assert ar.take_reply_slot("a@x.com", 2) is False            # case-insensitive, same counter
    assert ar.take_reply_slot("b@x.com", 2) is True
    assert all(v == ar.LIMIT_WINDOW_S for v in r.ex.values())
    assert all(ar.take_reply_slot("a@x.com", 0) for _ in range(5))   # 0 = no limit


def test_take_reply_slot_redis_down_is_closed(monkeypatch):
    from app.services.mail2priority import auto_reply as ar
    monkeypatch.setattr("redis.from_url", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    assert ar.take_reply_slot("a@x.com", 3) is False
