import json
from unittest.mock import AsyncMock, patch

import pytest

from chatgpt_agent.auth import AuthProvider
from chatgpt_agent.client import ChatAgent
from chatgpt_agent.storage import InMemorySessionStore
from chatgpt_agent.tools import ToolRegistry, ToolSpec
from chatgpt_agent.types import AgentConfig, ToolContext


class _StaticAuthProvider(AuthProvider):
    async def get_access_token(self) -> str:
        return "token"


@pytest.mark.asyncio
async def test_chat_agent_complete_returns_final_text_without_tools():
    agent = ChatAgent(
        config=AgentConfig(model="gpt-test", api_url="https://example.com"),
        auth_provider=_StaticAuthProvider(),
        session_store=InMemorySessionStore(),
        tool_registry=ToolRegistry(),
    )

    with patch.object(agent, "_create_response", new=AsyncMock(return_value={"output_text": "hello", "output": []})):
        response = await agent.complete(prompt="hi", session_id="s1", continue_session=True)

    assert response.text == "hello"
    stored = await agent.session_store.load("s1")
    assert len(stored) == 2
    assert stored[0].role == "user"
    assert stored[1].role == "assistant"


@pytest.mark.asyncio
async def test_chat_agent_complete_runs_tool_loop():
    async def _tool_handler(args, _ctx: ToolContext):
        return {"sum": args["a"] + args["b"]}

    registry = ToolRegistry(
        [
            ToolSpec(
                name="add_numbers",
                description="add",
                parameters={
                    "type": "object",
                    "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                    "required": ["a", "b"],
                    "additionalProperties": False,
                },
                handler=_tool_handler,
            )
        ]
    )
    agent = ChatAgent(
        config=AgentConfig(model="gpt-test", api_url="https://example.com"),
        auth_provider=_StaticAuthProvider(),
        session_store=InMemorySessionStore(),
        tool_registry=registry,
    )

    first_response = {
        "output": [
            {
                "type": "function_call",
                "call_id": "call_1",
                "name": "add_numbers",
                "arguments": json.dumps({"a": 2, "b": 3}),
            }
        ]
    }
    second_response = {"output_text": "Result is 5", "output": []}
    with patch.object(agent, "_create_response", new=AsyncMock(side_effect=[first_response, second_response])):
        response = await agent.complete(prompt="add 2 and 3", session_id="s2", continue_session=True)

    assert response.text == "Result is 5"
    assert len(response.tool_calls) == 1
    assert response.tool_calls[0]["name"] == "add_numbers"
    assert response.tool_calls[0]["result"]["sum"] == 5


@pytest.mark.asyncio
async def test_chat_agent_complete_enforces_max_tool_rounds():
    async def _tool_handler(_args, _ctx: ToolContext):
        return {"ok": True}

    registry = ToolRegistry(
        [
            ToolSpec(
                name="loop_tool",
                description="loop",
                parameters={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
                handler=_tool_handler,
            )
        ]
    )
    agent = ChatAgent(
        config=AgentConfig(model="gpt-test", api_url="https://example.com", max_tool_rounds=1),
        auth_provider=_StaticAuthProvider(),
        session_store=InMemorySessionStore(),
        tool_registry=registry,
    )

    looping_response = {
        "output": [{"type": "function_call", "call_id": "call_1", "name": "loop_tool", "arguments": "{}"}]
    }
    with patch.object(agent, "_create_response", new=AsyncMock(return_value=looping_response)):
        with pytest.raises(ValueError, match="Tool calling exceeded maximum iterations"):
            await agent.complete(prompt="loop", session_id="s3")
