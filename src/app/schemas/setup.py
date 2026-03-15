from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


# Shared properties
class SetupBase(BaseModel):
    symbol: Optional[str] = None
    direction: Optional[str] = None
    entry_type: Optional[str] = None
    entry_price: Optional[float] = None
    stop_loss_price: Optional[float] = None
    take_profit_price: Optional[float] = None
    position_size_type: Optional[str] = None
    position_size_value: Optional[float] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    confidence: Optional[int] = None
    status: Optional[str] = None
    strategy_version: Optional[str] = None


# Properties to receive on setup creation
class SetupCreate(SetupBase):
    symbol: str
    direction: str
    entry_type: str
    stop_loss_price: float
    take_profit_price: float
    position_size_type: str
    position_size_value: float
    status: str = "PENDING"


# Properties to receive on setup update
class SetupUpdate(SetupBase):
    pass


# Properties shared by models stored in DB
class SetupInDBBase(SetupBase):
    id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Properties to return to client
class Setup(SetupInDBBase):
    pass


# Properties stored in DB
class SetupInDB(SetupInDBBase):
    pass
