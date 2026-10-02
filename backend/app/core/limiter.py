from slowapi import Limiter


def _client_key(request) -> str:
    """Rate limits per real client (services/remote_access.client_ip; same as uvicorn's client behind nginx)."""
    from app.services.remote_access import client_ip
    return client_ip(request) or "unknown"


limiter = Limiter(key_func=_client_key)
