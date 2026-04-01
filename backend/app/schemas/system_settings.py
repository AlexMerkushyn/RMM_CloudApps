from pydantic import BaseModel
from typing import Dict, Any, Optional

class SystemSettingsBase(BaseModel):
    backup_path: str
    auto_backup_enabled: bool = False
    auto_backup_day: int = 7
    auto_backup_hour: int = 3
    module_settings: Optional[Dict[str, Any]] = None

class SystemSettingsResponse(SystemSettingsBase):
    id: int

    class Config:
        from_attributes = True

class SystemSettingsUpdate(BaseModel):
    backup_path: Optional[str] = None
    auto_backup_enabled: Optional[bool] = None
    auto_backup_day: Optional[int] = None
    auto_backup_hour: Optional[int] = None
    module_settings: Optional[Dict[str, Any]] = None
