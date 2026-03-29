# chatgpt_agent

Reusable Python package to run ChatGPT with:
- OAuth-first authentication
- API-key authentication (OpenAI and Kimi)
- Strict tool-calling (`function` tools)
- Pluggable session/auth persistence
- Optional Telegram adapter hooks

## What you get

- `ChatAgent.complete(...)` high-level async API
- Internal Responses API streaming and tool loop handling
- Tool abstractions: `ToolSpec`, `ToolRegistry`, `ToolContext`
- Storage abstractions: `SessionStore`, `AuthStore`
- In-memory defaults for local/testing
- Telegram helpers: `telegram_session_id`, `complete_from_telegram_text`

## Install

### From the package repository

```bash
pip install "git+ssh://git@github.com/robinmollah/chatgpt.git"
```

### Homebrew (CLI)

```bash
brew tap robinmollah/chatgpt git@github.com:robinmollah/chatgpt.git
brew install --HEAD robinmollah/chatgpt/chatgpt
```

After install, CLI command:

```bash
chatgpt "Hello from Homebrew"
```

### From local path

```bash
pip install -e /absolute/path/to/chatgpt
```

### Poetry

```bash
poetry add --editable /absolute/path/to/chatgpt
```

## Package layout

```text
chatgpt_agent/
  auth/
  client/
  integrations/telegram/
  storage/
  tools/
  types/
  factory.py
```

## Quick start

```python
from chatgpt_agent import AgentConfig
from chatgpt_agent.auth import OAuthBrowserAuthProvider
from chatgpt_agent.client import ChatAgent
from chatgpt_agent.storage import InMemoryAuthStore, InMemorySessionStore
from chatgpt_agent.tools import ToolContext, ToolRegistry, ToolSpec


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

agent = ChatAgent(
    config=AgentConfig(
        model="gpt-5.3-codex",
        api_url="https://chatgpt.com/backend-api/codex/responses",
    ),
    auth_provider=OAuthBrowserAuthProvider(
        client_id="your_client_id",
        auth_url="https://auth.openai.com/oauth/authorize",
        token_url="https://auth.openai.com/oauth/token",
        redirect_uri="http://localhost:1455/auth/callback",
        callback_host="0.0.0.0",
        callback_port=1455,
        auth_store=InMemoryAuthStore(),
    ),
    session_store=InMemorySessionStore(),
    tool_registry=ToolRegistry([tool]),
)

response = await agent.complete(
    prompt="What is 12.5 + 7.3? Use the tool.",
    session_id="chat:123",
    continue_session=True,
)

print(response.text)
print(response.tool_calls)
```

### API-key auth quick start (OpenAI/Kimi)

```python
from chatgpt_agent.auth import ApiKeyAuthProvider
from chatgpt_agent.client import ChatAgent
from chatgpt_agent.storage import InMemorySessionStore
from chatgpt_agent.types import AgentConfig

agent = ChatAgent(
    config=AgentConfig(
        model="gpt-4.1-mini",
        api_url="https://api.openai.com/v1/responses",
    ),
    auth_provider=ApiKeyAuthProvider(api_key="YOUR_OPENAI_OR_KIMI_KEY"),
    session_store=InMemorySessionStore(),
)
```

## Core API

### Config and response

- `AgentConfig`
  - `model`, `api_url`, `timeout_seconds`, `max_tool_rounds`
  - `instructions`, `stream_enabled`
  - `verbosity`, `reasoning_effort`, `reasoning_summary`
- `AgentResponse`
  - `text`, `tool_calls`, `raw_response`

### Auth

- `AuthProvider` interface
- `OAuthBrowserAuthProvider`
- `ApiKeyAuthProvider`

### Tools

- `ToolSpec`
- `ToolContext` (`session_id`, `extra_context`)
- `ToolRegistry`

### Storage

- `SessionStore` interface: `load`, `save`, `clear`
- `AuthStore` interface: `load`, `save`
- `InMemorySessionStore`, `InMemoryAuthStore`

### Helpers

- `create_default_agent(...)`
- Telegram adapter functions in `chatgpt_agent.integrations.telegram`

## Custom tools

### Contract

- Tool schema should be strict JSON object schema.
- Handler signature:
  - `async def handler(args: dict, context: ToolContext) -> Any`

