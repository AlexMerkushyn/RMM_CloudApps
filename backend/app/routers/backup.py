import os
import asyncio
from datetime import datetime
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.db.session import get_db
from app.routers.auth import get_current_user
from app.dependencies import check_permission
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
    user: User = Depends(get_current_user)
):
    # Allow access if user is Creator OR has management or portfolio read access
    if user.group and user.group.name == "Creator":
        return await get_or_create_settings(db)
    
    if not user.group:
        raise HTTPException(status_code=403, detail="Permission denied")
    
    # Check permissions directly from group permissions dict
    perms = user.group.permissions or {}
    
    def has_access(module_path: str) -> bool:
        try:
            parts = module_path.split('.')
            level = perms
            access = "none"
            
            if isinstance(level, dict):
                access = level.get('_access', 'none')
            elif isinstance(level, str):
                access = level
                
            for part in parts:
                if isinstance(level, dict) and part in level:
                    level = level[part]
                    if isinstance(level, dict):
                        if '_access' in level and level['_access'] != 'inherit':
                            access = level['_access']
                    elif isinstance(level, str) and level != 'inherit':
                        access = level
                else:
                    break
            return access in ['read', 'write']
        except Exception as e:
            import logging
            logging.error(f"Error checking permission for {module_path}: {str(e)}")
            return False
    
    if has_access('management') or has_access('portfolio'):
        return await get_or_create_settings(db)
    
    raise HTTPException(status_code=403, detail="Permission denied")


@router.put("/settings", response_model=SystemSettingsResponse)
async def update_backup_settings(
    update_data: SystemSettingsUpdate,
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(check_permission("management", "write"))
):
    settings = await get_or_create_settings(db)
    
    update_dict = update_data.model_dump(exclude_unset=True)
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
    user: dict = Depends(check_permission("management", "write"))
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
    user: dict = Depends(check_permission("management", "read"))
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
    user: dict = Depends(check_permission("management", "read"))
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
    user: dict = Depends(check_permission("management", "write"))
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
    user: dict = Depends(check_permission("management", "write"))
):
    settings = await get_or_create_settings(db)
    filepath = os.path.join(settings.backup_path, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Backup file not found")
        
    task = restore_db_task.delay(filepath)
    return {"task_id": task.id, "message": "Restore started"}

@router.get("/explore")
async def explore_directory(
    path: str = "",
    user: dict = Depends(check_permission("management", "read"))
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
async def backup_health():
    import redis
    from app.core.config import settings
    try:
        r = redis.from_url(settings.REDIS_URL, socket_timeout=5)
        is_alive = r.ping()
        return {"status": "ok", "redis": is_alive}
    except Exception as e:
        return {"status": "error", "redis": False, "detail": str(e)}
