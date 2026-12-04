"""
«נהלי עבודה» (routers/work_procedures.py, docs/WORK_PROCEDURES.md, owner 2026-10-21): three levels, rich text, «read,
understand and approve» for chosen users with a due date and a quiz whose answers never reach who takes it; permission
portfolio.work_procedures (read / write); adding and deleting have their own permissions portfolio.work_procedures_add /
portfolio.work_procedures_delete (owner 2026-12-04). Temporary companies / users «rbactest_wp…»; e-mails are recorded, never sent.
"""
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.user import User
from app.models.user_group import UserGroup

PREFIX = "rbactest_wp"


async def _setup():
    async with AsyncSessionLocal() as db:
        c = Company(name=PREFIX + "_c", slug=PREFIX + "_c")
        db.add(c)
        tokens, ids = {}, {}
        wp = "portfolio.work_procedures"
        for n, perms in (("writer", {wp: "write", wp + "_add": "write", wp + "_delete": "write"}), ("reader", {wp: "read"}),
                         ("none", {"portfolio.kb": "read"}),
                         # owner 2026-12-04: write alone neither adds nor deletes; add / delete work on top of read
                         ("editor", {wp: "write"}), ("adder", {wp: "read", wp + "_add": "write"}),
                         ("deleter", {wp: "read", wp + "_delete": "write"}), ("add_only", {wp + "_add": "write", wp + "_delete": "write"})):
            g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
            db.add(g)
            await db.flush()
            u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            await db.flush()
            tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            ids[n] = str(u.id)
        await db.commit()
        return str(c.id), tokens, ids


async def _cleanup():
    async with AsyncSessionLocal() as db:
        await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


@pytest.fixture(scope="module")
def ctx(app_client):
    try:
        app_client.portal.call(_cleanup)
        cid, tokens, ids = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, cid, tokens, ids
    app_client.portal.call(_cleanup)


