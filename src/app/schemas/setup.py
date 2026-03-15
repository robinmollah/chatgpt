from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


# Shared properties
class SetupBase(BaseModel):
    title: Optional[str] = None
    bias: Optional[str] = None
    entry_trigger: Optional[str] = None
    entry_zone: Optional[List[float]] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    invalidation: Optional[str] = None
    confluence: Optional[str] = None
    risk: Optional[float] = None


# Properties to receive on setup creation
class SetupCreate(SetupBase):
    title: str
    bias: str
    entry_trigger: str
    entry_zone: List[float]
    stop_loss: float
    take_profit: float
    invalidation: str
    confluence: str
    risk: float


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
