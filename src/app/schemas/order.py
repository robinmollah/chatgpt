from typing import Optional
from pydantic import BaseModel


class Order(BaseModel):
    id: str
    symbol: str
    type: str
    side: str
    price: float
    amount: float
    filled: float
    remaining: float
    status: str
    timestamp: int
