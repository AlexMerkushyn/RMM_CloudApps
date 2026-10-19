import pytest


@pytest.fixture(scope="session")
def app_client():
    """
    One in-process TestClient (one event loop) for all API tests: the async DB pool binds its
    connections to the loop, so separate TestClients per module would break each other.
    """
    from fastapi.testclient import TestClient

    from app.core.limiter import limiter
    from app.main import app

    limiter.enabled = False
    with TestClient(app) as client:
        yield client
    limiter.enabled = True


@pytest.fixture(scope="session", autouse=True)
def no_priority_tasks():
    """Tests never queue Celery tasks that may call Priority (the dev server's Priority is real and paid per call): the
    AD push queues «לא פעיל» for leavers (priority_auto_deactivate) — recorded here instead."""
    from app.tasks import priority_sync_tasks as pst
    calls = []
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(pst.priority_auto_deactivate, "delay", lambda *a, **k: calls.append(a))
        yield calls
