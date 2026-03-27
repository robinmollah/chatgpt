from app.schemas.chatgpt import ChatMessage, ContentItem
from app.services.chatgpt import ChatGPTService


def test_runtime_history_persists_within_app_lifecycle():
    service = ChatGPTService()
    messages = [
        ChatMessage(role="user", content=[ContentItem(type="text", text="Hello")]),
        ChatMessage(role="assistant", content=[ContentItem(type="text", text="Hi")]),
    ]

    service._save_history(messages, disable_history=False)
    loaded = service._load_history(continue_session=True, disable_history=False)

    assert len(loaded) == 2
    assert loaded[0].role == "user"
    assert loaded[1].role == "assistant"


def test_runtime_history_not_loaded_without_continue_session():
    service = ChatGPTService()
    service._save_history(
        [ChatMessage(role="user", content=[ContentItem(type="text", text="Persist me")])],
        disable_history=False,
    )

    loaded = service._load_history(continue_session=False, disable_history=False)
    assert loaded == []


def test_runtime_history_clears_when_history_disabled():
    service = ChatGPTService()
    service._save_history(
        [ChatMessage(role="user", content=[ContentItem(type="text", text="Persist me")])],
        disable_history=False,
    )

    service._save_history([], disable_history=True)
    loaded = service._load_history(continue_session=True, disable_history=False)
    assert loaded == []
