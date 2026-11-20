"""«אבחון מערכת» (services/diagnostics.py): a task that answers at once — the full check sends it and waits for the
answer to see that a worker takes tasks from the queue and the result comes back."""
from app.celery_app import celery_app


@celery_app.task(name="diagnostics_echo")
def diagnostics_echo(value: str) -> str:
    return value


@celery_app.task(name="portal_heartbeat")
def portal_heartbeat() -> None:
    """Every minute from beat (celery_app.py), run by a worker: `GET /api/health` reports «worker» when it stops (services/health.py)."""
    from app.services import health
    health.beat()
