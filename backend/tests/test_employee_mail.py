"""
Mail to employees (routers/employee_mail.py, services/employee_mail.py, docs/EMPLOYEE_MAIL.md, owner 2026-10-27): the fields a text
may use, templates (the seeded welcome mail), the preview, and the send — one mail per employee with HIS data, attachments from the
library and from the computer, skipped recipients with the reason, the password only for who may read it and never in a log.
Temporary company / users «rbactest_em…»; the SMTP is a fake, nothing is sent.
"""
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.documents import DocFile
from app.models.employee import Employee, EmployeeHistory
from app.models.employee_mail import EmployeeMailFile, EmployeeMailTemplate
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import site_password as sp
from app.services.domain_email_service import SmtpParams

PREFIX = "rbactest_em"


async def _setup():
    async with AsyncSessionLocal() as db:
        c = Company(name=PREFIX + "_c", slug=PREFIX + "_c")
        db.add(c)
        await db.flush()
        mk = lambda name, email, pw=None, mobile=None, extra=None: Employee(company_id=c.id, full_name=name, email=email, mobile_phone=mobile,  # noqa: E731
                                                                          site_password_enc=sp.encrypt(pw) if pw else None, extra_data=extra or {})
        emps = {"dana": mk("דנה כהן", "dana@example.com", "Pw-Dana-1!", "050-1111111", {"floor": "3"}), "ron": mk("רון לוי", "ron@example.com", "Pw-Ron-2!"),
                "nomail": mk("בלי מייל", None, "Pw-3!"), "nopass": mk("בלי סיסמה", "nopass@example.com"), "dup": mk("כפולה", "dana@example.com", "Pw-4!")}
        for e in emps.values():
            db.add(e)
        tokens, ids = {}, {}
        for n, perms in (("sender", {"portfolio.employee_mail": "write", "portfolio.employee_passwords": "read", "portfolio.employees": "write"}),
                         ("nopw", {"portfolio.employee_mail": "write"}), ("tpl", {"portfolio.employee_mail_templates": "write"}),
                         ("tplread", {"portfolio.employee_mail_templates": "read"}), ("none", {"portfolio.kb": "read"})):
            g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
            db.add(g)
            await db.flush()
            u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            await db.flush()
            tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
        doc = DocFile(title=PREFIX + " מדריך", content="<p>שלום מדריך</p>", kind="doc", created_by=PREFIX)
        db.add(doc)
        await db.commit()
        return str(c.id), {k: str(v.id) for k, v in emps.items()}, tokens, str(doc.id)


async def _cleanup():
    async with AsyncSessionLocal() as db:
        ids = [r for r in (await db.execute(select(Company.id).where(Company.name.like(PREFIX + "%")))).scalars().all()]
        if ids:
            await db.execute(delete(EmployeeHistory).where(EmployeeHistory.company_id.in_(ids)))
            await db.execute(delete(Employee).where(Employee.company_id.in_(ids)))
        await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
        await db.execute(delete(DocFile).where(DocFile.created_by == PREFIX))
        await db.execute(delete(EmployeeMailTemplate).where(EmployeeMailTemplate.name.like(PREFIX + "%")))
        await db.execute(delete(EmployeeMailFile).where(EmployeeMailFile.created_by.like(PREFIX + "%")))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


@pytest.fixture(scope="module")
def ctx(app_client):
    try:
        app_client.portal.call(_cleanup)
        cid, emps, tokens, doc = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, cid, emps, tokens, doc
    app_client.portal.call(_cleanup)


@pytest.fixture
def smtp(monkeypatch):
    sent = []

    async def fake_send(p, to, subject, html_body, attachments=None, reply_to=None):
        sent.append({"to": to, "subject": subject, "html": html_body, "attachments": [(a.filename, a.mime_type, len(a.content)) for a in attachments or []]})
        return True, None

    async def fake_smtp(db):
        return SmtpParams(host="smtp.test", port=25, username=None, password=None, sender="portal@test")
    import app.routers.employee_mail as r
    monkeypatch.setattr(r, "send_html", fake_send)
    monkeypatch.setattr(r.system_mail, "system_smtp", fake_smtp)
    return sent


