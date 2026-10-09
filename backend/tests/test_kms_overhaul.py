"""
«מאגר מידע פנימי» after the overhaul (routers/internal_kms.py, docs/INTERNAL_KMS.md): personal trash and versions,
read confirmations that keep confirmed dates, personal → general requests with approval, favorites, copy to personal,
no access to someone else's personal article. Temporary users «rbactest_kmso…».
"""
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.kms_article import KmsArticle
from app.models.user import User
from app.models.user_group import UserGroup

PREFIX = "rbactest_kmso"


async def _cleanup():
    async with AsyncSessionLocal() as db:
        ids = select(User.id).where(User.username.like(PREFIX + "%"))
        await db.execute(delete(KmsArticle).where(KmsArticle.created_by.in_(ids)))
        await db.execute(text("DELETE FROM kms_articles WHERE title LIKE :p"), {"p": "kmso %"})
        await db.execute(text("DELETE FROM kms_folders WHERE name LIKE :p"), {"p": "kmso %"})
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


async def _setup():
    async with AsyncSessionLocal() as db:
        out = {}
        for n, perms in (("alice", {}), ("bob", {}), ("writer", {"kms.general": "write", "kms.confirm_request": "write"}), ("editor", {"kms.general": "write"}), ("reader", {"kms.general": "read"}),
                         ("approver", {"kms.general": "read", "kms.approve": "write"})):
            g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
            db.add(g)
            await db.flush()
            u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            await db.flush()
            out[n] = ({"Authorization": f"Bearer {security.create_user_token(u)}"}, str(u.id))
        await db.commit()
        return out


@pytest.fixture(scope="module")
def ctx(app_client):
    try:
        app_client.portal.call(_cleanup)
        users = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    if app_client.get("/api/kms/tree?zone=personal", headers=users["alice"][0]).status_code == 503:
        pytest.skip("the internal KB module is off")
    yield app_client, {k: v[0] for k, v in users.items()}, {k: v[1] for k, v in users.items()}
    app_client.portal.call(_cleanup)


def test_personal_zone_trash_versions_and_privacy(ctx):
    c, h, _ = ctx
    a = c.post("/api/kms/articles", headers=h["alice"], json={"zone": "personal", "title": "kmso script", "content": "<pre><code>ls -la</code></pre>",
                                                              "kind": "script", "language": "bash"}).json()
    assert a["kind"] == "script" and a["language"] == "bash" and a["can_edit"] and a["created_by_name"] == "alice"
    # someone else: 404 everywhere, never «exists»
    for path in (f"/api/kms/articles/{a['id']}", f"/api/kms/articles/{a['id']}/versions", f"/api/kms/articles/{a['id']}/attachments"):
        assert c.get(path, headers=h["bob"]).status_code == 404
    # a version only when the text changes; an explicit null title is ignored (it used to be a 500)
    c.put(f"/api/kms/articles/{a['id']}", headers=h["alice"], json={"is_pinned": True, "title": None})
    assert c.get(f"/api/kms/articles/{a['id']}/versions", headers=h["alice"]).json() == []
    c.put(f"/api/kms/articles/{a['id']}", headers=h["alice"], json={"content": "<p>v2</p>"})
    vers = c.get(f"/api/kms/articles/{a['id']}/versions", headers=h["alice"]).json()
    assert len(vers) == 1 and vers[0]["created_by_name"] == "alice"
    assert c.put(f"/api/kms/articles/{a['id']}", headers=h["alice"], json={"title": "  "}).status_code == 422
    # personal delete goes to my trash, restorable
    assert c.delete(f"/api/kms/articles/{a['id']}", headers=h["alice"]).json()["trash_days"] == 30
    trash = c.get("/api/kms/trash?zone=personal", headers=h["alice"]).json()
    assert [t["id"] for t in trash] == [a["id"]] and trash[0]["deleted_at"]
    assert c.get("/api/kms/trash?zone=personal", headers=h["bob"]).json() == []
    assert c.post(f"/api/kms/trash/{a['id']}/restore", headers=h["bob"]).status_code == 404
    assert c.post(f"/api/kms/trash/{a['id']}/restore", headers=h["alice"]).status_code == 200


