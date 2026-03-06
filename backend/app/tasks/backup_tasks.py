import os
import subprocess
from datetime import datetime
from celery import shared_task
from urllib.parse import urlparse

def get_db_host():
    """
    Extracts the database host from DATABASE_URL or defaults to localhost.
    Works for both native (localhost) and Docker (db) setups.
    """
    db_url = os.getenv("DATABASE_URL", "")
    if "@" in db_url:
        try:
            # Handle postgresql+asyncpg://user:pass@host:port/db
            host_part = db_url.split("@")[1].split("/")[0]
            if ":" in host_part:
                return host_part.split(":")[0]
            return host_part
        except Exception:
            pass
    return os.getenv("POSTGRES_HOST", "localhost")

def get_db_container_name():
    """
    Tries to find the database container name.
    """
    try:
        # Check if a container named 'db' exists
        res = subprocess.run(["docker", "ps", "--filter", "name=db", "--format", "{{.Names}}"], capture_output=True, text=True)
        names = res.stdout.strip().split("\n")
        if names and "db" in names:
            return "db"
        
        # Try service-db-1 or service_db_1
        for name in names:
            if "db" in name:
                return name
        
        # Fallback to search all running containers for something like db
        res = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True)
        names = res.stdout.strip().split("\n")
        for name in names:
            if "db" in name.lower():
                return name
    except Exception:
        pass
    return "db" # Final fallback

@shared_task(name="backup_db_task")
def backup_db_task(backup_dir: str):
    """
    Executes pg_dump to backup the database to the specified directory.
    Returns the filename of the created backup.
    """
    import traceback
    try:
        os.makedirs(backup_dir, exist_ok=True)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"backup_{timestamp}.dump"
        filepath = os.path.join(backup_dir, filename)

        user = os.getenv("POSTGRES_USER", "postgres")
        password = os.getenv("POSTGRES_PASSWORD", "postgres")
        db_name = os.getenv("POSTGRES_DB", "postgres")
        host = get_db_host()

        # Try local pg_dump first
        local_tool = True
        try:
            subprocess.run(["pg_dump", "--version"], check=True, capture_output=True)
        except (subprocess.CalledProcessError, FileNotFoundError):
            local_tool = False

        if local_tool:
            os.environ["PGPASSWORD"] = password
            try:
                cmd = [
                    "pg_dump", "-h", host, "-U", user, "-F", "c", "-f", filepath, db_name
                ]
                subprocess.run(cmd, check=True, capture_output=True, text=True)
                return {"status": "success", "filename": filename, "filepath": filepath}
            except subprocess.CalledProcessError as e:
                return {"status": "error", "message": f"Local pg_dump failed: {e.stderr}"}
        else:
            # Fallback to docker exec
            container = get_db_container_name()
            try:
                # Command on host: docker exec -i {container} pg_dump -U postgres -F c servicedesk > filepath
                cmd = f'docker exec -i {container} pg_dump -U {user} -F c {db_name} > "{filepath}"'
                print(f"Executing: {cmd}")
                res = subprocess.run(cmd, shell=True, check=True, capture_output=True, text=True, timeout=300)
                if os.path.exists(filepath) and os.path.getsize(filepath) > 0:
                    return {"status": "success", "filename": filename, "filepath": filepath}
                else:
                    return {"status": "error", "message": f"Backup file not created or empty. Stderr: {res.stderr}"}
            except subprocess.TimeoutExpired:
                return {"status": "error", "message": "Docker backup timed out (5 minutes). Is Docker responding?"}
            except subprocess.CalledProcessError as e:
                return {"status": "error", "message": f"Docker fallback pg_dump failed (container: {container}): {e.stderr}"}
            except Exception as e:
                return {"status": "error", "message": f"Docker fallback failed: {str(e)}"}
    except Exception as e:
        return {"status": "error", "message": f"General task error: {str(e)}", "traceback": traceback.format_exc()}


@shared_task(name="restore_db_task")
def restore_db_task(filepath: str):
    """
    Executes pg_restore to restore the database from the specified file.
    """
    import traceback
    try:
        if not os.path.exists(filepath):
            return {"status": "error", "message": f"File not found: {filepath}"}

        user = os.getenv("POSTGRES_USER", "postgres")
        password = os.getenv("POSTGRES_PASSWORD", "postgres")
        db_name = os.getenv("POSTGRES_DB", "postgres")
        host = get_db_host()

        # Try local pg_restore first
        local_tool = True
        try:
            subprocess.run(["pg_restore", "--version"], check=True, capture_output=True, timeout=10)
        except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
            local_tool = False

        if local_tool:
            os.environ["PGPASSWORD"] = password
            try:
                cmd = [
                    "pg_restore", "-h", host, "-U", user, "-d", db_name, "-c", "-1", filepath
                ]
                subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=600)
                return {"status": "success", "message": "Restore completed successfully"}
            except subprocess.TimeoutExpired:
                return {"status": "error", "message": "Local restore timed out (10 minutes)."}
            except subprocess.CalledProcessError as e:
                return {"status": "error", "message": f"Local pg_restore failed: {e.stderr}"}
        else:
            # Fallback to docker exec
            container = get_db_container_name()
            try:
                # Command on host: docker exec -i {container} pg_restore -U postgres -d postgres -c -1 < filepath
                cmd = f'docker exec -i {container} pg_restore -U {user} -d {db_name} -c -1 < "{filepath}"'
                subprocess.run(cmd, shell=True, check=True, capture_output=True, text=True, timeout=600)
                return {"status": "success", "message": f"Docker fallback restore completed successfully (container: {container})"}
            except subprocess.TimeoutExpired:
                return {"status": "error", "message": "Docker restore timed out (10 minutes)."}
            except subprocess.CalledProcessError as e:
                return {"status": "error", "message": f"Docker fallback pg_restore failed (container: {container}): {e.stderr}"}
            except Exception as e:
                return {"status": "error", "message": f"Docker fallback failed: {str(e)}"}
    except Exception as e:
        return {"status": "error", "message": f"General task error: {str(e)}", "traceback": traceback.format_exc()}
