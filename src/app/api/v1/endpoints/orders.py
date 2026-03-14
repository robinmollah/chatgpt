from typing import Any, List, Optional
from fastapi import APIRouter, HTTPException, Query
from app.services.crypto import crypto_service
from app.schemas.order import Order

router = APIRouter()

@router.get("/open", response_model=List[Order])
async def get_open_orders(
    symbol: str = Query(..., description="Filter by symbol (e.g. BTC/USDT:USDT)")
) -> Any:
    """
    Fetch active futures open orders from Binance.
    """
    try:
        orders = await crypto_service.get_open_orders(symbol)
        return orders
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error fetching open orders: {str(e)}"
        )