def test_work_procedures(ctx, monkeypatch):
    client, cid, h, ids = ctx
    sent = []

    async def fake_mail(db, to, subject, html):
        sent.append((to, subject, html))
    import app.routers.internal_kms as kms
    monkeypatch.setattr(kms, "_mail", fake_mail)
    base = f"/api/companies/{cid}/work-procedures"
    assert client.get(base, headers=h["none"]).status_code == 403
    assert client.post(base, headers=h["reader"], json={"title": "x"}).status_code == 403
    users = {u["id"] for u in client.get("/api/work-procedures/assignable-users", headers=h["writer"]).json()}
    assert ids["reader"] in users and ids["none"] not in users

    quiz = [{"q": "מה עושים קודם?", "options": ["גיבוי", "מחיקה"], "correct": 0}]
    body = {"level": "critical", "title": "גיבוי לפני שינוי", "content": "<p>תמיד גיבוי</p><script>alert(1)</script>",
            "assignees": [ids["reader"], ids["none"]], "confirm_due_at": "2026-12-31", "confirm_quiz": quiz}
    r = client.post(base, headers=h["writer"], json=body)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["level"] == "critical" and "<script" not in p["content"] and p["assignees"] == [ids["reader"]]   # «none» cannot read it
    assert sent and sent[-1][0] == [f"{PREFIX}_reader@example.com"] and "לקריאה ואישור" in sent[-1][1] and f"/procedures?open={p['id']}" in sent[-1][2]
    client.post(base, headers=h["writer"], json={"level": "other", "title": "נוהל נוסף"})
    client.post(base, headers=h["writer"], json={"level": "important", "title": "נוהל חשוב"})
    lst = client.get(base, headers=h["reader"]).json()
    assert {x["level"] for x in lst} == {"critical", "important", "other"}
    mine = next(x for x in lst if x["id"] == p["id"])
    assert mine["my"]["status"] == "pending" and "confirmations" not in mine
    # the reader sees the quiz without the answers
    one = client.get(f"{base}/{p['id']}", headers=h["reader"]).json()
    assert one["confirm_quiz"] == [{"q": "מה עושים קודם?", "options": ["גיבוי", "מחיקה"]}] and not one["can_edit"]
    assert client.get("/api/work-procedures/mine", headers=h["reader"]).json()[0]["id"] == p["id"]
    bell = client.get("/api/notifications", headers=h["reader"]).json()
    bell = bell.get("items", bell) if isinstance(bell, dict) else bell
    assert any(i["kind"] == "procedures" and i["link"] == f"/portfolio/{cid}/procedures" for i in bell)
    # a question needs its text; a wrong quiz answer is not an approval; the right one is
    assert client.post(f"{base}/{p['id']}/confirm", headers=h["reader"], json={"status": "question"}).status_code == 422
    r = client.post(f"{base}/{p['id']}/confirm", headers=h["reader"], json={"status": "confirmed", "answers": [1]}).json()
    assert r["ok"] is False and r["wrong"] == [0]
    assert client.post(f"{base}/{p['id']}/confirm", headers=h["reader"], json={"status": "confirmed", "answers": [0]}).json()["status"] == "confirmed"
    assert client.post(f"{base}/{p['id']}/confirm", headers=h["writer"], json={"status": "confirmed"}).status_code == 409   # not asked
    conf = client.get(f"{base}/{p['id']}/confirmations", headers=h["writer"]).json()
    assert conf[0]["status"] == "confirmed" and conf[0]["quiz_attempts"] == 2
    assert client.get(f"{base}/{p['id']}/confirmations", headers=h["reader"]).status_code == 403
    # a real change: everyone answers again (an e-mail «עודכן»)
    r = client.put(f"{base}/{p['id']}", headers=h["writer"], json={"content": "<p>שונה</p>", "reconfirm": True})
    assert r.status_code == 200 and "עודכן" in sent[-1][1]
    assert client.get(f"{base}/{p['id']}/confirmations", headers=h["writer"]).json()[0]["status"] == "pending"
    assert client.post(f"{base}/{p['id']}/remind", headers=h["writer"]).json()["sent"] == 1
    # order: drag between columns
    lst = client.get(base, headers=h["writer"]).json()
    other = next(x for x in lst if x["level"] == "other")
    assert client.put(f"{base}/order", headers=h["writer"], json=[{"id": other["id"], "level": "important", "order": 0}]).status_code == 200
    assert next(x for x in client.get(base, headers=h["writer"]).json() if x["id"] == other["id"])["level"] == "important"
    # another company's procedure is 404
    assert client.get(f"/api/companies/00000000-0000-0000-0000-000000000000/work-procedures/{p['id']}", headers=h["writer"]).status_code == 404
    assert client.delete(f"{base}/{p['id']}", headers=h["reader"]).status_code == 403
    assert client.delete(f"{base}/{p['id']}", headers=h["writer"]).status_code == 200
    assert client.get("/api/work-procedures/mine", headers=h["reader"]).json() == []


async def _family():
    async with AsyncSessionLocal() as db:
        main = Company(name=PREFIX + "_main", slug=PREFIX + "-main")
        db.add(main)
        await db.flush()
        child = Company(name=PREFIX + "_child", slug=PREFIX + "-child", parent_id=main.id)
        db.add(child)
        await db.flush()
        grandchild = Company(name=PREFIX + "_grand", slug=PREFIX + "-grand", parent_id=child.id)
        db.add(grandchild)
        await db.commit()
        return str(main.id), str(child.id), str(grandchild.id)


