from sqlalchemy import Column, String, Boolean, ForeignKey, DateTime, Integer
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
import uuid
from app.models.base import Base
from datetime import datetime

class User(Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    full_name = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login = Column(DateTime, nullable=True)
    force_password_change = Column(Boolean, default=False)
    group_id = Column(UUID(as_uuid=True), ForeignKey("user_groups.id"), nullable=False)
    # Bumped on password change/reset, deactivation and "log out everywhere": older JWTs (claim "ver") stop working
    token_version = Column(Integer, nullable=False, default=0, server_default="0")
    # Two-factor login through Duo (app/services/mfa_service.py): off by default; the user may turn it on,
    # only Creator may turn it off
    mfa_enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    mfa_enabled_at = Column(DateTime, nullable=True)
    group = relationship("UserGroup", back_populates="users")
