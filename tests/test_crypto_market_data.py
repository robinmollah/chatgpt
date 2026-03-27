from unittest.mock import AsyncMock, patch

import pytest

from app.services.crypto import crypto_service


@pytest.mark.asyncio
async def test_get_funding_rate_maps_response():
    exchange = AsyncMock()
    exchange.fetch_funding_rate = AsyncMock(
        return_value={
            "symbol": "BTC/USDT",
            "fundingRate": "0.0002",
            "timestamp": 123,
            "datetime": "2025-01-01T00:00:00Z",
            "nextFundingTimestamp": 456,
            "nextFundingDatetime": "2025-01-01T08:00:00Z",
            "markPrice": "70000",
            "indexPrice": "69990",
        }
    )

    with patch("app.services.crypto.CryptoService._get_exchange", new=AsyncMock(return_value=exchange)):
        result = await crypto_service.get_funding_rate("BTC/USDT")

    assert result["symbol"] == "BTC/USDT"
    assert result["fundingRate"] == 0.0002
    assert result["markPrice"] == 70000.0


@pytest.mark.asyncio
async def test_get_open_interest_maps_response():
    exchange = AsyncMock()
    exchange.fetch_open_interest = AsyncMock(
        return_value={
            "symbol": "BTC/USDT",
            "openInterestAmount": "1234.5",
            "openInterestValue": "86415000",
            "timestamp": 123,
            "datetime": "2025-01-01T00:00:00Z",
        }
    )

    with patch("app.services.crypto.CryptoService._get_exchange", new=AsyncMock(return_value=exchange)):
        result = await crypto_service.get_open_interest("BTC/USDT")

    assert result["symbol"] == "BTC/USDT"
    assert result["openInterestAmount"] == 1234.5
    assert result["openInterestValue"] == 86415000.0


@pytest.mark.asyncio
async def test_get_order_book_maps_response_and_limit():
    exchange = AsyncMock()
    exchange.fetch_order_book = AsyncMock(
        return_value={
            "timestamp": 123,
            "datetime": "2025-01-01T00:00:00Z",
            "bids": [[100, 1], [99, 2]],
            "asks": [[101, 1.5], [102, 2.5]],
        }
    )

    with patch("app.services.crypto.CryptoService._get_exchange", new=AsyncMock(return_value=exchange)):
        result = await crypto_service.get_order_book("BTC/USDT", limit=10)

    assert result["symbol"] == "BTC/USDT"
    assert result["limit"] == 10
    assert result["bids"][0] == [100.0, 1.0]
    assert result["asks"][0] == [101.0, 1.5]
