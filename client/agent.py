import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from chatgpt_agent.auth.base import AuthProvider
from chatgpt_agent.storage.base import SessionStore
from chatgpt_agent.tools.registry import ToolRegistry
from chatgpt_agent.types.models import AgentConfig, AgentResponse, Attachment, ChatContentItem, ChatMessage, ToolContext


class ChatAgent:
    def __init__(
        self,
        *,
        config: AgentConfig,
        auth_provider: AuthProvider,
        session_store: SessionStore,
        tool_registry: Optional[ToolRegistry] = None,
    ):
        self.config = config
        self.auth_provider = auth_provider
        self.session_store = session_store
        self.tool_registry = tool_registry or ToolRegistry()

    def _build_input_messages(self, messages: List[ChatMessage]) -> List[Dict[str, Any]]:
        input_messages: List[Dict[str, Any]] = []
        for msg in messages:
            content_items = []
            text_item_type = "output_text" if msg.role == "assistant" else "input_text"

            if isinstance(msg.content, str):
                content_items.append({"type": text_item_type, "text": msg.content})
            else:
                for item in msg.content:
                    if item.type == "text":
                        content_items.append({"type": text_item_type, "text": item.text})
                    elif item.type == "image":
                        if msg.role == "assistant":
                            continue
                        content_items.append({"type": "input_image", "data": item.data, "mimeType": item.mimeType})

            input_messages.append({"role": msg.role, "content": content_items})
        return input_messages

    def _build_chat_messages(self, messages: List[ChatMessage]) -> List[Dict[str, Any]]:
        chat_messages: List[Dict[str, Any]] = []
        for msg in messages:
            if isinstance(msg.content, str):
                chat_messages.append({"role": msg.role, "content": msg.content})
                continue

            text_parts = [item.text or "" for item in msg.content if item.type == "text" and item.text]
            if not text_parts:
                continue
            chat_messages.append({"role": msg.role, "content": "\n".join(text_parts).strip()})
        return chat_messages

    @staticmethod
    def _uses_chat_completions(api_url: str) -> bool:
        return api_url.rstrip("/").endswith("/chat/completions")

    def _build_chat_tool_schemas(self) -> List[Dict[str, Any]]:
        tool_schemas: List[Dict[str, Any]] = []
        for tool in self.tool_registry.list_schemas():
            function_schema = {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": tool["parameters"],
            }
            tool_schemas.append({"type": "function", "function": function_schema})
        return tool_schemas

    def _sanitize_input_payload(self, input_payload: List[Dict[str, Any]] | str) -> List[Dict[str, Any]] | str:
        if not isinstance(input_payload, list):
            return input_payload

        sanitized: List[Dict[str, Any]] = []
        for item in input_payload:
            role = item.get("role")
            content = item.get("content")
            if role != "assistant" or not isinstance(content, list):
                sanitized.append(item)
                continue

            normalized_content: List[Dict[str, Any]] = []
            for content_item in content:
                if content_item.get("type") == "input_text":
                    normalized_content.append({**content_item, "type": "output_text"})
                else:
                    normalized_content.append(content_item)
            sanitized.append({**item, "content": normalized_content})
        return sanitized

    def _prepare_prompt_attachments(
        self,
        prompt: str,
        attachments: Optional[List[Attachment]],
    ) -> List[ChatContentItem]:
        content: List[ChatContentItem] = []
        for attachment in attachments or []:
            if attachment.type == "text":
                content.append(ChatContentItem(type="text", text=attachment.text or ""))
            elif attachment.type == "image":
                content.append(
                    ChatContentItem(type="image", data=attachment.data, mimeType=attachment.mime_type)
                )
        content.append(ChatContentItem(type="text", text=prompt))
        return content

    @staticmethod
    def attachments_from_file(file_path: str) -> List[Attachment]:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found at {file_path}")

        ext = path.suffix.lower()
        image_extensions = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
        }
        if ext in image_extensions:
            import base64

            data = base64.b64encode(path.read_bytes()).decode()
            return [Attachment(type="image", data=data, mime_type=image_extensions[ext])]
        return [Attachment(type="text", text=f"File: {file_path}\n\n{path.read_text()}")]

    async def _create_response(
        self,
        client: httpx.AsyncClient,
        headers: Dict[str, str],
        input_payload: List[Dict[str, Any]] | str,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": self.config.model,
            "input": self._sanitize_input_payload(input_payload),
            "instructions": self.config.instructions,
            "store": False,
            "stream": self.config.stream_enabled,
            "text": {"verbosity": self.config.verbosity},
            "reasoning": {"effort": self.config.reasoning_effort, "summary": self.config.reasoning_summary},
        }

        tool_schemas = self.tool_registry.list_schemas()
        if tool_schemas:
            payload["tools"] = tool_schemas
            payload["tool_choice"] = "auto"

        async with client.stream(
            "POST",
            self.config.api_url,
            headers=headers,
            json=payload,
            timeout=self.config.timeout_seconds,
        ) as resp:
            if resp.status_code != 200:
                error_text = await resp.aread()
                raise ValueError(f"AI Error: {error_text.decode()}")

            completed_response: Optional[Dict[str, Any]] = None
            output_text_deltas: List[str] = []

            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue

                data_str = line[6:].strip()
                if data_str == "[DONE]":
                    break

                try:
                    data = json.loads(data_str)
                except Exception:
                    continue

                msg_type = data.get("type")
                if msg_type == "response.output_text.delta":
                    output_text_deltas.append(data.get("delta", ""))
                elif msg_type == "response.completed":
                    completed_response = data.get("response", {})

            if completed_response is None:
                if output_text_deltas:
                    return {"output_text": "".join(output_text_deltas), "output": []}
                raise ValueError("AI Error: No completed response received from stream.")

            if output_text_deltas and not completed_response.get("output_text"):
                completed_response["output_text"] = "".join(output_text_deltas)
            return completed_response

    async def _create_chat_completions_response(
        self,
        client: httpx.AsyncClient,
        headers: Dict[str, str],
        messages: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "stream": False,
        }

        if self.config.instructions:
            payload["messages"] = [{"role": "system", "content": self.config.instructions}, *messages]

        tool_schemas = self._build_chat_tool_schemas()
        if tool_schemas:
            payload["tools"] = tool_schemas
            payload["tool_choice"] = "auto"

        response = await client.post(
            self.config.api_url,
            headers=headers,
            json=payload,
            timeout=self.config.timeout_seconds,
        )
        if response.status_code != 200:
            raise ValueError(f"AI Error: {response.text}")

        data = response.json()
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        tool_calls = message.get("tool_calls") or []

        if tool_calls:
            output = []
            for call in tool_calls:
                function_data = call.get("function") or {}
                output.append(
                    {
                        "type": "function_call",
                        "call_id": call.get("id"),
                        "name": function_data.get("name"),
                        "arguments": function_data.get("arguments", "{}"),
                        "reasoning_content": message.get("reasoning_content"),
                    }
                )
            return {"output": output}

        content = message.get("content")
        if isinstance(content, list):
            text = "".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict) and part.get("type") in {"text", "output_text"}
            )
        else:
            text = content or ""

        return {
            "output_text": text,
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": text}],
                }
            ],
        }

    @staticmethod
    def _extract_text_from_response(response: Dict[str, Any]) -> str:
        output_text = response.get("output_text")
        if output_text:
            return output_text

        text_parts: List[str] = []
        for item in response.get("output", []):
            if item.get("type") != "message":
                continue
            for part in item.get("content", []):
                if part.get("type") == "output_text":
                    text_parts.append(part.get("text", ""))
        return "".join(text_parts).strip()

    async def complete(
        self,
        *,
        prompt: str,
        session_id: str = "default",
        continue_session: bool = False,
        disable_history: bool = False,
        attachments: Optional[List[Attachment]] = None,
        extra_context: Optional[Dict[str, Any]] = None,
    ) -> AgentResponse:
        messages = await self.session_store.load(session_id) if continue_session and not disable_history else []
        messages.append(ChatMessage(role="user", content=self._prepare_prompt_attachments(prompt, attachments)))

        headers = await self.auth_provider.get_headers()
        if "Authorization" not in headers:
            access_token = await self.auth_provider.get_access_token()
            headers["Authorization"] = f"Bearer {access_token}"

        if "chatgpt.com/backend-api" in self.config.api_url:
            headers.setdefault("OpenAI-Beta", "responses=experimental")
            account_id = await self.auth_provider.get_account_id()
            if account_id:
                headers["Chatgpt-Account-Id"] = account_id

        async with httpx.AsyncClient() as client:
            if self._uses_chat_completions(self.config.api_url):
                chat_messages = self._build_chat_messages(messages)
                tool_calls: List[Dict[str, Any]] = []
                context = ToolContext(session_id=session_id, extra_context=extra_context or {})

                for _ in range(self.config.max_tool_rounds):
                    response = await self._create_chat_completions_response(client, headers, chat_messages)
                    function_calls = [item for item in response.get("output", []) if item.get("type") == "function_call"]
                    if function_calls:
                        assistant_tool_calls: List[Dict[str, Any]] = []
                        reasoning_content = function_calls[0].get("reasoning_content")
                        for call in function_calls:
                            args = json.loads(call.get("arguments", "{}"))
                            result = await self.tool_registry.execute(call["name"], args, context)
                            tool_calls.append({"name": call["name"], "arguments": args, "result": result})
                            assistant_tool_calls.append(
                                {
                                    "id": call["call_id"],
                                    "type": "function",
                                    "function": {
                                        "name": call["name"],
                                        "arguments": call.get("arguments", "{}"),
                                    },
                                }
                            )
                        assistant_message: Dict[str, Any] = {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": assistant_tool_calls,
                        }
                        if reasoning_content:
                            assistant_message["reasoning_content"] = reasoning_content
                        chat_messages.append(assistant_message)

                        for call in function_calls:
                            args = json.loads(call.get("arguments", "{}"))
                            result = next(
                                tool_call["result"]
                                for tool_call in reversed(tool_calls)
                                if tool_call["name"] == call["name"] and tool_call["arguments"] == args
                            )
                            chat_messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": call["call_id"],
                                    "name": call["name"],
                                    "content": json.dumps({"result": result}),
                                }
                            )
                        continue

                    text = self._extract_text_from_response(response)
                    if not text:
                        raise ValueError("AI Error: No content received from response.")

                    messages.append(ChatMessage(role="assistant", content=[ChatContentItem(type="text", text=text)]))
                    if not disable_history:
                        await self.session_store.save(session_id, messages)

                    return AgentResponse(text=text, tool_calls=tool_calls, raw_response=response)

                raise ValueError("AI Error: Tool calling exceeded maximum iterations.")

            current_input: List[Dict[str, Any]] = self._build_input_messages(messages)
            tool_calls: List[Dict[str, Any]] = []

            for _ in range(self.config.max_tool_rounds):
                response = await self._create_response(client, headers, current_input)
                function_calls = [item for item in response.get("output", []) if item.get("type") == "function_call"]
                if function_calls:
                    context = ToolContext(session_id=session_id, extra_context=extra_context or {})
                    tool_outputs: List[Dict[str, Any]] = []
                    for call in function_calls:
                        args = json.loads(call.get("arguments", "{}"))
                        result = await self.tool_registry.execute(call["name"], args, context)
                        tool_calls.append({"name": call["name"], "arguments": args, "result": result})
                        tool_outputs.append(
                            {
                                "type": "function_call_output",
                                "call_id": call["call_id"],
                                "output": json.dumps({"result": result}),
                            }
                        )
                    current_input = function_calls + tool_outputs
                    continue

                text = self._extract_text_from_response(response)
                if not text:
                    raise ValueError("AI Error: No content received from response.")

                messages.append(ChatMessage(role="assistant", content=[ChatContentItem(type="text", text=text)]))
                if not disable_history:
                    await self.session_store.save(session_id, messages)

                return AgentResponse(text=text, tool_calls=tool_calls, raw_response=response)

        raise ValueError("AI Error: Tool calling exceeded maximum iterations.")
