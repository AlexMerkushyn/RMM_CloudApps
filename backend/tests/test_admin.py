"""
«ניהול» (docs/ADMIN_MODULE.md): system SMTP and where mail goes out from (services/system_mail.py,
routers/smtp_config.py), ticket notifications, companies (slug, parent cycles, delete, Excel import),
/system/overview. Sending is faked; the smtp_configs rows are restored after the module.
Temporary users / groups / companies: admtest*.
"""
import io
import smtplib
import uuid

import openpyxl
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.employee import Employee
from app.models.smtp import SmtpConfig
from app.models.ticket import Ticket
from app.models.user import User
from app.models.user_group import UserGroup
from app.routers import smtp_config as smtp_router
from app.services import domain_email_service as des
from app.services import notification_service, system_mail

PREFIX = "admtest"


# ---------- sending: security modes ----------

class FakeServer:
    log = []

    def __init__(self, host, port, timeout=None, context=None, ssl_mode=False):
        FakeServer.log.append(("ssl" if ssl_mode else "plain", host, port))

    def ehlo(self): pass
    def starttls(self, context=None): FakeServer.log.append(("starttls",))
    def login(self, u, p): FakeServer.log.append(("login", u))
    def send_message(self, msg): FakeServer.log.append(("send", msg["From"], msg["To"]))
    def quit(self): pass


@pytest.fixture
def fake_smtplib(monkeypatch):
    FakeServer.log = []
    monkeypatch.setattr(smtplib, "SMTP", lambda h, p, timeout=None: FakeServer(h, p))
    monkeypatch.setattr(smtplib, "SMTP_SSL", lambda h, p, timeout=None, context=None: FakeServer(h, p, ssl_mode=True))
    return FakeServer.log


def _params(**kw):
    base = dict(host="smtp.example.com", port=587, username="u", password="p", sender="noreply@example.com")
    base.update(kw)
    return des.SmtpParams(**base)


def test_security_modes(fake_smtplib):
    des._send(_params(security="ssl", port=2465), ["a@example.com"], "s", "<p>x</p>")
    assert fake_smtplib[0] == ("ssl", "smtp.example.com", 2465)
    fake_smtplib.clear()
    des._send(_params(security="starttls", port=2525), ["a@example.com"], "s", "<p>x</p>")
    assert fake_smtplib[1] == ("starttls",)
    fake_smtplib.clear()
    # relay without login, no TLS
    des._send(_params(security="none", port=25, username=None, password=None, sender_name="פורטל שירות"), ["a@example.com"], "s", "x")
    assert [e[0] for e in fake_smtplib] == ["plain", "send"]
    assert "noreply@example.com" in fake_smtplib[-1][1] and "=?utf-8?" in fake_smtplib[-1][1]
    fake_smtplib.clear()
    # the domain module's params (no security) keep the old port rules
    des._send(_params(port=465), ["a@example.com"], "s", "x")
    assert fake_smtplib[0][0] == "ssl"


def test_params_from_config():
    cfg = SmtpConfig(host="h", port=465, username=None, password_enc=None, sender_email="s@example.com",
                     use_tls=False, verify_certs=False, security=None, sender_name="Portal")
    p = system_mail.params_from(cfg)
    assert p.security == "ssl" and p.verify is False and p.password is None and p.sender_name == "Portal"
    assert system_mail.split_recipients("a@x.com; b@x.com,, ") == ["a@x.com", "b@x.com"]


def test_ticket_mail_html():
    t = Ticket(id=uuid.uuid4(), company_id=uuid.uuid4(), ticket_type="תקלה", form_data={"name": "<b>דנה</b>", "urgent": True})
    subject, body = notification_service.build_ticket_mail(t, "חברה", {"properties": {"name": {"title": "שם"}}})
    assert subject == "קריאת שירות חדשה — חברה — תקלה"
    assert 'dir="rtl"' in body and "&lt;b&gt;דנה" in body and ">שם<" in body and ">כן<" in body


# ---------- API ----------