def test_read_confirmations_keep_confirmed(ctx):
    c, h, uid = ctx
    art = c.post("/api/kms/articles", headers=h["writer"], json={"zone": "general", "title": "kmso policy", "content": "<p>x</p>",
                                                                "requires_read_confirmation": True,
                                                                "assignees": [uid["reader"], uid["reader"], uid["alice"]]}).json()
    conf = c.get(f"/api/kms/articles/{art['id']}/confirmations", headers=h["writer"]).json()
    assert [x["user_id"] for x in conf] == [uid["reader"]]          # duplicates and users without access are dropped
    assert [x["id"] for x in c.get("/api/kms/my-confirmations", headers=h["reader"]).json()] == [art["id"]]
    c.post(f"/api/kms/articles/{art['id']}/confirmations/confirm", headers=h["reader"])
    # an ordinary save keeps the confirmation (it used to wipe all of them)
    c.put(f"/api/kms/articles/{art['id']}", headers=h["writer"], json={"content": "<p>y</p>", "requires_read_confirmation": True,
                                                                      "assignees": [uid["reader"], uid["approver"]]})
    conf = {x["user_id"]: x for x in c.get(f"/api/kms/articles/{art['id']}/confirmations", headers=h["writer"]).json()}
    assert conf[uid["reader"]]["confirmed_at"] and conf[uid["approver"]]["confirmed_at"] is None
    # «ask again» resets everyone
    c.put(f"/api/kms/articles/{art['id']}", headers=h["writer"], json={"reconfirm": True})
    assert all(x["confirmed_at"] is None for x in c.get(f"/api/kms/articles/{art['id']}/confirmations", headers=h["writer"]).json())
    assert c.get(f"/api/kms/articles/{art['id']}/confirmations", headers=h["reader"]).status_code == 403
    users = c.get("/api/kms/assignable-users", headers=h["writer"]).json()
    assert uid["reader"] in {u["id"] for u in users} and uid["alice"] not in {u["id"] for u in users}
    c.delete(f"/api/kms/articles/{art['id']}", headers=h["writer"])


def test_personal_to_general_with_approval(ctx):
    c, h, uid = ctx
    folder = c.post("/api/kms/folders", headers=h["writer"], json={"name": "kmso נהלים", "zone": "general"}).json()
    a = c.post("/api/kms/articles", headers=h["alice"], json={"zone": "personal", "title": "kmso snippet", "content": "<p>s</p>", "kind": "code"}).json()
    c.post(f"/api/kms/articles/{a['id']}/attachments", headers=h["alice"], files={"file": ("x.sh", b"echo hi", "text/plain")})
    assert c.post(f"/api/kms/articles/{a['id']}/promote", headers=h["bob"], json={}).status_code == 404
    p = c.post(f"/api/kms/articles/{a['id']}/promote", headers=h["alice"], json={"note": "useful", "target_folder_id": folder["id"], "keep_copy": False}).json()
    assert p["status"] == "pending" and p["target_folder_name"] == "kmso נהלים"
    assert c.post(f"/api/kms/articles/{a['id']}/promote", headers=h["alice"], json={}).status_code == 409
    assert c.get(f"/api/kms/articles/{a['id']}", headers=h["alice"]).json()["promotion"]["status"] == "pending"
    # only approvers see the queue and the personal article while it waits
    assert c.get("/api/kms/promotions", headers=h["writer"]).status_code == 403
    assert p["id"] in {x["id"] for x in c.get("/api/kms/promotions", headers=h["approver"]).json()}
    assert c.get(f"/api/kms/articles/{a['id']}", headers=h["approver"]).status_code == 200
    assert c.get("/api/kms/promotions/count", headers=h["approver"]).json()["to_approve"] >= 1
    r = c.post(f"/api/kms/promotions/{p['id']}/approve", headers=h["approver"], json={"note": "ok", "title": "kmso snippet — כללי"}).json()
    assert r["status"] == "approved" and r["result_article_id"]
    g = c.get(f"/api/kms/articles/{r['result_article_id']}", headers=h["reader"]).json()
    assert g["zone"] == "general" and g["folder_id"] == folder["id"] and g["created_by_name"] == "alice" and g["title"] == "kmso snippet — כללי"
    assert g["origin_article_id"] == a["id"] and g["attachments_count"] == 1 and g["kind"] == "code"
    assert c.get(f"/api/kms/articles/{a['id']}", headers=h["approver"]).status_code == 404     # decided — private again
    assert c.get(f"/api/kms/articles/{a['id']}", headers=h["alice"]).status_code == 404        # keep_copy=False → trash
    assert a["id"] in {t["id"] for t in c.get("/api/kms/trash?zone=personal", headers=h["alice"]).json()}
    # reject and cancel
    b = c.post("/api/kms/articles", headers=h["alice"], json={"zone": "personal", "title": "kmso other", "content": "<p>o</p>"}).json()
    p2 = c.post(f"/api/kms/articles/{b['id']}/promote", headers=h["alice"], json={}).json()
    assert c.post(f"/api/kms/promotions/{p2['id']}/reject", headers=h["approver"], json={"note": "duplicate"}).json()["status"] == "rejected"
    assert c.get(f"/api/kms/articles/{b['id']}", headers=h["alice"]).json()["promotion"]["decision_note"] == "duplicate"
    p3 = c.post(f"/api/kms/articles/{b['id']}/promote", headers=h["alice"], json={}).json()
    assert c.delete(f"/api/kms/promotions/{p3['id']}", headers=h["bob"]).status_code == 404
    assert c.delete(f"/api/kms/promotions/{p3['id']}", headers=h["alice"]).status_code == 200
    assert {x["status"] for x in c.get("/api/kms/promotions/mine", headers=h["alice"]).json()} >= {"approved", "rejected", "cancelled"}


