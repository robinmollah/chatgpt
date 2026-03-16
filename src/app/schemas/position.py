from typing import Optional

from pydantic import BaseModel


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
