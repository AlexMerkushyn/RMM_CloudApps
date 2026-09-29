"""Connection tests of the Mail2Priority settings page (services/mail2priority/checks.py) and the IMAP helpers."""
import socket
from datetime import date

from imap_tools import MailboxLoginError

from app.services.mail2priority import checks, mail_worker
from app.services.mail2priority.auto_reply import SmtpConfig
from app.services.mail2priority.priority_client import PriorityError


def test_open_mailbox_uses_starttls_on_143(monkeypatch):
    made = []
    monkeypatch.setattr(mail_worker, "MailBox", lambda *a, **kw: made.append(("ssl", a, kw)))
    monkeypatch.setattr(mail_worker, "MailBoxStartTls", lambda *a, **kw: made.append(("starttls", a, kw)))
    mail_worker.open_mailbox("mail.example", 143)
    mail_worker.open_mailbox("mail.example", 993)
    assert [m[0] for m in made] == ["starttls", "ssl"]
    assert made[1][2]["timeout"] == mail_worker.IMAP_TIMEOUT      # never an endless connect


def test_imap_error_texts():
    t = mail_worker.imap_error_text
    assert "תם הזמן" in t(TimeoutError(110, "Connection timed out"), "m.example", 993)
    assert "DNS" in t(socket.gaierror(-2, "Name or service not known"), "m.example", 993)
    assert "דחה" in t(ConnectionRefusedError(111, "refused"), "m.example", 143)
    assert "סיסמה" in t(MailboxLoginError("NO", "LOGIN failed"), "m.example", 993)


def test_check_priority(monkeypatch):
    calls = []

    def ok(self, method, path, params=None, **kw):
        calls.append((path, params.get("$select")))
        return {"value": []}

    monkeypatch.setattr(checks.PriorityAPIClient, "_request", ok)
    r = checks.check_priority("https://p.example/odata/Priority/tabula.ini/demo/", "api", "pw")
    assert r["ok"] and len(r["details"]) == 3
    assert all(sel for _, sel in calls)          # $select always (PHONEBOOK would return portal passwords)

    def denied(self, *a, **kw):
        raise PriorityError("HTTP 401: ", status=401)

    monkeypatch.setattr(checks.PriorityAPIClient, "_request", denied)
    r = checks.check_priority("https://p.example/x/", "api", "bad")
    assert not r["ok"] and "401" in r["message"]
    assert not checks.check_priority("p.example", "api", "pw")["ok"]
    assert not checks.check_priority("https://p.example/", "", "")["ok"]


class FakeFolder:
    def __init__(self, names):
        self.names = names

    def list(self):
        return [type("F", (), {"name": n})() for n in self.names]

    def set(self, name):
        pass

    def status(self, name, items):
        return {"MESSAGES": 42}


class FakeBox:
    def __init__(self, names):
        self.folder = FakeFolder(names)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def login(self, user, password, initial_folder="INBOX"):
        if password != "good":
            raise MailboxLoginError("NO", "LOGIN failed")
        return self

    def uids(self, criteria):
        return ["1", "2", "3"]


def test_check_imap(monkeypatch):
    monkeypatch.setattr(checks, "open_mailbox", lambda server, port, timeout=None: FakeBox(["INBOX", "Sent"]))
    r = checks.check_imap("m.example", 993, "a@example.com", "good", "INBOX", date(2026, 9, 1))
    assert r["ok"]
    assert any("42" in d for d in r["details"]) and any("3" in d for d in r["details"])
    assert any("תיווצר" in d for d in r["details"])                   # the Priority folder is created on the first scan
    assert "סיסמה" in checks.check_imap("m.example", 993, "a@example.com", "bad", "INBOX", None)["message"]
    r = checks.check_imap("m.example", 993, "a@example.com", "good", "Support", None)
    assert not r["ok"] and "Support" in r["message"] and "INBOX" in r["details"][-1]


def test_check_smtp(monkeypatch):
    smtp = SmtpConfig("smtp.example", 587, "starttls", "u", "p", "u@example.com")
    monkeypatch.setattr(checks, "verify", lambda cfg: ["חיבור", "STARTTLS", "התחברות"])
    assert checks.check_smtp(smtp)["ok"]

    def timeout(cfg):
        raise TimeoutError(110, "timed out")

    monkeypatch.setattr(checks, "verify", timeout)
    r = checks.check_smtp(smtp)
    assert not r["ok"] and "תם הזמן" in r["message"]
    assert not checks.check_smtp(SmtpConfig("", 587, "starttls", "", "", ""))["ok"]
