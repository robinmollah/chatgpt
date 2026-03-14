from sqlalchemy import Column, Integer, String, Float, Text, ARRAY, DateTime
from sqlalchemy.sql import func
from app.db.base_class import Base

class Setup(Base):
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, index=True, nullable=False)
    bias = Column(String, nullable=False)
    entry_trigger = Column(Text, nullable=False)
    entry_zone = Column(ARRAY(Float), nullable=False)
    stop_loss = Column(Float, nullable=False)
    take_profit = Column(Float, nullable=False)
    invalidation = Column(Text, nullable=False)
    confluence = Column(Text, nullable=False)
    risk = Column(Float, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
