from pydantic import BaseModel

class SystemSettingsBase(BaseModel):
    backup_path: str
    auto_backup_enabled: bool = False
    auto_backup_day: int = 7
    auto_backup_hour: int = 3

class SystemSettingsResponse(SystemSettingsBase):
    id: int

    class Config:
        from_attributes = True

class SystemSettingsUpdate(BaseModel):
    backup_path: str
    auto_backup_enabled: bool
    auto_backup_day: int
    auto_backup_hour: int