def test_fields_and_templates(ctx):
    client, cid, emps, h, doc = ctx
    assert client.get("/api/employee-mail/fields", headers=h["none"]).status_code == 403
    f = client.get(f"/api/employee-mail/fields?company_id={cid}", headers=h["sender"]).json()
    tokens = {x["token"] for x in f}
    assert {"name", "mail", "phone", "password", "company", "first_name"} <= tokens and next(x for x in f if x["token"] == "password")["sensitive"]

    # the welcome mail is seeded; templates are managed only with the templates permission
    tpl = client.get("/api/employee-mail/templates", headers=h["tplread"]).json()
    welcome = next(t for t in tpl if t["name"].startswith("מייל קבלת פנים"))
    assert "{name}" in welcome["body"] and "{mail}" in welcome["body"] and "{password}" in welcome["body"] and "scall.cloudapps.co.il" in welcome["body"]
    assert client.post("/api/employee-mail/templates", headers=h["tplread"], json={"name": PREFIX + "x"}).status_code == 403
    assert client.post("/api/employee-mail/templates", headers=h["sender"], json={"name": PREFIX + "x"}).status_code == 403
    made = client.post("/api/employee-mail/templates", headers=h["tpl"], json={
        "name": PREFIX + " תבנית", "subject": "שלום {name}\n", "body": "<p>היי {first_name}</p><script>x</script>", "attachments": [{"type": "doc", "id": doc}]}).json()
    assert made["subject"] == "שלום {name}" and "<script" not in made["body"] and made["attachments"][0]["type"] == "doc"
    assert client.post("/api/employee-mail/templates", headers=h["tpl"], json={"name": PREFIX + " ב", "attachments": [{"type": "doc", "id": "11111111-1111-1111-1111-111111111111"}]}).status_code == 422
    upd = client.put(f"/api/employee-mail/templates/{made['id']}", headers=h["tpl"], json={"name": PREFIX + " שונה", "subject": "s", "body": "<p>b</p>"}).json()
    assert upd["name"].endswith("שונה") and upd["attachments"] == []
    assert client.delete(f"/api/employee-mail/templates/{made['id']}", headers=h["tpl"]).status_code == 200
    assert client.delete(f"/api/employee-mail/templates/{made['id']}", headers=h["tpl"]).status_code == 404


def test_preview_and_send(ctx, smtp, app_client):
    client, cid, emps, h, doc = ctx
    base = f"/api/employee-mail/companies/{cid}"
    body = {"employee_ids": [emps["dana"], emps["ron"], emps["nomail"], emps["nopass"], emps["dup"]], "subject": "פרטי כניסה ל-{company} — {name}",
            "body": "<p>שלום {first_name}</p><p>משתמש: {mail}</p><p>סיסמא: {password}</p><p>קומה {floor} · {unknown}</p><p>נייד: {phone}</p>"}
    assert client.post(f"{base}/preview", headers=h["none"], json=body).status_code == 403
    assert client.post(f"{base}/preview", headers=h["nopw"], json=body).status_code == 403            # {password} needs the passwords permission
    pv = client.post(f"{base}/preview", headers=h["sender"], json=body).json()
    by = {r["id"]: r for r in pv["recipients"]}
    assert pv["uses_password"] and pv["can_send"] == 2
    assert "Pw-Dana-1!" not in by[emps["dana"]]["html"] and "••••••" in by[emps["dana"]]["html"]          # the preview never shows a password
    assert by[emps["dana"]]["subject"] == f"פרטי כניסה ל-{PREFIX}_c — דנה כהן" and "קומה 3" in by[emps["dana"]]["html"] and "{unknown}" in by[emps["dana"]]["html"]
    assert by[emps["nomail"]]["reason"] == "אין כתובת מייל תקינה" and by[emps["dup"]]["reason"].startswith("כתובת כפולה")
    assert by[emps["nopass"]]["reason"].startswith("אין סיסמה") and not by[emps["nopass"]]["ok"]
    assert smtp == []                                                                                   # nothing was sent

    # a file from the computer + a document of the library
    up = client.post("/api/employee-mail/files", headers=h["sender"], files={"file": ("guide.pdf", b"%PDF-1.4 test", "application/pdf")}).json()
    assert up["name"] == "guide.pdf" and up["type"] == "file"
    res = client.post(f"{base}/send", headers=h["sender"], json={**body, "attachments": [{"type": "doc", "id": doc}, {"type": "file", "id": up["id"]}]})
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["sent"] == 2 and out["failed"] == 0 and out["skipped"] == 3
    mails = {m["to"][0]: m for m in smtp}
    assert set(mails) == {"dana@example.com", "ron@example.com"}
    d, r = mails["dana@example.com"], mails["ron@example.com"]
    assert "Pw-Dana-1!" in d["html"] and "Pw-Ron-2!" in r["html"] and "Pw-Dana-1!" not in r["html"]      # each gets HIS data
    assert "שלום דנה" in d["html"] and "שלום רון" in r["html"] and "קומה 3" in d["html"] and "050-1111111" in d["html"]
    assert d["subject"] == f"פרטי כניסה ל-{PREFIX}_c — דנה כהן"
    assert {a[0] for a in d["attachments"]} == {PREFIX + " מדריך.pdf", "guide.pdf"} and any(a[1] == "application/pdf" for a in d["attachments"])

    # the history and the audit say it was sent — never the password
    async def rows():
        async with AsyncSessionLocal() as db:
            hist = (await db.execute(select(EmployeeHistory).where(EmployeeHistory.action == "mail", EmployeeHistory.company_id == cid))).scalars().all()
            aud = (await db.execute(text("SELECT details::text FROM audit_logs WHERE action='EMPLOYEE_MAIL_SEND' AND user_name=:u"), {"u": PREFIX + "_sender"})).scalars().all()
            return hist, aud
    hist, aud = client.portal.call(rows)
    assert len(hist) == 2 and all("Pw-" not in (x.note or "") for x in hist) and "פרטי כניסה" in hist[0].note
    assert aud and "Pw-" not in aud[0] and '"with_password": true' in aud[0]


