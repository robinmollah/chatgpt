from typing import Any, Dict, Optional

from chatgpt_agent.client.agent import ChatAgent
from chatgpt_agent.types.models import AgentResponse


def telegram_session_id(chat_id: int | str) -> str:
    return f"telegram_chat:{chat_id}"


async def complete_from_telegram_text(
    *,
    agent: ChatAgent,
    text: str,
    chat_id: int | str,
    continue_session: bool = True,
    disable_history: bool = False,
    extra_context: Optional[Dict[str, Any]] = None,
) -> AgentResponse:
    return await agent.complete(
        prompt=text,
        session_id=telegram_session_id(chat_id),
        continue_session=continue_session,
        disable_history=disable_history,
        extra_context=extra_context or {"chat_id": str(chat_id)},
    )
