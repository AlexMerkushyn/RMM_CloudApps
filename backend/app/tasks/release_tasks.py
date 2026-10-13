"""release_mail_tick (beat, every 15 minutes): after a deploy, the e-mail of the new version, once (services/release_mail.py)."""
from app.celery_app import celery_app
from app.tasks.async_runner import run_async


async def _tick():
    from app.db.session import AsyncSessionLocal
    from app.services import release_mail
    async with AsyncSessionLocal() as db:
        return await release_mail.tick(db)


@celery_app.task(name="release_mail_tick")
def release_mail_tick():
    import redis
    from app.core.config import settings
    r = redis.from_url(settings.REDIS_URL, socket_timeout=5)
    if not r.set("release_mail:tick", "1", nx=True, ex=600):
        return "busy"
    try:
        return run_async(_tick())
    finally:
        r.delete("release_mail:tick")