def test_favorites_and_copy_to_personal(ctx):
    c, h, _ = ctx
    g = c.post("/api/kms/articles", headers=h["writer"], json={"zone": "general", "title": "kmso howto", "content": "<p>h</p>", "kind": "howto"}).json()
    assert c.put(f"/api/kms/articles/{g['id']}/favorite?on=true", headers=h["reader"]).status_code == 200
    assert [f["id"] for f in c.get("/api/kms/favorites", headers=h["reader"]).json()] == [g["id"]]
    assert c.get(f"/api/kms/articles/{g['id']}", headers=h["reader"]).json()["is_favorite"]
    assert c.put(f"/api/kms/articles/{g['id']}/favorite?on=true", headers=h["alice"]).status_code == 403    # no general access
    own = c.post("/api/kms/articles", headers=h["alice"], json={"zone": "personal", "title": "kmso fav", "content": "<p>f</p>"}).json()
    c.put(f"/api/kms/articles/{own['id']}/favorite?on=true", headers=h["alice"])
    assert [f["id"] for f in c.get("/api/kms/favorites", headers=h["alice"]).json()] == [own["id"]]      # a personal favorite (was a 500)
    mine = c.post(f"/api/kms/articles/{g['id']}/copy-to-personal", headers=h["reader"]).json()
    assert mine["zone"] == "personal" and mine["origin_article_id"] == g["id"] and mine["can_edit"]
    assert c.get(f"/api/kms/articles/{g['id']}", headers=h["reader"]).json()["can_edit"] is False
    c.delete(f"/api/kms/articles/{g['id']}", headers=h["writer"])
    assert c.get("/api/kms/favorites", headers=h["reader"]).json() == []           # trashed — not listed


def test_search_everywhere(ctx):
    """zone=all: my personal articles and the general zone (if I may) — never someone else's personal ones."""
    c, h, _ = ctx
    c.post("/api/kms/articles", headers=h["alice"], json={"zone": "personal", "title": "kmso zebrafind mine", "content": "<p>z</p>"})
    c.post("/api/kms/articles", headers=h["bob"], json={"zone": "personal", "title": "kmso zebrafind bob", "content": "<p>z</p>"})
    g = c.post("/api/kms/articles", headers=h["writer"], json={"zone": "general", "title": "kmso zebrafind general", "content": "<p>z</p>"}).json()
    titles = lambda who: {a["title"] for a in c.get("/api/kms/search", headers=h[who], params={"q": "zebrafind", "zone": "all"}).json()}
    assert titles("alice") == {"kmso zebrafind mine"}                        # no general access
    assert titles("writer") == {"kmso zebrafind general"}
    c.delete(f"/api/kms/articles/{g['id']}", headers=h["writer"])



