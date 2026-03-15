from typing import List, Literal, Optional, Union

from pydantic import BaseModel


class ContentItem(BaseModel):
    type: Literal["text", "image"]
    text: Optional[str] = None
    data: Optional[str] = None
    mimeType: Optional[str] = None


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: Union[str, List[ContentItem]]


class ChatCompletionRequest(BaseModel):
    model: str
    messages: List[ChatMessage]
    systemPrompt: Optional[str] = None
    reasoning_effort: Optional[Literal["low", "medium", "high", "xhigh"]] = "medium"
    max_completion_tokens: Optional[int] = 4096


class ChatCompletionResponse(BaseModel):
    content: List[ContentItem]
    error: Optional[str] = None
