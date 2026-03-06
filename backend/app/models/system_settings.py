from sqlalchemy import Column, String, Integer
from app.models.base import Base

class SystemSettings(Base):
    """
    Global system settings, e.g. for backup paths.
    Using a single row strategy (id=1).
    """
    __tablename__ = "system_settings"

    id = Column(Integer, primary_key=True, index=True)
    backup_path = Column(String, default="/app/data/backups")
