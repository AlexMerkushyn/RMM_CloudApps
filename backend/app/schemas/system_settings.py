from pydantic import BaseModel

class SystemSettingsBase(BaseModel):
    backup_path: str

class SystemSettingsResponse(SystemSettingsBase):
    id: int

    class Config:
        from_attributes = True

class SystemSettingsUpdate(BaseModel):
    backup_path: str
