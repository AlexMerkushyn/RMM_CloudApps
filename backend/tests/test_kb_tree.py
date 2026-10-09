"""
KB tree of a company (routers/knowledge.py): folders stay inside their company and never form a
cycle, reorder accepts only the company's items, deleting a folder moves its content one level up,
and pin / move through reorder creates no article version. Against the configured database with
temporary companies and users rbactest_kbt*.
"""
import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.user import User
from app.models.user_group import UserGroup

PREFIX = "rbactest_kbt"


async def _setup():
    async with AsyncSessionLocal() as db:
        a = Company(name=PREFIX + "_a", slug=PREFIX + "_a")
        b = Company(name=PREFIX + "_b", slug=PREFIX + "_b")
        g = UserGroup(name=PREFIX + "_w", permissions=normalize_permissions({"portfolio.kb": "write"}))
        db.add_all([a, b, g])
        await db.flush()
        u = User(username=PREFIX + "_w", email=PREFIX + "_w@example.com",
                 hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
        db.add(u)
        await db.commit()
        return str(a.id), str(b.id), security.create_user_token(u)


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
        a, b, token = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, a, b, {"Authorization": f"Bearer {token}"}
    app_client.portal.call(_cleanup)


def _folder(client, h, company, name, parent=None):
    r = client.post(f"/api/companies/{company}/folders", headers=h, json={"name": name, "parent_id": parent})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _article(client, h, company, title, folder=None):
    r = client.post(f"/api/companies/{company}/articles", headers=h,
                    json={"title": title, "content": "<p>x</p>", "tags": [], "folder_id": folder})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _tree(client, h, company):
    t = client.get(f"/api/companies/{company}/kb", headers=h).json()
    return {f["id"]: f for f in t["folders"]}, {a["id"]: a for a in t["articles"]}


def test_folder_cycles_and_foreign_parents_are_rejected(ctx):
    client, a, b, h = ctx
    root = _folder(client, h, a, "root")
    child = _folder(client, h, a, "child", root)
    grand = _folder(client, h, a, "grand", child)
    foreign = _folder(client, h, b, "foreign")

    # a folder into its own descendant (the tree used to lose the whole branch)
    r = client.put(f"/api/companies/{a}/folders/{root}", headers=h, json={"parent_id": grand})
    assert r.status_code == 400
    assert client.put(f"/api/companies/{a}/folders/{root}", headers=h, json={"parent_id": root}).status_code == 400
    r = client.put(f"/api/companies/{a}/kb/reorder", headers=h,
                   json=[{"id": root, "item_type": "folder", "order": 0, "parent_id": grand}])
    assert r.status_code == 400
    # parents and items of another company
    assert client.post(f"/api/companies/{a}/folders", headers=h, json={"name": "x", "parent_id": foreign}).status_code == 404
    assert client.post(f"/api/companies/{a}/articles", headers=h,
                       json={"title": "x", "content": "", "tags": [], "folder_id": foreign}).status_code == 404
    r = client.put(f"/api/companies/{a}/kb/reorder", headers=h,
                   json=[{"id": foreign, "item_type": "folder", "order": 0, "parent_id": None}])
    assert r.status_code == 404
    other_article = _article(client, h, b, "other")
    r = client.put(f"/api/companies/{a}/kb/reorder", headers=h,
                   json=[{"id": other_article, "item_type": "article", "order": 0, "parent_id": root}])
    assert r.status_code == 404
    folders, _ = _tree(client, h, b)
    assert folders[foreign]["parent_id"] is None

    # a legal move still works: grand to the top level
    r = client.put(f"/api/companies/{a}/kb/reorder", headers=h,
                   json=[{"id": grand, "item_type": "folder", "order": 3, "parent_id": None}])
    assert r.status_code == 200
    assert _tree(client, h, a)[0][grand]["parent_id"] is None


def test_delete_folder_moves_content_to_parent(ctx):
    client, a, b, h = ctx
    top = _folder(client, h, a, "top")
    mid = _folder(client, h, a, "mid", top)
    sub = _folder(client, h, a, "sub", mid)
    art = _article(client, h, a, "in mid", mid)
    r = client.delete(f"/api/companies/{a}/folders/{mid}", headers=h)
    assert r.status_code == 200 and r.json()["moved_to"] == top
    folders, articles = _tree(client, h, a)
    assert mid not in folders
    assert folders[sub]["parent_id"] == top and articles[art]["folder_id"] == top


def test_pin_and_move_through_reorder_create_no_version(ctx):
    client, a, b, h = ctx
    f = _folder(client, h, a, "pinbox")
    art = _article(client, h, a, "pin me")
    r = client.put(f"/api/companies/{a}/kb/reorder", headers=h,
                   json=[{"id": art, "item_type": "article", "order": 0, "parent_id": f, "is_pinned": True}])
    assert r.status_code == 200
    _, articles = _tree(client, h, a)
    assert articles[art]["folder_id"] == f and articles[art]["is_pinned"] is True
    assert client.get(f"/api/companies/{a}/articles/{art}/versions", headers=h).json() == []


def test_search_inside_one_company_and_odd_input(ctx):
    client, a, b, h = ctx
    _article(client, h, a, "qwertyzz alpha")
    _article(client, h, b, "qwertyzz beta")
    everywhere = client.get("/api/search", headers=h, params={"q": "qwertyzz"}).json()
    assert {r["company_id"] for r in everywhere} >= {a, b}
    only_a = client.get("/api/search", headers=h, params={"q": "qwertyzz", "company_id": a}).json()
    assert {r["company_id"] for r in only_a} == {a}
    # tsquery syntax in user input is not an error any more
    for q in ("it's", "a:b", "x & (y", "::", "!"):
        assert client.get("/api/search", headers=h, params={"q": q}).status_code == 200, q


def test_folder_color(ctx):
    client, a, b, h = ctx
    f = _folder(client, h, a, "colored")
    assert client.put(f"/api/companies/{a}/folders/{f}", headers=h, json={"color": "violet"}).json()["color"] == "violet"
    assert client.put(f"/api/companies/{a}/folders/{f}", headers=h, json={"color": "#ff0000"}).status_code == 422
    assert _tree(client, h, a)[0][f]["color"] == "violet"


def test_create_article_with_related(ctx):
    """Creating an article with related ones (500 MissingGreenlet before 2026-10-07); a related article of another
    company is ignored."""
    client, a, b, h = ctx
    r1 = _article(client, h, a, "rel one")
    other = _article(client, h, b, "rel other company")
    r = client.post(f"/api/companies/{a}/articles", headers=h, json={"title": "with related", "content": "<p>x</p>",
                                                                    "related_article_ids": [r1, other]})
    assert r.status_code == 200, r.text
    assert [x["id"] for x in r.json()["related_articles"]] == [r1]


def test_surviving_parent_cuts_loops():
    from app.routers.knowledge import _surviving_parent
    a, b, c, d = "a", "b", "c", "d"
    assert _surviving_parent({a: None, b: a}, b) == a
    assert _surviving_parent({a: a}, a) is None                    # its own parent (old production data)
    assert _surviving_parent({a: b, b: a}, a) is None              # a loop through another folder
    assert _surviving_parent({a: b, b: c, c: b, d: a}, a) == b     # a loop above it that does not reach it: keep the parent


def test_delete_folder_in_a_loop(ctx):
    """Old data: folders whose parent chain loops back (before _check_parent). Deleting one must work, the rest goes up."""
    from app.db.session import AsyncSessionLocal
    client, a, b, h = ctx
    x = _folder(client, h, a, "loop x")
    y = _folder(client, h, a, "loop y", x)
    art = _article(client, h, a, "in x", x)

    async def make_loop():
        async with AsyncSessionLocal() as db:
            await db.execute(text("UPDATE kb_folders SET parent_id = :y WHERE id = :x"), {"x": x, "y": y})
            await db.commit()
    client.portal.call(make_loop)
    r = client.delete(f"/api/companies/{a}/folders/{x}", headers=h)
    assert r.status_code == 200 and r.json()["moved_to"] is None
    folders, articles = _tree(client, h, a)
    assert x not in folders and folders[y]["parent_id"] is None and articles[art]["folder_id"] is None


def test_folder_cannot_be_its_own_parent_in_db(ctx):
    from sqlalchemy.exc import IntegrityError
    from app.db.session import AsyncSessionLocal
    client, a, b, h = ctx
    x = _folder(client, h, a, "self")

    async def self_parent():
        async with AsyncSessionLocal() as db:
            try:
                await db.execute(text("UPDATE kb_folders SET parent_id = id WHERE id = :x"), {"x": x})
                await db.commit()
                return False
            except IntegrityError:
                return True
    assert client.portal.call(self_parent)
