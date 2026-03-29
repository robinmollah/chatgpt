from app.schemas.chatgpt import ChatMessage, ContentItem
from app.services.chatgpt import ChatGPTService


def test_build_input_messages_uses_output_text_for_assistant():
    service = ChatGPTService()
    messages = [
        ChatMessage(role="user", content=[ContentItem(type="text", text="What is BTC price?")]),
        ChatMessage(role="assistant", content=[ContentItem(type="text", text="BTC is 70000.")]),
        ChatMessage(role="user", content=[ContentItem(type="text", text="What is daily high?")]),
    ]

    payload = service._build_input_messages(messages)

    assert payload[0]["content"][0]["type"] == "input_text"
    assert payload[1]["content"][0]["type"] == "output_text"
    assert payload[2]["content"][0]["type"] == "input_text"


def test_sanitize_input_payload_normalizes_assistant_input_text():
    service = ChatGPTService()
    payload = [
        {"role": "user", "content": [{"type": "input_text", "text": "hello"}]},
        {"role": "assistant", "content": [{"type": "input_text", "text": "reply"}]},
        {"type": "function_call_output", "call_id": "call_1", "output": '{"result":1}'},
    ]

    sanitized = service._sanitize_input_payload(payload)

    assert sanitized[0]["content"][0]["type"] == "input_text"
    assert sanitized[1]["content"][0]["type"] == "output_text"
    assert sanitized[2]["type"] == "function_call_output"
