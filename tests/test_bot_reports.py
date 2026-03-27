from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.bot.main import send_positions_report
from app.schemas.position import Position


@pytest.mark.asyncio
async def test_send_positions_report_new_message():
    """Test that send_positions_report sends a new message when no message_id is provided."""
    mock_bot = AsyncMock()
    mock_bot.send_message.return_value = MagicMock(message_id=123)
    
    with patch("app.bot.main.crypto_service.get_positions", new_callable=AsyncMock) as mock_get_positions:
        mock_get_positions.return_value = [] # No positions
        
        msg_id = await send_positions_report("chat123", mock_bot)
        
        assert msg_id == 123
        mock_bot.send_message.assert_called_once()
        # Verify timestamp is in the text
        args, kwargs = mock_bot.send_message.call_args
        assert "Last updated:" in args[1]

@pytest.mark.asyncio
async def test_send_positions_report_edit_message():
    """Test that send_positions_report edits an existing message."""
    mock_bot = AsyncMock()
    
    with patch("app.bot.main.crypto_service.get_positions", new_callable=AsyncMock) as mock_get_positions:
        mock_get_positions.return_value = []
        
        msg_id = await send_positions_report("chat123", mock_bot, message_id=456)
        
        assert msg_id == 456
        mock_bot.edit_message_text.assert_called_once()
        args, kwargs = mock_bot.edit_message_text.call_args
        assert kwargs["message_id"] == 456
        assert "Last updated:" in args[0]

@pytest.mark.asyncio
async def test_send_positions_report_fallback_on_edit_fail():
    """Test that send_positions_report falls back to sending a new message if editing fails."""
    mock_bot = AsyncMock()
    from aiogram.exceptions import TelegramBadRequest
    mock_bot.edit_message_text.side_effect = TelegramBadRequest(method=MagicMock(), message="message to edit not found")
    mock_bot.send_message.return_value = MagicMock(message_id=789)
    
    with patch("app.bot.main.crypto_service.get_positions", new_callable=AsyncMock) as mock_get_positions:
        mock_get_positions.return_value = []
        
        msg_id = await send_positions_report("chat123", mock_bot, message_id=456)
        
        assert msg_id == 789
        mock_bot.edit_message_text.assert_called_once()
        mock_bot.send_message.assert_called_once()


@pytest.mark.asyncio
async def test_send_positions_report_includes_liq_and_margin():
    """Test that periodic report includes liquidation price and computed margin."""
    mock_bot = AsyncMock()
    mock_bot.send_message.return_value = MagicMock(message_id=321)

    positions = [
        Position(
            symbol="BTC/USDT",
            contracts=0.1,
            entryPrice=70000.0,
            markPrice=70500.0,
            unrealizedPnl=50.0,
            leverage=10.0,
            liquidationPrice=65000.0,
            side="long",
            notional=7000.0,
        )
    ]

    with patch("app.bot.main.crypto_service.get_positions", new_callable=AsyncMock) as mock_get_positions:
        mock_get_positions.return_value = positions
        msg_id = await send_positions_report("chat123", mock_bot)

    assert msg_id == 321
    args, kwargs = mock_bot.send_message.call_args
    report_text = args[1]
    assert "Liq: 65000.00" in report_text
    assert "Margin: 700.00" in report_text
