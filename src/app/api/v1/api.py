from fastapi import APIRouter

from app.api.v1.endpoints import alerts, balance, candles, notifications, orders, positions, setups

api_router = APIRouter()
api_router.include_router(balance.router, prefix="/balance", tags=["balance"])
api_router.include_router(candles.router, prefix="/candles", tags=["candles"])
api_router.include_router(alerts.router, prefix="/alerts", tags=["alerts"])
api_router.include_router(setups.router, prefix="/setups", tags=["setups"])
api_router.include_router(orders.router, prefix="/orders", tags=["orders"])
api_router.include_router(positions.router, prefix="/positions", tags=["positions"])
api_router.include_router(notifications.router, prefix="/notifications", tags=["notifications"])
