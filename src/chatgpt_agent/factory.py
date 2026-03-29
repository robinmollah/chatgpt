from typing import Optional

from chatgpt_agent.auth.base import AuthProvider
from chatgpt_agent.client.agent import ChatAgent
from chatgpt_agent.storage.base import SessionStore
from chatgpt_agent.tools.registry import ToolRegistry
from chatgpt_agent.types.models import AgentConfig


def create_default_agent(
    *,
    config: AgentConfig,
    auth_provider: AuthProvider,
    session_store: SessionStore,
    tools: Optional[ToolRegistry] = None,
) -> ChatAgent:
    return ChatAgent(
        config=config,
        auth_provider=auth_provider,
        session_store=session_store,
        tool_registry=tools or ToolRegistry(),
    )
