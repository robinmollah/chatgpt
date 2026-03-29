import json
from pathlib import Path
from typing import Any, Dict, List

from chatgpt_agent.storage.base import AuthStore, SessionStore
from chatgpt_agent.types.models import ChatMessage


class JsonFileAuthStore(AuthStore):
    def __init__(self, file_path: str):
        self.path = Path(file_path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    async def load(self) -> Dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            parsed = json.loads(self.path.read_text())
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    async def save(self, auth: Dict[str, Any]) -> None:
        self.path.write_text(json.dumps(auth, indent=2))


class JsonFileSessionStore(SessionStore):
    def __init__(self, file_path: str):
        self.path = Path(file_path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    async def load(self, session_id: str) -> List[ChatMessage]:
        payload = self._read_all()
        raw_messages = payload.get(session_id, [])
        if not isinstance(raw_messages, list):
            return []
        result: List[ChatMessage] = []
        for raw in raw_messages:
            try:
                result.append(ChatMessage(**raw))
            except Exception:
                continue
        return result

    async def save(self, session_id: str, messages: List[ChatMessage]) -> None:
        payload = self._read_all()
        payload[session_id] = [message.model_dump() for message in messages]
        self.path.write_text(json.dumps(payload, indent=2))

    async def clear(self, session_id: str) -> None:
        payload = self._read_all()
        payload.pop(session_id, None)
        self.path.write_text(json.dumps(payload, indent=2))

    def _read_all(self) -> Dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            parsed = json.loads(self.path.read_text())
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
