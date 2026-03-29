from unittest.mock import AsyncMock, patch

import pytest

from app.bot.main import _broadcast_lifecycle_message, stop_bot


@pytest.mark.asyncio
async def test_broadcast_lifecycle_message_sends_to_all_chat_ids():
    mock_bot = AsyncMock()
    mock_bot.send_message = AsyncMock()

    with patch("app.bot.main.bot", mock_bot), patch("app.bot.main.settings") as mock_settings:
        mock_settings.TELEGRAM_CHAT_IDS = ["111", "222"]
        await _broadcast_lifecycle_message("Bot restarted")

    assert mock_bot.send_message.await_count == 2


@pytest.mark.asyncio
async def test_stop_bot_sends_bot_killed_message():
    mock_bot = AsyncMock()
    mock_bot.send_message = AsyncMock()
    mock_bot.session.close = AsyncMock()

    with patch("app.bot.main.bot", mock_bot), patch("app.bot.main.settings") as mock_settings:
        mock_settings.TELEGRAM_CHAT_IDS = ["111"]
        await stop_bot()

    mock_bot.send_message.assert_awaited_once_with("111", "Bot killed")
    mock_bot.session.close.assert_awaited_once()
