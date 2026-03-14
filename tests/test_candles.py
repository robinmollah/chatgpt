import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from app.main import app
from app.schemas.candle import Candle

client = TestClient(app)

@pytest.mark.asyncio
async def test_get_candles_success():
    mock_candles = [
        Candle(timestamp=1700000000000, open=40000.0, high=41000.0, low=39000.0, close=40500.0, volume=100.0)
    ]
    
    with patch("app.api.v1.endpoints.candles.crypto_service.get_ohlcv", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_candles
        
        response = client.get("/api/v1/candles/?symbol=BTC/USDT&timeframe=1h&limit=1")
        
        assert response.status_code == 200
        data = response.json()
        assert data["symbol"] == "BTC/USDT"
        assert data["timeframe"] == "1h"
        assert len(data["candles"]) == 1
        assert data["candles"][0]["close"] == 40500.0

def test_get_candles_invalid_timeframe():
    response = client.get("/api/v1/candles/?symbol=BTC/USDT&timeframe=2h")
    assert response.status_code == 400
    assert "not supported" in response.json()["detail"]
