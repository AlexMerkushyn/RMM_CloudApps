"""
Users (owner 2026-10-22): several security groups per user — the permissions of all of them apply, Creator through any
group, the anti-escalation rules for every group; the profile (phone, city, address, gender, avatar, photo); «שכחתי סיסמה»
on the login page (the same answer for anything, an e-mail to the recipients / Creators). Users / groups usrtest_*.
"""
import io

import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.models.user_group import UserGroup

PREFIX = "usrtest_"


async def _cleanup():
    async with AsyncSessionLocal() as db:
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


async def _setup():
    async with AsyncSessionLocal() as db:
        groups = {}
        for n, perms in {"kb": {"portfolio.kb": "read"}, "emp": {"portfolio.employees": "write"},
                         "admin": {"users": "write", "users.groups": "read", "portfolio.kb": "write"},
                         "big": {"system.backup": "write"}}.items():
            g = UserGroup(name=f"{PREFIX}{n}", permissions=normalize_permissions(perms))
            db.add(g)
            groups[n] = g
        await db.flush()
        creator = (await db.execute(select(UserGroup).where(UserGroup.is_superuser.is_(True)))).scalars().first()
        users = {}
        for n, g in (("a", groups["kb"]), ("admin", groups["admin"]), ("c", creator)):
            u = User(username=f"{PREFIX}{n}", email=f"{PREFIX}{n}@example.com", hashed_password=security.get_password_hash("Temp-Password-2026"),
                     group_id=g.id, is_active=True)
            db.add(u)
            users[n] = u
        await db.commit()
        return {k: str(g.id) for k, g in groups.items()}, {k: str(u.id) for k, u in users.items()}, str(creator.id)


@pytest.fixture(scope="module")
def ctx(app_client):
    try:
        app_client.portal.call(_cleanup)
        groups, users, creator = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")

    async def token(uid):
        async with AsyncSessionLocal() as db:
            return security.create_user_token(await db.get(User, __import__("uuid").UUID(uid)))
    h = lambda n: {"Authorization": f"Bearer {app_client.portal.call(token, users[n])}"}  # noqa: E731
    yield app_client, groups, users, creator, h
    app_client.portal.call(_cleanup)


def test_several_groups(ctx):
    client, g, u, creator, h = ctx
    me = client.get("/api/auth/me", headers=h("a")).json()
    assert me["permissions"]["portfolio.kb"] == "read" and me["permissions"]["portfolio.employees"] == "none"
    # a manager within its own rights cannot add a group above them (system.backup); Creator can
    r = client.put(f"/api/users/{u['a']}", headers=h("admin"), json={"group_ids": [g["kb"], g["big"]]})
    assert r.status_code == 403
    r = client.put(f"/api/users/{u['a']}", headers=h("c"), json={"group_ids": [g["kb"], g["emp"]]})
    assert r.status_code == 200 and r.json()["group_id"] == g["kb"] and [x["id"] for x in r.json()["extra_groups"]] == [g["emp"]]
    me = client.get("/api/auth/me", headers=h("a")).json()
    assert me["permissions"]["portfolio.kb"] == "read" and me["permissions"]["portfolio.employees"] == "write"       # both groups
    assert me["extra_groups"] == [{"id": g["emp"], "name": PREFIX + "emp"}] and not me["is_superuser"]
    groups = {x["id"]: x for x in client.get("/api/rbac/groups", headers=h("c")).json()}
    assert groups[g["emp"]]["user_count"] == 1                                       # counted through the extra group
    assert client.delete(f"/api/rbac/groups/{g['emp']}", headers=h("c")).status_code == 400   # it has a member
    # a manager cannot manage a user that is in a group above it (any group)
    client.put(f"/api/users/{u['a']}", headers=h("c"), json={"group_ids": [g["kb"], g["big"]]})
    assert client.put(f"/api/users/{u['a']}", headers=h("admin"), json={"full_name": "x"}).status_code == 403
    # Creator through an extra group
    r = client.put(f"/api/users/{u['a']}", headers=h("c"), json={"group_ids": [g["kb"], creator]})
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=h("a")).json()["is_superuser"] is True
    r = client.put(f"/api/users/{u['a']}", headers=h("c"), json={"group_ids": [g["kb"]]})
    assert r.json()["extra_groups"] == [] and client.get("/api/auth/me", headers=h("a")).json()["is_superuser"] is False
    assert client.put(f"/api/users/{u['a']}", headers=h("c"), json={"group_ids": []}).status_code == 422
    # a new user straight into two groups
    r = client.post("/api/users/", headers=h("c"), json={"username": PREFIX + "new", "email": PREFIX + "new@example.com",
                                                         "password": "Brand-New-Pass-2026", "group_ids": [g["emp"], g["kb"]], "send_email": False})
    assert r.status_code == 200 and r.json()["group_id"] == g["emp"] and [x["id"] for x in r.json()["extra_groups"]] == [g["kb"]]