@pytest.fixture(scope="module")
def ctx(app_client):
    async def save_rows():
        async with AsyncSessionLocal() as db:
            return [dict(r) for r in (await db.execute(SmtpConfig.__table__.select())).mappings().all()]

    async def restore_rows(rows):
        async with AsyncSessionLocal() as db:
            await db.execute(SmtpConfig.__table__.delete())
            for r in rows:
                await db.execute(SmtpConfig.__table__.insert().values(**r))
            await db.commit()

    async def cleanup():
        async with AsyncSessionLocal() as db:
            ids = select(Company.id).where(Company.name.like(PREFIX + "%"))
            await db.execute(delete(Ticket).where(Ticket.company_id.in_(ids)))
            await db.execute(delete(Employee).where(Employee.company_id.in_(ids)))
            await db.execute(delete(SmtpConfig).where(SmtpConfig.company_id.in_(ids)))
            await db.execute(Company.__table__.update().where(Company.name.like(PREFIX + "%")).values(parent_id=None))
            await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            admin = UserGroup(name=PREFIX + "_a", permissions=normalize_permissions({"companies": "write", "system.smtp": "write"}))
            reader = UserGroup(name=PREFIX + "_r", permissions=normalize_permissions({"tickets.submit": "write"}))
            db.add_all([admin, reader])
            await db.flush()
            tokens = {}
            for n, g in (("a", admin), ("r", reader)):
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = security.create_user_token(u)
            await db.commit()
            return tokens

    try:
        saved = app_client.portal.call(save_rows)
        app_client.portal.call(cleanup)
        tokens = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, {k: {"Authorization": f"Bearer {t}"} for k, t in tokens.items()}
    app_client.portal.call(cleanup)
    app_client.portal.call(restore_rows, saved)


@pytest.fixture
def outbox(monkeypatch):
    sent = []

    async def fake_send(p, to, subject, html_body, attachments=None, reply_to=None):
        sent.append({"params": p, "to": to, "subject": subject, "html": html_body})
        return True, None

    monkeypatch.setattr(smtp_router, "send_html", fake_send)
    monkeypatch.setattr(notification_service, "send_html", fake_send)
    return sent


