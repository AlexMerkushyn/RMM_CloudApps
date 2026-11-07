import os
import subprocess
from datetime import datetime, timezone
from celery import shared_task
from urllib.parse import urlparse

def get_db_host():
    """
    Extracts the database host from DATABASE_URL or defaults to localhost.
    Works for both native (localhost) and Docker (db) setups.
    """
    from app.core.config import settings
    db_url = settings.DATABASE_URL
    if "@" in db_url:
        try:
            host_part = db_url.split("@")[1].split("/")[0]
            if ":" in host_part:
                return host_part.split(":")[0]
            return host_part
        except Exception:
            pass
    return "localhost"

def get_db_container_name():
    """Returns the expected name of the postgres container in Docker setups."""
    return "servicedesk-db-1"

@shared_task(name="backup_db_task")
def backup_db_task(backup_dir: str):
    """
    Executes pg_dump to backup the database to the specified directory.
    """
    import traceback
    from app.core.config import settings
    
    old_umask = os.umask(0o077)       # a dump holds password hashes and the whole client base: owner only (audit 2026-11-06, M8)
    try:
        if not os.path.exists(backup_dir):
            os.makedirs(backup_dir, mode=0o700, exist_ok=True)
        _owner_only(backup_dir)

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"backup_{timestamp}.dump"
        filepath = os.path.join(backup_dir, filename)

        # Safely get variables from settings instead of parsing the URL manually
        db_name = settings.POSTGRES_DB
        user = settings.POSTGRES_USER
        password = settings.POSTGRES_PASSWORD
        
        # Get host and port from DATABASE_URL manually as urlparse fails on unescaped #
        host = "localhost"
        port = 5432
        db_url_str = str(settings.DATABASE_URL)
        if "@" in db_url_str:
            try:
                host_part = db_url_str.split("@")[1].split("/")[0]
                if ":" in host_part:
                    host = host_part.split(":")[0]
                    port = int(host_part.split(":")[1])
                else:
                    host = host_part
            except Exception:
                pass

        # Try to use local pg_dump first
        try:
            # We set PGPASSWORD environment variable for the command
            env = os.environ.copy()
            if password:
                env["PGPASSWORD"] = password
            
            cmd = [
                "pg_dump",
                "-h", host,
                "-p", str(port),
                "-U", user,
                "-F", "c", # Custom format (best for pg_restore)
                "-f", filepath,
                db_name
            ]
            
            subprocess.run(cmd, env=env, check=True, capture_output=True, text=True, timeout=300)
            return {"status": "success", "filename": filename, "path": filepath}
        except (subprocess.CalledProcessError, FileNotFoundError) as e:
            # If local pg_dump fails or is not found, try via Docker
            print(f"Local pg_dump failed or not found, trying Docker... Error: {str(e)}")
            
            # Check if docker is available
            try:
                subprocess.run(["docker", "--version"], capture_output=True, check=True)
                docker_available = True
            except Exception:
                docker_available = False

            if docker_available:
                container = get_db_container_name()
                try:
                    # In Docker, we use the container's internal network to reach DB
                    # but we execute the command ON the container
                    # The dump is streamed into the host file; no shell, so paths cannot inject commands
                    with open(filepath, "wb") as out:
                        subprocess.run(["docker", "exec", container, "pg_dump", "-U", user, "-F", "c", db_name],
                                       stdout=out, stderr=subprocess.PIPE, check=True, timeout=300)
                    return {"status": "success", "filename": filename, "path": filepath, "method": "docker"}
                except Exception as de:
                    return {"status": "error", "message": f"Docker pg_dump failed: {str(de)}"}
            else:
                return {
                    "status": "error", 
                    "message": "Neither 'pg_dump' nor 'docker' were found in the system PATH. "
                               "Please install postgresql-client on the server."
                }

    except Exception as e:
        import logging
        logging.getLogger(__name__).error("backup failed: %s", traceback.format_exc())
        return {"status": "error", "message": f"General task error: {str(e)}"}
    finally:
        os.umask(old_umask)


def _owner_only(backup_dir: str) -> None:
    """Dumps made before this rule (0644) and the folder itself become readable by the service user only."""
    try:
        os.chmod(backup_dir, 0o700)
        for name in os.listdir(backup_dir):
            if name.endswith(".dump"):
                os.chmod(os.path.join(backup_dir, name), 0o600)
    except OSError:
        pass


