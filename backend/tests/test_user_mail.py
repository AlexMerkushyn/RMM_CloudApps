"""
E-mails to users (services/user_mail.py, routers/mail_templates.py, routers/users.py): login details of a new user,
the password reset, editable templates with an attachment, Creator only. Sending is replaced by a fake;
the mail_templates rows are restored after the module. Temporary users / groups rbactest_umail*.
"""
import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.mail_template import MailTemplate
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import user_mail

PREFIX = "rbactest_umail"


def test_render_and_html():
    assert user_mail.render("שלום {name} {unknown} {password}", {"name": "דנה", "password": "x"}) == "שלום דנה {unknown} x"
    h = user_mail.body_to_html("<b>a</b>\nhttps://portal.example.com:4444/x")
    assert "&lt;b&gt;" in h and "<br>" in h and 'href="https://portal.example.com:4444/x"' in h and 'dir="rtl"' in h
    for key in user_mail.KEYS:
        body = user_mail.DEFAULTS[key]["body"]
        assert "{password}" in body and "{username}" in body and "{portal_url}" in body
        assert "Duo" in user_mail.render(body, user_mail.SAMPLE)              # the mandatory Duo step stays
    # created with 2FA on (owner 2026-10-13): «already on — Duo enrolls at the first login», not «switch it on yourself»
    welcome = user_mail.DEFAULTS["user_welcome"]["body"]
    on = user_mail.render(welcome, {**user_mail.SAMPLE, "duo_step": user_mail._DUO_PRESET})
    off = user_mail.render(welcome, {**user_mail.SAMPLE, "duo_step": user_mail._DUO_STEP})
    assert "כבר מופעל" in on and "«הפעל דרך Duo»" not in on and "«הפעל דרך Duo»" in off


@pytest.fixture(scope="module")
def ctx(app_client):
    async def save_rows():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(MailTemplate.__table__.select())).mappings().all()
            return [dict(r) for r in rows]

    async def restore_rows(rows):
        async with AsyncSessionLocal() as db:
            await db.execute(MailTemplate.__table__.delete())
            for r in rows:
                await db.execute(MailTemplate.__table__.insert().values(**r))
            await db.commit()

    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            creator = UserGroup(name=PREFIX + "_c", is_superuser=True, permissions={})
            admin = UserGroup(name=PREFIX + "_a", permissions=normalize_permissions({"users": "write"}))
            target = UserGroup(name=PREFIX + "_t", permissions=normalize_permissions({}))
            db.add_all([creator, admin, target])
            await db.flush()
            users = {}
            for n, g in (("c", creator), ("a", admin)):
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=f"Admin {n}",
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                users[n] = u
            await db.commit()
            return {k: security.create_user_token(u) for k, u in users.items()}, str(target.id)

    try:
        saved = app_client.portal.call(save_rows)
        app_client.portal.call(cleanup)
        tokens, target_group = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, {k: {"Authorization": f"Bearer {t}"} for k, t in tokens.items()}, target_group
    app_client.portal.call(cleanup)
    app_client.portal.call(restore_rows, saved)


@pytest.fixture
def outbox(monkeypatch):
    sent = []

    async def fake_smtp(db):
        return object()

    async def fake_send(smtp, to, subject, html_body, attachments=None, reply_to=None):
        sent.append({"to": to, "subject": subject, "html": html_body, "attachments": attachments or []})
        return True, None

    monkeypatch.setattr(user_mail, "resolve_any_smtp", fake_smtp)
    monkeypatch.setattr(user_mail, "send_html", fake_send)
    return sent