def test_read_and_approve(ctx):
    """«בקשת אישור קריאה»: only with the permission; an answer is «approve» or a question with a comment; reminders,
    the due date, the tracker and the CSV."""
    c, h, uid = ctx
    body = {"zone": "general", "title": "kmso approve me", "content": "<p>x</p>", "requires_read_confirmation": True,
            "assignees": [uid["reader"], uid["approver"]], "confirm_due_at": "2020-01-01"}
    assert c.post("/api/kms/articles", headers=h["editor"], json=body).status_code == 403          # no «בקשת אישור קריאה»
    art = c.post("/api/kms/articles", headers=h["writer"], json=body).json()
    assert art["confirm_due_at"] == "2020-01-01"
    # an editor without the permission may edit the text, not the request
    assert c.put(f"/api/kms/articles/{art['id']}", headers=h["editor"], json={"content": "<p>y</p>", "requires_read_confirmation": True,
                                                                             "assignees": [uid["reader"], uid["approver"]]}).status_code == 200
    assert c.put(f"/api/kms/articles/{art['id']}", headers=h["editor"], json={"assignees": [uid["reader"]]}).status_code == 403
    # a question needs a comment; then approve
    assert c.post(f"/api/kms/articles/{art['id']}/confirmations/confirm", headers=h["reader"], json={"status": "question"}).status_code == 422
    assert c.post(f"/api/kms/articles/{art['id']}/confirmations/confirm", headers=h["reader"], json={"status": "question", "comment": "מה עם VPN?"}).json()["status"] == "question"
    st = c.get(f"/api/kms/articles/{art['id']}/my-status", headers=h["reader"]).json()
    assert st["needs_confirmation"] and st["status"] == "question" and st["due"] == "2020-01-01"
    rows = {r["user_id"]: r for r in c.get(f"/api/kms/articles/{art['id']}/confirmations", headers=h["writer"]).json()}
    assert rows[uid["reader"]]["comment"] == "מה עם VPN?" and rows[uid["approver"]]["status"] == "pending"
    c.post(f"/api/kms/articles/{art['id']}/confirmations/confirm", headers=h["approver"], json={})        # default: approve
    # reminders only to who did not answer, not twice within an hour
    assert c.post(f"/api/kms/articles/{art['id']}/confirmations/remind", headers=h["reader"]).status_code == 403
    first = c.post(f"/api/kms/articles/{art['id']}/confirmations/remind", headers=h["writer"]).json()["sent"]
    assert first == 0          # reader asked a question, approver approved — nobody is «pending»
    # the tracker and the CSV
    row = next(r for r in c.get("/api/kms/confirmation-requests", headers=h["writer"], params={"mine": True}).json() if r["id"] == art["id"])
    assert (row["total"], row["confirmed"], row["questions"], row["pending"], row["overdue"]) == (2, 1, 1, 0, False)
    assert c.get("/api/kms/confirmation-requests", headers=h["editor"]).status_code == 403
    csv = c.get(f"/api/kms/articles/{art['id']}/confirmations.csv", headers=h["writer"])
    assert csv.status_code == 200 and "אישר/ה" in csv.text and "מה עם VPN?" in csv.text
    # «ask everyone again» resets the answers
    c.put(f"/api/kms/articles/{art['id']}", headers=h["writer"], json={"reconfirm": True})
    assert {r["status"] for r in c.get(f"/api/kms/articles/{art['id']}/confirmations", headers=h["writer"]).json()} == {"pending"}
    users = c.get("/api/kms/assignable-users", headers=h["writer"]).json()
    assert all("group" in u for u in users)
    c.delete(f"/api/kms/articles/{art['id']}", headers=h["writer"])


def test_quiz_before_approving(ctx):
    """An optional quiz: approved only with every answer right; the answers never reach who takes it; attempts counted."""
    c, h, uid = ctx
    quiz = [{"q": "באיזה פורט?", "options": ["443", "80", "22"], "correct": 0}, {"q": "מי מאשר?", "options": ["Creator", "כל אחד"], "correct": 0}]
    bad = {"zone": "general", "title": "kmso quiz bad", "requires_read_confirmation": True, "assignees": [uid["reader"]],
           "confirm_quiz": [{"q": "x", "options": ["only one"], "correct": 0}]}
    assert c.post("/api/kms/articles", headers=h["writer"], json=bad).status_code == 422
    art = c.post("/api/kms/articles", headers=h["writer"], json={**bad, "title": "kmso quiz", "confirm_quiz": quiz}).json()
    assert art["confirm_quiz"][0]["correct"] == 0                         # the requester sees the answers
    seen = c.get(f"/api/kms/articles/{art['id']}", headers=h["reader"]).json()["confirm_quiz"]
    assert seen and all("correct" not in q for q in seen)                # the reader does not
    r = c.post(f"/api/kms/articles/{art['id']}/confirmations/confirm", headers=h["reader"], json={"answers": [0, 1]}).json()
    assert r["ok"] is False and r["wrong"] == [1] and r["attempts"] == 1
    assert c.post(f"/api/kms/articles/{art['id']}/confirmations/confirm", headers=h["reader"], json={}).json()["wrong"] == [0, 1]
    assert c.post(f"/api/kms/articles/{art['id']}/confirmations/confirm", headers=h["reader"], json={"answers": [0, 0]}).json()["status"] == "confirmed"
    row = next(x for x in c.get(f"/api/kms/articles/{art['id']}/confirmations", headers=h["writer"]).json() if x["user_id"] == uid["reader"])
    assert row["status"] == "confirmed" and row["quiz_attempts"] == 3
    # an editor without «בקשת אישור קריאה» cannot change the quiz; the question answer still works without the quiz
    assert c.put(f"/api/kms/articles/{art['id']}", headers=h["editor"], json={"confirm_quiz": []}).status_code == 403
    c.delete(f"/api/kms/articles/{art['id']}", headers=h["writer"])
