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
