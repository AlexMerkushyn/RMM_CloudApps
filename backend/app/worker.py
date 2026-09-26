from app.celery_app import celery_app


@celery_app.task(name="check_all_domains_periodic")
def check_all_domains_task():
    """Periodic task to check all domains for SSL and registration expiry"""
    from app.tasks.domain_tasks import check_all_domains_periodic
    check_all_domains_periodic()

# The beat schedule lives in app/celery_app.py only — do not reassign celery_app.conf.beat_schedule here.
