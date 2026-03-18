from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


# Shared properties
class AlertBase(BaseModel):
    symbol: Optional[str] = None
    condition: Optional[str] = None
    price: Optional[float] = None
    description: Optional[str] = None
    setup_id: Optional[int] = None
    is_active: Optional[bool] = True
    is_triggered: Optional[bool] = False
    triggered_at: Optional[datetime] = None


# Properties to receive on alert creation
class AlertCreate(AlertBase):
    symbol: str
    condition: str
    price: float


# Properties to receive on alert update
class AlertUpdate(AlertBase):
    pass


# Properties shared by models stored in DB
class AlertInDBBase(AlertBase):
    id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Properties to return to client
class Alert(AlertInDBBase):
    pass


# Properties stored in DB
class AlertInDB(AlertInDBBase):
    pass
