import pytest
from unittest.mock import AsyncMock, patch
from app.bot.main import position_change_callback, previous_positions_state
from app.schemas.position import Position

@pytest.mark.asyncio
async def test_position_change_callback_new_position():
    # Setup
    with patch("app.bot.main.bot") as mock_bot, \
         patch("app.bot.main.settings") as mock_settings, \
         patch("app.bot.main.previous_positions_state", {}):
        
        mock_settings.TELEGRAM_CHAT_IDS = ["12345"]
        mock_bot.send_message = AsyncMock()
        
        new_position = Position(
            symbol="BTC/USDT",
            contracts=1.0,
            entryPrice=50000.0,
            leverage=10.0,
            side="long",
            unrealizedPnl=10.5
        )
        
        # Action
        await position_change_callback([new_position])
        
        # Assert
        mock_bot.send_message.assert_called_once()
        args, kwargs = mock_bot.send_message.call_args
        assert args[0] == "12345"
        assert "NEW POSITION OPENED" in args[1]
        assert "PNL: `10.500` 🟩" in args[1]
        assert "Entry: `50000.0`" in args[1]

@pytest.mark.asyncio
async def test_position_change_callback_closed_position():
    # Setup
    old_position = Position(
        symbol="ETH/USDT",
        contracts=2.0,
        entryPrice=3000.0,
        markPrice=3100.0,
        leverage=5.0,
        side="long",
        unrealizedPnl=200.0
    )
    
    with patch("app.bot.main.bot") as mock_bot, \
         patch("app.bot.main.settings") as mock_settings:
        
        import app.bot.main
        app.bot.main.previous_positions_state = {"ETH/USDT": old_position}
        mock_settings.TELEGRAM_CHAT_IDS = ["12345"]
        mock_bot.send_message = AsyncMock()
        
        # Action - empty list means position was closed
        await position_change_callback([])
        
        # Assert
        mock_bot.send_message.assert_called_once()
        args, kwargs = mock_bot.send_message.call_args
        assert args[0] == "12345"
        assert "POSITION CLOSED" in args[1]
        assert "PNL: `200.000` 🟩" in args[1]
        assert "Entry: `3000.0`" in args[1]
        assert "Exit (approx): `3100.0`" in args[1]
