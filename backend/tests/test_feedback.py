"""
Feedback reports (red-panda button): submission with screenshots, image validation, Creator-only
handling, e-mail content (sending is replaced by a fake). Temporary users rbactest_fb*.
"""
import io
import json

import pytest
from PIL import Image
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.feedback import FeedbackReport
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import feedback_service as svc

PREFIX = "rbactest_fb"


def _png(w=40, h=30) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 60, 20)).save(buf, "PNG")
    return buf.getvalue()


def test_inspect_image():
    assert svc.inspect_image(_png())[:2] == ("image/png", "png")
    for bad in (b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"not an image", b"\x89PNG\r\n\x1a\nbroken"):
        with pytest.raises(svc.InvalidAttachment):
            svc.inspect_image(bad)


def test_render_email_escapes():
    r = FeedbackReport(number=7, kind="bug", severity="high", title="<script>x</script>", description="a <b>b</b>",
                       steps="1. open\n2. click", user_name="tech", user_email="t@example.com",
                       diagnostics={"errors": [{"message": "TypeError <x>"}], "api_errors": [{"method": "GET", "url": "/api/x", "status": 500}]})
    body = svc.render_email(r, [], "https://portal.example/feedback?open=7")
    assert "<script>" not in body and "&lt;script&gt;" in body
    assert "1. open<br>" not in body and "2. click" in body          # blocks keep newlines via pre-wrap
    assert "TypeError &lt;x&gt;" in body and "/api/x" in body and "open=7" in body


