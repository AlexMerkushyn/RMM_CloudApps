"""Remote access through Cloudflare (docs/REMOTE_ACCESS.md) — remote_access_editor_check (beat, hourly; also queued right
away when someone's diagram editor did not load): the diagram editor's files must pass Access without the login
(services/editor_path.py); blocked + a stored Cloudflare token → the portal fixes it by itself."""
import logging

from app.celery_app import celery_app
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)


async def _check() -> dict:
    from app.db.session import AsyncSessionLocal
    from app.services import editor_path
    async with AsyncSessionLocal() as db:
        return await editor_path.auto(db)


@celery_app.task(name="remote_access_editor_check")
def remote_access_editor_check():
    res = run_async(_check())
    if res.get("fixed") or res.get("ok") is False:
        log.info("diagram editor path: %s", res)
    return res
