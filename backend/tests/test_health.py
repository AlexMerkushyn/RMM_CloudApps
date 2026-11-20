"""GET /api/health, the heartbeat and the unhandled-error answer (incident 2026-11-20, docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md)."""
import asyncio
import json
import time

from starlette.requests import Request

from app.services import diagnostics, health


def test_health_ok_without_sign_in(app_client):
    from app.tasks.diagnostics_tasks import portal_heartbeat
    portal_heartbeat()                                           # what beat + the worker do every minute
    r = app_client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert r.headers["cache-control"] == "no-store"


def test_health_fails_on_db_redis_and_old_heartbeat(app_client, monkeypatch):
    async def no(*_a):
        return False
    monkeypatch.setattr(health, "_db_ok", no)
    r = app_client.get("/api/health")
    assert r.status_code == 503 and r.json()["status"] == "fail" and "db" in r.json()["failed"]

    async def old_beat():
        return True, health.HEARTBEAT_MAX_AGE + 60
    monkeypatch.setattr(health, "_redis_heartbeat", old_beat)
    assert app_client.get("/api/health").json()["failed"] == ["db", "worker"]

    async def no_redis():
        return False, None
    monkeypatch.setattr(health, "_redis_heartbeat", no_redis)
    assert app_client.get("/api/health").json()["failed"] == ["db", "redis"]   # no «worker» guess when Redis itself is down

    async def never_beat():
        return True, None
    monkeypatch.setattr(health, "_redis_heartbeat", never_beat)
    assert "worker" in app_client.get("/api/health").json()["failed"]


def test_heartbeat_is_fresh_after_the_task():
    from app.tasks.diagnostics_tasks import portal_heartbeat
    portal_heartbeat()
    ok, age = asyncio.run(health._redis_heartbeat())
    assert ok and age is not None and age < 30


def _request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/api/auth/token", "headers": [], "query_string": b""})


def test_unhandled_error_says_db_unavailable_or_server_error(monkeypatch):
    from app import main
    state = {"ok": False, "calls": 0}

    async def db_ok():
        state["calls"] += 1
        return state["ok"]
    monkeypatch.setattr(health, "_db_ok", db_ok)
    monkeypatch.setattr(health, "_db_down_cache", None)

    r = asyncio.run(main._unhandled_error(_request(), RuntimeError("could not access file")))
    body = json.loads(r.body)
    assert r.status_code == 503 and body["code"] == "db_unavailable" and "מסד הנתונים" in body["detail"]
    assert "could not access" not in r.body.decode()             # the error itself never reaches the client
    asyncio.run(main._unhandled_error(_request(), RuntimeError("x")))
    assert state["calls"] == 1                                   # cached: an outage does not open a test connection per request

    monkeypatch.setattr(health, "_db_down_cache", None)
    state["ok"] = True
    r = asyncio.run(main._unhandled_error(_request(), RuntimeError("bug")))
    assert r.status_code == 500 and json.loads(r.body) == {"detail": main.SERVER_ERROR_TEXT, "code": "server_error"}

    monkeypatch.setattr(health, "_db_down_cache", (time.monotonic() - health.DB_DOWN_CACHE_S - 1, True))   # expired
    assert asyncio.run(main._unhandled_error(_request(), RuntimeError("bug"))).status_code == 500


def test_diagnostics_warns_about_unused_extensions():
    w = diagnostics._warnings({"database": {"extensions": [{"name": "plpgsql", "version": "1.0"}, {"name": "timescaledb", "version": "2.32.0"}]},
                               "app": {"backup": {"last_at": "2099-01-01T00:00:00+00:00"}}})
    keys = {x["key"]: x for x in w}
    assert "ext:timescaledb" in keys and keys["ext:timescaledb"]["level"] == "warn" and "ext:plpgsql" not in keys
