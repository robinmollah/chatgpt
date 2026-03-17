from typing import List, Optional

from pydantic import BaseModel

from app.schemas.order import Order


class Position(BaseModel):
    symbol: str
    contracts: float
    entryPrice: Optional[float] = None
    markPrice: Optional[float] = None
    unrealizedPnl: Optional[float] = None
    leverage: Optional[float] = None
    liquidationPrice: Optional[float] = None
    side: Optional[str] = None
    notional: Optional[float] = None
    timestamp: Optional[int] = None
    orders: Optional[List[Order]] = None
