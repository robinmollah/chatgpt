from fastapi import APIRouter
from app.api.v1.endpoints import candles, alerts, setups

api_router = APIRouter()
api_router.include_router(candles.router, prefix="/candles", tags=["candles"])
api_router.include_router(alerts.router, prefix="/alerts", tags=["alerts"])
api_router.include_router(setups.router, prefix="/setups", tags=["setups"])
