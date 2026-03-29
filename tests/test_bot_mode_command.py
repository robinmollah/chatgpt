from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.bot.main import cmd_mode


@pytest.mark.asyncio
async def test_mode_command_shows_current_mode():
    message = AsyncMock()
    message.text = "/mode"
    message.from_user.id = 123

    mock_service = MagicMock()
    mock_service.get_market_mode.return_value = "futures"

    with patch("app.bot.main.settings") as mock_settings, patch("app.bot.main.crypto_service", mock_service):
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        await cmd_mode(message)

    message.answer.assert_awaited()
    assert "Current mode" in message.answer.await_args.args[0]
    assert "FUTURES" in message.answer.await_args.args[0]


@pytest.mark.asyncio
async def test_mode_command_switches_to_spot():
    message = AsyncMock()
    message.text = "/mode spot"
    message.from_user.id = 123

    mock_ws_task = MagicMock()
    mock_service = MagicMock()
    mock_service.get_market_mode.side_effect = ["futures", "spot"]
    mock_service.set_market_mode = AsyncMock()
    mock_service.is_futures_mode.return_value = False

    with patch("app.bot.main.settings") as mock_settings, patch("app.bot.main.crypto_service", mock_service):
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        with patch("app.bot.main.ws_monitor_task", mock_ws_task):
            await cmd_mode(message)

    mock_service.set_market_mode.assert_awaited_once_with("spot")
    mock_ws_task.cancel.assert_called_once()
    message.answer.assert_awaited()
    assert "Mode switched to *SPOT*" in message.answer.await_args.args[0]
