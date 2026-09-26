import uuid
from sqlalchemy import Column, String, Boolean
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from app.models.base import Base

class UserGroup(Base):
    __tablename__ = "user_groups"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, unique=True, index=True, nullable=False)
    is_system = Column(Boolean, default=False, nullable=False)
    # Flat {permission_key: "none"|"read"|"write"} validated against app/core/permissions.py
    permissions = Column(JSONB, default=dict, nullable=False)
    # The superuser group (Creator): bypasses every check. Set only by migrations, never via the API
    is_superuser = Column(Boolean, default=False, nullable=False, server_default="false")
    # Pre-2026-09-26 tree format, kept by the RBAC migration for downgrade
    legacy_permissions = Column(JSONB, nullable=True)

    users = relationship("User", back_populates="group")