### Template

```python
from typing import Any, Dict
from chatgpt_agent.tools import ToolContext, ToolSpec

GET_PRICE_SCHEMA = {
    "type": "object",
    "properties": {
        "symbol": {"type": "string"},
    },
    "required": ["symbol"],
    "additionalProperties": False,
}


async def get_price_handler(args: Dict[str, Any], context: ToolContext) -> Dict[str, Any]:
    return {
        "symbol": args["symbol"],
        "chat_id": context.extra_context.get("chat_id"),
    }


tool = ToolSpec(
    name="get_price",
    description="Get price for a symbol",
    parameters=GET_PRICE_SCHEMA,
    handler=get_price_handler,
    strict=True,
)
```

## Telegram integration

This package intentionally provides adapter hooks, not a full bot command router.

```python
from chatgpt_agent.integrations.telegram import complete_from_telegram_text

result = await complete_from_telegram_text(
    agent=agent,
    text=message.text,
    chat_id=message.chat.id,
    continue_session=True,
    disable_history=False,
    extra_context={"user_id": str(message.from_user.id)},
)

await message.answer(result.text)
```

### aiogram sketch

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

## Persistence notes

- `InMemorySessionStore` is process-lifetime only.
- For production, provide your own `SessionStore` and `AuthStore` (Redis/DB/file).
- `disable_history=True` skips saving history for that request.

## Behavior guarantees

- Assistant messages are normalized to `output_text` format automatically.
- Tool loop is bounded by `max_tool_rounds`.
- Tool-call outputs are fed back to the model in Responses API format.

## Error handling guidance

- Wrap `agent.complete(...)` in your bot/API error boundary.
- Log raw exceptions server-side.
- Return user-safe messages at the transport layer.

## CLI usage (`chatgpt`)

The package installs a CLI entrypoint named `chatgpt`.

```bash
chatgpt "Summarize BTC market structure."
```

Pipe mode:

```bash
echo "What is 12 + 7?" | chatgpt
```

Session options:

```bash
chatgpt -s my-session -c "Continue from previous context"
chatgpt --no-history "One-off prompt"
```

Important options:

- `--model` (default: `gpt-5.3-codex`)
- `--auth-mode` (`oauth`, `openai`, `kimi`)
- `--api-key` (for `openai`/`kimi` mode)
- `--api-url` (optional override; default is mode-specific)
- `--client-id`
- `--auth-url`
- `--token-url`
- `--redirect-uri`
- `--callback-host`

### Auth modes and env vars

`oauth` mode (default, ChatGPT backend):
- Default API URL: `https://chatgpt.com/backend-api/codex/responses`
- Uses browser OAuth flow and token persistence.

`openai` mode:
- Default API URL: `https://api.openai.com/v1/responses`
- API key lookup order:
  1. `--api-key`
  2. `CHATGPT_AGENT_OPENAI_API_KEY`
  3. `OPENAI_API_KEY`
  4. `CHATGPT_AGENT_API_KEY`

`kimi` mode:
- Default API URL: `https://api.moonshot.cn/v1/responses`
- API key lookup order:
  1. `--api-key`
  2. `CHATGPT_AGENT_KIMI_API_KEY`
  3. `KIMI_API_KEY`
  4. `MOONSHOT_API_KEY`
  5. `CHATGPT_AGENT_API_KEY`

Examples:

```bash
OPENAI_API_KEY=sk-... chatgpt --auth-mode openai --model gpt-4.1-mini "Say hi"
```

```bash
KIMI_API_KEY=km-... chatgpt --auth-mode kimi --model kimi-k2 "Summarize this market move"
```
- `--callback-port`

Environment variable overrides:

- `CHATGPT_AGENT_CONFIG_DIR` (default: `~/.chatgpt-agent`)
- `CHATGPT_AGENT_MODEL`
- `CHATGPT_AGENT_API_URL`
- `CHATGPT_AGENT_CLIENT_ID`
- `CHATGPT_AGENT_AUTH_URL`
- `CHATGPT_AGENT_TOKEN_URL`
- `CHATGPT_AGENT_REDIRECT_URI`
- `CHATGPT_AGENT_CALLBACK_HOST`
- `CHATGPT_AGENT_CALLBACK_PORT`
