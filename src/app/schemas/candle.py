from typing import List

from pydantic import BaseModel


class Candle(BaseModel):
    timestamp: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class CandleList(BaseModel):
    symbol: str
    timeframe: str
    candles: List[Candle]
