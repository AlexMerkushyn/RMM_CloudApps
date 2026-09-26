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
