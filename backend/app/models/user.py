from sqlalchemy import Column, String, Boolean, ForeignKey, DateTime, Integer, Table, Text
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
import uuid
from app.models.base import Base
from datetime import datetime

# The extra security groups of a user besides the main one (owner 2026-10-22): the permissions of all of them apply
# (app/dependencies.effective_permissions — the highest level of each key; Creator if any group is the superuser group)
user_group_members = Table(
    "user_group_members", Base.metadata,
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("group_id", UUID(as_uuid=True), ForeignKey("user_groups.id", ondelete="CASCADE"), primary_key=True, index=True),
)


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
    # loaded with every user (selectin): the permission checks read them, and async sessions cannot lazy-load
    extra_groups = relationship("UserGroup", secondary=user_group_members, lazy="selectin", order_by="UserGroup.name")
    # profile (owner 2026-10-22): avatar = "" | "icon:<key>" (components/Users/avatars.tsx) | "photo" (photo = a small
    # JPEG data URI, services/user_photo.py)
    phone = Column(String(40), nullable=True)
    # the internal number on the company PBX (docs/asterisc/); one number = one user, set by an administrator (telephony.settings)
    pbx_extension = Column(String(10), nullable=True, unique=True)
    # what the browser does when a call to this user is answered (stage 6): auto = open the company's «בית» in a new tab | button | off
    pbx_popup_mode = Column(String(8), nullable=True)
    city = Column(String(120), nullable=True)
    address = Column(String(255), nullable=True)
    gender = Column(String(10), nullable=True)        # male | female | other
    avatar = Column(String(40), nullable=True)
    photo = Column(Text, nullable=True)