def _png() -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (400, 300), "orange").save(b, "PNG")
    return b.getvalue()


def test_profile_and_photo(ctx):
    client, g, u, creator, h = ctx
    r = client.put("/api/users/me", headers=h("a"), json={"phone": "050-1234567", "city": "חיפה", "address": "הנמל 1", "gender": "female",
                                                         "avatar": "icon:fox"})
    assert r.status_code == 200 and r.json()["city"] == "חיפה" and r.json()["avatar"] == "icon:fox" and r.json()["gender"] == "female"
    assert client.put("/api/users/me", headers=h("a"), json={"gender": "robot"}).status_code == 422
    assert client.put("/api/users/me", headers=h("a"), json={"avatar": "javascript:x"}).status_code == 422
    r = client.post("/api/users/me/photo", headers=h("a"), files={"file": ("me.png", _png(), "image/png")})
    assert r.status_code == 200 and r.json()["avatar"] == "photo" and r.json()["photo"].startswith("data:image/jpeg;base64,")
    assert len(r.json()["photo"]) < 40000                                            # a small square, not the upload
    assert client.post("/api/users/me/photo", headers=h("a"), files={"file": ("x.png", b"<svg onload=alert(1)>", "image/png")}).status_code == 422
    me = client.get("/api/auth/me", headers=h("a")).json()
    assert me["photo"].startswith("data:image/jpeg") and me["phone"] == "050-1234567"
    r = client.delete("/api/users/me/photo", headers=h("a"))
    assert r.json()["photo"] is None and r.json()["avatar"] is None
    # a manager sets the profile of a user within its rights; not of a user above it
    assert client.put(f"/api/users/{u['a']}", headers=h("admin"), json={"city": "אילת"}).json()["city"] == "אילת"
    assert client.post(f"/api/users/{u['c']}/photo", headers=h("admin"), files={"file": ("me.png", _png(), "image/png")}).status_code == 403


