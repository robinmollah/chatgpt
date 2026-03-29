# chatgpt_agent

Reusable ChatGPT agent package for Python apps that need:
- OAuth-first ChatGPT access
- Tool-calling with strict JSON schemas
- Pluggable session/auth persistence
- Optional Telegram adapter hooks

This package is shipped from this repository under `src/chatgpt_agent`.

## Features

- High-level async `ChatAgent.complete(...)` API
- Built-in Responses API streaming + internal tool loop
- Strict tool registry (`ToolSpec`, `ToolRegistry`)
- `SessionStore` abstraction with in-memory implementation
- `AuthProvider` abstraction with browser OAuth implementation
- Telegram session helper + completion adapter

## Package structure

```text
chatgpt_agent/
  auth/
    base.py
    oauth_browser.py
  client/
    agent.py
  tools/
    registry.py
  storage/
    base.py
    memory.py
  integrations/telegram/
    adapter.py
  types/
    models.py
  factory.py
```

## Installation

### 1) Install from git repo

```bash
pip install "git+https://github.com/<org>/<repo>.git"
```

### 2) Install from local path (recommended for active development)

```bash
pip install -e /absolute/path/to/autotrader-backend
```

### 3) Poetry project dependency from local path

```bash
poetry add --editable /absolute/path/to/autotrader-backend
```

## Quick start

```python
from chatgpt_agent import AgentConfig, ToolSpec
from chatgpt_agent.auth import OAuthBrowserAuthProvider
from chatgpt_agent.client import ChatAgent
from chatgpt_agent.storage import InMemorySessionStore, InMemoryAuthStore
from chatgpt_agent.tools import ToolRegistry, ToolContext


async def add_numbers(args, _ctx: ToolContext):
    return {"result": args["a"] + args["b"]}


tool = ToolSpec(
    name="add_numbers",
    description="Add two numbers",
    parameters={
        "type": "object",
        "properties": {
            "a": {"type": "number"},
            "b": {"type": "number"},
        },
        "required": ["a", "b"],
        "additionalProperties": False,
    },
    handler=add_numbers,
    strict=True,
)

registry = ToolRegistry([tool])
auth_store = InMemoryAuthStore()
session_store = InMemorySessionStore()

auth_provider = OAuthBrowserAuthProvider(
    client_id="your_client_id",
    auth_url="https://auth.openai.com/oauth/authorize",
    token_url="https://auth.openai.com/oauth/token",
    redirect_uri="http://localhost:1455/auth/callback",
    callback_host="0.0.0.0",
    callback_port=1455,
    auth_store=auth_store,
)

agent = ChatAgent(
    config=AgentConfig(
        model="gpt-5.3-codex",
        api_url="https://chatgpt.com/backend-api/codex/responses",
    ),
    auth_provider=auth_provider,
    session_store=session_store,
    tool_registry=registry,
)

result = await agent.complete(
    prompt="What is 12.5 + 7.3? Use tool.",
    session_id="chat:123",
    continue_session=True,
)

print(result.text)
print(result.tool_calls)
```

## Public API

### Types

- `AgentConfig`
  - `model`, `api_url`, `timeout_seconds`, `max_tool_rounds`
  - `instructions`, `stream_enabled`
  - `verbosity`, `reasoning_effort`, `reasoning_summary`
- `AgentResponse`
  - `text`, `tool_calls`, `raw_response`
- `ToolSpec`
  - `name`, `description`, `parameters`, `handler`, `strict`
- `ToolContext`
  - `session_id`, `extra_context`
- `ChatMessage`, `ChatContentItem`, `Attachment`

### Core classes

- `ChatAgent`
- `ToolRegistry`
- `AuthProvider` (interface)
- `OAuthBrowserAuthProvider`
- `SessionStore` (interface)
- `InMemorySessionStore`, `InMemoryAuthStore`

### Factory

- `create_default_agent(config, auth_provider, session_store, tools=None)`

## Tool system (custom tools)

Tools are registered through `ToolRegistry` and executed by name when the model emits `function_call`.

### Tool contract

- `parameters` must be JSON-schema-like object schema.
- Use strict schemas (`additionalProperties: false`) to minimize tool-call errors.
- Handler signature:
  - `async def handler(args: dict, context: ToolContext) -> Any`

### Minimal template

```python
from typing import Any, Dict
from chatgpt_agent.tools import ToolSpec, ToolContext


MY_SCHEMA = {
    "type": "object",
    "properties": {
        "symbol": {"type": "string"},
        "limit": {"type": "integer"},
    },
    "required": ["symbol", "limit"],
    "additionalProperties": False,
}


async def my_handler(args: Dict[str, Any], context: ToolContext) -> Dict[str, Any]:
    return {
        "symbol": args["symbol"],
        "limit": args["limit"],
        "session_id": context.session_id,
        "chat_id": context.extra_context.get("chat_id"),
    }


my_tool = ToolSpec(
    name="get_symbol_data",
    description="Fetch data for a symbol",
    parameters=MY_SCHEMA,
    handler=my_handler,
    strict=True,
)
```

## Session and auth persistence

### Session history

`SessionStore` controls chat memory persistence.

- `load(session_id) -> List[ChatMessage]`
- `save(session_id, messages) -> None`
- `clear(session_id) -> None`

Default: `InMemorySessionStore` (process-lifetime memory).

For production, inject your own store (Redis/DB).

### OAuth credentials

`OAuthBrowserAuthProvider` depends on `AuthStore`:

- `load() -> dict`
- `save(auth: dict) -> None`

Default example: `InMemoryAuthStore`.
You can implement Redis/file/DB-backed `AuthStore` in the host app.

## Telegram integration (adapter hooks)

This package provides helper hooks, not a full bot router.

```python
from chatgpt_agent.integrations.telegram import (
    complete_from_telegram_text,
    telegram_session_id,
)

# session key helper
sid = telegram_session_id(message.chat.id)

# run completion
response = await complete_from_telegram_text(
    agent=agent,
    text=message.text,
    chat_id=message.chat.id,
    continue_session=True,
    disable_history=False,
    extra_context={"user_id": str(message.from_user.id)},
)

await message.answer(response.text)
```

### aiogram usage sketch

```python
@dp.message(Command("chatgpt"))
async def cmd_chatgpt(message: types.Message):
    prompt = message.text.replace("/chatgpt", "").strip()
    if not prompt:
        await message.answer("Usage: /chatgpt <prompt>")
        return

    result = await complete_from_telegram_text(
        agent=agent,
        text=prompt,
        chat_id=message.chat.id,
        continue_session=True,
    )
    await message.answer(result.text)
```

## Behavior details

- Assistant/user content normalization is handled internally so assistant turn text is serialized as `output_text`.
- Tool loop is bounded by `AgentConfig.max_tool_rounds`.
- If no final text is returned by the API response, agent raises a descriptive error.
- `disable_history=True` skips session persistence for that request.

## Error handling recommendations

- Catch exceptions around `agent.complete(...)` in your bot/API layer.
- Return user-safe messages while logging detailed error text.
- For tool handlers, raise `ValueError` for input validation issues and let caller map to user-friendly output.

## Testing recommendations for host apps

- Unit-test tool handlers independently.
- Add integration tests for:
  - single tool call success
  - multi-step tool loop
  - max tool round overflow
  - session isolation by chat/session id
  - OAuth token refresh path

## Notes for this repository

- This repo currently wraps `chatgpt_agent` from `src/app/services/chatgpt.py` for backward compatibility with existing bot/service call paths.
- Existing `app.services.chatgpt_tools.*` modules are still used and registered through adapters.
