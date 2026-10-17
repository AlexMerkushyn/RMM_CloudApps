"""«ניהול» → «אבחון מערכת» (services/diagnostics.py, owner 2026-10-17): the summary (cheap, cached), the warnings, the
full check (its own permission level, one at a time, audited). The full check's real round trips (internet, SMTP…) are
not run here — `full` is replaced."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import diagnostics

PREFIX = "diagtest"


@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            tokens = {}
            for n, perms in {"read": {"system.diagnostics": "read"}, "write": {"system.diagnostics": "write"}, "none": {"tickets.submit": "write"}}.items():
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            await db.commit()
            return tokens
    try:
        app_client.portal.call(cleanup)
        tokens = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, tokens
    app_client.portal.call(cleanup)


def test_summary_permissions_and_shape(ctx):
    client, h = ctx
    assert client.get("/api/system/diagnostics", headers=h["none"]).status_code == 403
    d = client.get("/api/system/diagnostics?refresh=true", headers=h["read"]).json()
    assert {"server", "services", "processes", "database", "redis", "app", "disks", "warnings"} <= set(d)
    assert d["server"]["cpu"]["count"] >= 1 and 0 <= d["server"]["memory"]["used_pct"] <= 100
    assert d["database"]["version"] and d["database"]["migration"]["ok"] is True          # the test DB is at head
    assert any(x["path"] == "/" for x in d["disks"]) and isinstance(d["services"], list)
    assert d["redis"]["latency_ms"] >= 0
    # cached: the second call is the same object for 15 s
    assert client.get("/api/system/diagnostics", headers=h["read"]).json()["at"] == d["at"]


def test_warnings_rules():
    now = datetime.now(timezone.utc)
    w = diagnostics._warnings({
        "server": {"memory": {"used_pct": 98, "available_h": "100 MB", "swap_used_pct": 60}, "cpu": {"load": [9.0, 1, 1], "count": 4, "load_pct": 225}},
        "disks": [{"path": "/", "label": "/", "used_pct": 96, "free_h": "1 GB", "inodes_pct": 10}],
        "services": [{"unit": "servicedesk-worker", "label": "worker", "state": "failed", "sub": "failed"}, {"unit": "nginx", "label": "nginx", "state": "active", "restarts": 5}],
        "database": {"max_connections": 100, "connections_total": 90, "migration": {"ok": False, "current": ["a"], "heads": ["b"]}, "longest_query_s": 400, "idle_in_tx": 2},
        "redis": {"celery_queue": 500},
        "app": {"backup": {"last_at": (now - timedelta(days=10)).isoformat()}, "tls": {"days": 2}, "beat_file_age_s": 3600, "logins_24h": {"failed": 30}},
    })
    keys = {x["key"]: x["level"] for x in w}
    assert keys["disk:/"] == "error" and keys["memory"] == "error" and keys["unit:servicedesk-worker"] == "error"
    assert keys["migrations"] == "error" and keys["tls"] == "error"
    assert {"swap", "load", "restarts:nginx", "db_conn", "long_query", "idle_tx", "queue", "backup_old", "beat", "logins"} <= set(keys)
    assert w[0]["level"] == "error"                                              # errors first
    assert diagnostics._warnings({"app": {"backup": {}}})[0]["key"] == "backup"


def test_full_check_level_lock_and_audit(ctx, monkeypatch):
    client, h = ctx

    async def fake_full(_factory):
        return [{"key": "x", "label": "X", "status": "ok", "detail": "", "ms": 1}, {"key": "y", "label": "Y", "status": "warn", "detail": "", "ms": 2}]
    monkeypatch.setattr(diagnostics, "full", fake_full)
    assert client.post("/api/system/diagnostics/full", headers=h["read"]).status_code == 403
    r = client.post("/api/system/diagnostics/full", headers=h["write"])
    assert r.status_code == 200 and r.json()["counts"] == {"ok": 1, "warn": 1, "error": 0}
    import redis
    from app.core.config import settings
    rd = redis.from_url(settings.REDIS_URL)
    rd.set("diag:full", "someone", ex=30)
    try:
        assert client.post("/api/system/diagnostics/full", headers=h["write"]).status_code == 409   # one at a time
    finally:
        rd.delete("diag:full")

    async def audited():
        async with AsyncSessionLocal() as db:
            return (await db.execute(text("SELECT count(*) FROM audit_logs WHERE action = 'DIAGNOSTICS_FULL' AND user_name = :u"), {"u": PREFIX + "_write"})).scalar()
    assert client.portal.call(audited) == 1