def test_send_rules(ctx, smtp, monkeypatch):
    client, cid, emps, h, doc = ctx
    base = f"/api/employee-mail/companies/{cid}"
    plain = {"employee_ids": [emps["dana"]], "subject": "שלום", "body": "<p>היי {name}</p>"}
    # without {password} the passwords permission is not needed
    assert client.post(f"{base}/send", headers=h["nopw"], json=plain).json()["sent"] == 1
    assert client.post(f"{base}/send", headers=h["none"], json=plain).status_code == 403
    assert client.post(f"{base}/send", headers=h["nopw"], json={**plain, "employee_ids": [emps["nomail"]]}).status_code == 422       # nobody to send to
    assert client.post(f"{base}/send", headers=h["nopw"], json={**plain, "attachments": [{"type": "doc", "id": "11111111-1111-1111-1111-111111111111"}]}).status_code == 422
    import uuid
    assert client.post(f"{base}/send", headers=h["nopw"], json={**plain, "employee_ids": [str(uuid.uuid4()) for _ in range(101)]}).status_code == 422
    # «חתימה למיילים» of the sender (owner 2026-11-28): added by default (its picture inline), «signature: false» leaves it out
    import io
    from PIL import Image
    pic = io.BytesIO(); Image.new("RGB", (200, 80), "navy").save(pic, "JPEG")
    client.put("/api/users/me/signature", headers=h["nopw"], json={"text": "רוני — תמיכה"})
    client.post("/api/users/me/signature/image", headers=h["nopw"], files={"file": ("s.jpg", pic.getvalue(), "image/jpeg")})
    try:
        pv = client.post(f"{base}/preview", headers=h["nopw"], json=plain).json()
        assert "רוני — תמיכה" in pv["recipients"][0]["html"] and "data:image/jpeg" in pv["recipients"][0]["html"]
        client.post(f"{base}/send", headers=h["nopw"], json=plain)
        assert "רוני — תמיכה" in smtp[-1]["html"] and "cid:sig-" in smtp[-1]["html"] and smtp[-1]["attachments"][-1][0] == "signature.jpg"
        client.post(f"{base}/send", headers=h["nopw"], json={**plain, "signature": False})
        assert "רוני — תמיכה" not in smtp[-1]["html"] and not smtp[-1]["attachments"]
    finally:
        client.put("/api/users/me/signature", headers=h["nopw"], json={"text": ""})
        client.delete("/api/users/me/signature/image", headers=h["nopw"])

    from app.services.domain_email_service import SmtpNotConfigured
    import app.routers.employee_mail as r

    async def no_smtp(db):
        raise SmtpNotConfigured("שרת הדואר היוצא של המערכת לא הוגדר")
    monkeypatch.setattr(r.system_mail, "system_smtp", no_smtp)
    assert client.post(f"{base}/send", headers=h["nopw"], json=plain).status_code == 409
