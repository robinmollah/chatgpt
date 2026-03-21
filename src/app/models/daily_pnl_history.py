from sqlalchemy import Column, Date, DateTime, Float, Integer, UniqueConstraint
from sqlalchemy.sql import func

from app.db.base_class import Base


class DailyPnlHistory(Base):
    id = Column(Integer, primary_key=True, index=True)
    day = Column(Date, nullable=False, index=True)
    pnl = Column(Float, nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), server_default=func.now())
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("day", name="uq_dailypnlhistory_day"),)
