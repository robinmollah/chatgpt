import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime
from app.bot.main import send_positions_report, report_message_ids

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
