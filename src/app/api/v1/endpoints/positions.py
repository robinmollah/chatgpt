from typing import Any, List, Optional
from fastapi import APIRouter, HTTPException, Query
from app.services.crypto import crypto_service
from app.schemas.position import Position

router = APIRouter()

@router.get("/", response_model=List[Position])
async def get_active_positions(
    symbols: Optional[List[str]] = Query(None, description="Filter by symbols (e.g. BTC/USDT:USDT)")
) -> Any:
    """
    Fetch active futures holding positions from Binance.
    """
    try:
        positions = await crypto_service.get_positions(symbols)
        return positions
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error fetching active positions: {str(e)}"
        )
