from abc import ABC, abstractmethod
from typing import Any, Dict, List

from chatgpt_agent.types.models import ChatMessage


class SessionStore(ABC):
    @abstractmethod
    async def load(self, session_id: str) -> List[ChatMessage]:
        raise NotImplementedError

    @abstractmethod
    async def save(self, session_id: str, messages: List[ChatMessage]) -> None:
        raise NotImplementedError

    @abstractmethod
    async def clear(self, session_id: str) -> None:
        raise NotImplementedError


class AuthStore(ABC):
    @abstractmethod
    async def load(self) -> Dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    async def save(self, auth: Dict[str, Any]) -> None:
        raise NotImplementedError
