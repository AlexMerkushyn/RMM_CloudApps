from celery import Celery
from app.core.config import settings

celery_app = Celery("service_desk")
celery_app.conf.broker_url = settings.REDIS_URL
celery_app.conf.result_backend = settings.REDIS_URL
celery_app.conf.task_serializer = 'json'
celery_app.conf.result_serializer = 'json'
celery_app.conf.accept_content = ['json']
celery_app.conf.timezone = 'UTC'
celery_app.conf.enable_utc = True

celery_app.conf.broker_transport_options = {
    'visibility_timeout': 3600,
    'socket_timeout': 30,
    'socket_connect_timeout': 30,
}
celery_app.conf.result_backend_transport_options = {
    'socket_timeout': 30,
    'socket_connect_timeout': 30,
}

# Explicitly include the task modules here
celery_app.conf.update(include=['app.tasks.backup_tasks', 'app.tasks.domain_tasks', 'app.tasks.audit_tasks', 'app.tasks.kms_tasks', 'app.tasks.tls_tasks', 'app.tasks.mail2priority_tasks', 'app.tasks.whatsapp_tasks', 'app.tasks.wa_relay_tasks', 'app.tasks.firewall_tasks', 'app.tasks.acronis_tasks', 'app.tasks.m365_tasks', 'app.tasks.priority_sync_tasks', 'app.tasks.release_tasks', 'app.tasks.diagnostics_tasks', 'app.tasks.screenconnect_tasks', 'app.tasks.remote_access_tasks', 'app.tasks.cdata_tasks', 'app.tasks.pbx_tasks', 'app.tasks.voice_ai_tasks', 'app.tasks.service_calls_tasks', 'app.worker'])

from celery.schedules import crontab

celery_app.conf.beat_schedule = {
    # GET /api/health: proves beat + worker + queue together (services/health.py, incident 2026-11-20)
    'portal-heartbeat': {'task': 'portal_heartbeat', 'schedule': 60.0, 'options': {'expires': 60}},
    'acronis-tick': {'task': 'acronis_tick', 'schedule': 60.0, 'options': {'expires': 60}},
    # C-Data (Microsoft licences): the parts that are due — reading only (tasks/cdata_tasks.py)
    'cdata-tick': {'task': 'cdata_tick', 'schedule': 60.0, 'options': {'expires': 60}},
    'acronis-auto-fetch': {'task': 'acronis_auto_fetch', 'schedule': crontab(minute=0)},     # hourly; acts only at 05:00 Israel
    'cdata-alerts-daily': {'task': 'cdata_alerts_daily', 'schedule': crontab(hour=5, minute=0)},     # 08:00 Israel
    'home-domains-sync': {'task': 'home_domains_sync', 'schedule': 3600.0, 'options': {'expires': 3600}},
    'remote-access-editor-check': {'task': 'remote_access_editor_check', 'schedule': 3600.0, 'options': {'expires': 3600}},
    'm365-tick': {'task': 'm365_tick', 'schedule': 60.0, 'options': {'expires': 60}},
    'priority-sync-tick': {'task': 'priority_sync_tick', 'schedule': 300.0, 'options': {'expires': 300}},
    'whatsapp-tick': {'task': 'whatsapp_tick', 'schedule': 5.0, 'options': {'expires': 5}},
    'wa-relay-tick': {'task': 'wa_relay_tick', 'schedule': 5.0, 'options': {'expires': 5}},
    'firewall-tick': {'task': 'firewall_tick', 'schedule': 600.0, 'options': {'expires': 300}},
    'screenconnect-tick': {'task': 'screenconnect_tick', 'schedule': 60.0, 'options': {'expires': 60}},
    'service-calls-tick': {'task': 'service_calls_tick', 'schedule': 60.0, 'options': {'expires': 60}},   # «קריאות שירות»: what sync.due says
    'check-backup-every-hour': {
        'task': 'check_auto_backup',
        'schedule': crontab(minute=0),
    },
    'auto-cleanup-audit-logs-midnight': {
        'task': 'auto_cleanup_audit_logs',
        'schedule': crontab(hour=0, minute=0),
    },
    'check-domains-every-5-hours': {
        'task': 'check_all_domains_periodic',
        'schedule': crontab(minute=0, hour='*/5'),
    },
    # the PBX web certificate: a daily look and (only when switched on) the renewal by CSR (tasks/pbx_tasks.py)
    'pbx-monitor-tick': {'task': 'pbx_monitor_tick', 'schedule': 300.0, 'options': {'expires': 240}},
    'pbx-security-tick': {'task': 'pbx_security_tick', 'schedule': 60.0, 'options': {'expires': 50}},
    # the PBX protection state (fail2ban bans, ports, configuration): every minute — a ban of OUR address mails at once (owner 2026-11-18)
    'pbx-bans-tick': {'task': 'pbx_bans_tick', 'schedule': 60.0, 'options': {'expires': 50}},
    'pbx-calls-close-stale': {'task': 'pbx_calls_close_stale', 'schedule': 600.0, 'options': {'expires': 540}},
    'pbx-calls-purge': {'task': 'pbx_calls_purge', 'schedule': crontab(hour=3, minute=10)},
    'pbx-cert-daily': {'task': 'pbx_cert_daily', 'schedule': crontab(hour=4, minute=40)},
    # «עוזר קולי»: retry the tickets, close lost calls, remove old recordings (tasks/voice_ai_tasks.py)
    'voice-ai-tick': {'task': 'voice_ai_tick', 'schedule': 300.0, 'options': {'expires': 240}},
    'renew-portal-tls-daily': {
        'task': 'tls_renew_daily',
        'schedule': crontab(hour=4, minute=15),
    },
    'scan-domains-daily': {
        'task': 'scan_all_domains_periodic',
        'schedule': crontab(hour=1, minute=30),
    },
    # «מעקב דומיינים»: the daily digest goes out once its hour (domain_settings.digest_hour, Israel time) has come
    # after a deploy: the e-mail «what is new in this version», once per version (services/release_mail.py)
    'release-mail-tick': {
        'task': 'release_mail_tick',
        'schedule': 900.0,
        'options': {'expires': 600},
    },
    'domain-digest-tick': {
        'task': 'domain_digest_tick',
        'schedule': 600.0,
        'options': {'expires': 300},
    },
    # Mail2Priority: the pass itself runs only when its poll interval (settings, >= 10 s) has elapsed
    'mail2priority-tick': {
        'task': 'mail2priority_tick',
        'schedule': 10.0,
        'options': {'expires': 10},
    },
    'kms-confirmation-reminders-daily': {          # «מאגר מידע פנימי»: read & approve reminders, 09:00 Israel
        'task': 'kms_confirmation_reminders',
        'schedule': crontab(hour=6, minute=0),
    },
    'purge-deleted-kms-articles-daily': {
        'task': 'purge_deleted_kms_articles',
        'schedule': crontab(hour=3, minute=0),
    },
}
