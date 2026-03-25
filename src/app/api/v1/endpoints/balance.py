import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.schemas.balance import Balance
from app.services.crypto import crypto_service

logger = logging.getLogger("autotrader.api")
router = APIRouter()


@router.get("/", response_model=Balance)
async def get_balance(asset: str = Query("USDT", description="Asset to fetch balance for, e.g. USDT")) -> Any:
    """
    Fetch account wallet balance for the requested asset from Binance.
    """
    try:
        return await crypto_service.get_balance(asset=asset.upper())
    except ValueError as e:
        logger.error(f"Validation error fetching balance for {asset}: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error fetching balance for {asset}: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error fetching balance: {str(e)}")
