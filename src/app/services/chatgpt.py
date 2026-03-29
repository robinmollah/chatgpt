import sys
from pathlib import Path

# Add the 'src' directory to sys.path to allow running this script directly
current_file = Path(__file__).resolve()
src_root = current_file.parent.parent.parent
if str(src_root) not in sys.path:
    sys.path.insert(0, str(src_root))

import argparse
import asyncio
import base64
import hashlib
import json
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from app.core.config import settings
from app.core.logging import logger
from app.core.redis import redis_client
from app.schemas.chatgpt import ChatCompletionResponse, ChatMessage, ContentItem
from app.services.chatgpt_tools import execute_tool, get_tool_schemas
from chatgpt_agent import AgentConfig
from chatgpt_agent.auth import AuthProvider
from chatgpt_agent.client import ChatAgent
from chatgpt_agent.storage import SessionStore
from chatgpt_agent.tools import ToolContext, ToolRegistry, ToolSpec
from chatgpt_agent.types import ChatContentItem as AgentChatContentItem
from chatgpt_agent.types import ChatMessage as AgentChatMessage


class OAuthCallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = urlparse(self.path).query
        params = parse_qs(query)
        if "code" in params:
            self.server.auth_code = params["code"][0]
            self.server.received_state = params.get("state", [None])[0]
            self.send_response(200)
            self.send_header("Content-type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h1>Authentication successful!</h1><p>You can close this window now.</p>")
        else:
            self.send_response(400)
            self.end_headers()

    def log_message(self, format, *args):
        pass


class OAuthManager:
    def __init__(self):
        self.client_id = settings.OPENAI_CODEX_CLIENT_ID
        self.auth_url = settings.OPENAI_CODEX_AUTH_URL
        self.token_url = settings.OPENAI_CODEX_TOKEN_URL
        self.redirect_uri = settings.OPENAI_CODEX_REDIRECT_URI

    def _generate_pkce(self):
        code_verifier = secrets.token_urlsafe(64)
        code_challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).decode().rstrip("=")
        return code_verifier, code_challenge

    async def login(self) -> Dict[str, Any]:
        code_verifier, code_challenge = self._generate_pkce()
        state = secrets.token_urlsafe(16)
        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "scope": "openid profile email offline_access",
            "redirect_uri": self.redirect_uri,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "codex_cli_simplified_flow": "true",
            "id_token_add_organizations": "true",
            "state": state,
        }

        auth_url = f"{self.auth_url}?{urlencode(params)}"
        logger.info("Opening browser for authentication...")
        logger.info(f"If it doesn't open automatically, please visit: {auth_url}")
        webbrowser.open(auth_url)

        callback_address = (settings.OPENAI_CODEX_CALLBACK_BIND_HOST, settings.OPENAI_CODEX_CALLBACK_PORT)
        server = HTTPServer(callback_address, OAuthCallbackHandler)
        server.auth_code = None
        server.received_state = None

        while not server.auth_code:
            await asyncio.to_thread(server.handle_request)

        if server.received_state != state:
            raise ValueError("Invalid OAuth state: CSRF protection triggered.")

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                self.token_url,
                data={
                    "client_id": self.client_id,
                    "grant_type": "authorization_code",
                    "code": server.auth_code,
                    "redirect_uri": self.redirect_uri,
                    "code_verifier": code_verifier,
                },
            )
            resp.raise_for_status()
            return resp.json()

    async def refresh_token(self, refresh_token: str) -> Dict[str, Any]:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                self.token_url,
                data={
                    "client_id": self.client_id,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
            )
            resp.raise_for_status()
            return resp.json()


class _LegacySessionStore(SessionStore):
    def __init__(self, service: "ChatGPTService"):
        self._service = service

    async def load(self, session_id: str) -> List[AgentChatMessage]:
        messages = self._service._runtime_histories.get(session_id, [])
        result: List[AgentChatMessage] = []
        for msg in messages:
            if isinstance(msg.content, str):
                result.append(AgentChatMessage(role=msg.role, content=msg.content))
                continue
            result.append(
                AgentChatMessage(
                    role=msg.role,
                    content=[
                        AgentChatContentItem(type=item.type, text=item.text, data=item.data, mimeType=item.mimeType)
                        for item in msg.content
                    ],
                )
            )
        return result

    async def save(self, session_id: str, messages: List[AgentChatMessage]) -> None:
        converted: List[ChatMessage] = []
        for msg in messages:
            if isinstance(msg.content, str):
                converted.append(ChatMessage(role=msg.role, content=msg.content))
                continue
            converted.append(
                ChatMessage(
                    role=msg.role,
                    content=[
                        ContentItem(type=item.type, text=item.text, data=item.data, mimeType=item.mimeType)
                        for item in msg.content
                    ],
                )
            )
        self._service._runtime_histories[session_id] = converted

    async def clear(self, session_id: str) -> None:
        self._service._runtime_histories.pop(session_id, None)