@shared_task(name="restore_db_task")
def restore_db_task(filepath: str):
    """
    Restores the database from a given dump file.
    DANGEROUS: Replacies current data.
    """
    import traceback
    from app.core.config import settings

    if not os.path.exists(filepath):
        return {"status": "error", "message": "Backup file not found"}

    try:
        # Safely get variables from settings
        db_name = settings.POSTGRES_DB
        user = settings.POSTGRES_USER
        password = settings.POSTGRES_PASSWORD
        
        # Get host and port
        host = "localhost"
        port = 5432
        db_url_str = str(settings.DATABASE_URL)
        if "@" in db_url_str:
            try:
                host_part = db_url_str.split("@")[1].split("/")[0]
                if ":" in host_part:
                    host = host_part.split(":")[0]
                    port = int(host_part.split(":")[1])
                else:
                    host = host_part
            except Exception:
                pass

        # Try local pg_restore
        try:
            env = os.environ.copy()
            if password:
                env["PGPASSWORD"] = password
            
            # -c = clean (drop objects), -1 = single transaction
            cmd = [
                "pg_restore",
                "-h", host,
                "-p", str(port),
                "-U", user,
                "-d", db_name,
                "-c",
                "-1",
                filepath
            ]
            subprocess.run(cmd, env=env, check=True, capture_output=True, text=True, timeout=600)
            return {"status": "success", "message": "Local restore completed successfully"}
        except (subprocess.CalledProcessError, FileNotFoundError):
            # Try Docker fallback
            try:
                subprocess.run(["docker", "--version"], capture_output=True, check=True)
                docker_available = True
            except Exception:
                docker_available = False

        if docker_available:
            container = get_db_container_name()
            try:
                with open(filepath, "rb") as dump:
                    subprocess.run(["docker", "exec", "-i", container, "pg_restore", "-U", user, "-d", db_name, "-c", "-1"],
                                   stdin=dump, capture_output=True, check=True, timeout=600)
                return {"status": "success", "message": "Docker restore completed successfully"}
            except Exception as e:
                return {"status": "error", "message": f"Docker restore failed: {str(e)}"}

        return {
            "status": "error", 
            "message": "Neither 'pg_restore' nor 'docker' were found in the system PATH."
        }

    except Exception as e:
        return {"status": "error", "message": f"General task error: {str(e)}", "traceback": traceback.format_exc()}


@shared_task(name="check_auto_backup")
def check_auto_backup():
    """
    Scheduled task to check if an auto-backup should be performed.
    """
    from datetime import datetime, timezone
    import os
    from app.models.system_settings import SystemSettings
    from sqlalchemy import select

    async def run_check():
        from app.db.session import AsyncSessionLocal
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(SystemSettings).order_by(SystemSettings.id))
            settings = result.scalars().first()
            if not settings or not settings.auto_backup_enabled:
                return "Auto-backup disabled"

            now = datetime.now(timezone.utc)  # auto_backup_hour is configured in UTC
            
            # Check hour
            if now.hour != settings.auto_backup_hour:
                return f"Not the right hour: current {now.hour}, target {settings.auto_backup_hour}"

            # Check day: 0-6 (Mon-Sun), 7 (Daily)
            if settings.auto_backup_day != 7:
                if now.weekday() != settings.auto_backup_day:
                    return f"Not the right day: current {now.weekday()}, target {settings.auto_backup_day}"

            # Check if backup for this hour/day already exists to avoid duplicates
            # (Simple check by filename prefix backup_YYYYMMDD_HH)
            prefix = now.strftime("backup_%Y%m%d_%H")
            backup_dir = settings.backup_path
            if not os.path.isabs(backup_dir):
                backup_dir = os.path.abspath(os.path.join(os.getcwd(), backup_dir))
            
            if os.path.exists(backup_dir):
                for filename in os.listdir(backup_dir):
                    if filename.startswith(prefix):
                        return "Backup for this slot already exists"

            # Trigger backup
            backup_db_task.delay(backup_dir)
            return "Auto-backup triggered"

    try:
        # Since this is a sync Celery task calling async logic
        from app.tasks.async_runner import run_async
        return run_async(run_check())
    except Exception as e:
        return f"Error in check_auto_backup: {str(e)}"
