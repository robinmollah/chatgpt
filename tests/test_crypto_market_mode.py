from unittest.mock import AsyncMock

import pytest

from app.services.crypto import CryptoService


@pytest.mark.asyncio
async def test_get_positions_returns_empty_in_spot_mode():
    service = CryptoService()
    service.market_mode = "spot"

    positions = await service.get_positions()

    assert positions == []


@pytest.mark.asyncio
async def test_get_position_history_uses_ledger_in_spot_mode():
    service = CryptoService()
    service.market_mode = "spot"
    service._get_exchange = AsyncMock(return_value=object())  # type: ignore[attr-defined]
    service._rate_limited_rest_call = AsyncMock(  # type: ignore[attr-defined]
        return_value=[
            {
                "symbol": "BTC/USDT",
                "amount": -10.5,
                "currency": "USDT",
                "timestamp": 1700000000000,
                "type": "trade",
            }
        ]
    )

    rows = await service.get_position_history(limit=5)

    assert len(rows) == 1
    assert rows[0]["symbol"] == "BTC/USDT"
    assert rows[0]["income"] == -10.5
    assert rows[0]["asset"] == "USDT"
