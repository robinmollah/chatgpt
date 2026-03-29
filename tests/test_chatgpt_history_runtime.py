from app.schemas.chatgpt import ChatMessage, ContentItem
from app.services.chatgpt import ChatGPTService


def test_runtime_history_persists_within_app_lifecycle():
    service = ChatGPTService()
    messages = [
        ChatMessage(role="user", content=[ContentItem(type="text", text="Hello")]),
        ChatMessage(role="assistant", content=[ContentItem(type="text", text="Hi")]),
    ]

    service._save_history(messages, disable_history=False, session_id="telegram_chat:1")
    loaded = service._load_history(continue_session=True, disable_history=False, session_id="telegram_chat:1")

    assert len(loaded) == 2
    assert loaded[0].role == "user"
    assert loaded[1].role == "assistant"


def test_runtime_history_not_loaded_without_continue_session():
    service = ChatGPTService()
    service._save_history(
        [ChatMessage(role="user", content=[ContentItem(type="text", text="Persist me")])],
        disable_history=False,
        session_id="telegram_chat:1",
    )

    loaded = service._load_history(continue_session=False, disable_history=False, session_id="telegram_chat:1")
    assert loaded == []


def test_runtime_history_is_isolated_per_session():
    service = ChatGPTService()
    service._save_history(
        [ChatMessage(role="user", content=[ContentItem(type="text", text="Session A")])],
        disable_history=False,
        session_id="telegram_chat:a",
    )
    service._save_history(
        [ChatMessage(role="user", content=[ContentItem(type="text", text="Session B")])],
        disable_history=False,
        session_id="telegram_chat:b",
    )

    loaded_a = service._load_history(continue_session=True, disable_history=False, session_id="telegram_chat:a")
    loaded_b = service._load_history(continue_session=True, disable_history=False, session_id="telegram_chat:b")
    assert loaded_a[0].content[0].text == "Session A"
    assert loaded_b[0].content[0].text == "Session B"


def test_disable_history_does_not_clear_existing_runtime_history():
    service = ChatGPTService()
    service._save_history(
        [ChatMessage(role="user", content=[ContentItem(type="text", text="Persist me")])],
        disable_history=False,
        session_id="telegram_chat:1",
    )

    service._save_history([], disable_history=True, session_id="telegram_chat:1")
    loaded = service._load_history(continue_session=True, disable_history=False, session_id="telegram_chat:1")
    assert len(loaded) == 1
    assert loaded[0].content[0].text == "Persist me"