class _LegacyOAuthProvider(AuthProvider):
    def __init__(self, service: "ChatGPTService"):
        self._service = service

    async def get_access_token(self) -> str:
        auth = await self._service._load_auth()
        oauth_data = auth.get("openai-codex")
        if not oauth_data:
            creds = await self._service.oauth_manager.login()
            auth["openai-codex"] = {"type": "oauth", **creds}
            await self._service._save_auth(auth)
            return creds["access_token"]

        access_token = oauth_data.get("access_token")
        if self._service._is_access_token_valid(access_token):
            return access_token

        refresh_token = oauth_data.get("refresh_token")
        if refresh_token:
            try:
                oauth = await self._service.oauth_manager.refresh_token(refresh_token)
                auth["openai-codex"] = {"type": "oauth", **oauth}
                await self._service._save_auth(auth)
                return oauth["access_token"]
            except Exception as e:
                logger.warning(f"Refresh token failed, falling back to full OAuth login: {e}")

        creds = await self._service.oauth_manager.login()
        auth["openai-codex"] = {"type": "oauth", **creds}
        await self._service._save_auth(auth)
        return creds["access_token"]

    async def get_account_id(self) -> Optional[str]:
        token = await self.get_access_token()
        return self._service._extract_account_id(token)


class ChatGPTService:
    def __init__(self):
        self.config_dir = Path(settings.OPENAI_CODEX_CONFIG_DIR).expanduser()
        self.creds_file = self.config_dir / "auth.json"
        self._runtime_histories: Dict[str, List[ChatMessage]] = {}
        self.oauth_manager = OAuthManager()
        self._ensure_config_dir()

        self._tool_registry = ToolRegistry(self._build_tool_specs())
        self._agent = ChatAgent(
            config=AgentConfig(
                model=settings.OPENAI_CODEX_DEFAULT_MODEL,
                api_url=settings.OPENAI_CODEX_API_URL,
                timeout_seconds=60.0,
                max_tool_rounds=5,
                instructions="You are a helpful AI assistant. Use tools when needed to answer correctly.",
                stream_enabled=True,
            ),
            auth_provider=_LegacyOAuthProvider(self),
            session_store=_LegacySessionStore(self),
            tool_registry=self._tool_registry,
        )

    def _build_tool_specs(self) -> List[ToolSpec]:
        specs: List[ToolSpec] = []
        for schema in get_tool_schemas():
            parameters = schema.get("parameters", {})
            description = schema.get("description", "")
            name = schema.get("name", "")
            strict = schema.get("strict", True)

            async def handler(args: Dict[str, Any], _context: ToolContext, tool_name: str = name) -> Any:
                return await execute_tool(tool_name, args)

            specs.append(
                ToolSpec(
                    name=name,
                    description=description,
                    parameters=parameters,
                    handler=handler,
                    strict=strict,
                )
            )
        return specs

    def _ensure_config_dir(self):
        self.config_dir.mkdir(parents=True, exist_ok=True)

    async def _load_auth(self) -> Dict[str, Any]:
        try:
            redis_data = await redis_client.get(settings.OPENAI_CODEX_REDIS_AUTH_KEY)
            if redis_data:
                parsed = json.loads(redis_data)
                if isinstance(parsed, dict):
                    return parsed
        except Exception as exc:
            logger.warning(f"Failed to read ChatGPT OAuth credentials from Redis: {exc}")

        if self.creds_file.exists():
            try:
                return json.loads(self.creds_file.read_text())
            except Exception:
                pass
        return {}

    async def _save_auth(self, auth: Dict[str, Any]):
        try:
            await redis_client.set(settings.OPENAI_CODEX_REDIS_AUTH_KEY, json.dumps(auth))
        except Exception as exc:
            logger.warning(f"Failed to write ChatGPT OAuth credentials to Redis: {exc}")
        self.creds_file.write_text(json.dumps(auth, indent=2))

    def _is_access_token_valid(self, access_token: Optional[str], skew_seconds: int = 60) -> bool:
        if not access_token:
            return False
        try:
            payload_b64 = access_token.split(".")[1]
            padding = "=" * (-len(payload_b64) % 4)
            payload_json = base64.urlsafe_b64decode(payload_b64 + padding).decode()
            payload = json.loads(payload_json)
            exp = payload.get("exp")
            if exp is None:
                return True
            return int(exp) > int(time.time()) + skew_seconds
        except Exception:
            return True

    async def get_authenticated_client(self, auth: Dict[str, Any]) -> str:
        oauth_data = auth.get("openai-codex")
        if not oauth_data:
            creds = await self.oauth_manager.login()
            auth["openai-codex"] = {"type": "oauth", **creds}
            await self._save_auth(auth)
            return creds["access_token"]

        access_token = oauth_data.get("access_token")
        if self._is_access_token_valid(access_token):
            return access_token

        refresh_token = oauth_data.get("refresh_token")
        if not refresh_token:
            creds = await self.oauth_manager.login()
            auth["openai-codex"] = {"type": "oauth", **creds}
            await self._save_auth(auth)
            return creds["access_token"]

        try:
            oauth = await self.oauth_manager.refresh_token(refresh_token)
            auth["openai-codex"] = {"type": "oauth", **oauth}
            await self._save_auth(auth)
            return oauth["access_token"]
        except Exception as e:
            logger.warning(f"Refresh token failed, falling back to full OAuth login: {e}")
            creds = await self.oauth_manager.login()
            auth["openai-codex"] = {"type": "oauth", **creds}
            await self._save_auth(auth)
            return creds["access_token"]

    def _extract_account_id(self, access_token: str) -> Optional[str]:
        try:
            payload_b64 = access_token.split(".")[1]
            padding = "=" * (4 - len(payload_b64) % 4)
            payload_json = base64.b64decode(payload_b64 + padding).decode()
            payload = json.loads(payload_json)
            return payload.get("account_id")
        except Exception:
            return None

    # Backward-compatible helper methods used in tests.
    def _load_history(self, continue_session: bool, disable_history: bool, session_id: str) -> List[ChatMessage]:
        if not disable_history and continue_session:
            history = self._runtime_histories.get(session_id, [])
            return [ChatMessage(**m.model_dump()) for m in history]
        return []

    def _save_history(self, messages: List[ChatMessage], disable_history: bool, session_id: str):
        if disable_history:
            return
        self._runtime_histories[session_id] = [ChatMessage(**m.model_dump()) for m in messages]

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

    def _sanitize_input_payload(self, input_payload: List[Dict[str, Any]] | str) -> List[Dict[str, Any]] | str:
        return self._agent._sanitize_input_payload(input_payload)

    def _get_tools(self) -> List[Dict[str, Any]]:
        return self._tool_registry.list_schemas()

    async def _call_function(self, name: str, args: Dict[str, Any]) -> Any:
        return await execute_tool(name, args)

    async def _manage_alerts(self, args: Dict[str, Any]) -> Dict[str, Any]:
        return await execute_tool("manage_alerts", args)

    def get_sample_tool_calling_request(self) -> Dict[str, Any]:
        return {
            "model": settings.OPENAI_CODEX_DEFAULT_MODEL,
            "input": "What is 12.5 plus 7.3? Use the add_numbers tool.",
            "tools": self._get_tools(),
            "tool_choice": "auto",
            "store": False,
        }

    def get_sample_tool_calling_followup(self) -> List[Dict[str, Any]]:
        return [
            {
                "type": "function_call_output",
                "call_id": "call_123",
                "output": json.dumps({"result": 19.8}),
            }
        ]

    async def get_completion(
        self,
        prompt: str,
        file_path: Optional[str] = None,
        continue_session: bool = False,
        disable_history: bool = False,
        session_id: str = "default",
    ) -> ChatCompletionResponse:
        attachments = ChatAgent.attachments_from_file(file_path) if file_path else None
        try:
            response = await self._agent.complete(
                prompt=prompt,
                session_id=session_id,
                continue_session=continue_session,
                disable_history=disable_history,
                attachments=attachments,
                extra_context={"session_id": session_id},
            )
            return ChatCompletionResponse(content=[ContentItem(type="text", text=response.text)])
        except Exception as e:
            return ChatCompletionResponse(content=[], error=str(e))


