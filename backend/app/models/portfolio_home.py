from sqlalchemy import Boolean, Column, DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB

from app.models.base import Base


class PortfolioHomeTemplate(Base):
    """A named template of «דף הבית» (structure only, services/portfolio_home.as_template). Exactly one is the default:
    the page of companies not filled yet and the base of companies created by the Excel import."""
    __tablename__ = "portfolio_home_templates"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False, unique=True)
    data = Column(JSONB, nullable=False, default=dict)
    is_default = Column(Boolean, nullable=False, default=False)
    created_by = Column(String(255), nullable=True)
    updated_by = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