def test_mail_signature(ctx):
    """«חתימה למיילים» (owner 2026-11-28): only the own one; text + a resized picture; links; escaped; a CID picture in the e-mail."""
    from PIL import Image
    from app.db.session import AsyncSessionLocal
    from app.models.user import User
    from app.services import mail_signature as ms
    client, g, u, creator, h = ctx
    r = client.get("/api/users/me/signature", headers=h("a"))
    assert r.status_code == 200 and r.json()["set"] is False and r.json()["preview"] == ""
    r = client.put("/api/users/me/signature", headers=h("a"), json={"text": "\nדנה כהן <script>x</script>\nתמיכה · 03-5551234\nwww.example.co.il · dana@example.com\n\n"})
    j = r.json()
    assert r.status_code == 200 and j["set"] and j["text"].startswith("דנה כהן") and not j["text"].endswith("\n")
    assert "<script>" not in j["preview"] and "&lt;script&gt;" in j["preview"]
    assert 'href="https://www.example.co.il"' in j["preview"] and 'href="mailto:dana@example.com"' in j["preview"]
    assert client.put("/api/users/me/signature", headers=h("a"), json={"text": "\n".join("x" * 5 for _ in range(30))}).status_code == 422
    assert client.put("/api/users/me/signature", headers=h("a"), json={"image_place": "left"}).status_code == 422
    # a picture: resized into the box; a transparent one stays PNG; not an image → 422
    big = io.BytesIO(); Image.new("RGBA", (1200, 900), (255, 0, 0, 0)).save(big, "PNG")
    r = client.post("/api/users/me/signature/image", headers=h("a"), files={"file": ("logo.png", big.getvalue(), "image/png")})
    assert r.status_code == 200 and r.json()["image"].startswith("data:image/png;base64,") and "<img" in r.json()["preview"]
    r = client.post("/api/users/me/signature/image", headers=h("a"), files={"file": ("logo.png", _png(), "image/png")})
    assert r.json()["image"].startswith("data:image/jpeg;base64,")
    assert client.post("/api/users/me/signature/image", headers=h("a"), files={"file": ("x.png", b"<svg onload=alert(1)>", "image/png")}).status_code == 422
    assert client.put("/api/users/me/signature", headers=h("a"), json={"image_place": "below"}).json()["image_place"] == "below"
    # another user's signature is untouched; only /me exists

    async def check():
        async with AsyncSessionLocal() as db:
            import uuid as _uuid
            ua, ub = await db.get(User, _uuid.UUID(u["a"])), await db.get(User, _uuid.UUID(u["admin"]))
            sig = await ms.for_mail(db, ua)
            assert sig and len(sig.attachments) == 1 and sig.attachments[0].content_id
            assert f'src="cid:{sig.attachments[0].content_id}"' in sig.html and "data:" not in sig.html
            w, hh = Image.open(io.BytesIO(sig.attachments[0].content)).size
            assert w <= ms.BOX[0] and hh <= ms.BOX[1]
            assert await ms.for_mail(db, ub) is None
    client.portal.call(check)
    assert client.get("/api/users/me/signature", headers=h("admin")).json()["set"] is False
    r = client.delete("/api/users/me/signature/image", headers=h("a"))
    assert r.json()["image"] is None and r.json()["set"] is True          # the text stays
    assert client.put("/api/users/me/signature", headers=h("a"), json={"text": ""}).json()["set"] is False


def test_forgot_password(ctx, monkeypatch):
    client, g, u, creator, h = ctx
    import redis
    from app.core.config import settings
    from app.core.limiter import limiter
    from app.services import domain_email_service as des
    r_ = redis.from_url(settings.REDIS_URL)
    for k in r_.scan_iter("pwhelp:*"):
        r_.delete(k)
    sent = []

    async def fake_send(p, to, subject, body, *a, **k):
        sent.append((to, subject, body))
        return True, None

    async def fake_smtp(db):
        return object()
    monkeypatch.setattr(des, "send_html", fake_send)
    monkeypatch.setattr(des, "resolve_any_smtp", fake_smtp)

    async def keep():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(SystemSettings.password_help_recipients).order_by(SystemSettings.id).limit(1))).scalar()
    before = client.portal.call(keep)
    try:
        assert client.put("/api/system/password-help", headers=h("a"), json={"recipients": []}).status_code == 403
        assert client.put("/api/system/password-help", headers=h("c"), json={"recipients": ["bad"]}).status_code == 422
        r = client.put("/api/system/password-help", headers=h("c"), json={"recipients": ["Helpdesk@Example.com"]})
        assert r.json() == {"recipients": ["helpdesk@example.com"], "effective": ["helpdesk@example.com"]}
        limiter.enabled = False
        unknown = client.post("/api/auth/forgot-password", json={"login": "nobody-" + PREFIX})
        known = client.post("/api/auth/forgot-password", json={"login": f"{PREFIX}a@example.com"})
        assert unknown.status_code == known.status_code == 200 and unknown.json() == known.json()   # nothing to learn from it
        assert len(sent) == 1 and sent[0][0] == ["helpdesk@example.com"] and PREFIX + "a" in sent[0][2] and "/users" in sent[0][2]
        client.post("/api/auth/forgot-password", json={"login": PREFIX + "a"})
        assert len(sent) == 1                                                           # once in 15 minutes per user
        # no recipients set → the Creator group
        assert client.put("/api/system/password-help", headers=h("c"), json={"recipients": []}).json()["effective"]
    finally:
        limiter.enabled = False

        async def restore():
            async with AsyncSessionLocal() as db:
                row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
                row.password_help_recipients = before
                await db.commit()
        client.portal.call(restore)
        for k in r_.scan_iter("pwhelp:*"):
            r_.delete(k)
