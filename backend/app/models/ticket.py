import uuid
from sqlalchemy import Column, String, ForeignKey, DateTime, func, Enum
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from app.models.base import Base
import enum

class TicketStatus(str, enum.Enum):
    NEW = "NEW"
    PENDING = "PENDING"
    CLOSED = "CLOSED"

class Ticket(Base):
    __tablename__ = "tickets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=False)
    
    # Дублируем тип для быстрого поиска/фильтрации без парсинга JSON
    ticket_type = Column(String, nullable=False) 
    
    # Сами данные формы, которые должны соответствовать схеме
    form_data = Column(JSONB, nullable=False)
    
    status = Column(String, default=TicketStatus.NEW.value)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    company = relationship("app.models.company.Company")
