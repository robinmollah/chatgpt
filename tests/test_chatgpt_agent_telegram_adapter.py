from unittest.mock import AsyncMock

import pytest

from chatgpt_agent.integrations.telegram import complete_from_telegram_text, telegram_session_id


def test_telegram_session_id():
    assert telegram_session_id(123) == "telegram_chat:123"


@pytest.mark.asyncio
async def test_complete_from_telegram_text_forwards_to_agent():
    agent = AsyncMock()
    await complete_from_telegram_text(agent=agent, text="hello", chat_id=777)
    agent.complete.assert_awaited_once()
    kwargs = agent.complete.await_args.kwargs
    assert kwargs["prompt"] == "hello"
    assert kwargs["session_id"] == "telegram_chat:777"
