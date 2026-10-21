import logging
from app.tasks.async_runner import run_async
from datetime import datetime, timedelta, timezone
from app.db.session import AsyncSessionLocal
from app.models.kms_article import KmsArticle
from sqlalchemy import select, delete
from celery import shared_task

logger = logging.getLogger(__name__)

async def _purge_deleted_articles():
    async with AsyncSessionLocal() as db:
        from app.core.permissions import module_enabled
        from app.dependencies import get_module_settings
        if not module_enabled(await get_module_settings(db), "internal_kms"):   # «מודולים»: off stops it too
            return
        try:
            cutoff_date = datetime.now(timezone.utc) - timedelta(days=30)
            
            # We need to find articles where deleted_at < cutoff_date
            query = select(KmsArticle).where(KmsArticle.deleted_at < cutoff_date)
            result = await db.execute(query)
            articles_to_delete = result.scalars().all()
            
            count = len(articles_to_delete)
            if count > 0:
                logger.info(f"Found {count} articles to permanently delete.")
                from app.routers.internal_kms import remove_attachment_files
                await remove_attachment_files(db, [a.id for a in articles_to_delete])
                for article in articles_to_delete:
                    await db.delete(article)
                await db.commit()
                logger.info(f"Successfully deleted {count} old KMS articles.")
            else:
                logger.info("No old KMS articles to delete.")
                
        except Exception as e:
            logger.error(f"Error purging deleted KMS articles: {e}")
            await db.rollback()

@shared_task(name='purge_deleted_kms_articles')
def purge_deleted_kms_articles():
    """
    Physically deletes articles of both zones of «מאגר מידע פנימי» that are in the trash for over 30 days (and their files).
    """
    logger.info("Starting purge of deleted KMS articles...")
    run_async(_purge_deleted_articles())


async def _confirmation_reminders():
    """«מאגר מידע פנימי»: a day before the due date and every day after it (up to 14 days) everyone who did not approve
    a general article gets a reminder (routers/internal_kms.send_reminders; at most one a day per user)."""
    from datetime import date, timedelta as td
    from app.core.permissions import module_enabled
    from app.dependencies import get_module_settings
    from app.routers.internal_kms import send_reminders
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "internal_kms"):
            return 0
        today = date.today()
        arts = (await db.execute(select(KmsArticle).where(
            KmsArticle.zone == "general", KmsArticle.deleted_at.is_(None), KmsArticle.requires_read_confirmation.is_(True),
            KmsArticle.confirm_due_at.isnot(None), KmsArticle.confirm_due_at <= today + td(days=1),
            KmsArticle.confirm_due_at >= today - td(days=14)))).scalars().all()
        sent = 0
        for a in arts:
            try:
                sent += await send_reminders(db, a, None, min_gap_hours=20)
            except Exception as e:          # one article never stops the others
                logger.warning("kms reminder %s: %s", a.id, e)
                await db.rollback()
        # «נהלי עבודה» of the companies (routers/work_procedures.py, 2026-10-21): the same rule
        from app.models.work_procedure import WorkProcedure
        from app.routers.work_procedures import send_reminders as wp_reminders
        procs = (await db.execute(select(WorkProcedure).where(
            WorkProcedure.confirm_due_at.isnot(None), WorkProcedure.confirm_due_at <= today + td(days=1),
            WorkProcedure.confirm_due_at >= today - td(days=14)))).scalars().all()
        for p in procs:
            try:
                sent += await wp_reminders(db, p, None, min_gap_hours=20)
            except Exception as e:
                logger.warning("work procedure reminder %s: %s", p.id, e)
                await db.rollback()
        return sent


@shared_task(name='kms_confirmation_reminders')
def kms_confirmation_reminders():
    return run_async(_confirmation_reminders())
