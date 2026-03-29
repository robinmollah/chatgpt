from unittest.mock import AsyncMock, patch

import pytest

from app.bot.main import cmd_trades


@pytest.mark.asyncio
async def test_trades_command_requires_spot_mode():
    message = AsyncMock()
    message.text = "/trades BTC/USDT 5"
    message.from_user.id = 123

    with patch("app.bot.main.settings") as mock_settings, patch("app.bot.main.crypto_service") as mock_crypto:
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        mock_crypto.is_futures_mode.return_value = True
        await cmd_trades(message)

    message.answer.assert_awaited()
    assert "available only in spot mode" in message.answer.await_args.args[0]


@pytest.mark.asyncio
async def test_trades_command_lists_spot_trades():
    message = AsyncMock()
    message.text = "/trades BTC/USDT 2"
    message.from_user.id = 123

    payload = [
        {
            "symbol": "BTC/USDT",
            "side": "buy",
            "amount": 0.01,
            "price": 70000.0,
            "cost": 700.0,
            "timestamp": 1700000000000,
        },
        {
            "symbol": "BTC/USDT",
            "side": "sell",
            "amount": 0.01,
            "price": 71000.0,
            "cost": 710.0,
            "timestamp": 1700000060000,
        },
    ]

    with patch("app.bot.main.settings") as mock_settings, patch("app.bot.main.crypto_service") as mock_crypto:
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        mock_crypto.is_futures_mode.return_value = False
        mock_crypto.get_spot_trade_history = AsyncMock(return_value=payload)
        await cmd_trades(message)

    message.answer.assert_awaited()
    text = message.answer.await_args.args[0]
    assert "Spot Trade History" in text
    assert "BUY" in text
    assert "SELL" in text