async def _setup():
    async with AsyncSessionLocal() as db:
        creator_g = UserGroup(name=PREFIX + "_c", is_superuser=True, is_system=False, permissions={})
        tech_g = UserGroup(name=PREFIX + "_t", permissions=normalize_permissions({}))
        db.add_all([creator_g, tech_g])
        await db.flush()
        users = {}
        for name, g in (("c", creator_g), ("t", tech_g)):
            u = User(username=f"{PREFIX}_{name}", email=f"{PREFIX}_{name}@example.com", full_name=f"Test {name}",
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            users[name] = u
        await db.commit()
        return {k: security.create_user_token(u) for k, u in users.items()}


async def _cleanup():
    async with AsyncSessionLocal() as db:
        ids = (await db.execute(text("SELECT id FROM feedback_reports WHERE user_name LIKE 'Test %' AND user_email LIKE :p"),
                                {"p": PREFIX + "%"})).scalars().all()
        for rid in ids:
            svc.remove_files(rid)
        await db.execute(delete(FeedbackReport).where(FeedbackReport.id.in_(ids)))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


@pytest.fixture(scope="module")
def ctx(app_client):
    client = app_client
    try:
        client.portal.call(_cleanup)
        tokens = client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield client, {k: {"Authorization": f"Bearer {t}"} for k, t in tokens.items()}
    client.portal.call(_cleanup)


@pytest.fixture
def sent(monkeypatch):
    """Replaces SMTP: records what would be sent to the Creator recipients of the test."""
    calls = []

    async def fake_smtp(_db):
        return object()

    async def fake_send(_smtp, to, subject, body, attachments=None, reply_to=None):
        calls.append({"to": to, "subject": subject, "body": body, "attachments": attachments or [], "reply_to": reply_to})
        return True, None

    async def fake_recipients(_db):
        return [f"{PREFIX}_c@example.com"]
    monkeypatch.setattr(svc, "resolve_any_smtp", fake_smtp)
    monkeypatch.setattr(svc, "send_html", fake_send)
    monkeypatch.setattr(svc, "recipients", fake_recipients)
    return calls


def _payload(**over):
    data = {"kind": "bug", "severity": "high", "title": "הכפתור לא עובד", "description": "לחצתי ולא קרה כלום",
            "steps": "1. פתח דומיינים\n2. לחץ על בדיקה", "expected": "בדיקה", "actual": "שגיאה 500",
            "page_url": "http://portal/domains", "app_version": "2.1.0",
            "diagnostics": {"screen": "1920x1080", "errors": [{"message": "boom"}]}}
    data.update(over)
    return json.dumps(data)


def test_submit_and_handle_report(ctx, sent):
    client, h = ctx
    r = client.post("/api/feedback", headers={**h["t"], "Origin": "http://portal.example"},
                    data={"data": _payload()}, files=[("files", ("screen.png", _png(), "image/png")),
                                                      ("files", ("second.png", _png(10, 10), "image/png"))])
    assert r.status_code == 201, r.text
    rep = r.json()
    assert rep["status"] == "new" and len(rep["attachments"]) == 2 and rep["user_email"] == f"{PREFIX}_t@example.com"

    # the e-mail (background task) with both screenshots inline and the diagnostics as JSON
    assert len(sent) == 1
    mail = sent[0]
    assert mail["to"] == [f"{PREFIX}_c@example.com"] and mail["reply_to"] == f"{PREFIX}_t@example.com"
    assert f"#{rep['number']}" in mail["subject"] and "הכפתור לא עובד" in mail["subject"]
    assert [a.mime_type for a in mail["attachments"]] == ["image/png", "image/png", "application/json", "image/png"]
    assert mail["attachments"][-1].content_id == "panda" and "cid:panda" in mail["body"]
    assert "cid:att0" in mail["body"] and f"open={rep['number']}" in mail["body"]

    # a technician cannot read reports; Creator can
    assert client.get("/api/feedback", headers=h["t"]).status_code == 403
    assert client.get(f"/api/feedback/{rep['number']}", headers=h["t"]).status_code == 403
    listing = client.get("/api/feedback", headers=h["c"]).json()
    item = next(x for x in listing if x["number"] == rep["number"])
    assert item["attachment_count"] == 2 and item["email_status"] == "sent" and item["diagnostics"] is None
    full = client.get(f"/api/feedback/{rep['number']}", headers=h["c"]).json()
    assert full["diagnostics"]["screen"] == "1920x1080"

    att = full["attachments"][0]
    assert client.get(f"/api/feedback/attachments/{att['id']}", headers=h["t"]).status_code == 403
    img = client.get(f"/api/feedback/attachments/{att['id']}", headers=h["c"])
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    assert img.headers["content-security-policy"] == "default-src 'none'"

    r = client.patch(f"/api/feedback/{rep['number']}", headers=h["c"], json={"status": "done", "admin_note": "תוקן"})
    assert r.status_code == 200 and r.json()["status"] == "done"
    assert client.patch(f"/api/feedback/{rep['number']}", headers=h["c"], json={"status": "nope"}).status_code == 422

    folder = svc.report_dir(rep["id"])
    assert folder.is_dir()
    assert client.delete(f"/api/feedback/{rep['number']}", headers=h["c"]).status_code == 200
    assert not folder.exists()
    assert client.get(f"/api/feedback/{rep['number']}", headers=h["c"]).status_code == 404


def test_submit_validation(ctx, sent):
    client, h = ctx
    assert client.post("/api/feedback", data={"data": _payload()}).status_code == 401
    assert client.post("/api/feedback", headers=h["t"], data={"data": _payload(kind="spam")}).status_code == 422
    assert client.post("/api/feedback", headers=h["t"], data={"data": "not json"}).status_code == 422
    r = client.post("/api/feedback", headers=h["t"], data={"data": _payload()},
                    files=[("files", ("x.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>", "image/svg+xml"))])
    assert r.status_code == 400
    many = [("files", (f"{i}.png", _png(), "image/png")) for i in range(svc.MAX_FILES + 1)]
    assert client.post("/api/feedback", headers=h["t"], data={"data": _payload()}, files=many).status_code == 400
    # without screenshots is fine
    assert client.post("/api/feedback", headers=h["t"], data={"data": _payload(kind="suggestion")}).status_code == 201


def test_feedback_settings(ctx):
    client, h = ctx
    assert client.get("/api/feedback/settings", headers=h["t"]).status_code == 403
    s = client.get("/api/feedback/settings", headers=h["c"]).json()
    assert f"{PREFIX}_c@example.com" in s["effective"] or s["recipients"]   # default: Creator users
    assert client.put("/api/feedback/settings", headers=h["c"], json={"recipients": "bad-address"}).status_code == 422


def test_notify_reporter(ctx, sent):
    client, h = ctx
    rep = client.post("/api/feedback", headers=h["t"], data={"data": _payload(kind="suggestion")}).json()
    sent.clear()
    n = rep["number"]
    assert client.post(f"/api/feedback/{n}/notify-reporter", headers=h["t"], json={"message": "תוקן"}).status_code == 403
    assert client.post(f"/api/feedback/{n}/notify-reporter", headers=h["c"], json={"message": ""}).status_code == 422
    r = client.post(f"/api/feedback/{n}/notify-reporter", headers=h["c"],
                    json={"message": "ההצעה שלך <הוטמעה> בגרסה 2.2", "status": "done"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "done" and body["reporter_notified_at"] and body["reporter_notified_by"] == "Test c"
    mail = sent[-1]
    assert mail["to"] == [f"{PREFIX}_t@example.com"] and mail["reply_to"] == f"{PREFIX}_c@example.com"
    assert f"#{n}" in mail["subject"] and "טופל" in mail["subject"]
    assert "&lt;הוטמעה&gt;" in mail["body"] and "cid:panda" in mail["body"]
    assert [a.content_id for a in mail["attachments"]] == ["panda"]


def test_notify_reporter_send_failure_keeps_status(ctx, sent, monkeypatch):
    client, h = ctx
    rep = client.post("/api/feedback", headers=h["t"], data={"data": _payload()}).json()

    async def failing(*_a, **_k):
        return False, "SMTP down"
    monkeypatch.setattr(svc, "send_html", failing)
    r = client.post(f"/api/feedback/{rep['number']}/notify-reporter", headers=h["c"], json={"message": "תוקן", "status": "done"})
    assert r.status_code == 502 and "SMTP down" in r.json()["detail"]
    full = client.get(f"/api/feedback/{rep['number']}", headers=h["c"]).json()
    assert full["status"] == "new" and full["reporter_notified_at"] is None


def test_notify_reporter_with_files(ctx, sent):
    """Owner 2026-12-04: «עדכון את המדווח במייל» may carry files — checked like a reply's files (type by extension AND first bytes,
    no HTML), ≤ 5, never stored; their names stay with the message; a picture someone attached is a normal attachment."""
    client, h = ctx
    rep = client.post("/api/feedback", headers=h["t"], data={"data": _payload(kind="suggestion")}).json()
    n = rep["number"]
    url = f"/api/feedback/{n}/notify-reporter-files"
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    pdf = b"%PDF-1.4 test"
    sent.clear()
    assert client.post(url, headers=h["t"], data={"message": "מצורף"}, files=[("files", ("a.pdf", pdf, "application/pdf"))]).status_code == 403
    bad = client.post(url, headers=h["c"], data={"message": "מצורף"}, files=[("files", ("x.html", b"<html><script>", "text/html"))])
    assert bad.status_code == 422 and "x.html" in bad.json()["detail"]
    fake = client.post(url, headers=h["c"], data={"message": "מצורף"}, files=[("files", ("fake.pdf", b"<script>", "application/pdf"))])
    assert fake.status_code == 422
    many = [("files", (f"f{i}.pdf", pdf, "application/pdf")) for i in range(6)]
    assert client.post(url, headers=h["c"], data={"message": "מצורף"}, files=many).status_code == 422
    assert sent == []                                                     # nothing went out on a refusal
    r = client.post(url, headers=h["c"], data={"message": "הנה המסמך", "status": "done"},
                    files=[("files", ("guide.pdf", pdf, "application/pdf")), ("files", ("shot.png", png, "image/png"))])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "done" and "guide.pdf" in body["reporter_message"] and "shot.png" in body["reporter_message"]
    atts = sent[-1]["attachments"]
    assert [a.filename for a in atts] == ["red-panda.png", "guide.pdf", "shot.png"]
    assert [a.content_id for a in atts] == ["panda", None, None]
    from app.services.domain_email_service import SmtpParams, _build_message
    msg = _build_message(SmtpParams(host="h", port=25, username=None, password=None, sender="a@example.com"), ["b@example.com"], "s", "<p>x</p>", atts)
    disp = {p.get_filename(): p.get("Content-Disposition", "").split(";")[0] for p in msg.walk() if p.get_filename()}
    assert disp == {"red-panda.png": "inline", "guide.pdf": "attachment", "shot.png": "attachment"}
