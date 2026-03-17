from typing import Optional

from pydantic import BaseModel


class Order(BaseModel):
    id: str
    symbol: str
    type: str
    side: str
    price: float
    stopPrice: Optional[float] = None
    amount: float
    filled: float
    remaining: float
    status: str
    timestamp: int