def test_main_company_procedures_shown_in_children(ctx, monkeypatch):
    """Owner 2026-11-26: every procedure of the main company is shown in its child companies too — read and approve there,
    edited / ordered / deleted only in its own company; an unrelated company does not see it."""
    client, cid, h, ids = ctx
    import app.routers.internal_kms as kms

    async def fake_mail(db, to, subject, html):
        return None
    monkeypatch.setattr(kms, "_mail", fake_mail)
    main, child, grand = client.portal.call(_family)
    r = client.post(f"/api/companies/{main}/work-procedures", headers=h["writer"],
                    json={"level": "important", "title": "נוהל של הראשית", "content": "<p>לכולם</p>", "assignees": [ids["reader"]]})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    own = client.post(f"/api/companies/{child}/work-procedures", headers=h["writer"], json={"level": "important", "title": "נוהל של הבת"}).json()

    rows = client.get(f"/api/companies/{child}/work-procedures", headers=h["writer"]).json()
    assert [x["title"] for x in rows] == ["נוהל של הבת", "נוהל של הראשית"]          # own first
    inh = rows[1]
    assert inh["inherited"] == {"company_id": main, "company": PREFIX + "_main"} and inh["can_edit"] is False
    assert rows[0]["inherited"] is None and rows[0]["can_edit"] is True
    # a grandchild sees it too; the main company itself shows it as its own; an unrelated company does not
    assert any(x["id"] == pid and x["inherited"]["company_id"] == main for x in client.get(f"/api/companies/{grand}/work-procedures", headers=h["reader"]).json())
    assert next(x for x in client.get(f"/api/companies/{main}/work-procedures", headers=h["writer"]).json() if x["id"] == pid)["inherited"] is None
    assert all(x["id"] != pid for x in client.get(f"/api/companies/{cid}/work-procedures", headers=h["writer"]).json())
    assert client.get(f"/api/companies/{cid}/work-procedures/{pid}", headers=h["reader"]).status_code == 404

    # read and approve from the child
    one = client.get(f"/api/companies/{child}/work-procedures/{pid}", headers=h["reader"])
    assert one.status_code == 200 and "לכולם" in one.json()["content"] and one.json()["inherited"]["company_id"] == main
    ok = client.post(f"/api/companies/{child}/work-procedures/{pid}/confirm", headers=h["reader"], json={"status": "confirmed"})
    assert ok.status_code == 200 and ok.json()["ok"] is True

    # never changed from the child
    assert client.put(f"/api/companies/{child}/work-procedures/{pid}", headers=h["writer"], json={"title": "x"}).status_code == 404
    assert client.delete(f"/api/companies/{child}/work-procedures/{pid}", headers=h["writer"]).status_code == 404
    assert client.put(f"/api/companies/{child}/work-procedures/order", headers=h["writer"],
                      json=[{"id": pid, "level": "critical", "order": 1}]).status_code == 404
    assert client.put(f"/api/companies/{child}/work-procedures/order", headers=h["writer"],
                      json=[{"id": own["id"], "level": "important", "order": 1}]).status_code == 200
    assert client.get(f"/api/companies/{main}/work-procedures/{pid}", headers=h["writer"]).json()["title"] == "נוהל של הראשית"


def test_add_and_delete_are_own_permissions(ctx, monkeypatch):
    """Owner 2026-12-04: «הוספת נהלי עבודה» and «מחיקת נהלי עבודה» are separate from «נהלי עבודה» write (which still edits)."""
    client, cid, h, ids = ctx
    import app.routers.internal_kms as kms

    async def fake_mail(db, to, subject, html):
        return None
    monkeypatch.setattr(kms, "_mail", fake_mail)
    base = f"/api/companies/{cid}/work-procedures"
    # write without add: no new procedure; add without read of the tab: none either
    assert client.post(base, headers=h["editor"], json={"title": "בלי הוספה"}).status_code == 403
    assert client.post(base, headers=h["add_only"], json={"title": "בלי צפייה"}).status_code == 403
    # add on top of read: adds (and may pick who approves), but does not edit — that stays write
    assert client.get("/api/work-procedures/assignable-users", headers=h["adder"]).status_code == 200
    assert client.get("/api/work-procedures/assignable-users", headers=h["deleter"]).status_code == 403
    r = client.post(base, headers=h["adder"], json={"level": "other", "title": "נוהל מהמוסיף", "assignees": [ids["reader"]]})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert r.json()["can_edit"] is False
    assert [c["user_id"] for c in client.get(f"{base}/{pid}/confirmations", headers=h["editor"]).json()] == [ids["reader"]]
    assert client.put(f"{base}/{pid}", headers=h["adder"], json={"title": "x"}).status_code == 403
    assert client.put(f"{base}/{pid}", headers=h["editor"], json={"title": "נוהל ערוך"}).status_code == 200
    # delete: write alone, add or delete without read of the tab cannot; delete on top of read can
    for n in ("editor", "adder", "add_only", "reader"):
        assert client.delete(f"{base}/{pid}", headers=h[n]).status_code == 403, n
    assert client.delete(f"{base}/{pid}", headers=h["deleter"]).status_code == 200
    assert all(x["id"] != pid for x in client.get(base, headers=h["reader"]).json())
