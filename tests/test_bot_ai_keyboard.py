from unittest.mock import AsyncMock, patch

import pytest

from app.bot.main import ASK_AI_CALLBACK, cb_ask_ai, cmd_start


@pytest.mark.asyncio
async def test_start_includes_ask_ai_inline_button():
    message = AsyncMock()
    message.text = "/start"
    message.from_user.id = 123

    with patch("app.bot.main.settings") as mock_settings:
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        await cmd_start(message)

    message.answer.assert_awaited_once()
    reply_markup = message.answer.await_args.kwargs["reply_markup"]
    assert reply_markup.inline_keyboard[0][0].text == "Ask AI"
    assert reply_markup.inline_keyboard[0][0].callback_data == ASK_AI_CALLBACK


@pytest.mark.asyncio
async def test_ask_ai_callback_sends_chatgpt_hint():
    callback_query = AsyncMock()
    callback_query.data = ASK_AI_CALLBACK
    callback_query.from_user.id = 123
    callback_query.message = AsyncMock()

    with patch("app.bot.main.settings") as mock_settings:
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        await cb_ask_ai(callback_query)

    callback_query.answer.assert_awaited_once()
    callback_query.message.answer.assert_awaited_once()
    assert "/chatgpt <your prompt>" in callback_query.message.answer.await_args.args[0]
