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


@pytest.fixture(scope="session", autouse=True)
def cdata_never_live():
    """The C-Data account is LIVE (purchases cost money): in the tests its client refuses every call without the fake
    transport (services/cdata/client.NETWORK_ALLOWED), and no sync task is ever queued."""
    from app.services.cdata import client as cdc
    from app.tasks import cdata_tasks as ct
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(cdc, "NETWORK_ALLOWED", False)
        mp.setattr(ct.cdata_sync_now, "delay", lambda *a, **k: None)
        yield


@pytest.fixture(scope="session", autouse=True)
def no_home_domains_task():
    """Saving a «בית» page queues home_domains_sync, which adds the pages' domains to the monitoring and scans them — never
    from the tests (the dev server's worker would add the test companies' domains); tests call home_domains.run(scan=False)."""
    from app.tasks import domain_tasks as dt
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dt.home_domains_sync, "delay", lambda *a, **k: None)
        yield


@pytest.fixture(scope="session", autouse=True)
def push_jobs_in_the_test_loop():
    """«שליחה ל-Priority» runs in Celery (priority_sync_push); in the tests the job runs as a task of the app's own event loop
    (no worker) — the endpoint's wait sees it finish, so the tests get the answer at once."""
    import asyncio
    from app.tasks import priority_sync_tasks as pst
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(pst.priority_sync_push, "delay", lambda *a: asyncio.get_running_loop().create_task(pst._push_job(*a)))
        yield
