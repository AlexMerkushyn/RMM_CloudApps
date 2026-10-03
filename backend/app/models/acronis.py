"""
Acronis Cyber Protect Cloud integration (docs/acronis/). READ-ONLY: nothing is ever created / changed / deleted in Acronis.

acronis_settings  one row (id=1): data center URL, API client (secret encrypted), what the client belongs to
acronis_requests  every call made to the Acronis API (method, path, status, time) — shown on the portal
"""
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB

from app.models.base import Base


class AcronisSettings(Base):
    __tablename__ = "acronis_settings"

    id = Column(Integer, primary_key=True, default=1)
    enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    datacenter_url = Column(String(255), nullable=True)      # e.g. https://eu2-cloud.acronis.com
    client_id = Column(String(64), nullable=True)
    client_secret_enc = Column(LargeBinary, nullable=True)
    tenant_id = Column(String(64), nullable=True)            # the API client's tenant (detected on check)
    tenant_name = Column(String(255), nullable=True)
    tenant_kind = Column(String(32), nullable=True)
    last_check_at = Column(DateTime(timezone=True), nullable=True)
    last_check_ok = Column(Boolean, nullable=True)
    last_error = Column(Text, nullable=True)
    options = Column(JSONB, nullable=False, default=dict, server_default="{}")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class AcronisRequest(Base):
    __tablename__ = "acronis_requests"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    method = Column(String(8), nullable=False)
    path = Column(String(1000), nullable=False)
    status = Column(Integer, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    tenant_scope = Column(String(64), nullable=True)
    error = Column(Text, nullable=True)
    source = Column(String(40), nullable=True)               # check | explorer | tenants | ...
    user_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
