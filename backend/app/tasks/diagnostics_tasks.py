"""«אבחון מערכת» (services/diagnostics.py): a task that answers at once — the full check sends it and waits for the
answer to see that a worker takes tasks from the queue and the result comes back."""
from app.celery_app import celery_app


@celery_app.task(name="diagnostics_echo")
def diagnostics_echo(value: str) -> str:
    return value
