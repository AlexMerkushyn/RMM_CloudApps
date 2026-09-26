import os
import asyncio
from datetime import datetime
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.db.session import get_db
from app.dependencies import check_permission, is_superuser, require_superuser
from app.models.user import User
from app.models.system_settings import SystemSettings
from app.schemas.system_settings import SystemSettingsResponse, SystemSettingsUpdate

router = APIRouter(prefix="/backup", tags=["Backup"])

async def get_or_create_settings(db: AsyncSession) -> SystemSettings:
    result = await db.execute(select(SystemSettings).order_by(SystemSettings.id))
    settings = result.scalars().first()
    if not settings:
        settings = SystemSettings(backup_path="data/backups")
        db.add(settings)
        await db.commit()
        await db.refresh(settings)
    return settings

@router.get("/settings", response_model=SystemSettingsResponse)
async def get_backup_settings(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(check_permission("system.backup", "read"))
):
    return await get_or_create_settings(db)


@router.put("/settings", response_model=SystemSettingsResponse)
async def update_backup_settings(
    update_data: SystemSettingsUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(check_permission("system.backup", "write"))
):
    settings = await get_or_create_settings(db)

    # Module switches live at /api/system/modules; the backup directory is Creator-only
    # (it decides where the server writes files and what restore reads)
    update_dict = update_data.model_dump(exclude_unset=True, exclude={"module_settings"})
    if "backup_path" in update_dict and update_dict["backup_path"] != settings.backup_path and not is_superuser(user):
        raise HTTPException(status_code=403, detail="Only Creator can change the backup directory")
    for key, value in update_dict.items():
        setattr(settings, key, value)

    db.add(settings)
    await db.commit()
    await db.refresh(settings)
    return settings

from app.tasks.backup_tasks import backup_db_task, restore_db_task
from celery.result import AsyncResult

@router.post("/create")
async def create_backup(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(check_permission("system.backup", "write"))
):
    try:
        settings = await get_or_create_settings(db)
        
        # Absolute path check for Windows
        backup_path = settings.backup_path
        if not os.path.isabs(backup_path):
            backup_path = os.path.abspath(os.path.join(os.getcwd(), backup_path))

        # Pre-check: Ensure backup directory exists or can be created
        if not os.path.exists(backup_path):
            try:
                os.makedirs(backup_path, exist_ok=True)
            except Exception as e:
                import traceback
                print(f"Error creating directory {backup_path}: {traceback.format_exc()}")
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Cannot create backup directory {backup_path}: {str(e)}"
                )

        try:
            task = backup_db_task.delay(backup_path)
            return {"task_id": task.id, "message": "Backup started"}
        except Exception as e:
            import traceback
            print(f"Error queuing task: {traceback.format_exc()}")
            # If Celery is not running or Redis is unreachable
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to queue backup task. Is Redis running? Error: {str(e)}"
            )
    except Exception as e:
        import traceback
        error_msg = traceback.format_exc()
        print(f"General error in create_backup: {error_msg}")
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Unexpected error: {str(e)}\n\nTraceback:\n{error_msg}"
        )

from app.celery_app import celery_app
from celery.result import AsyncResult

@router.get("/status/{task_id}")
async def get_task_status(
    task_id: str,
    user: User = Depends(check_permission("system.backup", "read"))
):
    task_result = AsyncResult(task_id, app=celery_app)
    result = None
    if task_result.ready():
        result = task_result.result
        # If result is an exception or error dict, format it nicely
        if isinstance(result, Exception):
            result = str(result)
            
    return {
        "task_id": task_id,
        "status": task_result.status,
        "result": result
    }

@router.get("/list")
async def list_backups(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(check_permission("system.backup", "read"))
):
    settings = await get_or_create_settings(db)
    if not os.path.exists(settings.backup_path):
        return []
        
    try:
        files_in_dir = os.listdir(settings.backup_path)
    except PermissionError:
        # If we don't have permission to read the directory, return an empty list
        return []
    except Exception:
        # Catch any other potential errors during directory listing
        return []
        
    backups = []
    for filename in files_in_dir:
        if filename.endswith(".dump"):
            filepath = os.path.join(settings.backup_path, filename)
            stats = os.stat(filepath)
            backups.append({
                "filename": filename,
                "size": stats.st_size,
                "created_at": datetime.fromtimestamp(stats.st_mtime).isoformat()
            })
    return sorted(backups, key=lambda x: x["created_at"], reverse=True)

@router.delete("/{filename}")
async def delete_backup(
    filename: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(check_permission("system.backup", "write"))
):
    settings = await get_or_create_settings(db)
    filepath = os.path.join(settings.backup_path, filename)
    
    # Security check: ensure the file is within the backup directory and has .dump extension
    if not filename.endswith(".dump") or ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
        
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Backup file not found")
        
    try:
        os.remove(filepath)
        return {"message": f"Backup {filename} deleted successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete backup: {str(e)}")

@router.post("/restore/{filename}")
async def restore_backup(
    filename: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_superuser)
):
    """Creator only: replaces the whole database, including users and permissions."""
    if not filename.endswith(".dump") or ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    settings = await get_or_create_settings(db)
    filepath = os.path.join(settings.backup_path, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Backup file not found")
        
    task = restore_db_task.delay(filepath)
    return {"task_id": task.id, "message": "Restore started"}

@router.get("/explore")
async def explore_directory(
    path: str = "",
    user: User = Depends(require_superuser)
):
    if not path:
        if os.name == 'nt':
            # return logic drives for Windows
            import ctypes
            drives = []
            bitmask = ctypes.windll.kernel32.GetLogicalDrives()
            for letter in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ':
                if bitmask & 1:
                    drives.append({"name": f"{letter}:\\", "path": f"{letter}:\\"})
                bitmask >>= 1
            return {"current": "", "directories": drives, "is_root": True}
        else:
            path = "/"

    if not os.path.exists(path):
        raise HTTPException(status_code=400, detail="Path does not exist")
    
    directories = []
    try:
        for item in os.listdir(path):
            item_path = os.path.join(path, item)
            if os.path.isdir(item_path):
                directories.append({"name": item, "path": item_path})
    except PermissionError:
        pass # Ignore folders we cannot access
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
        
    directories.sort(key=lambda x: x["name"].lower())
    parent = os.path.dirname(path) if os.path.dirname(path) != path else ""
    return {"current": path, "parent": parent, "directories": directories, "is_root": False}

@router.get("/health")
async def backup_health(_user: User = Depends(check_permission("system.backup", "read"))):
    import redis
    from app.core.config import settings
    try:
        r = redis.from_url(settings.REDIS_URL, socket_timeout=5)
        is_alive = r.ping()
        return {"status": "ok", "redis": is_alive}
    except Exception as e:
        return {"status": "error", "redis": False, "detail": str(e)}
