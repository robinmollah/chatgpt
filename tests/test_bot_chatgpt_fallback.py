from unittest.mock import AsyncMock, patch

import pytest

from app.bot.main import handle_plain_text_as_chatgpt
from app.schemas.chatgpt import ChatCompletionResponse, ContentItem


@pytest.mark.asyncio
async def test_plain_text_is_forwarded_to_chatgpt():
    message = AsyncMock()
    message.text = "What is BTC price now?"
    message.from_user.id = 123
    message.chat.id = 123

    status_message = AsyncMock()
    message.answer = AsyncMock(return_value=status_message)

    ai_response = ChatCompletionResponse(content=[ContentItem(type="text", text="BTC is 70000.")], error=None)

    with (
        patch("app.bot.main.settings") as mock_settings,
        patch(
            "app.bot.main.chatgpt_service.get_completion",
            new=AsyncMock(return_value=ai_response),
        ) as completion_mock,
    ):
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        await handle_plain_text_as_chatgpt(message)

    completion_mock.assert_awaited_once_with(
        prompt="What is BTC price now?",
        continue_session=True,
        disable_history=False,
        session_id="telegram_chat:123",
    )
    status_message.edit_text.assert_awaited_once_with("BTC is 70000.")


@pytest.mark.asyncio
async def test_plain_text_handler_ignores_commands():
    message = AsyncMock()
    message.text = "/positions"
    message.from_user.id = 123

    with (
        patch("app.bot.main.settings") as mock_settings,
        patch("app.bot.main.chatgpt_service.get_completion", new=AsyncMock()) as completion_mock,
    ):
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        await handle_plain_text_as_chatgpt(message)

    completion_mock.assert_not_awaited()
