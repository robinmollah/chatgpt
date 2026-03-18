import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.schemas.candle import CandleList
from app.services.crypto import crypto_service

logger = logging.getLogger("autotrader.api")
router = APIRouter()

SUPPORTED_TIMEFRAMES = ["3m", "5m", "15m", "1h", "1d"]


@router.get("/", response_model=CandleList)
async def get_candles(
    symbol: str = Query(..., description="Crypto symbol (e.g. BTC/USDT)"),
    timeframe: str = Query(..., description=f"Timeframe (e.g. {', '.join(SUPPORTED_TIMEFRAMES)})"),
    limit: int = Query(100, ge=1, le=1000, description="Number of candles"),
) -> Any:
    """
    Fetch crypto coin candles on 3m, 5m, 15m, 1h, 1d timeframe.
    """
    if timeframe not in SUPPORTED_TIMEFRAMES:
        raise HTTPException(
            status_code=400,
            detail=f"Timeframe '{timeframe}' is not supported. Supported timeframes: {', '.join(SUPPORTED_TIMEFRAMES)}",
        )

    try:
        candles = await crypto_service.get_ohlcv(symbol, timeframe, limit=limit)
        return CandleList(symbol=symbol, timeframe=timeframe, candles=candles)
    except Exception as e:
        logger.error(f"Error fetching candles for {symbol} ({timeframe}): {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error fetching candles: {str(e)}")