def test_new_user_gets_login_details_and_reset_mail(ctx, outbox):
    client, h, group = ctx
    r = client.post("/api/users/", headers=h["a"], json={"username": PREFIX + "_new", "email": f"{PREFIX}_new@example.com",
                                                         "full_name": "דנה כהן", "password": "Strong-Temp-4471", "group_id": group})
    assert r.status_code == 200, r.text
    assert r.json()["email_sent"] is True and r.json()["email_error"] is None
    mail = outbox[-1]
    assert mail["to"] == [f"{PREFIX}_new@example.com"]
    assert "Strong-Temp-4471" in mail["html"] and PREFIX + "_new" in mail["html"] and "דנה כהן" in mail["html"] and "Duo" in mail["html"]
    # without the e-mail
    r = client.post("/api/users/", headers=h["a"], json={"username": PREFIX + "_quiet", "email": f"{PREFIX}_quiet@example.com",
                                                         "password": "Strong-Temp-4471", "group_id": group, "send_email": False})
    assert r.json()["email_sent"] is None and len(outbox) == 1
    # Creator resets the password → the reset mail with the new temporary password
    uid = r.json()["id"]
    r = client.post(f"/api/users/{uid}/reset-password", headers=h["c"], json={"new_password": "Other-Temp-9932"})
    assert r.status_code == 200 and r.json()["email_sent"] is True
    assert "Other-Temp-9932" in outbox[-1]["html"] and outbox[-1]["subject"] == user_mail.DEFAULTS["password_reset"]["subject"]


def test_failed_mail_is_reported_not_fatal(ctx, monkeypatch):
    client, h, group = ctx

    async def no_smtp(db):
        raise user_mail.SmtpNotConfigured("SMTP לא מוגדר")

    monkeypatch.setattr(user_mail, "resolve_any_smtp", no_smtp)
    r = client.post("/api/users/", headers=h["a"], json={"username": PREFIX + "_nosmtp", "email": f"{PREFIX}_nosmtp@example.com",
                                                         "password": "Strong-Temp-4471", "group_id": group})
    assert r.status_code == 200 and r.json()["email_sent"] is False and "SMTP" in r.json()["email_error"]


def test_templates_are_creator_only_editable_with_attachment(ctx, outbox):
    client, h, group = ctx
    assert client.get("/api/mail-templates", headers=h["a"]).status_code == 403
    t = client.get("/api/mail-templates", headers=h["c"]).json()
    assert [x["key"] for x in t["templates"]] == ["user_welcome", "password_reset"] and "password" in t["placeholders"]
    r = client.put("/api/mail-templates/user_welcome", headers=h["c"], json={"subject": "ברוכים הבאים {name}", "body": "סיסמה: {password}\nכניסה: {portal_url}"})
    assert r.json()["custom_subject"] and r.json()["custom_body"]
    r = client.post("/api/mail-templates/user_welcome/attachment", headers=h["c"],
                    files={"file": ("guide.pdf", b"%PDF-1.4 guide", "application/pdf")})
    assert r.json()["attachment_name"] == "guide.pdf" and r.json()["attachment_size"] == 14
    assert client.put("/api/mail-templates/nope", headers=h["c"], json={}).status_code == 404

    r = client.post("/api/users/", headers=h["a"], json={"username": PREFIX + "_tpl", "email": f"{PREFIX}_tpl@example.com",
                                                         "full_name": "רון", "password": "Strong-Temp-4471", "group_id": group})
    mail = outbox[-1]
    assert mail["subject"] == "ברוכים הבאים רון" and "סיסמה: Strong-Temp-4471" in mail["html"]
    assert mail["attachments"][0].filename == "guide.pdf"
    # test mail goes to the Creator, marked
    r = client.post("/api/mail-templates/user_welcome/test", headers=h["c"])
    assert r.json()["to"] == f"{PREFIX}_c@example.com" and outbox[-1]["subject"].startswith("[בדיקה]")
    # empty text and no file = the default again
    client.delete("/api/mail-templates/user_welcome/attachment", headers=h["c"])
    r = client.put("/api/mail-templates/user_welcome", headers=h["c"], json={"subject": "", "body": ""})
    assert not r.json()["custom_subject"] and not r.json()["custom_body"] and r.json()["attachment_name"] is None
    assert r.json()["body"] == user_mail.DEFAULTS["user_welcome"]["body"]
