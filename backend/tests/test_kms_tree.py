"""
Internal KMS tree (routers/internal_kms.py): the same integrity rules as the company KB — a parent must be a
folder of the same zone (and, in the personal zone, of the same owner), no cycles, reorder only of visible items;
deleting a folder moves its subfolders up; folder colors. Against the configured database with temporary users
rbactest_kmst*; skipped when the KMS module is off.
"""
import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.kms_article import KmsArticle
from app.models.kms_folder import KmsFolder
from app.models.user import User
from app.models.user_group import UserGroup

PREFIX = "rbactest_kmst"


async def _setup():
    async with AsyncSessionLocal() as db:
        g = UserGroup(name=PREFIX + "_w", permissions=normalize_permissions({"kms.general": "write"}))
        db.add(g)
        await db.flush()
        users = []
        for n in ("a", "b"):
            u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com",
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            users.append(u)
        await db.commit()
        return [security.create_user_token(u) for u in users]


async def _cleanup():
    async with AsyncSessionLocal() as db:
        await db.execute(delete(KmsArticle).where(KmsArticle.title.like(PREFIX + "%")))
        await db.execute(delete(KmsFolder).where(KmsFolder.name.like(PREFIX + "%")))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


@pytest.fixture(scope="module")
def ctx(app_client):
    try:
        app_client.portal.call(_cleanup)
        ta, tb = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    ha, hb = {"Authorization": f"Bearer {ta}"}, {"Authorization": f"Bearer {tb}"}
    if app_client.get("/api/kms/tree", headers=ha, params={"zone": "personal"}).status_code == 503:
        app_client.portal.call(_cleanup)
        pytest.skip("KMS module is disabled")
    yield app_client, ha, hb
    app_client.portal.call(_cleanup)


def _folder(client, h, name, zone="personal", parent=None):
    r = client.post("/api/kms/folders", headers=h, json={"name": PREFIX + name, "zone": zone, "parent_id": parent})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _tree(client, h, zone="personal"):
    t = client.get("/api/kms/tree", headers=h, params={"zone": zone}).json()
    return {f["id"]: f for f in t["folders"]}, {a["id"]: a for a in t["articles"]}


def test_parents_stay_in_zone_and_owner_and_never_cycle(ctx):
    client, ha, hb = ctx
    top = _folder(client, ha, "top")
    sub = _folder(client, ha, "sub", parent=top)
    general = _folder(client, ha, "general", zone="general")
    # another user's personal folder, or a folder of the other zone, is not a parent
    assert client.post("/api/kms/folders", headers=hb, json={"name": PREFIX + "x", "zone": "personal", "parent_id": top}).status_code == 404
    assert client.post("/api/kms/folders", headers=ha, json={"name": PREFIX + "x", "zone": "personal", "parent_id": general}).status_code == 404
    r = client.post("/api/kms/articles", headers=hb, json={"title": PREFIX + "x", "zone": "personal", "folder_id": top, "content": ""})
    assert r.status_code == 404
    # cycles
    assert client.put(f"/api/kms/folders/{top}", headers=ha, json={"parent_id": sub}).status_code == 400
    r = client.put("/api/kms/reorder", headers=ha, params={"zone": "personal"},
                   json=[{"id": top, "item_type": "folder", "order": 0, "parent_id": sub}])
    assert r.status_code == 400
    # reorder of items the user does not see
    r = client.put("/api/kms/reorder", headers=hb, params={"zone": "personal"},
                   json=[{"id": top, "item_type": "folder", "order": 0, "parent_id": None}])
    assert r.status_code == 404
    assert _tree(client, ha)[0][sub]["parent_id"] == top


def test_delete_moves_subfolders_up_and_colors(ctx):
    client, ha, hb = ctx
    root = _folder(client, ha, "g-root", zone="general")
    mid = _folder(client, ha, "g-mid", zone="general", parent=root)
    leaf = _folder(client, ha, "g-leaf", zone="general", parent=mid)
    art_leaf = client.post("/api/kms/articles", headers=ha, json={"title": PREFIX + "in leaf", "zone": "general", "folder_id": leaf, "content": ""}).json()["id"]
    art_mid = client.post("/api/kms/articles", headers=ha, json={"title": PREFIX + "in mid", "zone": "general", "folder_id": mid, "content": ""}).json()["id"]
    r = client.delete(f"/api/kms/folders/{mid}", headers=ha)
    assert r.status_code == 200 and r.json()["moved_to"] == root
    folders, articles = _tree(client, ha, "general")
    assert folders[leaf]["parent_id"] == root                    # the subfolder survives, one level up
    assert articles[art_leaf]["folder_id"] == leaf                # with its articles
    assert art_mid not in articles                                # the folder's own articles went to the trash
    assert any(a["id"] == art_mid for a in client.get("/api/kms/trash", headers=ha).json())

    assert client.put(f"/api/kms/folders/{leaf}", headers=ha, json={"color": "teal"}).json()["color"] == "teal"
    assert client.put(f"/api/kms/folders/{leaf}", headers=ha, json={"color": "neon"}).status_code == 422
    assert client.put(f"/api/kms/folders/{leaf}", headers=ha, json={"color": None}).json()["color"] is None


def test_delete_folder_in_a_loop(ctx):
    """Old data: a parent chain that loops back (before check_parent) — the delete works, the rest goes to the top level."""
    client, ha, hb = ctx
    x = _folder(client, ha, "loop-x")
    y = _folder(client, ha, "loop-y", parent=x)

    async def make_loop():
        async with AsyncSessionLocal() as db:
            await db.execute(text("UPDATE kms_folders SET parent_id = :y WHERE id = :x"), {"x": x, "y": y})
            await db.commit()
    client.portal.call(make_loop)
    r = client.delete(f"/api/kms/folders/{x}", headers=ha)
    assert r.status_code == 200 and r.json()["moved_to"] is None
    folders, _ = _tree(client, ha)
    assert x not in folders and folders[y]["parent_id"] is None


def test_search_odd_input(ctx):
    client, ha, hb = ctx
    for q in ("it's", "a:b", "x & (y", "::"):
        assert client.get("/api/kms/search", headers=ha, params={"zone": "personal", "q": q}).status_code == 200, q


def test_search_finds_title_content_and_tags(ctx):
    """kms_articles.search_vector had no trigger: /kms/search returned nothing at all."""
    client, ha, hb = ctx
    r = client.post("/api/kms/articles", headers=ha, json={"title": PREFIX + " zzorbit", "zone": "personal",
                                                        "content": "<p>נוהל zzmarimba</p>", "tags": ["zztagword"]})
    assert r.status_code == 200
    for q in ("zzorbit", "zzmarimba", "zztagword", "zzmari"):
        hits = client.get("/api/kms/search", headers=ha, params={"zone": "personal", "q": q}).json()
        assert [h["id"] for h in hits] == [r.json()["id"]], q
    # another user's personal article is not found
    assert client.get("/api/kms/search", headers=hb, params={"zone": "personal", "q": "zzorbit"}).json() == []
