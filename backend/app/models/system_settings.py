from sqlalchemy import Column, String, Integer, Boolean, Text
from sqlalchemy.dialects.postgresql import JSONB
from app.models.base import Base

class SystemSettings(Base):
    """
    Global system settings, e.g. for backup paths.
    Using a single row strategy (id=1).
    """
    __tablename__ = "system_settings"

    id = Column(Integer, primary_key=True, index=True)
    backup_path = Column(String, default="data/backups")
    
    # Auto-backup settings
    auto_backup_enabled = Column(Boolean, default=False)
    auto_backup_day = Column(Integer, default=7)  # 0-6 (Mon-Sun), 7 (Daily)
    auto_backup_hour = Column(Integer, default=3) # 0-23 (UTC)

    # Feedback reports (routers/feedback.py): comma-separated e-mails; empty = all active Creator users
    feedback_recipients = Column(Text, nullable=True)

    # Dynamic module settings
    module_settings = Column(JSONB, default=lambda: {
        "open_ticket": True,
        "domain_tracking": True,
        "internal_kms": True,
        "portfolio": {
            "enabled": True,
            "submodules": {
                "employees": True,
                "kb": True,
                "network_map": True,
                "diagram": True
            }
        }
    })
