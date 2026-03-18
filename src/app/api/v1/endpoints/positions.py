import logging
from typing import Any, List, Optional

from fastapi import APIRouter, HTTPException, Query

from app.schemas.position import Position
from app.services.crypto import crypto_service

logger = logging.getLogger("autotrader.api")
router = APIRouter()


@router.get("/", response_model=List[Position])
async def get_active_positions(
    symbols: Optional[List[str]] = Query(None, description="Filter by symbols (e.g. BTC/USDT:USDT)"),
    include_orders: bool = Query(False, description="If enabled, fetch stop loss and take profit orders and return"),
) -> Any:
    """
    Fetch active futures holding positions from Binance.
    """
    try:
        positions = await crypto_service.get_positions(symbols, include_orders=include_orders)
        return positions
    except ValueError as e:
        logger.error(f"Validation error fetching active positions: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error fetching active positions: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error fetching active positions: {str(e)}")