chatgpt_service = ChatGPTService()


async def main():
    parser = argparse.ArgumentParser(description="ChatGPT CLI in Python")
    parser.add_argument("prompt", nargs="?", default="Hello! What is the capital of France?", help="User prompt")
    parser.add_argument("-f", "--file", help="Path to file or image")
    parser.add_argument("-c", "--continue", action="store_true", dest="continue_session", help="Continue session")
    parser.add_argument("--no-history", action="store_true", help="Disable history")
    parser.add_argument(
        "--print-tool-example",
        action="store_true",
        help="Print a sample Responses API tool-calling request and follow-up payload.",
    )

    args = parser.parse_args()

    try:
        if args.print_tool_example:
            print("# Sample tool-calling request")
            print(json.dumps(chatgpt_service.get_sample_tool_calling_request(), indent=2))
            print("\n# Sample follow-up tool output")
            print(json.dumps(chatgpt_service.get_sample_tool_calling_followup(), indent=2))
            return

        response = await chatgpt_service.get_completion(
            prompt=args.prompt,
            file_path=args.file,
            continue_session=args.continue_session,
            disable_history=args.no_history,
        )

        if response.error:
            logger.error(f"Error: {response.error}")
        else:
            for item in response.content:
                if item.type == "text":
                    print(item.text)
    except Exception as e:
        logger.exception(f"Application error: {e}")


if __name__ == "__main__":
    asyncio.run(main())
