import pytest

from chatgpt_agent.storage import InMemorySessionStore
from chatgpt_agent.types import ChatContentItem, ChatMessage


@pytest.mark.asyncio
async def test_in_memory_session_store_is_isolated_per_session():
    store = InMemorySessionStore()
    await store.save("a", [ChatMessage(role="user", content=[ChatContentItem(type="text", text="A")])])
    await store.save("b", [ChatMessage(role="user", content=[ChatContentItem(type="text", text="B")])])

    a = await store.load("a")
    b = await store.load("b")

    assert a[0].content[0].text == "A"
    assert b[0].content[0].text == "B"


@pytest.mark.asyncio
async def test_in_memory_session_store_clear():
    store = InMemorySessionStore()
    await store.save("s", [ChatMessage(role="user", content=[ChatContentItem(type="text", text="hello")])])
    await store.clear("s")
    assert await store.load("s") == []
