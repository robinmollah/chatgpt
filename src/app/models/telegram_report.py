from sqlalchemy import Column, Float, Integer, String, DateTime
from sqlalchemy.sql import func
from app.db.base_class import Base

class TelegramReport(Base):
    id = Column(Integer, primary_key=True, index=True)
    chat_id = Column(String, index=True, nullable=False, unique=True)
    interval_minutes = Column(Float, nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), server_default=func.now())
    created_at = Column(DateTime(timezone=True), server_default=func.now())