def test_system_smtp_crud_and_test(ctx, outbox):
    client, h = ctx
    client.portal.call(_clear_system)
    assert client.get("/api/smtp/global", headers=h["a"]).json()["configured"] is False
    # no system SMTP → services fail with the «ניהול» hint, without the domain module fallback
    with pytest.raises(des.SmtpNotConfigured, match="ניהול"):
        client.portal.call(_resolve_any)
    body = {"host": "smtp.example.com", "port": 465, "security": "ssl", "username": "mailer", "password": "Secret-1",
            "sender_email": "noreply@example.com", "sender_name": "פורטל", "recipients": "ops@example.com; it@example.com"}
    r = client.put("/api/smtp/global", headers=h["a"], json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["configured"] and out["is_password_set"] and out["security"] == "ssl" and "password" not in out
    assert out["recipients"] == "ops@example.com, it@example.com"
    # saving without a password keeps it
    r = client.put("/api/smtp/global", headers=h["a"], json={**body, "password": ""})
    assert r.json()["is_password_set"]
    p = client.portal.call(_resolve_any)
    assert p.password == "Secret-1" and p.security == "ssl" and p.sender_name == "פורטל"
    # bad recipient
    assert client.put("/api/smtp/global", headers=h["a"], json={**body, "recipients": "nope"}).status_code == 422
    # test: to the current user by default, to a given address, with typed values
    r = client.post("/api/smtp/global/test", headers=h["a"], json={})
    assert r.json()["to"] == f"{PREFIX}_a@example.com" and outbox[-1]["params"].password == "Secret-1"
    r = client.post("/api/smtp/global/test", headers=h["a"], json={"to": "x@example.com", "server": {**body, "host": "other.example.com", "password": ""}})
    assert outbox[-1]["to"] == ["x@example.com"] and outbox[-1]["params"].host == "other.example.com" and outbox[-1]["params"].password == "Secret-1"
    # relay without login
    r = client.put("/api/smtp/global", headers=h["a"], json={**body, "username": "", "security": "none", "port": 25})
    assert not r.json()["is_password_set"]
    assert client.get("/api/smtp/global", headers=h["r"]).status_code == 403
    ov = client.get("/api/smtp/overview", headers=h["a"]).json()
    assert ov["system"]["configured"] and {u["key"] for u in ov["usage"]} >= {"user_mail", "tickets", "domains", "mail2priority"}


async def _clear_system():
    async with AsyncSessionLocal() as db:
        await db.execute(delete(SmtpConfig).where(SmtpConfig.company_id.is_(None)))
        await db.commit()


async def _resolve_any():
    async with AsyncSessionLocal() as db:
        return await des.resolve_any_smtp(db)


def test_company_mail_and_ticket_notification(ctx, outbox):
    client, h = ctx
    client.put("/api/smtp/global", headers=h["a"], json={"host": "sys.example.com", "port": 587, "security": "starttls",
                                                         "username": "", "sender_email": "sys@example.com", "recipients": "all@example.com"})
    c = client.post("/api/companies/", headers=h["a"], json={"name": PREFIX + " Mail"}).json()
    cid = c["id"]
    assert client.get(f"/api/companies/{cid}/smtp", headers=h["a"]).json()["configured"] is False
    r = client.put(f"/api/companies/{cid}/smtp", headers=h["a"], json={"recipients": "boss@example.com"})
    assert r.status_code == 200 and r.json()["recipients"] == "boss@example.com" and not r.json()["own_server"]

    async def ticket():
        async with AsyncSessionLocal() as db:
            t = Ticket(company_id=uuid.UUID(cid), ticket_type="תקלה", form_data={"x": 1})
            db.add(t)
            await db.commit()
            return str(t.id)

    tid = client.portal.call(ticket)
    client.portal.call(notification_service.NotificationService.send_ticket_notification, tid)
    assert outbox[-1]["to"] == ["boss@example.com"] and outbox[-1]["params"].host == "sys.example.com"
    # own server of the company
    r = client.put(f"/api/companies/{cid}/smtp", headers=h["a"], json={"recipients": "boss@example.com", "own_server": True,
                   "server": {"host": "own.example.com", "port": 25, "security": "none", "sender_email": "c@example.com"}})
    assert r.json()["own_server"]
    client.portal.call(notification_service.NotificationService.send_ticket_notification, tid)
    assert outbox[-1]["params"].host == "own.example.com"
    rows = client.get("/api/smtp/overview", headers=h["a"]).json()["companies"]
    assert any(x["company_id"] == cid and x["own_server"] for x in rows)
    assert client.delete(f"/api/companies/{cid}/smtp", headers=h["a"]).status_code == 200
    client.portal.call(notification_service.NotificationService.send_ticket_notification, tid)
    assert outbox[-1]["to"] == ["all@example.com"]


def test_company_slug_parent_and_delete(ctx):
    client, h = ctx
    a = client.post("/api/companies/", headers=h["a"], json={"name": f"  {PREFIX}   Alpha  ", "slug": ""}).json()
    assert a["name"] == f"{PREFIX} Alpha" and a["slug"] == f"{PREFIX}-alpha"
    heb = client.post("/api/companies/", headers=h["a"], json={"name": PREFIX + " חברה"}).json()
    assert heb["slug"] == PREFIX
    r = client.post("/api/companies/", headers=h["a"], json={"name": PREFIX + " dup", "slug": a["slug"]})
    assert r.status_code == 409
    assert client.post("/api/companies/", headers=h["a"], json={"name": PREFIX + " x", "slug": "Bad Slug"}).status_code == 422
    assert client.post("/api/companies/", headers=h["a"], json={"name": "   "}).status_code == 422
    b = client.post("/api/companies/", headers=h["a"], json={"name": PREFIX + " Beta", "parent_id": a["id"]}).json()
    # cycle: Alpha under its own child
    r = client.put(f"/api/companies/{a['id']}", headers=h["a"], json={"parent_id": b["id"]})
    assert r.status_code == 422 and "מעגל" in r.json()["detail"]
    assert client.put(f"/api/companies/{a['id']}", headers=h["a"], json={"parent_id": a["id"]}).status_code == 422
    r = client.put(f"/api/companies/{b['id']}", headers=h["a"], json={"is_active": False})
    assert r.json()["is_active"] is False
    names = [c["name"] for c in client.get("/api/companies/?active_only=true", headers=h["r"]).json()]
    assert f"{PREFIX} Alpha" in names and f"{PREFIX} Beta" not in names
    # usage + delete with employees and tickets (no DB cascade); the child becomes top-level
    async def add_data():
        async with AsyncSessionLocal() as db:
            db.add(Employee(company_id=uuid.UUID(a["id"]), full_name="x y"))
            db.add(Ticket(company_id=uuid.UUID(a["id"]), ticket_type="t", form_data={}))
            await db.commit()
    client.portal.call(add_data)
    u = client.get(f"/api/companies/{a['id']}/usage", headers=h["a"]).json()
    assert u["employees"] == 1 and u["tickets"] == 1 and u["children"] == 1
    stats = {s["company_id"]: s for s in client.get("/api/companies/stats", headers=h["a"]).json()}
    assert stats[a["id"]]["employees"] == 1
    assert client.delete(f"/api/companies/{a['id']}", headers=h["r"]).status_code == 403
    assert client.delete(f"/api/companies/{a['id']}", headers=h["a"]).status_code == 200
    assert client.get(f"/api/companies/{b['id']}", headers=h["a"]).json()["parent_id"] is None


def test_company_list_has_no_limit(ctx):
    client, h = ctx

    async def many():
        async with AsyncSessionLocal() as db:
            for i in range(105):
                db.add(Company(name=f"{PREFIX} bulk {i:03}", slug=f"{PREFIX}-bulk-{i:03}", employee_settings={}, portfolio_data={}))
            await db.commit()
    client.portal.call(many)
    names = [c["name"] for c in client.get("/api/companies/", headers=h["a"]).json()]
    assert sum(n.startswith(f"{PREFIX} bulk") for n in names) == 105


def test_company_excel_import(ctx):
    client, h = ctx
    client.post("/api/companies/", headers=h["a"], json={"name": PREFIX + " Exists", "slug": PREFIX + "-exists"})
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["שם חברה", "מזהה", "חברת אם", "פעילה", "שם מלא"])   # "שם מלא" must not be taken as the name
    ws.append([PREFIX + " Parent", PREFIX + "-parent", "", "כן", "zzz"])
    ws.append([PREFIX + " Child", "", PREFIX + "-parent", "לא", "zzz"])
    ws.append([PREFIX + " exists", "", "", "", ""])
    ws.append([PREFIX + " Bad", "Bad Slug", "", "", ""])
    ws.append([PREFIX + " Orphan", "", "nope", "", ""])
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post("/api/companies/import-excel", headers=h["a"],
                    files={"file": ("c.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert r.status_code == 200, r.text
    res = r.json()
    assert (res["imported"], res["skipped"], res["errors"]) == (3, 1, 1)
    companies = {c["name"]: c for c in client.get("/api/companies/", headers=h["a"]).json()}
    parent, child = companies[PREFIX + " Parent"], companies[PREFIX + " Child"]
    assert child["parent_id"] == parent["id"] and child["is_active"] is False and child["slug"].startswith(PREFIX + "-child")
    assert "לא נמצאה" in [x for x in res["rows"] if x["name"] == PREFIX + " Orphan"][0]["message"]
    r = client.post("/api/companies/import-excel", headers=h["a"], files={"file": ("c.csv", "foo,bar\n1,2\n".encode(), "text/csv")})
    assert r.status_code == 400 and "שם החברה" in r.json()["detail"]
    assert client.get("/api/companies/import-template", headers=h["a"]).status_code == 200


def test_system_overview(ctx):
    client, h = ctx
    r = client.get("/api/system/overview", headers=h["a"])
    assert r.status_code == 200
    d = r.json()
    assert d["version"] and "total" in d["companies"] and "configured" in d["smtp"] and d["is_superuser"] is False
    assert client.get("/api/system/overview", headers=h["r"]).status_code == 403
