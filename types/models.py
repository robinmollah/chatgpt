from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Literal, Optional, Union

from pydantic import BaseModel


class ChatContentItem(BaseModel):
    type: Literal["text", "image"]
    text: Optional[str] = None
    data: Optional[str] = None
    mimeType: Optional[str] = None


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: Union[str, List[ChatContentItem]]


class Attachment(BaseModel):
    type: Literal["text", "image"]
    text: Optional[str] = None
    data: Optional[str] = None
    mime_type: Optional[str] = None


@dataclass
class AgentConfig:
    model: str
    api_url: str
    timeout_seconds: float = 60.0
    max_tool_rounds: int = 5
    instructions: str = "You are a helpful AI assistant. Use tools when needed to answer correctly."
    stream_enabled: bool = True
    verbosity: str = "medium"
    reasoning_effort: str = "medium"
    reasoning_summary: str = "concise"


@dataclass
class ToolContext:
    session_id: str
    extra_context: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: Dict[str, Any]
    handler: Callable[[Dict[str, Any], ToolContext], Awaitable[Any]]
    strict: bool = True

    def as_schema(self) -> Dict[str, Any]:
        return {
            "type": "function",
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "strict": self.strict,
        }


@dataclass
class AgentResponse:
    text: str
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    raw_response: Dict[str, Any] = field(default_factory=dict)
