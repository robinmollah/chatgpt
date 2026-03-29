from chatgpt_agent.auth import AuthProvider
from chatgpt_agent.client import ChatAgent
from chatgpt_agent.storage import InMemorySessionStore
from chatgpt_agent.types import AgentConfig, ChatContentItem, ChatMessage


class _StaticAuthProvider(AuthProvider):
    async def get_access_token(self) -> str:
        return "token"


def test_agent_build_input_messages_uses_output_text_for_assistant():
    agent = ChatAgent(
        config=AgentConfig(model="gpt-test", api_url="https://example.com"),
        auth_provider=_StaticAuthProvider(),
        session_store=InMemorySessionStore(),
    )
    messages = [
        ChatMessage(role="user", content=[ChatContentItem(type="text", text="hi")]),
        ChatMessage(role="assistant", content=[ChatContentItem(type="text", text="hello")]),
    ]

    payload = agent._build_input_messages(messages)
    assert payload[0]["content"][0]["type"] == "input_text"
    assert payload[1]["content"][0]["type"] == "output_text"


def test_agent_sanitize_input_payload_normalizes_assistant_input_text():
    agent = ChatAgent(
        config=AgentConfig(model="gpt-test", api_url="https://example.com"),
        auth_provider=_StaticAuthProvider(),
        session_store=InMemorySessionStore(),
    )
    payload = [
        {"role": "assistant", "content": [{"type": "input_text", "text": "reply"}]},
        {"role": "user", "content": [{"type": "input_text", "text": "next"}]},
    ]
    sanitized = agent._sanitize_input_payload(payload)

    assert sanitized[0]["content"][0]["type"] == "output_text"
    assert sanitized[1]["content"][0]["type"] == "input_text"
