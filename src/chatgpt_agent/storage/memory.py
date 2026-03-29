from typing import Any, Dict, List

from chatgpt_agent.storage.base import AuthStore, SessionStore
from chatgpt_agent.types.models import ChatMessage


class InMemorySessionStore(SessionStore):
    def __init__(self):
        self._messages_by_session: Dict[str, List[ChatMessage]] = {}

    async def load(self, session_id: str) -> List[ChatMessage]:
        messages = self._messages_by_session.get(session_id, [])
        return [ChatMessage(**message.model_dump()) for message in messages]

    async def save(self, session_id: str, messages: List[ChatMessage]) -> None:
        self._messages_by_session[session_id] = [ChatMessage(**message.model_dump()) for message in messages]

    async def clear(self, session_id: str) -> None:
        self._messages_by_session.pop(session_id, None)


class InMemoryAuthStore(AuthStore):
    def __init__(self):
        self._auth: Dict[str, Any] = {}

    async def load(self) -> Dict[str, Any]:
        return dict(self._auth)

    async def save(self, auth: Dict[str, Any]) -> None:
        self._auth = dict(auth)
