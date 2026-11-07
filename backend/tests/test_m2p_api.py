"""
Mail2Priority inside the portal: the Redis schedule (replaces APScheduler), the Celery pass
(lock, state, sync worker on AsyncSession.run_sync), RBAC and the settings API against the
configured database with temporary users rbactest_m2pa*. The settings row is restored afterwards.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, func, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.mail2priority import Mail2PriorityEmail, Mail2PrioritySettings
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.mail2priority import state
from app.services.mail2priority.settings_store import snapshot_of

PREFIX = "rbactest_m2pa"
MID = "<rbactest-m2pa-"


class FakeRedis:
    """The subset of redis-py used by state.py."""

    def __init__(self):
        self.kv, self.h = {}, {}

    def set(self, k, v, nx=False, ex=None):
        if nx and k in self.kv:
            return None
        self.kv[k] = str(v)
        return True

    def get(self, k):
        return self.kv.get(k)

    def mget(self, *keys):
        return [self.kv.get(k) for k in keys]

    def mset(self, mapping):
        self.kv.update({k: str(v) for k, v in mapping.items()})

    def exists(self, k):
        return int(k in self.kv or k in self.h)

    def delete(self, k):
        self.kv.pop(k, None)
        self.h.pop(k, None)

    def expire(self, k, ttl):
        return True

    def incr(self, k):
        self.kv[k] = str(int(self.kv.get(k) or 0) + 1)

    def hgetall(self, k):
        return dict(self.h.get(k, {}))

    def hset(self, k, field=None, value=None, mapping=None):
        d = self.h.setdefault(k, {})
        if mapping:
            d.update({f: str(v) for f, v in mapping.items()})
        if field is not None:
            d[field] = str(value)

    def hincrby(self, k, field, n):
        d = self.h.setdefault(k, {})
        d[field] = str(int(d.get(field) or 0) + n)

    def pipeline(self):
        return self

    def execute(self):
        return []


@pytest.fixture
def fake_redis(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(state, "r", lambda: fake)
    return fake


# ─── Schedule and state (no database) ─────────────────────────────────────────
def test_due_plans_by_whole_intervals(fake_redis):
    t0 = datetime(2026, 9, 29, 12, 0, 0, tzinfo=timezone.utc)
    assert state.due(60, t0) is False                                  # first tick only plans
    assert state.get_schedule() == (t0 + timedelta(seconds=60), 60)
    assert state.due(60, t0 + timedelta(seconds=59)) is False
    assert state.due(60, t0 + timedelta(seconds=61)) is True
    assert state.get_schedule()[0] == t0 + timedelta(seconds=120)
    # a long pass: missed runs are not caught up
    assert state.due(60, t0 + timedelta(seconds=400)) is True
    assert state.get_schedule()[0] == t0 + timedelta(seconds=420)
    # the interval changed: the plan restarts one new interval from now
    assert state.due(30, t0 + timedelta(seconds=421)) is False
    assert state.get_schedule() == (t0 + timedelta(seconds=451), 30)


def test_lock_queue_and_counters(fake_redis):
    token = state.acquire_lock()
    assert token and state.acquire_lock() is None and state.is_running()
    state.release_lock("other")                 # someone else's token does not release it
    assert state.is_running()
    state.release_lock(token)
    assert not state.is_running()
    state.mark_queued()
    assert state.is_running()                   # a queued manual pass is shown as running
    state.clear_queued()
    state.run_started()
    state.run_finished("partial", "log", 3, 1)
    state.run_finished("success", "log2", 2, 0)
    s = state.get_state()
    assert (s["processed_count"], s["error_count"], s["last_run_status"], s["last_run_log"]) == (5, 1, "success", "log2")
    assert s["last_run_at"]
    state.reset_stats()
    assert state.get_state()["processed_count"] == 0 and state.get_state()["last_run_at"] is None


def test_worker_state_without_redis_is_idle(monkeypatch):
    import redis

    class Down:
        def __getattr__(self, name):
            def fail(*a, **kw):
                raise redis.ConnectionError("down")
            return fail

    monkeypatch.setattr(state, "r", lambda: Down())
    assert state.is_running() is False and state.get_state()["processed_count"] == 0
    with pytest.raises(redis.RedisError):
        state.acquire_lock()                     # fail closed: no pass without the lock


# ─── Database: settings row saved and restored around the module ──────────────
_COLUMNS = [c.name for c in Mail2PrioritySettings.__table__.columns]


async def _save_settings_row():
    """Saves the real row; for the tests scanning is on (the owner may have paused it on this host)."""
    async with AsyncSessionLocal() as db:
        row = await db.get(Mail2PrioritySettings, 1)
        saved = {c: getattr(row, c) for c in _COLUMNS} if row else None
        if row:
            row.scanning_enabled, row.scanning_paused_at, row.scanning_paused_by = True, None, None
            await db.commit()
        return saved


async def _restore_settings_row(saved):
    async with AsyncSessionLocal() as db:
        await db.execute(delete(Mail2PrioritySettings))
        if saved:
            db.add(Mail2PrioritySettings(**saved))
        await db.commit()


async def _cleanup():
    async with AsyncSessionLocal() as db:
        await db.execute(delete(Mail2PriorityEmail).where(Mail2PriorityEmail.message_id.like(MID + "%")))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


async def _setup():
    groups = {
        "admin": {"mail2priority.journal": "write", "mail2priority.settings": "write", "mail2priority.contacts": "write"},
        "reader": {"mail2priority.journal": "read", "mail2priority.settings": "read"},
        "none": {},
    }
    async with AsyncSessionLocal() as db:
        users = {}
        for name, perms in groups.items():
            g = UserGroup(name=f"{PREFIX}_{name}", permissions=normalize_permissions(perms))
            db.add(g)
            await db.flush()
            u = User(username=f"{PREFIX}_{name}", email=f"{PREFIX}_{name}@example.com",
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            users[name] = u
        await db.commit()
        return {k: security.create_user_token(u) for k, u in users.items()}


@pytest.fixture(scope="module")
def ctx(app_client):
    try:
        saved = app_client.portal.call(_save_settings_row)
        app_client.portal.call(_cleanup)
        tokens = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, {k: {"Authorization": f"Bearer {t}"} for k, t in tokens.items()}
    app_client.portal.call(_cleanup)
    app_client.portal.call(_restore_settings_row, saved)


def test_permissions(ctx, fake_redis, monkeypatch):
    client, h = ctx
    from app.tasks import mail2priority_tasks
    monkeypatch.setattr(mail2priority_tasks, "queue_run", lambda: None)
    base = "/api/mail2priority"
    for path in ("/emails", "/worker/status", "/worker/schedule", "/health", "/settings"):
        assert client.get(base + path, headers=h["reader"]).status_code == 200, path
        assert client.get(base + path, headers=h["none"]).status_code == 403, path
    for method, path in (("post", "/worker/run"), ("post", "/worker/reset-stats"), ("post", "/settings"),
                         ("delete", "/settings/autoreply/attachment"), ("post", "/settings/autoreply/test"),
                         ("post", "/emails/1/retry"), ("post", "/emails/1/choose"),
                         ("post", "/settings/test/priority"), ("post", "/settings/test/imap"), ("post", "/settings/test/smtp"),
                         ("get", "/contacts/customers?q=ab"), ("get", "/contacts/import/status"),
                         ("post", "/contacts/import")):
        kwargs = {"json": {}} if method == "post" else {}
        assert getattr(client, method)(base + path, headers=h["reader"], **kwargs).status_code == 403, path


def test_settings_passwords_encrypted_and_never_returned(ctx, fake_redis):
    client, h = ctx
    body = {
        "priority_base_url": "https://prio.example/odata/Priority/tabula.ini/demo",
        "priority_api_user": "api", "priority_api_pass": "Prio-Secret-1",
        "imap_server": "mail.example", "imap_port": 993, "imap_email": "support@example.com",
        "imap_password": "Imap-Secret-1", "imap_folder": "INBOX", "poll_interval_seconds": 45,
        "is_mock_mode": True, "attachments_allowed_ext": ".PDF; *.docx pdf",
    }
    r = client.post("/api/mail2priority/settings", headers=h["admin"], json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["priority_base_url"].endswith("/")                      # trailing slash added
    assert out["attachments_allowed_ext"] == "pdf, docx"
    assert out["priority_api_pass_is_set"] and out["imap_password_is_set"] and not out["smtp_password_is_set"]
    assert "Secret" not in r.text
    assert state.get_schedule()[1] == 45                               # interval change reschedules

    # an empty password keeps the stored one; the stored value is Fernet, not the plain text
    r = client.post("/api/mail2priority/settings", headers=h["admin"], json={**body, "imap_password": ""})
    assert r.json()["imap_password_is_set"]

    async def stored():
        async with AsyncSessionLocal() as db:
            return snapshot_of(await db.get(Mail2PrioritySettings, 1)), (await db.get(Mail2PrioritySettings, 1)).imap_password_enc
    snap, enc = client.portal.call(stored)
    assert snap["imap_password"] == "Imap-Secret-1" and snap["priority_api_pass"] == "Prio-Secret-1"
    assert b"Imap-Secret-1" not in bytes(enc)
    assert "Secret" not in client.get("/api/mail2priority/settings", headers=h["reader"]).text

    # validation from the original schema
    bad = client.post("/api/mail2priority/settings", headers=h["admin"],
                      json={**body, "autoreply_enabled": True, "autoreply_subject": " ", "autoreply_body": "x"})
    assert bad.status_code == 422
    bad = client.post("/api/mail2priority/settings", headers=h["admin"],
                      json={**body, "attachments_restrict_enabled": True, "attachments_allowed_ext": ".."})
    assert bad.status_code == 422
    assert client.post("/api/mail2priority/settings", headers=h["admin"],
                       json={**body, "poll_interval_seconds": 5}).status_code == 422


def test_run_now_is_queued(ctx, fake_redis, monkeypatch):
    client, h = ctx
    from app.tasks import mail2priority_tasks
    queued = []
    monkeypatch.setattr(mail2priority_tasks.mail2priority_run, "delay", lambda: queued.append(True))
    r = client.post("/api/mail2priority/worker/run", headers=h["admin"])
    assert r.json()["status"] == "started" and queued == [True]
    status = client.get("/api/mail2priority/worker/status", headers=h["reader"]).json()
    assert status["is_running"] is True and status["is_mock_mode"] is True
    assert client.post("/api/mail2priority/worker/run", headers=h["admin"]).json()["status"] == "already_running"


def test_pass_runs_sync_worker_on_the_async_session(ctx, fake_redis, monkeypatch):
    """The Celery pass: lock, state, and the sync worker writing through AsyncSession.run_sync."""
    client, _ = ctx
    from app.tasks import mail2priority_tasks

    seen = {}

    def fake_worker(snapshot, db, heartbeat=None):
        heartbeat()
        seen["password"] = snapshot["imap_password"]
        db.add(Mail2PriorityEmail(message_id=MID + "sync>", sender="x", subject="s", status="pending", attempts=0))
        db.commit()
        rec = db.scalar(select(Mail2PriorityEmail).where(Mail2PriorityEmail.message_id == MID + "sync>"))
        rec.status = "done"
        db.commit()
        db.add(Mail2PriorityEmail(message_id=MID + "sync>", sender="dup"))
        try:
            db.commit()
        except Exception:
            db.rollback()                                   # the per-email rollback of the worker
        return {"processed": 1, "errors": 0, "log": "📊 סיכום"}

    monkeypatch.setattr("app.services.mail2priority.mail_worker.run_worker_sync", fake_worker)
    assert client.portal.call(mail2priority_tasks._pass, False) == "done"
    assert seen["password"] == "Imap-Secret-1"
    s = state.get_state()
    assert (s["last_run_status"], s["processed_count"], s["is_running"]) == ("success", 1, False)

    async def count():
        async with AsyncSessionLocal() as db:
            return await db.scalar(select(func.count()).where(Mail2PriorityEmail.message_id == MID + "sync>",
                                                              Mail2PriorityEmail.status == "done"))
    assert client.portal.call(count) == 1

    # scheduled tick: the first one only plans the next pass
    assert client.portal.call(mail2priority_tasks._pass, True) == "not due"
    # a pass while another holds the lock is skipped
    fake_redis.set(state.LOCK_KEY, "busy")
    fake_redis.delete(state.NEXT_RUN_KEY)
    assert client.portal.call(mail2priority_tasks._pass, False) == "already running"


def test_settings_checks_use_stored_passwords(ctx, fake_redis, monkeypatch):
    """An empty password field in the test = the stored one (after test_settings_passwords_... saved them)."""
    client, h = ctx
    from app.services.mail2priority import checks
    seen = {}
    monkeypatch.setattr(checks, "check_priority", lambda url, user, pw: seen.update(p=(url, pw)) or {"ok": True, "message": "ok", "details": []})
    monkeypatch.setattr(checks, "check_imap", lambda *a: seen.update(i=a) or {"ok": False, "message": "x", "details": []})
    monkeypatch.setattr(checks, "check_smtp", lambda cfg: seen.update(s=cfg) or {"ok": True, "message": "ok", "details": ["a"]})
    r = client.post("/api/mail2priority/settings/test/priority", headers=h["admin"],
                    json={"priority_base_url": "https://prio.example/odata/Priority/tabula.ini/demo", "priority_api_user": "api", "priority_api_pass": ""})
    assert r.status_code == 200, r.text
    assert r.json()["ok"] and seen["p"] == ("https://prio.example/odata/Priority/tabula.ini/demo/", "Prio-Secret-1")
    # another address with an empty password never gets the stored one (audit 2026-11-06, M1)
    r = client.post("/api/mail2priority/settings/test/priority", headers=h["admin"],
                    json={"priority_base_url": "https://evil.example/x", "priority_api_user": "api", "priority_api_pass": ""})
    assert r.status_code == 400
    r = client.post("/api/mail2priority/settings/test/imap", headers=h["admin"],
                    json={"imap_server": "m.example", "imap_email": "a@example.com", "imap_password": "typed"})
    assert r.json() == {"ok": False, "message": "x", "details": []} and seen["i"][3] == "typed"
    client.post("/api/mail2priority/settings/test/smtp", headers=h["admin"],
                json={"imap_server": "mail.example", "imap_port": 993, "imap_email": "support@example.com"})
    assert (seen["s"].server, seen["s"].user, seen["s"].password) == ("mail.example", "support@example.com", "Imap-Secret-1")


def test_pause_and_resume_scanning(ctx, fake_redis, monkeypatch):
    client, h = ctx
    from app.tasks import mail2priority_tasks
    queued = []
    monkeypatch.setattr(mail2priority_tasks.mail2priority_run, "delay", lambda: queued.append(True))
    fake_redis.delete(state.LOCK_KEY)
    fake_redis.delete(state.QUEUED_KEY)
    assert client.post("/api/mail2priority/worker/pause", headers=h["reader"]).status_code == 403

    r = client.post("/api/mail2priority/worker/pause", headers=h["admin"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["scanning_enabled"] is False and body["scanning_paused_by"] == PREFIX + "_admin" and body["scanning_paused_at"]
    assert state.stop_requested() and state.pass_heartbeat("t") is False     # a running pass stops at the next email
    assert client.post("/api/mail2priority/worker/run", headers=h["admin"]).status_code == 409
    assert queued == []
    # neither a scheduled nor a manual pass runs while paused
    assert client.portal.call(mail2priority_tasks._pass, True) == "paused"
    assert client.portal.call(mail2priority_tasks._pass, False) == "paused"
    assert client.get("/api/mail2priority/worker/status", headers=h["reader"]).json()["scanning_enabled"] is False
    # paused: no stale «next run» — the panel re-asked for it in a loop and froze the portal (2026-10-07)
    sched = client.get("/api/mail2priority/worker/schedule", headers=h["reader"]).json()
    assert sched["paused"] is True and sched["next_run_at"] is None

    r = client.post("/api/mail2priority/worker/resume", headers=h["admin"])
    assert r.json()["scanning_enabled"] is True and r.json()["scanning_paused_by"] is None
    assert not state.stop_requested() and state.get_schedule()[0] is not None
    assert client.post("/api/mail2priority/worker/run", headers=h["admin"]).json()["status"] == "started"
