"""
Authorization rules end to end (docs/RBAC_REWORK_PLAN.md): runs the app in-process against the
configured database with temporary users/groups named rbactest_*, removed afterwards.
Skipped when the database is not reachable.
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text

from app.core import security
from app.core.limiter import limiter
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.audit_log import AuditLog
from app.models.kms_article import KmsArticle
from app.models.user import User
from app.models.user_group import UserGroup

PREFIX = "rbactest_"
PASSWORD = "Temp-Password-2026"


class Env:
    def __init__(self, client):
        self.client = client
        self.users: dict[str, User] = {}
        self.groups: dict[str, UserGroup] = {}

    def run(self, coro_fn, *args):
        return self.client.portal.call(coro_fn, *args)

    def headers(self, name):
        return {"Authorization": f"Bearer {self.token(name)}"}

    def token(self, name):
        return security.create_user_token(self.run(self._fresh_user, self.users[name].id))

    async def _fresh_user(self, user_id):
        async with AsyncSessionLocal() as db:
            return await db.get(User, user_id)

    def user(self, name):
        return self.run(self._fresh_user, self.users[name].id)


async def _make_group(name, perms, superuser=False, system=False):
    async with AsyncSessionLocal() as db:
        g = UserGroup(name=PREFIX + name, permissions=normalize_permissions(perms),
                      is_superuser=superuser, is_system=system)
        db.add(g)
        await db.commit()
        await db.refresh(g)
        return g


async def _make_user(name, group_id):
    async with AsyncSessionLocal() as db:
        u = User(username=PREFIX + name, email=f"{PREFIX}{name}@example.com",
                 hashed_password=security.get_password_hash(PASSWORD), group_id=group_id, is_active=True)
        db.add(u)
        await db.commit()
        await db.refresh(u)
        return u


async def _cleanup():
    async with AsyncSessionLocal() as db:
        ids = [r[0] for r in (await db.execute(select(User.id).where(User.username.like(PREFIX + "%")))).all()]
        if ids:
            await db.execute(delete(KmsArticle).where(KmsArticle.created_by.in_(ids)))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(delete(AuditLog).where(AuditLog.user_name.like(PREFIX + "%")))
        await db.commit()


async def _db_alive():
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT 1"))


@pytest.fixture(scope="module")
def env():
    limiter.enabled = False
    with TestClient(app) as client:
        e = Env(client)
        try:
            e.run(_db_alive)
        except Exception as exc:  # pragma: no cover
            pytest.skip(f"database not available: {exc}")
        e.run(_cleanup)
        g = e.groups
        g["root"] = e.run(_make_group, "root", {}, True, True)
        g["useradmin"] = e.run(_make_group, "useradmin", {"users": "write", "companies": "read"})
        g["groupadmin"] = e.run(_make_group, "groupadmin", {"users.groups": "write", "companies": "write"})
        g["reader"] = e.run(_make_group, "reader", {"companies": "read"})
        g["full"] = e.run(_make_group, "full", {"users": "write", "companies": "write", "system.backup": "write"})
        g["system"] = e.run(_make_group, "system", {}, False, True)
        g["nothing"] = e.run(_make_group, "nothing", {})
        for name, group in [("root", "root"), ("root2", "root"), ("useradmin", "useradmin"),
                            ("groupadmin", "groupadmin"), ("reader", "reader"), ("reader2", "reader"),
                            ("full", "full"), ("nothing", "nothing"), ("nothing2", "nothing")]:
            e.users[name] = e.run(_make_user, name, g[group].id)
        yield e
        e.run(_cleanup)
    limiter.enabled = True


def _put_user(env, actor, target, body):
    return env.client.put(f"/api/users/{env.users[target].id}", json=body, headers=env.headers(actor))


# --- users -------------------------------------------------------------------

def test_user_admin_cannot_edit_self(env):
    r = _put_user(env, "useradmin", "useradmin", {"group_id": str(env.groups["full"].id)})
    assert r.status_code == 403


def test_user_admin_cannot_assign_higher_group(env):
    r = _put_user(env, "useradmin", "reader", {"group_id": str(env.groups["full"].id)})
    assert r.status_code == 403
    r = _put_user(env, "useradmin", "reader", {"group_id": str(env.groups["root"].id)})
    assert r.status_code == 403


def test_user_admin_can_assign_lower_group(env):
    r = _put_user(env, "useradmin", "reader2", {"group_id": str(env.groups["nothing"].id), "full_name": "x"})
    assert r.status_code == 200, r.text
    assert r.json()["group_id"] == str(env.groups["nothing"].id)


def test_user_admin_cannot_manage_higher_user(env):
    assert _put_user(env, "useradmin", "full", {"full_name": "x"}).status_code == 403
    assert _put_user(env, "useradmin", "root", {"is_active": False}).status_code == 403
    r = env.client.delete(f"/api/users/{env.users['full'].id}", headers=env.headers("useradmin"))
    assert r.status_code == 403


def test_update_ignores_password_field(env):
    before = env.user("nothing").hashed_password
    r = _put_user(env, "useradmin", "nothing", {"password": "Other-Password-99"})
    assert r.status_code == 200
    assert env.user("nothing").hashed_password == before


def test_only_superuser_resets_passwords(env):
    target = env.users["nothing2"].id
    body = {"new_password": "Reset-Password-2026"}
    assert env.client.post(f"/api/users/{target}/reset-password", json=body,
                           headers=env.headers("useradmin")).status_code == 403
    old = env.headers("nothing2")
    r = env.client.post(f"/api/users/{target}/reset-password", json=body, headers=env.headers("root"))
    assert r.status_code == 200, r.text
    u = env.user("nothing2")
    assert u.force_password_change and security.verify_password("Reset-Password-2026", u.hashed_password)
    assert env.client.get("/api/auth/me", headers=old).status_code == 401  # sessions ended


def test_created_user_must_change_password_and_policy_applies(env):
    body = {"username": PREFIX + "New1", "email": f"{PREFIX}new1@example.com", "password": "short",
            "group_id": str(env.groups["reader"].id)}
    assert env.client.post("/api/users/", json=body, headers=env.headers("useradmin")).status_code == 422
    body["password"] = "Fresh-Password-2026"
    r = env.client.post("/api/users/", json=body, headers=env.headers("useradmin"))
    assert r.status_code == 200, r.text
    assert r.json()["force_password_change"] is True
    assert r.json()["username"] == PREFIX + "new1"  # stored lower-case
    body.update(username=PREFIX + "new2", email=f"{PREFIX}new2@example.com", group_id=str(env.groups["full"].id))
    assert env.client.post("/api/users/", json=body, headers=env.headers("useradmin")).status_code == 403


def test_last_superuser_and_self_protection(env):
    root = env.users["root"].id
    assert env.client.delete(f"/api/users/{root}", headers=env.headers("root")).status_code == 403
    assert _put_user(env, "root", "root", {"is_active": False}).status_code == 403


def test_change_own_password(env):
    h = env.headers("reader")
    r = env.client.post("/api/users/change-password", headers=h,
                        json={"old_password": "wrong", "new_password": "Brand-New-Pass-1"})
    assert r.status_code == 400
    r = env.client.post("/api/users/change-password", headers=h,
                        json={"old_password": PASSWORD, "new_password": "Brand-New-Pass-1"})
    assert r.status_code == 200, r.text
    new_token = r.json()["access_token"]
    assert env.client.get("/api/auth/me", headers=h).status_code == 401
    me = env.client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_token}"})
    assert me.status_code == 200 and me.json()["permissions"]["companies"] == "read"


def test_logout_revokes_token(env):
    h = env.headers("reader2")
    assert env.client.post("/api/auth/logout", headers=h).status_code == 200
    assert env.client.get("/api/auth/me", headers=h).status_code == 401


def test_login_is_case_insensitive_and_generic_on_failure(env):
    r = env.client.post("/api/auth/token", data={"username": (PREFIX + "Full").upper(), "password": PASSWORD})
    assert r.status_code == 200, r.text
    r = env.client.post("/api/auth/token", data={"username": PREFIX + "full", "password": "nope"})
    assert r.status_code == 401


# --- groups ------------------------------------------------------------------

def test_group_admin_rules(env):
    h = env.headers("groupadmin")
    # own group
    r = env.client.put(f"/api/rbac/groups/{env.groups['groupadmin'].id}", json={"permissions": {"users.groups": "write", "companies": "write", "users": "write"}}, headers=h)
    assert r.status_code == 403
    # cannot grant more than own
    r = env.client.post("/api/rbac/groups", json={"name": PREFIX + "g1", "permissions": {"users": "write"}}, headers=h)
    assert r.status_code == 403
    # system group
    r = env.client.put(f"/api/rbac/groups/{env.groups['system'].id}", json={"permissions": {}}, headers=h)
    assert r.status_code == 403
    # a lower group is fine; client cannot mark it as system
    r = env.client.post("/api/rbac/groups", json={"name": PREFIX + "g2", "permissions": {"companies": "read"}, "is_system": True}, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["is_system"] is False and r.json()["is_superuser"] is False
    # invalid keys are rejected
    r = env.client.post("/api/rbac/groups", json={"name": PREFIX + "g3", "permissions": {"management": "write"}}, headers=h)
    assert r.status_code == 422


def test_superuser_group_permissions_are_fixed(env):
    r = env.client.put(f"/api/rbac/groups/{env.groups['root'].id}", json={"permissions": {}}, headers=env.headers("root"))
    assert r.status_code == 400


def test_groups_visible_to_user_admin(env):
    assert env.client.get("/api/rbac/groups", headers=env.headers("useradmin")).status_code == 200
    assert env.client.get("/api/rbac/groups", headers=env.headers("nothing")).status_code == 403


# --- other modules -----------------------------------------------------------

def test_audit_rules(env):
    assert env.client.get("/api/audit-logs", headers=env.headers("useradmin")).status_code == 403
    assert env.client.post("/api/audit/cleanup?days=365", headers=env.headers("full")).status_code == 403
    assert env.client.post("/api/audit/cleanup?days=0", headers=env.headers("root")).status_code == 422


def test_backup_restore_is_superuser_only(env):
    r = env.client.post("/api/backup/restore/x.dump", headers=env.headers("full"))
    assert r.status_code == 403
    assert env.client.get("/api/backup/explore", headers=env.headers("full")).status_code == 403


def test_no_access_group_sees_nothing(env):
    h = env.headers("nothing")
    for path in ("/api/companies/", "/api/users/", "/api/domains", "/api/audit-logs"):
        assert env.client.get(path, headers=h).status_code == 403, path
    assert env.client.get("/api/system/modules", headers=h).status_code == 200


def test_kms_personal_zone(env):
    owner, other = env.headers("nothing"), env.headers("reader")
    r = env.client.post("/api/kms/articles", headers=owner, json={"zone": "personal", "title": "mine", "content": "<p>x</p>"})
    assert r.status_code == 200, r.text
    art = r.json()["id"]
    assert env.client.get(f"/api/kms/articles/{art}", headers=other).status_code == 403
    assert env.client.get("/api/kms/tree?zone=general", headers=owner).status_code == 403
    files = {"file": ("a.txt", b"secret", "text/plain")}
    up = env.client.post(f"/api/kms/articles/{art}/attachments", headers=owner, files=files)
    assert up.status_code == 201, up.text
    att = up.json()["id"]
    assert env.client.get(f"/api/kms/attachments/{att}/download", headers=other).status_code == 403
    assert env.client.get(f"/api/kms/attachments/{att}/download", headers=owner).status_code == 200
    assert env.client.delete(f"/api/kms/articles/{art}", headers=owner).status_code == 200


def test_attachment_folders_not_public(env):
    assert env.client.get("/static/kms_attachments/anything.txt").status_code == 404
    assert env.client.get("/static/attachments/anything.txt").status_code == 404


def test_upload_rejects_svg(env):
    files = {"file": ("x.svg", b"<svg onload='alert(1)'/>", "image/svg+xml")}
    assert env.client.post("/api/upload", headers=env.headers("root"), files=files).status_code == 400


def test_portfolio_editor_limited_company_update(env):
    async def mk():
        return await _make_group("home", {"portfolio.home": "write"})
    g = env.run(mk)
    u = env.run(_make_user, "home", g.id)
    env.users["home"] = u
    cid = env.client.get("/api/companies/", headers=env.headers("root")).json()
    if not cid:
        pytest.skip("no companies in the database")
    cid = cid[0]["id"]
    h = env.headers("home")
    assert env.client.put(f"/api/companies/{cid}", json={"name": "hijack"}, headers=h).status_code == 403
    current = env.client.get(f"/api/companies/{cid}", headers=h)
    assert current.status_code == 200
    data = current.json().get("portfolio_data") or {}
    assert env.client.put(f"/api/companies/{cid}", json={"portfolio_data": data}, headers=h).status_code == 200


def test_unique_ids_not_guessable_tokens(env):
    # tokens carry the user id (not the username) and a unique jti
    t1, t2 = env.token("full"), env.token("full")
    p1 = security.jwt.decode(t1, security.settings.SECRET_KEY, algorithms=[security.ALGORITHM])
    p2 = security.jwt.decode(t2, security.settings.SECRET_KEY, algorithms=[security.ALGORITHM])
    assert uuid.UUID(p1["sub"]) == env.users["full"].id and p1["jti"] != p2["jti"]
