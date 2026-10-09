"""
«נהלי החברה» (routers/knowledge.py, docs/PROJECT_STATE.md §5.4): up to two procedure articles per company; only
portfolio.procedures sets them and changes / deletes them (also their files and versions); everyone with
portfolio.kb reads them; the company home lists them. Temporary companies / users «rbactest_kbp…».
"""
import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.user import User
from app.models.user_group import UserGroup

PREFIX = "rbactest_kbp"


async def _setup():
    async with AsyncSessionLocal() as db:
        c = Company(name=PREFIX + "_c", slug=PREFIX + "_c")
        db.add(c)
        tokens = {}
        for n, perms in (("writer", {"portfolio.kb": "write", "portfolio.home": "read"}),
                         ("boss", {"portfolio.kb": "write", "portfolio.procedures": "write", "portfolio.home": "read"}),
                         ("reader", {"portfolio.kb": "read"})):
            g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
            db.add(g)
            await db.flush()
            u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com",
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            await db.flush()
            tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
        await db.commit()
        return str(c.id), tokens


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
        cid, tokens = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, cid, tokens
    app_client.portal.call(_cleanup)


def test_procedures(ctx):
    client, cid, h = ctx
    base = f"/api/companies/{cid}/articles"
    new = lambda who, title, proc=False: client.post(base, headers=h[who], json={"title": title, "content": "<p>x</p>", "tags": [], "is_procedure": proc})

    # only the permission creates or marks a procedure
    assert new("writer", "נוהל 1", True).status_code == 403
    p1 = new("boss", "נוהל 1", True).json()
    assert p1["is_procedure"] and p1["updated_by"] == f"{PREFIX}_boss"
    plain = new("writer", "מאמר רגיל").json()["id"]
    assert client.put(f"{base}/{plain}/procedure", headers=h["writer"], json={"is_procedure": True}).status_code == 403
    assert client.put(f"{base}/{plain}/procedure", headers=h["boss"], json={"is_procedure": True}).json()["is_procedure"]
    # at most two
    r = new("boss", "נוהל 3", True)
    assert r.status_code == 409 and "2" in r.json()["detail"]
    other = new("writer", "עוד מאמר").json()["id"]
    assert client.put(f"{base}/{other}/procedure", headers=h["boss"], json={"is_procedure": True}).status_code == 409

    # everyone with the KB reads them; only the permission changes / deletes them and their files / versions
    assert client.get(f"{base}/{p1['id']}", headers=h["reader"]).json()["is_procedure"]
    assert client.put(f"{base}/{p1['id']}", headers=h["writer"], json={"title": "שונה"}).status_code == 403
    assert client.delete(f"{base}/{p1['id']}", headers=h["writer"]).status_code == 403
    up = client.post(f"/api/articles/{p1['id']}/attachments", headers=h["writer"], files={"file": ("a.txt", b"x", "text/plain")})
    assert up.status_code == 403
    assert client.put(f"{base}/{p1['id']}", headers=h["boss"], json={"title": "נוהל 1 — מעודכן"}).status_code == 200
    vid = client.get(f"{base}/{p1['id']}/versions", headers=h["boss"]).json()[0]["id"]
    assert client.post(f"{base}/{p1['id']}/versions/{vid}/restore", headers=h["writer"]).status_code == 403
    # a normal article is unchanged for writers
    assert client.put(f"{base}/{other}", headers=h["writer"], json={"title": "עוד מאמר 2"}).status_code == 200

    # the tree and the company home show them
    tree = {a["id"]: a for a in client.get(f"/api/companies/{cid}/kb", headers=h["writer"]).json()["articles"]}
    assert tree[p1["id"]]["is_procedure"] and tree[plain]["is_procedure"] and not tree[other]["is_procedure"]
    home = client.get(f"/api/portfolio-home/{cid}", headers=h["writer"]).json()
    assert {x["id"] for x in home["kb"]["procedures"]} == {p1["id"], plain}

    # back to a normal article — then a writer may change it again
    assert client.put(f"{base}/{plain}/procedure", headers=h["boss"], json={"is_procedure": False}).json()["is_procedure"] is False
    assert client.put(f"{base}/{plain}", headers=h["writer"], json={"title": "רגיל שוב"}).status_code == 200
    assert client.delete(f"{base}/{p1['id']}", headers=h["boss"]).status_code == 200
